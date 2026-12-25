"""Duel de portefeuilles fictifs : le vôtre contre une équipe d'agents Claude.

    python duel.py decider vous "MSFT, NVDA, MC.PA" --egal --pourquoi "..."
    python duel.py decider equipe "MSFT 12, XLV 20" --modele claude-opus-5-6 --pourquoi "..."      (poids en %)
    python duel.py garder equipe --modele claude-opus-5-6 --pourquoi "..."  (ne rien changer cette semaine, scellé aussi)
    python duel.py regle dossiers/2026-12-28                                (règle automatique de la semaine)
    python duel.py point                                                    (met à jour le classement)

Aucun ordre réel n'est passé.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

import engine

ROOT = Path(__file__).parent
JOURNAL = ROOT / "journal.jsonl"
START, END = pd.Timestamp("2026-12-28"), pd.Timestamp("2027-06-28")
BOOKS = {"vous": "Vous", "equipe": "Équipe d'agents", "solo": "Agent seul", "regle": "Règle automatique", "sp500": "S&P 500"}
CLAUDE = ("equipe", "solo")
PLAYERS = ("vous", *CLAUDE)       # la règle et l'indice sont des repères, ils ne peuvent pas gagner
LIMITED = (*CLAUDE, "regle")      # mêmes plafonds et même univers
RULE_SIZE = 10
MODEL_SINCE = datetime(2027, 1, 1, tzinfo=timezone.utc)      # ensuite, chaque ligne des agents nomme son modèle
EURO = (".PA", ".AS", ".DE", ".MI", ".MC", ".BR")
FX = "EURUSD=X"
MAX_ABSENT = 5                   # au-delà, c'est une panne de Yahoo et non une action disparue


def universe() -> tuple[dict, dict]:
    data = json.loads((ROOT / "universe.json").read_text(encoding="utf-8"))
    return data["stocks"], data["etfs"]


def load_journal(path: Path = JOURNAL) -> list[dict]:
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    engine.verify(entries)
    return entries


def parse_weights(text: str, equal: bool = False) -> dict[str, float]:
    """« MSFT 12, XLV 20 » en pourcentages, ou une simple liste avec ``equal``."""
    weights: dict[str, float] = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        match = re.fullmatch(r"([A-Za-z0-9.\-]+)(?:\s+([\d.]+)\s*%?)?", part)
        if not match or (match[2] is None) != equal:
            raise ValueError(f"ligne illisible : {part!r}")
        ticker = match[1].upper()
        if ticker in weights:
            raise ValueError(f"{ticker} apparaît deux fois")
        weights[ticker] = 0.0 if equal else float(match[2]) / 100
    return {t: 1 / len(weights) for t in weights} if equal else weights


def to_dollars(opens: pd.DataFrame, closes: pd.DataFrame, sessions: pd.DatetimeIndex) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Convertit les valeurs en euros et aligne tout sur les séances de New York.

    Un jour où Paris est fermé et New York ouvert, la valeur garde son dernier cours connu.
    """
    fx_open, fx_close = opens[FX].ffill(), closes[FX].ffill()
    opens, closes = opens.drop(columns=FX), closes.drop(columns=FX)
    for ticker in closes.columns:
        if ticker.endswith(EURO):
            last = closes[ticker].ffill()
            opens[ticker] = opens[ticker].fillna(last.shift(1)) * fx_open
            closes[ticker] = last * fx_close
        elif "." in ticker:
            raise ValueError(f"{ticker} : place boursière non gérée (seulement New York et zone euro)")
    return opens.loc[sessions], closes.loc[sessions].ffill()


