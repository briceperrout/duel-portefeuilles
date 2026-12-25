"""Prépare la semaine : classement, dossier chiffré et état remis à chaque portefeuille d'agents.

    python semaine.py        (affiche le dossier créé, ou « TERMINÉ » quand le duel est fini)

Chaque agent reçoit son propre état et rien sur les autres : il n'a pas à ouvrir le journal.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

import dossier
import duel
import engine
import previsions
from dashboard import write


def next_monday(now: datetime) -> pd.Timestamp:
    """Lundi de la semaine où une décision prise maintenant serait exécutée."""
    day = pd.Timestamp(now.astimezone(engine.NEW_YORK).date()) + pd.offsets.BDay(1)
    return day - pd.Timedelta(days=day.weekday())


def state(book: dict, change: pd.DataFrame) -> dict:
    """Ce qu'un agent a le droit de savoir : son portefeuille, son résultat et sa dernière décision."""
    percent = lambda weights: {t: round(w * 100, 2) for t, w in sorted(weights.items(), key=lambda i: -i[1])}
    held = book["poids"]
    return {"poids_actuels": percent(held or book["vise"]),
            "liquidites": round((1 - sum((held or book["vise"]).values())) * 100, 2),
            "risque": dossier.portfolio_risk(held or book["vise"], change),
            "valeur": round(float(book["nav"].iloc[-1]), 2) if len(book["nav"]) else engine.CAPITAL,
            "rendement": book["rendement"], "perte_max": book["perte_max"],
            "derniere_decision": {k: book["decisions"][-1][k] for k in ("decide_le", "pourquoi")} if book["decisions"] else None}


def write_states(result: dict, folder: Path, change: pd.DataFrame) -> None:
    for name in duel.CLAUDE:
        text = json.dumps(state(result["books"][name], change), ensure_ascii=False, indent=1)
        (folder / f"etat-{name}.json").write_text(text, encoding="utf-8")


def main() -> None:
    result = duel.standings()
    write(result, duel.ROOT / "tableau.html")
    for book in result["books"].values():
        print(book["label"], *(f"{book[k]:+.2%}" if book[k] is not None else "–" for k in ("rendement", "perte_max")),
              "bat le hasard :", "–" if book["mieux_que_hasard"] is None else f"{book['mieux_que_hasard']:.0%}")
    print(previsions.summary(result["previsions"]["notes"]))
    monday = next_monday(datetime.now(timezone.utc))
    if monday >= duel.END:
        print("TERMINÉ : plus aucune décision à prendre, dernière séance le", duel.END.date())
        return
    folder = duel.ROOT / "dossiers" / str(monday.date())
    if (folder / "equipe.json").exists() and (folder / "solo.json").exists():
        print("DÉJÀ FAIT :", folder)
        return
    write_states(result, folder, dossier.save(folder))
    if monday <= previsions.LAST_WEEK:
        table = pd.read_csv(folder / "chiffres.csv", index_col="ticker")
        (folder / "panel.json").write_text(json.dumps(previsions.questions(monday, table)), encoding="utf-8")
    print("DOSSIER :", folder)


if __name__ == "__main__":
    main()
