"""Prévisions notées : un agent annonce une probabilité, le marché dit s'il avait raison.

Question posée chaque semaine pour les actions du S&P 100 (vingt tirées au sort la première semaine) : « quelle est la probabilité que
cette action fasse mieux que le S&P 500 sur les vingt prochaines séances ? »

    python previsions.py sceller dossiers/2027-01-04 --modele claude-opus-5-6      (lit previsions.json dans le dossier)
    python previsions.py groupe dossiers/2027-01-04 --modele claude-opus-5-6       (moyenne de cinq avis : previsions.json, previsions-2.json...)
    python previsions.py notes

Repères : pile ou face (50 % partout), « non » partout, et une règle mécanique, « la tendance continue ».
Critère principal, fixé avant tout résultat : le classement. Il se juge une seule fois, à la fin du duel.
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import duel
import engine

JOURNAL = duel.ROOT / "previsions.jsonl"
SIZE, HORIZON = 20, 20                        # actions la première semaine, séances
ALL_SINCE = pd.Timestamp("2027-01-04")        # ensuite, toutes les actions : un vrai talent se repère mieux
ROLES = ["généraliste", "tendance", "valorisation", "révisions", "actualité et risque"]      # le premier est l'agent seul
OPINIONS = len(ROLES)
ROLES_SINCE = pd.Timestamp("2027-01-04")      # avant : cinq fois le même généraliste, comme point de comparaison
LAST_WEEK = duel.END - pd.Timedelta(days=35)  # après, vingt séances ne tiennent plus avant la fin du duel
TREND = 0.05                                  # la règle mécanique annonce 55 % ou 45 %
BLOCK, MIN_BLOCKS = 4, 3                      # semaines par bloc (une fenêtre de vingt séances), blocs pour une marge d'erreur
STUDENT = {2: 2.920, 3: 2.353, 4: 2.132, 5: 2.015}      # seuils à 90 % selon le nombre de blocs moins un
BINS = [0, .45, .5, .55, .6, 1]
BIN_NAMES = ["moins de 45 %", "45 à 50 %", "50 à 55 %", "55 à 60 %", "60 % et plus"]


def panel(monday: pd.Timestamp) -> list[str]:
    """Les questions de la semaine, que ni l'agent ni personne ne choisit : tout le S&P 100, ou vingt tirées au sort au début."""
    names = sorted(set(duel.universe()[0]) - {"GOOG"})      # GOOG et GOOGL sont la même société
    if pd.Timestamp(monday) >= ALL_SINCE:
        return names
    return sorted(random.Random(f"previsions-{pd.Timestamp(monday).date()}").sample(names, SIZE))


def questions(monday: pd.Timestamp, table: pd.DataFrame) -> list[str]:
    """Le panel, sans les actions qui n'ont plus de cours : leur résultat serait impossible à mesurer."""
    return [t for t in panel(monday) if pd.notna(table["cours"].get(t))]


def trend_rule(table: pd.DataFrame, names: list[str]) -> dict[str, float]:
    """55 % si l'action a battu le S&P 500 sur six mois, 45 % sinon."""
    past = table["perf_6m"]
    return {t: .5 + TREND if past[t] > past["SPY"] else .5 - TREND for t in names}


def _start(moment: datetime, monday: pd.Timestamp) -> pd.Timestamp:
    """Première séance après la prévision, jamais avant le lundi du dossier."""
    return max(engine.next_session(moment), monday)


