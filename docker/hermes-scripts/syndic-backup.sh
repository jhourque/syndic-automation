#!/bin/bash
# Tâche périodique Hermes (cron --no-agent : aucun LLM) : sauvegarde chiffrée de l'état vers Drive (ADR 0010).
# Sortie vide = déjà fait aujourd'hui. Code de sortie non nul = échec (anomalie créée dans SQLite).
: "${SYNDIC_MODE:?SYNDIC_MODE absent (environnement du cron)}"
exec /opt/syndic/bin/syndic backup-cloud --quiet-if-ok
