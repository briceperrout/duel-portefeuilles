"""Contrôle public : les journaux n'ont fait que s'allonger, et aucun rapport publié n'a changé.

    python verifier.py              (compare toutes les versions enregistrées dans git, puis les fichiers actuels)

Chaque ligne repasse aussi toutes les règles du jeu, et les lignes nouvelles doivent être publiées avant l'ouverture du marché
où elles s'appliquent. Code de sortie 2 si le seul défaut est ce retard, 1 pour le reste.

L'empreinte chaînée détecte une ligne retouchée, pas un journal entièrement recalculé. L'historique git, lui, garde les
anciennes versions. GitHub relance ce contrôle à chaque envoi et garde la date de chaque passage.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

import duel
import engine
import previsions

FILES = {"journal.jsonl": duel.validate, "previsions.jsonl": previsions.validate}


class Late(ValueError):
    """Ligne valable mais publiée après l'ouverture : à publier quand même, et à signaler."""


def git(folder: Path, *command: str) -> str:
    return subprocess.run(["git", "-C", str(folder), *command], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def only_grew(versions: list[tuple[str, str]], name: str) -> None:
    """Chaque version (étiquette, contenu) doit commencer par la précédente, à l'octet près."""
    for (old, before), (new, after) in zip(versions, versions[1:]):
        if not after.startswith(before):
            raise ValueError(f"{name} : une ligne déjà publiée a changé entre {old} et {new}")


def history(folder: Path, name: str, tip: str = "HEAD") -> list[tuple[str, str]]:
    commits = git(folder, "log", "--reverse", "--topo-order", "--format=%h", tip, "--", name).split()
    found = []
    for commit in commits:
        exists = git(folder, "ls-tree", "--name-only", commit, "--", name).strip()
        found.append((commit, git(folder, "show", f"{commit}:{name}") if exists else ""))
    return found


def reports_untouched(folder: Path) -> None:
    """Un fichier de dossiers/ une fois enregistré ne change plus et ne disparaît plus, même pour être remis ensuite."""
    options = ("--no-renames", "--name-status", "--diff-filter=MDT")
    changed = git(folder, "log", "-m", *options, "--format=", "--", "dossiers") + git(folder, "diff", *options, "HEAD", "--", "dossiers")
    if changed.strip():
        raise ValueError(f"rapport déjà publié modifié ou supprimé : {changed.split()[1]}")


def reports_on_time(folder: Path, before: str, fresh: list[tuple[str, dict]], now: datetime) -> None:
    """Un rapport ajouté après l'ouverture de sa semaine pourrait être écrit en connaissant la suite."""
    limits = [execution(entry) for _, entry in fresh]
    for path in git(folder, "diff", "--no-renames", "--name-only", "--diff-filter=A", before, "HEAD", "--", "dossiers").splitlines():
        monday = pd.Timestamp(path.split("/")[1])
        first = monday - pd.Timedelta(days=1) + engine.SESSION
        last = max([first, *(day for day in limits if day.isocalendar()[:2] == monday.isocalendar()[:2])])
        if now >= engine.opening(last):
            raise Late(f"{path} : publié après l'ouverture du {last:%d/%m/%Y}")


def execution(entry: dict) -> pd.Timestamp:
    """Séance où une ligne s'applique."""
    moment = datetime.fromisoformat(entry.get("decide_le") or entry["fait_le"])
    return previsions._start(moment, pd.Timestamp(entry["semaine"])) if "semaine" in entry else duel.first_session(moment)


def replay(name: str, entries: list[dict]) -> None:
    for number, entry in enumerate(entries):
        try:
            FILES[name](entry, entries[:number])
        except KeyError as error:
            raise ValueError(f"{name}, entrée n° {number + 1} : champ {error} absent") from None
        except ValueError as error:
            raise ValueError(f"{name}, entrée n° {number + 1} : {error}") from None


def on_time(name: str, entry: dict, now: datetime) -> None:
    """``now`` vient de l'horloge de GitHub quand le contrôle y tourne : elle ne dépend pas de l'auteur du journal."""
    moment = datetime.fromisoformat(entry.get("decide_le") or entry["fait_le"])
    if moment > now + timedelta(minutes=5):
        raise ValueError(f"{name}, entrée n° {entry['n']} : datée dans le futur")
    day = execution(entry)
    if now >= engine.opening(day):
        raise Late(f"{name}, entrée n° {entry['n']} : publiée après l'ouverture du {day:%d/%m/%Y}")


def check(folder: Path, before: str = "", now: datetime | None = None) -> dict[str, int]:
    """``before`` : version publiée avant l'envoi. Elle doit rester dans l'historique, sinon il a été réécrit."""
    if before.strip("0"):
        known = subprocess.run(["git", "-C", str(folder), "merge-base", "--is-ancestor", before, "HEAD"], capture_output=True)
        if known.returncode:
            raise ValueError(f"l'historique publié a été réécrit : la version {before[:7]} n'en fait plus partie")
    counts, fresh, now = {}, [], now or datetime.now(timezone.utc)
    reports_untouched(folder)
    for name in FILES:
        current = (folder / name).read_text(encoding="utf-8") if (folder / name).exists() else ""
        only_grew([*history(folder, name), ("fichier actuel", current)], name)
        entries = [json.loads(line) for line in current.splitlines()]
        engine.verify(entries)
        replay(name, entries)
        if before.strip("0"):
            exists = git(folder, "ls-tree", "--name-only", before, "--", name).strip()
            known = len(git(folder, "show", f"{before}:{name}").splitlines()) if exists else 0
            fresh += [(name, entry) for entry in entries[known:]]
        counts[name] = len(entries)
    for name, entry in fresh:
        on_time(name, entry, now)
    if before.strip("0"):
        reports_on_time(folder, before, fresh, now)
    return counts


if __name__ == "__main__":
    try:
        for file, number in check(Path(__file__).parent, os.environ.get("AVANT", "")).items():
            print(f"{file} : {number} entrées conformes, aucune ligne publiée n'a changé")
        print("dossiers : aucun rapport publié n'a changé")
    except Late as error:
        print(f"PUBLICATION TARDIVE, {error}", file=sys.stderr)
        sys.exit(2)
    except ValueError as error:
        sys.exit(f"CONTRÔLE REFUSÉ, {error}")