def validate(entry: dict, previous: list[dict]) -> None:
    """Toutes les règles d'une série. Sert au moment de sceller, puis au contrôle public de chaque ligne."""
    moment, monday = datetime.fromisoformat(entry["fait_le"]), pd.Timestamp(entry["semaine"])
    if duel.week_of_execution(moment) != tuple(monday.isocalendar())[:2]:
        raise ValueError(f"le dossier {entry['semaine']} n'est pas celui de la semaine à venir")
    duel.check_common(entry, moment, datetime.fromisoformat(previous[-1]["fait_le"]) if previous else None)
    mine, group = [e for e in previous if e["semaine"] == entry["semaine"]], "avis" in entry
    if any(("avis" in e) == group for e in mine):
        raise ValueError(f"les {'avis' if group else 'prévisions'} du {entry['semaine']} sont déjà {'scellés' if group else 'scellées'}")
    if group and not mine:
        raise ValueError("sceller d'abord la prévision de l'agent seul")
    if group and _start(moment, monday) != _start(datetime.fromisoformat(mine[0]["fait_le"]), monday):
        raise ValueError("trop tard : le marché a ouvert depuis la prévision de l'agent seul")
    opinions = entry["avis"] if group else [entry["probabilites"]]
    names = set(mine[0]["probabilites"] if group else opinions[0])
    missing = set(panel(monday)) - names
    if not names <= set(panel(monday)) or len(missing) > duel.MAX_ABSENT or any(set(o) != names for o in opinions):
        raise ValueError(f"actions manquantes ou en trop dans la série du {entry['semaine']}")
    if not all(.01 <= p <= .99 for o in opinions for p in o.values()):
        raise ValueError("chaque probabilité doit être comprise entre 1 et 99 %")
    if group and (len(opinions) != OPINIONS or opinions[0] != mine[0]["probabilites"] or entry["moyenne"] != _mean(opinions)):
        raise ValueError(f"la moyenne du {entry['semaine']} ne correspond pas aux cinq avis")


def _mean(opinions: list[dict[str, float]]) -> dict[str, float]:
    return {t: round(float(np.mean([o[t] for o in opinions])), 4) for t in sorted(opinions[0])}


def _read(file: Path, expected: list[str]) -> tuple[dict[str, float], dict]:
    data = json.loads(file.read_text(encoding="utf-8"))
    chances = {t: float(p) / 100 for t, p in data["probabilites"].items()}
    if sorted(chances) != expected:
        raise ValueError(f"{file.name}, actions manquantes ou en trop : {sorted(set(chances) ^ set(expected))}")
    if not all(.01 <= p <= .99 for p in chances.values()):
        raise ValueError(f"{file.name} : chaque probabilité doit être comprise entre 1 et 99 %")
    return chances, data.get("pourquoi", {})


def _append(entry: dict, entries: list[dict], path: Path) -> dict:
    entry = {"n": len(entries) + 1} | {k: v for k, v in entry.items() if k != "modele" or v}
    validate(entry, entries)
    sealed = engine.seal(entry, entries)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(sealed, ensure_ascii=False) + "\n")
    return sealed


def seal(folder: Path, now: datetime | None = None, path: Path = JOURNAL, model: str = "") -> dict:
    """Vérifie puis scelle les prévisions du dossier. Une seule série par semaine, sans retour en arrière."""
    now = now or datetime.now(timezone.utc)
    monday = pd.Timestamp(folder.name)
    table = pd.read_csv(folder / "chiffres.csv", index_col="ticker")
    chances, reasons = _read(folder / "previsions.json", questions(monday, table))
    entries = duel.load_journal(path)
    return _append({"semaine": folder.name, "fait_le": now.isoformat(timespec="seconds"), "probabilites": chances,
                    "tendance": trend_rule(table, sorted(chances)), "pourquoi": reasons, "modele": model}, entries, path)


def seal_group(folder: Path, now: datetime | None = None, path: Path = JOURNAL, model: str = "") -> dict:
    """Scelle les cinq avis de la semaine et leur moyenne, à côté de la prévision de l'agent seul.

    Refusé si le marché a ouvert entre les deux : la moyenne profiterait d'une information que l'agent seul n'avait pas.
    """
    now = now or datetime.now(timezone.utc)
    entries = duel.load_journal(path)
    mine = [e for e in entries if e["semaine"] == folder.name]
    if not mine:
        raise ValueError("sceller d'abord la prévision de l'agent seul")
    names = sorted(mine[0]["probabilites"])
    others = [_read(folder / f"previsions-{i}.json", names)[0] for i in range(2, OPINIONS + 1)]
    opinions = [mine[0]["probabilites"], *others]
    return _append({"semaine": folder.name, "fait_le": now.isoformat(timespec="seconds"), "avis": opinions, "moyenne": _mean(opinions),
                    "specialites": ROLES if pd.Timestamp(folder.name) >= ROLES_SINCE else None, "modele": model}, entries, path)