def fetch(tickers: set[str], since: str = "2026-12-14", now: datetime | None = None,
          optional: set[str] = frozenset()) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Ouvertures et clôtures en dollars, dividendes compris, séances terminées seulement.

    ``tickers`` : indispensables, erreur s'il en manque un. ``optional`` : une absente est signalée et laissée vide.
    """
    import yfinance as yf

    needed = {*tickers, "SPY"} | ({FX} if any(t.endswith(EURO) for t in tickers) else set())
    raw = yf.download(sorted({*needed, *optional, FX}), start=since, auto_adjust=True, progress=False, timeout=20)
    now = (now or datetime.now(timezone.utc)).astimezone(engine.NEW_YORK)
    today = pd.Timestamp(now.date())
    raw = raw[raw.index <= (today if (now.hour, now.minute) >= (16, 20) else today - timedelta(days=1))]
    opens, closes = raw["Open"].copy(), raw["Close"].copy()
    absent = {t for t in {*needed, *optional} if closes[t].isna().all()}
    if absent & needed:
        raise ValueError(f"aucun cours pour {', '.join(sorted(absent & needed))}")
    if len(absent) > MAX_ABSENT:
        raise ValueError(f"{len(absent)} actions sans cours : panne probable de Yahoo, réessayer plus tard")
    if absent:
        print(f"SANS COURS, ignorées car personne ne les détient : {', '.join(sorted(absent))}", file=sys.stderr)
    return to_dollars(opens, closes, closes.index[closes["SPY"].notna()])


def first_session(moment: datetime) -> pd.Timestamp:
    """Séance où une décision prise à ``moment`` doit s'exécuter, jamais avant le départ."""
    return max(engine.next_session(moment), START)


def week_of_execution(moment: datetime) -> tuple[int, int]:
    """Semaine (année, numéro) de cette séance."""
    return tuple(first_session(moment).isocalendar())[:2]


def check_common(entry: dict, moment: datetime, latest: datetime | None) -> None:
    """Vrai pour une décision comme pour une prévision : l'ordre des dates et le modèle utilisé."""
    if latest and moment < latest:
        raise ValueError(f"entrée antidatée : {moment.isoformat()} vient après {latest.isoformat()} dans le journal")
    if moment >= MODEL_SINCE and entry.get("portefeuille", "equipe") in CLAUDE and not entry.get("modele"):
        raise ValueError("le modèle utilisé doit être indiqué")


def validate(entry: dict, previous: list[dict]) -> None:
    """Toutes les règles d'une décision. Sert au moment de sceller, puis au contrôle public de chaque ligne."""
    book, moment = entry["portefeuille"], datetime.fromisoformat(entry["decide_le"])
    if book not in (*LIMITED, "vous"):
        raise ValueError(f"portefeuille inconnu : {book}")
    mine = [e for e in previous if e["portefeuille"] == book]
    if "garder" in entry:
        if entry["garder"] is not True or "poids" in entry or book not in LIMITED or not any("poids" in e for e in mine):
            raise ValueError("« garder » se scelle seul, pour un portefeuille d'agents ou la règle, et après une première décision")
        if any(week_of_execution(datetime.fromisoformat(e["decide_le"])) == week_of_execution(moment) for e in mine):
            raise ValueError("une décision est déjà scellée pour cette semaine")
    elif book in LIMITED:
        engine.check_claude_limits(entry["poids"], *universe())
    else:
        engine.check_weights(entry["poids"])
    check_common(entry, moment, datetime.fromisoformat(previous[-1]["decide_le"]) if previous else None)
    today = pd.Timestamp(moment.astimezone(engine.NEW_YORK).date())
    for old in (datetime.fromisoformat(e["decide_le"]) for e in mine):
        if week_of_execution(old) == week_of_execution(moment) and first_session(old) <= today:
            raise ValueError("une seule décision par semaine : celle de cette semaine est déjà exécutée")


def decide(book: str, weights: dict[str, float] | None, reason: str, now: datetime | None = None,
           path: Path = JOURNAL, model: str = "") -> dict:
    """Scelle une décision, datée par l'horloge et jamais par l'appelant. Sans poids : ne rien changer, choix tracé mais sans ordre."""
    now = now or datetime.now(timezone.utc)
    entries = load_journal(path)
    entry = {"n": len(entries) + 1, "portefeuille": book, "decide_le": now.isoformat(timespec="seconds"),
             **({"garder": True} if weights is None else {"poids": weights}), "pourquoi": reason} | ({"modele": model} if model else {})
    validate(entry, entries)
    entry = engine.seal(entry, entries)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def deadline(day: pd.Timestamp) -> str:
    return f"à publier avant le {day:%d/%m/%Y} à 9 h 30, heure de New York"


