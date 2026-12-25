#!/bin/sh
# Scelle la décision d'un agent telle qu'il l'a écrite : ./sceller.sh equipe dossiers/2026-12-28/equipe.json
set -e
cd "$(dirname "$0")"
poids=$(.venv/bin/python -c 'import json,sys; print(", ".join(f"{t} {w}" for t, w in json.load(open(sys.argv[1]))["poids"].items()))' "$2")
raison=$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1]))["pourquoi"])' "$2")
.venv/bin/python duel.py decider "$1" "$poids" --pourquoi "$raison"
