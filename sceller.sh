#!/bin/sh
# Scelle la décision d'un agent telle qu'il l'a écrite : ./sceller.sh equipe dossiers/2027-01-04/equipe.json claude-opus-5-6
# {"garder": true, "pourquoi": "..."} laisse le portefeuille tel quel : rien n'est scellé, aucun frais.
set -e
cd "$(dirname "$0")"
if .venv/bin/python -c 'import json,sys; sys.exit(json.load(open(sys.argv[1])).get("garder") is not True)' "$2"; then
  echo "$1 : portefeuille gardé tel quel"; exit 0
fi
poids=$(.venv/bin/python -c 'import json,sys; print(", ".join(f"{t} {w}" for t, w in json.load(open(sys.argv[1]))["poids"].items()))' "$2")
raison=$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1]))["pourquoi"])' "$2")
.venv/bin/python duel.py decider "$1" "$poids" --pourquoi "$raison" --modele "${3:?indiquer le modèle utilisé}"
