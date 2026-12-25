"""Prévisions notées : un agent annonce une probabilité, le marché dit s'il avait raison.

Question posée chaque semaine pour vingt actions tirées au sort dans le S&P 100 : « quelle est la probabilité que
cette action fasse mieux que le S&P 500 sur les vingt prochaines séances ? »

    python previsions.py sceller dossiers/2026-12-28      (lit previsions.json dans le dossier)
    python previsions.py groupe dossiers/2026-12-28       (moyenne de cinq avis : previsions.json, previsions-2.json...)
    python previsions.py notes

Deux repères : pile ou face (50 % partout) et une règle mécanique, « la tendance continue ».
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
SIZE, HORIZON = 20, 20                        # actions par semaine, séances
ROLES = ["généraliste", "tendance", "valorisation", "révisions", "actualité et risque"]      # le premier est l'agent seul
OPINIONS = len(ROLES)
ROLES_SINCE = pd.Timestamp("2027-01-04")      # avant : cinq fois le même généraliste, comme point de comparaison
LAST_WEEK = duel.END - pd.Timedelta(days=35)  # après, vingt séances ne tiennent plus avant la fin du duel
TREND = 0.05                                  # la règle mécanique annonce 55 % ou 45 %
BINS = [0, .45, .5, .55, .6, 1]
BIN_NAMES = ["moins de 45 %", "45 à 50 %", "50 à 55 %", "55 à 60 %", "60 % et plus"]


def panel(monday: pd.Timestamp) -> list[str]:
    """Vingt actions tirées au sort, graine = date du lundi : ni l'agent ni personne ne choisit les questions."""
    names = sorted(set(duel.universe()[0]) - {"GOOG"})      # GOOG et GOOGL sont la même société
    return sorted(random.Random(f"previsions-{pd.Timestamp(monday).date()}").sample(names, SIZE))


def trend_rule(table: pd.DataFrame, names: list[str]) -> dict[str, float]:
    """55 % si l'action a battu le S&P 500 sur six mois, 45 % sinon."""
    past = table["perf_6m"]
    return {t: .5 + TREND if past[t] > past["SPY"] else .5 - TREND for t in names}


def _start(moment: datetime, monday: pd.Timestamp) -> pd.Timestamp:
    """Premier jour ouvré après la prévision, jamais avant le lundi du dossier."""
    return max(pd.Timestamp(moment.astimezone(engine.NEW_YORK).date()) + pd.offsets.BDay(1), monday)


def _read(file: Path, monday: pd.Timestamp) -> tuple[dict[str, float], dict]:
    data = json.loads(file.read_text(encoding="utf-8"))
    chances = {t: float(p) / 100 for t, p in data["probabilites"].items()}
    if sorted(chances) != panel(monday):
        raise ValueError(f"{file.name}, actions manquantes ou en trop : {sorted(set(chances) ^ set(panel(monday)))}")
    if not all(.01 <= p <= .99 for p in chances.values()):
        raise ValueError(f"{file.name} : chaque probabilité doit être comprise entre 1 et 99 %")
    return chances, data.get("pourquoi", {})


def _append(entry: dict, entries: list[dict], path: Path) -> dict:
    sealed = engine.seal({"n": len(entries) + 1} | entry, entries)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(sealed, ensure_ascii=False) + "\n")
    return sealed


def seal(folder: Path, now: datetime | None = None, path: Path = JOURNAL) -> dict:
    """Vérifie puis scelle les prévisions du dossier. Une seule série par semaine, sans retour en arrière."""
    now = now or datetime.now(timezone.utc)
    monday = pd.Timestamp(folder.name)
    if duel.week_of_execution(now) != tuple(monday.isocalendar())[:2]:
        raise ValueError(f"le dossier {folder.name} n'est pas celui de la semaine à venir")
    chances, reasons = _read(folder / "previsions.json", monday)
    entries = duel.load_journal(path)
    if any(e["semaine"] == folder.name for e in entries):
        raise ValueError(f"les prévisions du {folder.name} sont déjà scellées")
    table = pd.read_csv(folder / "chiffres.csv", index_col="ticker")
    return _append({"semaine": folder.name, "fait_le": now.isoformat(timespec="seconds"), "probabilites": chances,
                    "tendance": trend_rule(table, sorted(chances)), "pourquoi": reasons}, entries, path)