def outcomes(entries: list[dict], opens: pd.DataFrame, closes: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par prévision. ``reussi`` : 1 si l'action a battu SPY, 0 sinon, vide tant que ce n'est pas fini.

    Mesure : de l'ouverture qui suit la prévision à la clôture de la vingtième séance, dividendes compris.
    """
    rows, groups = [], {e["semaine"]: e for e in entries if "avis" in e}
    for entry in (e for e in entries if "avis" not in e):
        group = groups.get(entry["semaine"])
        start = engine.execution_date(datetime.fromisoformat(entry["fait_le"]), closes.index[closes.index >= duel.START])
        window = closes.index[closes.index >= start][:HORIZON] if start is not None else []
        done = len(window) == HORIZON
        growth = closes.loc[window[-1]] / opens.loc[start] - 1 if done else None
        for ticker, chance in entry["probabilites"].items():
            gap = growth[ticker] - growth["SPY"] if done else np.nan
            rows.append({"semaine": entry["semaine"], "ticker": ticker, "p": chance, "tendance": entry["tendance"][ticker],
                         "moyenne": group["moyenne"][ticker] if group else np.nan,
                         "desaccord": float(np.std([o[ticker] for o in group["avis"]])) if group else np.nan,
                         **({f"avis_{r}": o[ticker] for r, o in zip(group["specialites"], group["avis"])} if group and group.get("specialites") else {}),
                         "ecart": gap, "reussi": float(gap > 0) if gap == gap else np.nan, "fini": done})
    return pd.DataFrame(rows, columns=["semaine", "ticker", "p", "tendance", "moyenne", "desaccord", *(f"avis_{r}" for r in ROLES), "ecart", "reussi", "fini"])


def _interval(weeks: pd.Series) -> tuple[float, float] | None:
    """Intervalle à 90 % de la moyenne, à partir de blocs d'au moins quatre semaines.

    Les fenêtres de vingt séances se chevauchent : deux semaines voisines partagent l'essentiel de leur résultat. On compare
    donc les moyennes des blocs entre elles (test de Student), au lieu de compter chaque semaine comme un essai séparé.
    """
    count = len(weeks) // BLOCK
    if count < MIN_BLOCKS:
        return None
    means = np.array([part.mean() for part in np.array_split(weeks.to_numpy(dtype=float), count)])
    margin = STUDENT[count - 1] * means.std(ddof=1) / count ** .5
    return float(means.mean() - margin), float(means.mean() + margin)


def _weekly_ranking(done: pd.DataFrame, name: str) -> pd.Series:
    return pd.Series([g[name].rank().corr(g["ecart"].rank()) for _, g in done.groupby("semaine")
                      if g[name].nunique() > 1 and g["ecart"].nunique() > 1], dtype=float)


def _ranking(done: pd.DataFrame, name: str) -> float | None:
    """Corrélation de rang moyenne par semaine entre probabilité et écart réel : 1 parfait, 0 hasard, -1 à l'envers."""
    weeks = _weekly_ranking(done, name)
    return float(weeks.mean()) if len(weeks) else None


def _side(done: pd.DataFrame, name: str) -> float | None:
    """Part des avis du bon côté de 50 % ; répondre 50 % n'est pas un avis."""
    sided = done[(done[name] - .5).abs() > 1e-9]
    return float(((sided[name] > .5) == (sided["reussi"] == 1)).mean()) if len(sided) else None


def _group(done: pd.DataFrame) -> dict | None:
    """La moyenne fait-elle mieux que l'agent seul, sur les mêmes prévisions ? Se trompe-t-on plus en cas de désaccord ?"""
    done = done.dropna(subset=["moyenne"])
    if done.empty:
        return None
    alone, mean = ((done[name] - done["reussi"]) ** 2 for name in ("p", "moyenne"))
    split = done["desaccord"] > done["desaccord"].median()
    return {"nombre": len(done), "erreur": float(mean.mean()), "bon_sens": _side(done, "moyenne"), "classement": _ranking(done, "moyenne"),
            "gain": float((alone - mean).mean()), "gain_90": _interval((alone - mean).groupby(done["semaine"]).mean()),
            "bon_sens_accord": _side(done[~split], "moyenne"), "bon_sens_desaccord": _side(done[split], "moyenne")}


def _roles(done: pd.DataFrame) -> list[dict]:
    """Notes de chaque spécialité, sur les semaines où elles existent."""
    done = done.dropna(subset=[c for c in done if c.startswith("avis_")])
    if done.empty or "avis_tendance" not in done:
        return []
    return [{"role": r, "nombre": len(done), "erreur": float(((done[f"avis_{r}"] - done["reussi"]) ** 2).mean()),
             "bon_sens": _side(done, f"avis_{r}"), "classement": _ranking(done, f"avis_{r}")} for r in ROLES]


def score(rows: pd.DataFrame) -> dict:
    """Notes sur les prévisions terminées. Erreur = score de Brier : 0 parfait, 0,25 pour qui répond toujours 50 %."""
    done = rows.dropna(subset=["reussi"])
    result = {"terminees": len(done), "en_cours": int((~rows["fini"].astype(bool)).sum()),
              "sans_cours": int((rows["fini"].astype(bool) & rows["reussi"].isna()).sum()), "semaines": done["semaine"].nunique()}
    if done.empty:
        return result
    error = {name: (done[name] - done["reussi"]) ** 2 for name in ("p", "tendance")}
    groups = done.groupby(pd.cut(done["p"], BINS, labels=BIN_NAMES, right=False), observed=True)
    return result | {
        "erreur": float(error["p"].mean()), "erreur_tendance": float(error["tendance"].mean()),
        "gain": float(.25 - error["p"].mean()), "gain_90": _interval((.25 - error["p"]).groupby(done["semaine"]).mean()),
        "bon_sens": _side(done, "p"), "bon_sens_tendance": _side(done, "tendance"), "groupe": _group(done), "roles": _roles(done),
        "classement": _ranking(done, "p"), "classement_90": _interval(_weekly_ranking(done, "p")), "classement_tendance": _ranking(done, "tendance"),
        "part_reussie": float(done["reussi"].mean()), "bon_sens_non": float(1 - done["reussi"].mean()),
        "calibration": [{"tranche": name, "nombre": len(g), "annonce": float(g["p"].mean()), "reel": float(g["reussi"].mean())}
                        for name, g in groups]}


def report(opens: pd.DataFrame, closes: pd.DataFrame, path: Path = JOURNAL) -> dict:
    entries = duel.load_journal(path)
    rows = outcomes(entries, opens, closes)
    return {"notes": score(rows) | {"definitif": bool(len(closes)) and closes.index[-1] >= duel.END}, "derniere": next((e for e in reversed(entries) if "avis" not in e), None),
            "groupe": next((e for e in reversed(entries) if "avis" in e), None)}


def verdict(notes: dict) -> str:
    """Une seule conclusion, sur le classement et à la fin : la relire chaque semaine multiplierait les fausses alertes."""
    sure = notes["classement_90"]
    if sure is None:
        return f"Trop tôt : il faut au moins {BLOCK * MIN_BLOCKS} semaines notées."
    text = ("l'agent classe les actions mieux que le hasard" if sure[0] > 0 else "l'agent classe les actions moins bien que le hasard"
            if sure[1] < 0 else "le classement de l'agent peut venir de la chance")
    return f"Verdict final : {text}." if notes.get("definitif") else f"Provisoire, le verdict se lit le 28 juin : {text}."


def summary(notes: dict) -> str:
    if not notes["terminees"]:
        return f"Prévisions : {notes['en_cours']} en cours, aucune terminée"
    side = "–" if notes["bon_sens"] is None else f"{notes['bon_sens']:.0%}"
    rank = "–" if notes["classement"] is None else f"{notes['classement']:+.2f}"
    lost = f" {notes['sans_cours']} sans cours." if notes["sans_cours"] else ""
    return (f"Prévisions : {notes['terminees']} terminées, classement {rank} (hasard 0). {verdict(notes)}{lost} Bon sens {side} "
            f"(tendance {notes['bon_sens_tendance']:.0%}, « non » partout {notes['bon_sens_non']:.0%}), erreur {notes['erreur']:.4f} (tendance {notes['erreur_tendance']:.4f}, pile ou face 0.2500)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="commande", required=True)
    for name in ("sceller", "groupe"):
        command = commands.add_parser(name)
        command.add_argument("dossier", type=Path)
        command.add_argument("--modele", required=True, help="identifiant exact du modèle")
    commands.add_parser("notes")
    args = parser.parse_args()
    if args.commande == "sceller":
        entry = seal(args.dossier.resolve(), model=args.modele)
        print(f"Série n° {entry['n']} scellée ({len(entry['probabilites'])} prévisions), empreinte {entry['hash'][:12]}")
    elif args.commande == "groupe":
        entry = seal_group(args.dossier.resolve(), model=args.modele)
        print(f"Moyenne de {len(entry['avis'])} avis scellée, empreinte {entry['hash'][:12]}")
    else:
        print(summary(report(*duel.fetch(set(duel.universe()[0])))["notes"]))


if __name__ == "__main__":
    main()