def rule_weights(table: pd.DataFrame, stocks) -> dict[str, float]:
    """Les dix actions qui ont le plus monté en six mois, à parts égales. Aucun jugement, aucun réglage."""
    past = table["perf_6m"].reindex(sorted(set(stocks) - {"GOOG"})).dropna()      # GOOG et GOOGL : même société
    best = past.sort_values(ascending=False, kind="stable").index[:RULE_SIZE]
    return {t: 1 / RULE_SIZE for t in best}


def apply_rule(folder: Path, now: datetime | None = None, path: Path = JOURNAL) -> dict | None:
    """Scelle la semaine de la règle : ses dix actions, ou « garder » si la liste est la même. Rien si c'est déjà fait."""
    now = now or datetime.now(timezone.utc)
    if week_of_execution(now) != tuple(pd.Timestamp(folder.name).isocalendar())[:2]:
        raise ValueError(f"le dossier {folder.name} n'est pas celui de la semaine à venir")
    table = pd.read_csv(folder / "chiffres.csv", index_col="ticker")
    weights = rule_weights(table, universe()[0])
    mine = [e for e in load_journal(path) if e["portefeuille"] == "regle"]
    last = next((e["poids"] for e in reversed(mine) if "poids" in e), {})
    if set(last) == set(weights):
        done = any(week_of_execution(datetime.fromisoformat(e["decide_le"])) == week_of_execution(now) for e in mine)
        return None if done else decide("regle", None, "Même liste que la dernière fois : rien à échanger.", now, path)
    reason = "Les dix plus fortes hausses du S&P 100 sur six mois : " + ", ".join(
        f"{t} {table.at[t, 'perf_6m']:+.0%}".replace("%", " %") for t in weights) + "."
    return decide("regle", weights, reason, now, path)


def orders_of(book: str, entries: list[dict], sessions: pd.DatetimeIndex) -> list[tuple[pd.Timestamp, dict]]:
    sessions = sessions[(sessions >= START) & (sessions <= END)]
    found = ((engine.execution_date(datetime.fromisoformat(e["decide_le"]), sessions), e["poids"])
             for e in entries if e["portefeuille"] == book and "poids" in e)
    return [(day, weights) for day, weights in found if day is not None]


def winner(books: dict, final: bool) -> str:
    """Règle fixée avant le départ : le meilleur rendement gagne. Le Sharpe dit ensuite si le risque pris l'explique."""
    playing = {k: books[k] for k in PLAYERS if books[k]["rendement"] is not None}
    if not playing:
        return "Gagnant : le duel n'a pas commencé."
    first = max(playing, key=lambda k: playing[k]["rendement"])
    gain = f"{books[first]['rendement']:+.2%}".replace(".", ",").replace("%", " %")
    text = f"{'Gagnant' if final else 'En tête, provisoire'} : {books[first]['label']} ({gain})."
    if all(b["sharpe"] is not None for b in playing.values()):
        steady = max(playing, key=lambda k: playing[k]["sharpe"])
        text += (" En tête aussi une fois corrigé du risque." if steady == first else
                 f" Corrigé du risque (Sharpe), c'est {books[steady]['label']} : l'avance tient en partie au risque pris.")
    better = [books[k]["label"] for k in ("sp500", "regle") if (books[k]["rendement"] or 0) > books[first]["rendement"]]
    return text + (f" Fait moins bien que : {', '.join(better)}." if better else "")


