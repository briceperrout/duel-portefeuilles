"""Prévisions notées : un agent annonce une probabilité, le marché dit s'il avait raison.

Question posée chaque semaine pour vingt actions tirées au sort dans le S&P 100 : « quelle est la probabilité que
cette action fasse mieux que le S&P 500 sur les vingt prochaines séances ? »

    python previsions.py sceller dossiers/2026-12-28      (lit previsions.json dans le dossier)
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


def seal(folder: Path, now: datetime | None = None, path: Path = JOURNAL) -> dict:
    """Vérifie puis scelle les prévisions du dossier. Une seule série par semaine, sans retour en arrière."""
    now = now or datetime.now(timezone.utc)
    monday = pd.Timestamp(folder.name)
    if duel.week_of_execution(now) != tuple(monday.isocalendar())[:2]:
        raise ValueError(f"le dossier {folder.name} n'est pas celui de la semaine à venir")
    data = json.loads((folder / "previsions.json").read_text(encoding="utf-8"))
    chances = {t: float(p) / 100 for t, p in data["probabilites"].items()}
    if sorted(chances) != panel(monday):
        raise ValueError(f"actions manquantes ou en trop : {sorted(set(chances) ^ set(panel(monday)))}")
    if not all(.01 <= p <= .99 for p in chances.values()):
        raise ValueError("chaque probabilité doit être comprise entre 1 et 99 %")
    entries = duel.load_journal(path)
    if any(e["semaine"] == folder.name for e in entries):
        raise ValueError(f"les prévisions du {folder.name} sont déjà scellées")
    table = pd.read_csv(folder / "chiffres.csv", index_col="ticker")
    entry = engine.seal({"n": len(entries) + 1, "semaine": folder.name, "fait_le": now.isoformat(timespec="seconds"),
                         "probabilites": chances, "tendance": trend_rule(table, sorted(chances)),
                         "pourquoi": data.get("pourquoi", {})}, entries)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def outcomes(entries: list[dict], opens: pd.DataFrame, closes: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par prévision. ``reussi`` : 1 si l'action a battu SPY, 0 sinon, vide tant que ce n'est pas fini.

    Mesure : de l'ouverture qui suit la prévision à la clôture de la vingtième séance, dividendes compris.
    """
    rows = []
    for entry in entries:
        start = engine.execution_date(datetime.fromisoformat(entry["fait_le"]), closes.index[closes.index >= duel.START])
        window = closes.index[closes.index >= start][:HORIZON] if start is not None else []
        done = len(window) == HORIZON
        growth = closes.loc[window[-1]] / opens.loc[start] - 1 if done else None
        for ticker, chance in entry["probabilites"].items():
            gap = growth[ticker] - growth["SPY"] if done else np.nan
            rows.append({"semaine": entry["semaine"], "ticker": ticker, "p": chance, "tendance": entry["tendance"][ticker],
                         "ecart": gap, "reussi": float(gap > 0) if gap == gap else np.nan})
    return pd.DataFrame(rows, columns=["semaine", "ticker", "p", "tendance", "ecart", "reussi"])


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


def score(rows: pd.DataFrame) -> dict:
    """Notes sur les prévisions terminées. Erreur = score de Brier : 0 parfait, 0,25 pour qui répond toujours 50 %."""
    done = rows.dropna(subset=["reussi"])
    result = {"terminees": len(done), "en_cours": len(rows) - len(done), "semaines": done["semaine"].nunique()}
    if done.empty:
        return result
    error = {name: (done[name] - done["reussi"]) ** 2 for name in ("p", "tendance")}
    sided = done[done["p"] != .5]
    groups = done.groupby(pd.cut(done["p"], BINS, labels=BIN_NAMES, right=False), observed=True)
    return result | {
        "erreur": float(error["p"].mean()), "erreur_tendance": float(error["tendance"].mean()),
        "gain": float(.25 - error["p"].mean()), "gain_90": _interval((.25 - error["p"]).groupby(done["semaine"]).mean()),
        "bon_sens": float(((sided["p"] > .5) == (sided["reussi"] == 1)).mean()) if len(sided) else None,
        "bon_sens_tendance": float(((done["tendance"] > .5) == (done["reussi"] == 1)).mean()),
        "classement": _ranking(done, "p"), "classement_tendance": _ranking(done, "tendance"),
        "part_reussie": float(done["reussi"].mean()),
        "calibration": [{"tranche": name, "nombre": len(g), "annonce": float(g["p"].mean()), "reel": float(g["reussi"].mean())}
                        for name, g in groups]}


def report(opens: pd.DataFrame, closes: pd.DataFrame, path: Path = JOURNAL) -> dict:
    entries = duel.load_journal(path)
    rows = outcomes(entries, opens, closes)
    return {"notes": score(rows), "derniere": entries[-1] if entries else None}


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
    commands.add_parser("notes")
    args = parser.parse_args()
    if args.commande == "sceller":
        entry = seal(args.dossier.resolve())
        print(f"Série n° {entry['n']} scellée ({len(entry['probabilites'])} prévisions), empreinte {entry['hash'][:12]}")
    else:
        print(summary(report(*duel.fetch(set(duel.universe()[0])))["notes"]))


if __name__ == "__main__":
    main()
