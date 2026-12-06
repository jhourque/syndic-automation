#!/usr/bin/env bash
# make dev-stop : arrête et supprime le conteneur DEV (données conservées sous data/).
. "$(dirname "$0")/../common/lib.sh"
NAME="${SYNDIC_DEV_CONTAINER:-syndic-hermes-dev}"
docker rm -f "$NAME" >/dev/null 2>&1 && log "$NAME supprimé." || log "Aucun conteneur $NAME."
