# Duel de portefeuilles

[![Contrôle](https://github.com/briceperrout/duel-portefeuilles/actions/workflows/controle.yml/badge.svg)](https://github.com/briceperrout/duel-portefeuilles/actions/workflows/controle.yml)

Des agents d'IA savent-ils vraiment choisir des actions, ou ont-ils seulement de la chance ? Une personne et deux
portefeuilles d'agents Claude s'affrontent en temps réel pendant six mois, avec 100 000 $ **fictifs** chacun.

![Chaque samedi : trois analystes, un vérificateur de faits, puis une équipe, un agent seul et cinq prévisionnistes. Tout est publié avant l'ouverture du lundi et contrôlé par GitHub.](images/semaine.svg)

Trois choix distinguent ce projet d'un backtest classique :

- **Aucune triche avec le temps.** Les décisions portent sur un avenir que personne ne connaît, modèle compris. Elles sont
  publiées avant l'ouverture, et GitHub vérifie qu'aucune ligne ne change ensuite.
- **La chance est mesurée.** Les agents affrontent aussi une règle automatique sans IA et 500 portefeuilles tirés au sort.
- **Les limites sont écrites d'avance.** Le critère, le test et ses chances de détecter un vrai talent ont été fixés avant tout résultat.

**Dates** : du 28 décembre 2026 au 28 juin 2027. Premières prévisions notées fin janvier 2027. Aucun ordre réel
n'est passé et rien ici n'est un conseil en investissement.

## Règles

- **Durée** : de l'ouverture de New York du 28 décembre 2026 au 28 juin 2027, 100 000 $ fictifs chacun.
- **Décisions** : une par semaine au plus. Une décision s'exécute à l'ouverture de la première séance qui suit le jour
  (heure de New York) où elle est scellée : personne ne décide en connaissant le prix.
- **Pour tous** : pas de levier, pas de vente à découvert, frais de 0,05 % du montant échangé, dividendes compris.
  Les valeurs en euros sont converties en dollars. Les liquidités ne rapportent rien.
- **Pour les agents et la règle automatique** : S&P 100 et 21 ETF seulement, 15 % maximum par entreprise et 25 % par ETF. Le code refuse le reste.
- **Gagnant** : le meilleur rendement entre vous, l'équipe et l'agent seul, à la clôture du 28 juin 2027. Le ratio de Sharpe (rendement
  divisé par la volatilité, liquidités à 0 %) est donné à côté : s'il désigne un autre portefeuille, l'avance tient en partie au
  risque pris. Le S&P 500 et la règle automatique sont des repères ; si l'un d'eux fait mieux que le gagnant, c'est dit aussi. Règle
  écrite avant l'ouverture du 28 décembre 2026.
- **Journal** : `journal.jsonl` enchaîne les décisions par empreinte. En modifier une ancienne casse les suivantes.
  `verifier.py` compare en plus toutes les versions publiées : une ligne ou un rapport de `dossiers/` déjà en ligne ne peut plus
  changer sans que le contrôle échoue. « Ne rien changer » est scellé aussi. Chaque ligne repasse toutes les règles (plafonds, ordre
  des dates, une décision par semaine), et une ligne nouvelle doit arriver avant l'ouverture où elle s'applique. GitHub relance ce
  contrôle à chaque envoi, avec les tests.

## Concurrents

| Portefeuille | Rôle |
|---|---|
| Vous | L'adversaire |
| Équipe d'agents | Trois analystes, un vérificateur de faits, un haussier, un baissier, puis un directeur des risques qui décide |
| Agent seul | Lit les mêmes rapports et décide sans débat : l'écart avec l'équipe mesure l'utilité du débat |
| Règle automatique | Les dix actions du S&P 100 qui ont le plus monté en six mois, à parts égales, sans IA. Recalculée chaque semaine ; rien ne bouge si la liste est la même. L'écart avec les agents mesure ce que leur analyse ajoute à la simple tendance |
| S&P 500 | ETF SPY acheté au départ et conservé |
| Hasard | 500 portefeuilles de huit actions du S&P 100 tirées au sort et conservées. Les tirages sont fixés au départ |

## Prévisions notées

Un classement final ne dit pas si les agents prévoient bien : la chance y pèse trop. Chaque semaine, un agent estime donc,
pour les actions du S&P 100, la probabilité de battre le S&P 500 sur les vingt séances suivantes. Les
probabilités sont scellées dans `previsions.jsonl` avant l'ouverture, puis notées sans intervention.

- **Erreur** : score de Brier, moyenne de (probabilité − résultat)². 0 est parfait, 0,25 correspond à « 50 % partout ».
- **Bon sens** : part des avis du bon côté de 50 %.
- **Classement** : corrélation de rang entre probabilités et écarts réels, chaque semaine. C'est le critère principal.
- **Repères** : pile ou face, « non » partout (un peu plus d'une action sur deux fait moins bien que l'indice), et une règle mécanique « la tendance continue » (55 % si l'action a battu l'indice sur six mois).
- **Moyenne de cinq agents** : cinq agents répondent séparément à la même question ; le premier sert aussi d'« agent seul ». La
  première semaine, ce sont cinq généralistes, dont les avis étaient presque identiques (corrélation d'environ 0,9). Depuis le
  4 janvier 2027, quatre d'entre eux ont une spécialité (tendance, valorisation, révisions des analystes, actualité et risque)
  et ne lisent que les fichiers qui s'y rapportent.
- **Désaccord** : écart-type des cinq avis. On regarde si les erreurs sont plus fréquentes quand les avis divergent.
- **Marge d'erreur** : intervalle à 90 %, test de Student sur des blocs d'au moins quatre semaines, car les fenêtres se
  chevauchent. Il faut au moins douze semaines notées.
- **Verdict** : un seul, le 28 juin 2027. Le relire chaque semaine multiplierait les fausses alertes ; d'ici là il est marqué provisoire.

La première série porte sur vingt actions tirées au sort, les suivantes sur les cent actions (GOOG et GOOGL comptent pour une).
Ce changement, le critère principal et le test ont été fixés en décembre 2026, avant tout résultat.

Ce que ce test peut voir, d'après 1 500 simulations par cas sur cinq ans de cours réels, avec 22 séries :

| Talent réel de l'agent (corrélation de rang) | Détecté avec 20 actions | Détecté avec 100 actions |
|---|---|---|
| Aucun (0) : fausse alerte | 6 % | 6 % |
| Petit (0,05) | 17 à 21 % | 26 à 40 % |
| Net (0,10) | 36 à 48 % | 56 à 85 % |

Les fourchettes vont d'avis qui persistent d'une semaine à l'autre (à gauche) à des avis renouvelés (à droite). Ne rien
détecter ne prouvera donc pas l'absence de talent. Ces prévisions sont à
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
.venv/bin/python previsions.py sceller dossiers/2027-01-04 --modele claude-opus-5-6 # scelle les prévisions de la semaine
.venv/bin/python previsions.py groupe dossiers/2027-01-04 --modele claude-opus-5-6 # scelle la moyenne des cinq avis
./sceller.sh equipe dossiers/2027-01-04/equipe.json claude-opus-5-6             # scelle la décision d’un agent, « garder » compris
.venv/bin/python verifier.py                                                    # aucune ligne ni aucun rapport publié n’a changé
.venv/bin/python -m pytest                                                      # tests, sans réseau
```

Le déroulé de chaque semaine est dans [PROTOCOLE.md](PROTOCOLE.md).

## Limites

- Six mois et cinq portefeuilles : une victoire ne prouve pas une compétence. Comparer au hasard et au risque pris.
- Les risques pris ne sont pas les mêmes. Sur les six mois avant le départ, le portefeuille « Vous » aurait eu une volatilité de 25 %,
  contre 14 % pour l'équipe, et amplifié les mouvements du S&P 500 (bêta de 1,1 contre 0,6). Une hausse de 10 % de l'indice lui
  donnerait donc environ 5 points d'avance sans meilleur choix, et une baisse autant de retard.
- L'équipe et l'agent seul partent avec des portefeuilles très proches (corrélation de 0,95 sur ces six mois, écart typique d'environ
  3 points par semestre). Le duel ne dira sans doute pas si le débat est utile.
- Les agents se trompent parfois sur les faits. Au départ, un rapport donnait NVIDIA sans PDG permanent alors que Jensen Huang avait
  été rétabli le 23 novembre 2026, et l'équipe a cité cette « direction incertaine » pour écarter l'action. La décision est restée
  scellée ; un vérificateur de faits a été ajouté à partir du 2 janvier 2027. Avant de l'adopter, des erreurs ont
  été cachées exprès dans un dossier d'essai : la première version a confirmé l'erreur sur NVIDIA ; la version corrigée, qui cherche
  aussi si chaque fait a été annulé depuis, a trouvé les deux erreurs cachées, dans deux essais sur deux. C'est peu d'essais : il en
  laissera sans doute passer.
- Les agents ne donnent pas deux fois la même réponse. Leurs rapports sont conservés dans `dossiers/`, pas leur hasard.
- L'agent qui coordonne l'expérience connaît le portefeuille adverse, pas ceux qui décident.
- Tous les agents utilisent le même modèle, Claude Opus 5.6 au départ du duel : leur accord ne prouve rien. À partir de 2027,
  chaque ligne nomme son modèle, tel que l'agent coordinateur le déclare.
- Depuis le 4 janvier 2027, le dossier contient aussi les révisions de bénéfices et les corrélations mesurées. Les décisions de
  départ ont été prises sans elles.
- Si une action détenue n'a plus de cours chez Yahoo, le classement s'arrête avec une erreur : il faudra la traiter à la main.
- Les cours viennent de Yahoo ; l'ouverture est supposée accessible au prix affiché.

## Licence

[MIT](LICENSE) pour le code. Les cours et données financières viennent de Yahoo et restent soumis à ses conditions.
