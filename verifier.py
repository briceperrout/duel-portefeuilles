"""Contrôle public : les journaux n'ont fait que s'allonger, version après version.

    python verifier.py              (compare toutes les versions enregistrées dans git, puis les fichiers actuels)

L'empreinte chaînée détecte une ligne retouchée, pas un journal entièrement recalculé. L'historique git, lui, garde les
anciennes versions. GitHub relance ce contrôle à chaque envoi et garde la date de chaque passage.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import engine

FILES = ("journal.jsonl", "previsions.jsonl")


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


def check(folder: Path, before: str = "") -> dict[str, int]:
    """``before`` : version publiée avant l'envoi. Elle doit rester dans l'historique, sinon il a été réécrit."""
    if before.strip("0"):
        known = subprocess.run(["git", "-C", str(folder), "merge-base", "--is-ancestor", before, "HEAD"], capture_output=True)
        if known.returncode:
            raise ValueError(f"l'historique publié a été réécrit : la version {before[:7]} n'en fait plus partie")
    counts = {}
    for name in FILES:
        current = (folder / name).read_text(encoding="utf-8") if (folder / name).exists() else ""
        only_grew([*history(folder, name), ("fichier actuel", current)], name)
        entries = [json.loads(line) for line in current.splitlines()]
        engine.verify(entries)
        counts[name] = len(entries)
    return counts


if __name__ == "__main__":
    try:
        for file, number in check(Path(__file__).parent, os.environ.get("AVANT", "")).items():
            print(f"{file} : {number} entrées, aucune ligne publiée n'a changé")
    except ValueError as error:
        sys.exit(f"CONTRÔLE REFUSÉ, {error}")
