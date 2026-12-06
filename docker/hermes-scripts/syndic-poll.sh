#!/bin/bash
# Tâche périodique Hermes (cron --no-agent : aucun LLM). Sortie vide = silence. Copiée depuis l'image à chaque démarrage.
# Refuse de tourner sans mode explicite : jamais de repli silencieux sur DEV ou sur une autre base.
: "${SYNDIC_MODE:?SYNDIC_MODE absent (environnement du cron)}"
exec /opt/syndic/bin/syndic poll --quiet-if-idle
