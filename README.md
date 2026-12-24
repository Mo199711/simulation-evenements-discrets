# Simulation à événements discrets d'un support informatique (tickets)

![tests](https://github.com/Mo199711/simulation-evenements-discrets/actions/workflows/tests.yml/badge.svg)

Combien de temps un ticket attend il au service informatique, où se trouve le goulot d'étranglement, et quel recrutement réduit vraiment les délais ? Ce projet répond à ces questions avec une **simulation à événements discrets** d'un support à trois niveaux, écrite en Python sans bibliothèque de simulation, et validée contre la théorie des files d'attente.

> Projet réalisé en équipe dans le cadre du Master Ingénierie et Science des Données (ISM-AG), Université Toulouse Jean-Jaurès, module *Supply Chain et systèmes complexes*. Le livrable d'origine présentait la démarche et un schéma du modèle ; la simulation, les paramètres et l'analyse ci dessous ont été entièrement réalisés pour cette publication.

## Le problème

La direction des systèmes d'information (DSI) d'une université reçoit des tickets sur trois sujets : **Apogée** (logiciel de scolarité), **Machine** (postes de travail) et **Réseau**. Chaque ticket :

1. arrive selon un processus de Poisson propre à son sujet ;
2. est traité par le **niveau 1** (assistance), qui le résout ou l'escalade ;
3. s'il est escaladé, passe au **niveau 2**, puis éventuellement au **niveau 3**, qui résout toujours.

Chaque niveau est un groupe d'agents qui sert une file unique ; les tickets **VIP** (10 %) passent devant les autres, sans interrompre un traitement en cours.

```
Arrivées (3 sources) ──> File N1 ──> Agents N1 ──> résolu ?  ──oui──> Fin
                                                     │ non
                                                     v
                         File N2 ──> Agents N2 ──> résolu ?  ──oui──> Fin
                                                     │ non
                                                     v
                         File N3 ──> Agent N3  ──────────────────────> Fin
```

### Paramètres

Le projet d'origine ne contenait pas de données : les paramètres ci dessous sont **illustratifs**, choisis pour être plausibles, et réunis dans [`data/parametres.json`](data/parametres.json) pour être remplacés par des données réelles d'historique de tickets.

| Sujet | Arrivées (tickets/heure) | Durée moyenne N1 / N2 / N3 (min) | Escalade N1→N2 | Escalade N2→N3 |
|---|---:|---:|---:|---:|
| Apogée | 2,0 | 10 / 30 / 90 | 40 % | 20 % |
| Machine | 3,0 | 10 / 25 / 60 | 30 % | 10 % |
| Réseau | 1,5 | 10 / 40 / 120 | 50 % | 30 % |

Agents : 2 au niveau 1, 2 au niveau 2, 1 au niveau 3. Durées de traitement exponentielles (le coefficient de variation est réglable). Le temps est compté en heures ouvrées.

## Méthode

* **Moteur à événements discrets** écrit à la main ([`src/simulation.py`](src/simulation.py)) : un échéancier (tas binaire) contient les arrivées et les fins de traitement ; chaque niveau a un compteur d'agents libres et une file à priorité.
* **Régime permanent** : 2 000 heures d'arrivées par réplication, dont 200 heures de chauffe exclues des statistiques. Après la dernière arrivée, la simulation continue jusqu'à la résolution de tous les tickets, pour ne pas écarter les tickets longs encore en cours.
* **20 réplications indépendantes** par scénario (environ 11 700 tickets observés par réplication), résultats donnés avec un **intervalle de confiance à 95 %** (loi de Student).
* **Validation par la théorie** (tests automatisés) : attente d'une file M/M/1 et M/M/2 comparée à la formule d'Erlang C, attente au niveau 3 comparée à la formule de **Pollaczek-Khinchine** (file M/G/1), occupation des agents comparée à la charge théorique, taux d'escalade observés comparés aux probabilités d'entrée.

## Résultats

![Scénarios](results/scenarios.png)

### Configuration de référence

| Indicateur | Valeur (IC 95 %) |
|---|---:|
| Temps de résolution moyen | 1,10 h (± 0,07) |
| Tickets standard / VIP | 1,15 h / 0,67 h |
| Tickets résolus en moins de 4 h | 94,9 % |
| Part des tickets qui atteignent le niveau 3 | 7,3 % |
| Temps de résolution de ces tickets | **8,4 h** (± 0,9), dont 36 % en moins de 4 h |
| Attente moyenne en file au niveau 3 | 337 min (± 51) |
| Occupation N1 / N2 / N3 | 54 % / 64 % / 77 % |

La simulation est cohérente avec la théorie : occupations théoriques de 54 %, 64 % et 78 %, et attente théorique au niveau 3 de **368 min** selon Pollaczek-Khinchine, contre 383 min (± 72) simulées sans priorité VIP.

### Comparaison des scénarios

| Scénario | Résolution moyenne | Résolus en moins de 4 h | Résolution des tickets N3 | Occupation N3 |
|---|---:|---:|---:|---:|
| Référence (2/2/1 agents) | 1,10 h | 94,9 % | 8,4 h | 77 % |
| +1 agent niveau 1 | 1,11 h | 94,8 % | 9,2 h | 78 % |
| +1 agent niveau 2 | 1,04 h | 95,3 % | 8,9 h | 78 % |
| **+1 agent niveau 3** | **0,71 h** | **97,7 %** | **3,1 h** | 39 % |
| Sans priorité VIP | 1,16 h | 94,6 % | 9,2 h | 78 % |
| Demande +20 % | 2,57 h | 92,1 % | 26,0 h | 94 % |
| Demande +20 % et +1 agent N3 | 0,93 h | 95,7 % | 3,7 h | 46 % |

**À retenir.**

* **Le goulot d'étranglement est le niveau 3**, alors qu'il ne traite que 7 % des tickets. Avec un seul expert occupé à 77 % et des interventions longues et très variables, les tickets escaladés attendent en moyenne plus de cinq heures avant d'être pris en charge.
* **Recruter au mauvais endroit ne sert à rien** : un agent de plus au niveau 1 ou au niveau 2 ne change pas le temps de résolution moyen de façon significative (les intervalles de confiance se recouvrent). Un second expert au niveau 3 divise ce temps par 1,5 en moyenne, et par 2,7 pour les tickets escaladés, dont la part résolue en moins de 4 h passe de 36 % à 74 %.
* **Le système est fragile face à la demande** : avec 20 % de tickets en plus, le niveau 3 monte à 94 % d'occupation et les tickets escaladés attendent plus d'une journée ouvrée (26 h en moyenne). Un second expert absorbe cette hausse.
* **La priorité VIP est presque gratuite** : elle divise par 1,8 le délai des VIP (0,67 h contre 1,19 h sans priorité), sans pénaliser de façon mesurable les tickets standard, car les VIP ne sont que 10 % du flux.

Les tableaux complets (avec intervalles de confiance et attentes par niveau) sont dans [`results/`](results/).

## Améliorations par rapport à la version du cours

* **Un modèle exécutable** : le livrable d'origine défendait l'intérêt de la simulation et proposait un schéma, sans implémentation ni chiffre. Le modèle est ici programmé, paramétré et exploité sur sept scénarios.
* **Un seul schéma cohérent** : la présentation contenait deux schémas incompatibles (l'un orientait chaque sujet vers une file dédiée découpée en niveaux, l'autre enchaînait des étapes d'évaluation après chaque résolution). Ils sont unifiés en un circuit à trois niveaux où l'évaluation est une probabilité d'escalade dépendant du sujet.
* **Les tickets VIP réellement modélisés** : mentionnés dans le texte mais absents du schéma, ils ont ici une priorité non préemptive, et un scénario mesure son effet.
* **Des résultats statistiquement fondés** : le texte promettait des « résultats robustes », ce que permet seulement la répétition. Chaque scénario est répliqué 20 fois, avec période de chauffe et intervalles de confiance.
* **Une simulation vérifiée** : tests de conformité aux formules d'Erlang C et de Pollaczek-Khinchine, de reproductibilité et de cohérence des parcours de tickets.
* Code modulaire, paramètres externalisés, tests automatisés et intégration continue.

## Lancer le projet

```bash
pip install -r requirements.txt
python main.py      # simule les 7 scénarios et écrit les résultats dans results/ (moins d'une minute)
pytest -q           # vérifie le moteur contre la théorie des files d'attente
```

## Structure

```
data/parametres.json        paramètres du modèle (arrivées, durées, escalades, agents)
src/simulation.py           moteur à événements discrets, indicateurs, formules théoriques
main.py                     scénarios, tableaux et figure
tests/test_simulation.py    tests pytest (Erlang C, Pollaczek-Khinchine, cohérence)
results/                    tableaux CSV et figure
```

## Outils

Python, numpy, pandas, scipy, matplotlib, pytest, GitHub Actions.

## Auteur

Mondir Ibrahimi, Data Scientist. [GitHub](https://github.com/Mo199711)