def seal_group(folder: Path, now: datetime | None = None, path: Path = JOURNAL) -> dict:
    """Scelle les cinq avis de la semaine et leur moyenne, à côté de la prévision de l'agent seul.

    Refusé si le marché a ouvert entre les deux : la moyenne profiterait d'une information que l'agent seul n'avait pas.
    """
    now, monday = now or datetime.now(timezone.utc), pd.Timestamp(folder.name)
    entries = duel.load_journal(path)
    mine = [e for e in entries if e["semaine"] == folder.name]
    if any("avis" in e for e in mine):
        raise ValueError(f"les avis du {folder.name} sont déjà scellés")
    if not mine:
        raise ValueError("sceller d'abord la prévision de l'agent seul")
    if _start(now, monday) != _start(datetime.fromisoformat(mine[0]["fait_le"]), monday):
        raise ValueError("trop tard : le marché a ouvert depuis la prévision de l'agent seul")
    others = [_read(folder / f"previsions-{i}.json", monday)[0] for i in range(2, OPINIONS + 1)]
    opinions = [mine[0]["probabilites"], *others]
    mean = {t: round(float(np.mean([o[t] for o in opinions])), 4) for t in panel(monday)}
    return _append({"semaine": folder.name, "fait_le": now.isoformat(timespec="seconds"), "avis": opinions, "moyenne": mean,
                    "specialites": ROLES if monday >= ROLES_SINCE else None}, entries, path)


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
                         "ecart": gap, "reussi": float(gap > 0) if gap == gap else np.nan})
    return pd.DataFrame(rows, columns=["semaine", "ticker", "p", "tendance", "moyenne", "desaccord", *(f"avis_{r}" for r in ROLES), "ecart", "reussi"])


def _interval(gain: pd.Series, draws: int = 2000, block: int = 4) -> tuple[float, float] | None:
    """Intervalle à 90 % du gain moyen, par blocs de quatre semaines car les fenêtres se chevauchent."""
    weeks = gain.to_numpy()
    if len(weeks) < 2 * block:
        return None
    starts = np.random.default_rng(2026).integers(0, len(weeks), (draws, -(-len(weeks) // block)))
    picks = ((starts[:, :, None] + np.arange(block)) % len(weeks)).reshape(draws, -1)[:, :len(weeks)]
    low, high = np.quantile(weeks[picks].mean(axis=1), [.05, .95])
    return float(low), float(high)


def _ranking(done: pd.DataFrame, name: str) -> float | None:
    """Corrélation de rang moyenne par semaine entre probabilité et écart réel : 1 parfait, 0 hasard, -1 à l'envers."""
    weeks = [g[name].rank().corr(g["ecart"].rank()) for _, g in done.groupby("semaine") if g[name].nunique() > 1 and g["ecart"].nunique() > 1]
    return float(np.mean(weeks)) if weeks else None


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
    result = {"terminees": len(done), "en_cours": len(rows) - len(done), "semaines": done["semaine"].nunique()}
    if done.empty:
        return result
    error = {name: (done[name] - done["reussi"]) ** 2 for name in ("p", "tendance")}
    groups = done.groupby(pd.cut(done["p"], BINS, labels=BIN_NAMES, right=False), observed=True)
    return result | {
        "erreur": float(error["p"].mean()), "erreur_tendance": float(error["tendance"].mean()),
        "gain": float(.25 - error["p"].mean()), "gain_90": _interval((.25 - error["p"]).groupby(done["semaine"]).mean()),
        "bon_sens": _side(done, "p"), "bon_sens_tendance": _side(done, "tendance"), "groupe": _group(done), "roles": _roles(done),
        "classement": _ranking(done, "p"), "classement_tendance": _ranking(done, "tendance"),
        "part_reussie": float(done["reussi"].mean()),
        "calibration": [{"tranche": name, "nombre": len(g), "annonce": float(g["p"].mean()), "reel": float(g["reussi"].mean())}
                        for name, g in groups]}


def report(opens: pd.DataFrame, closes: pd.DataFrame, path: Path = JOURNAL) -> dict:
    entries = duel.load_journal(path)
    rows = outcomes(entries, opens, closes)
    return {"notes": score(rows), "derniere": next((e for e in reversed(entries) if "avis" not in e), None),
            "groupe": next((e for e in reversed(entries) if "avis" in e), None)}


def summary(notes: dict) -> str:
    if not notes["terminees"]:
        return f"Prévisions : {notes['en_cours']} en cours, aucune terminée"
    side = "–" if notes["bon_sens"] is None else f"{notes['bon_sens']:.0%}"
    return (f"Prévisions : {notes['terminees']} terminées, bon sens {side} (tendance {notes['bon_sens_tendance']:.0%}), "
            f"erreur {notes['erreur']:.4f} (tendance {notes['erreur_tendance']:.4f}, pile ou face 0.2500)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="commande", required=True)
    commands.add_parser("sceller").add_argument("dossier", type=Path)
    commands.add_parser("groupe").add_argument("dossier", type=Path)
    commands.add_parser("notes")
    args = parser.parse_args()
    if args.commande == "sceller":
        entry = seal(args.dossier.resolve())
        print(f"Série n° {entry['n']} scellée ({len(entry['probabilites'])} prévisions), empreinte {entry['hash'][:12]}")
    elif args.commande == "groupe":
        entry = seal_group(args.dossier.resolve())
        print(f"Moyenne de {len(entry['avis'])} avis scellée, empreinte {entry['hash'][:12]}")
    else:
        print(summary(report(*duel.fetch(set(duel.universe()[0])))["notes"]))


if __name__ == "__main__":
    main()
