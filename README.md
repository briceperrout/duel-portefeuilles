# Duel de portefeuilles

Un portefeuille choisi par une personne contre deux portefeuilles choisis par des agents Claude, en temps réel et
avec de l'argent **fictif**. Aucun ordre n'est passé et rien ici n'est un conseil en investissement.

## Règles

- **Durée** : de l'ouverture de New York du 28 décembre 2026 au 28 juin 2027, 100 000 $ fictifs chacun.
- **Décisions** : une par semaine au plus. Une décision s'exécute à l'ouverture de la première séance qui suit le jour
  (heure de New York) où elle est scellée : personne ne décide en connaissant le prix.
- **Pour tous** : pas de levier, pas de vente à découvert, frais de 0,05 % du montant échangé, dividendes compris.
  Les valeurs en euros sont converties en dollars. Les liquidités ne rapportent rien.
- **Pour les agents et la règle automatique** : S&P 100 et 21 ETF seulement, 15 % maximum par action et 25 % par ETF. Le code refuse le reste.
- **Journal** : `journal.jsonl` enchaîne les décisions par empreinte. En modifier une ancienne casse les suivantes.

## Concurrents

| Portefeuille | Rôle |
|---|---|
| Vous | L'adversaire |
| Équipe d'agents | Trois analystes, un haussier, un baissier, puis un directeur des risques qui décide |
| Agent seul | Lit les mêmes rapports et décide sans débat : l'écart avec l'équipe mesure l'utilité du débat |
| Règle automatique | Les dix actions du S&P 100 qui ont le plus monté en six mois, à parts égales, sans IA. Recalculée chaque semaine ; rien ne bouge si la liste est la même. L'écart avec les agents mesure ce que leur analyse ajoute à la simple tendance |
| S&P 500 | ETF SPY acheté au départ et conservé |
| Hasard | 500 portefeuilles de huit actions du S&P 100 tirées au sort et conservées |

## Prévisions notées

Un classement final ne dit pas si les agents prévoient bien : la chance y pèse trop. Chaque semaine, un agent estime donc,
pour vingt actions du S&P 100 tirées au sort, la probabilité de battre le S&P 500 sur les vingt séances suivantes. Les
probabilités sont scellées dans `previsions.jsonl` avant l'ouverture, puis notées sans intervention.

- **Erreur** : score de Brier, moyenne de (probabilité − résultat)². 0 est parfait, 0,25 correspond à « 50 % partout ».
- **Bon sens** : part des avis du bon côté de 50 %.
- **Classement** : corrélation de rang entre probabilités et écarts réels.
- **Repères** : pile ou face, et une règle mécanique « la tendance continue » (55 % si l'action a battu l'indice sur six mois).
- **Moyenne de cinq agents** : cinq agents répondent séparément à la même question ; le premier sert aussi d'« agent seul ». La
  première semaine, ce sont cinq généralistes, dont les avis étaient presque identiques (corrélation d'environ 0,9). Depuis le
  4 janvier 2027, quatre d'entre eux ont une spécialité (tendance, valorisation, révisions des analystes, actualité et risque)
  et ne lisent que les fichiers qui s'y rapportent.
- **Désaccord** : écart-type des cinq avis. On regarde si les erreurs sont plus fréquentes quand les avis divergent.
- **Marge d'erreur** : intervalle à 90 % par blocs de quatre semaines, car les fenêtres se chevauchent.

Vingt-deux séries sont prévues, soit 440 prévisions. Elles ne valent pas 440 essais indépendants. Ces prévisions sont à
côté du duel : elles ne changent ni les portefeuilles ni leurs règles.

## Utilisation

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt               # installation
```

```bash
.venv/bin/python duel.py point                                                  # classement et tableau.html
.venv/bin/python duel.py decider vous "MSFT 40, MC.PA 35" --pourquoi "..."      # poids en %, le reste en liquidités
.venv/bin/python semaine.py                                                     # dossier de la semaine et état des agents
.venv/bin/python duel.py regle dossiers/2027-01-04                              # règle automatique de la semaine
.venv/bin/python previsions.py sceller dossiers/2027-01-04                       # scelle les prévisions de la semaine
.venv/bin/python previsions.py groupe dossiers/2027-01-04                        # scelle la moyenne des cinq avis
./sceller.sh equipe dossiers/2027-01-04/equipe.json                             # scelle la décision d’un agent
.venv/bin/python -m pytest                                                      # tests, sans réseau
```

Le déroulé de chaque semaine est dans [PROTOCOLE.md](PROTOCOLE.md).

## Limites

- Six mois et cinq portefeuilles : une victoire ne prouve pas une compétence. Comparer au hasard et au risque pris.
- Les agents ne donnent pas deux fois la même réponse. Leurs rapports sont conservés dans `dossiers/`, pas leur hasard.
- L'agent qui coordonne l'expérience connaît le portefeuille adverse, pas ceux qui décident.
- Tous les agents utilisent le même modèle, Claude Opus 5.6 au départ du duel : leur accord ne prouve rien.
- Depuis le 4 janvier 2027, le dossier contient aussi les révisions de bénéfices et les corrélations mesurées. Les décisions de
  départ ont été prises sans elles.
- Les cours viennent de Yahoo ; l'ouverture est supposée accessible au prix affiché.