def standings() -> dict:
    """Tout ce que montre le tableau de bord."""
    entries, (stocks, _) = load_journal(), universe()
    opens, closes = fetch({t for e in entries for t in e.get("poids", {})}, optional=set(stocks))
    opens, closes = opens[opens.index <= END], closes[closes.index <= END]
    books = {}
    for book, label in BOOKS.items():
        orders = [(START, {"SPY": 1.0})] if book == "sp500" else orders_of(book, entries, closes.index)
        if START not in closes.index:
            orders = []
        nav, trades, weights = engine.simulate(orders, opens, closes)
        mine = [e for e in entries if e["portefeuille"] == book]
        books[book] = {"label": label, "nav": nav, "trades": trades, "poids": weights,
                       "vise": next((e["poids"] for e in reversed(mine) if "poids" in e), {}), "decisions": mine, **engine.metrics(nav)}
    luck = engine.random_navs(list(stocks), START, opens, closes) if START in closes.index else pd.DataFrame()
    for data in books.values():
        data["mieux_que_hasard"] = (float((luck.iloc[-1] < data["nav"].iloc[-1]).mean())
                                    if len(luck) and len(data["nav"]) else None)
    from previsions import JOURNAL as FORECASTS, report

    models = sorted({e["modele"] for e in [*entries, *load_journal(FORECASTS)] if e.get("modele")})
    return {"modeles": models, "books": books, "gagnant": winner(books, closes.index[-1] >= END), "hasard": luck, "derniere_seance": closes.index[-1], "previsions": report(opens, closes)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="commande", required=True)
    new = commands.add_parser("decider")
    new.add_argument("portefeuille", choices=["vous", *CLAUDE])
    new.add_argument("poids")
    new.add_argument("--egal", action="store_true", help="même poids pour chaque ligne")
    new.add_argument("--pourquoi", default="")
    new.add_argument("--modele", default="", help="identifiant exact du modèle, obligatoire pour les agents")
    keep = commands.add_parser("garder")
    keep.add_argument("portefeuille", choices=CLAUDE)
    keep.add_argument("--pourquoi", required=True)
    keep.add_argument("--modele", required=True)
    commands.add_parser("point")
    commands.add_parser("regle").add_argument("dossier", type=Path)
    args = parser.parse_args()
    if args.commande == "decider":
        if args.portefeuille in CLAUDE and not args.modele:
            parser.error("--modele est obligatoire pour un portefeuille d'agents")
        weights = parse_weights(args.poids, args.egal)
        engine.check_weights(weights)
        fetch(set(weights))      # refuse une valeur sans cours avant de sceller
        entry = decide(args.portefeuille, weights, args.pourquoi, model=args.modele)
        print(f"Décision n° {entry['n']} scellée ({BOOKS[args.portefeuille]}), empreinte {entry['hash'][:12]}, "
              f"{deadline(first_session(datetime.fromisoformat(entry['decide_le'])))}")
        return
    if args.commande == "garder":
        entry = decide(args.portefeuille, None, args.pourquoi, model=args.modele)
        print(f"Décision n° {entry['n']} scellée ({BOOKS[args.portefeuille]}) : portefeuille gardé tel quel")
        return
    if args.commande == "regle":
        entry = apply_rule(args.dossier.resolve())
        print("Règle : semaine déjà scellée" if entry is None else
              f"Décision n° {entry['n']} scellée (Règle automatique) : {', '.join(entry.get('poids', ['liste inchangée']))}")
        return
    from dashboard import write
    from previsions import summary

    result = standings()
    for data in result["books"].values():
        score = "en attente de la première séance" if data["rendement"] is None else (
            f"{data['rendement']:+.2%}, perte max {data['perte_max']:.2%}, mieux que {data['mieux_que_hasard']:.0%} des tirages")
        print(f"{data['label']:<16} {score}")
    print(result["gagnant"])
    print(summary(result["previsions"]["notes"]))
    if len(result["modeles"]) > 1:
        print(f"ATTENTION, le modèle a changé pendant le duel : {', '.join(result['modeles'])}")
    print(f"Tableau de bord : {write(result, ROOT / 'tableau.html')}")


if __name__ == "__main__":
    main()
