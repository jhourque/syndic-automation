# ADR 0001 — Image Docker officielle Hermes aussi en DEV

Statut : accepté (2026-12-06). **Déviation de CLAUDE.md §4.1** (« Hermes installé et lancé directement, sans conteneur obligatoire »).

## Contexte
La PROD exécute l'image Hermes officielle épinglée sur Jetson (ARM64). Une installation native en DEV
(Python 3.14) créerait un contexte différent de la PROD.

## Décision
Le DEV utilise la même image officielle, épinglée par digest, lancée par `docker run`, avec un `HERMES_HOME`
DEV distinct monté depuis `data/dev/`. Pas de Docker Compose.

## Conséquences
- DEV (amd64) et PROD (arm64) diffèrent par l'architecture ; les tests ARM64 se font sur le Jetson.
- Le conteneur DEV ne reçoit aucun identifiant Google : seuls les adaptateurs locaux/mock sont disponibles.
- Le conteneur DEV ne partage jamais de volume avec PROD.
