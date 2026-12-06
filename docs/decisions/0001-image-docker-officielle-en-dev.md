# ADR 0001 — Image Docker officielle Hermes aussi en DEV

Statut : accepté (2026-12-06). **Déviation de CLAUDE.md §4.1** (« Hermes installé et lancé directement, sans conteneur obligatoire »).

## Contexte
La PROD exécute l'image Hermes officielle épinglée (par exemple sur un Jetson ARM64, sans que ce soit obligatoire : ADR 0005). Une installation native en DEV
(Python 3.14) créerait un contexte différent de la PROD.

## Décision
Le DEV utilise la même image officielle, épinglée par digest, lancée par `docker run`, avec un `HERMES_HOME`
DEV distinct monté depuis `data/dev/`. Pas de Docker Compose.

## Conséquences
- DEV et PROD peuvent différer par l'architecture (voir ADR 0005) : les tests se rejouent sur chaque cible utilisée.
- Le conteneur DEV ne reçoit aucun identifiant Google : seuls les adaptateurs locaux/mock sont disponibles.
- Le conteneur DEV ne partage jamais de volume avec PROD.
