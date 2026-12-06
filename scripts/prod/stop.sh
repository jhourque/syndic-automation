#!/usr/bin/env bash
# make stop : arrête et supprime le conteneur PROD. L'état vit sur les volumes hôte et n'est pas touché.
. "$(dirname "$0")/../common/lib.sh"; load_settings
if docker ps -aq --filter "name=^/${SYNDIC_CONTAINER_NAME}\$" | grep -q .; then
  docker stop --time 60 "$SYNDIC_CONTAINER_NAME" >/dev/null; docker rm "$SYNDIC_CONTAINER_NAME" >/dev/null
  log "Conteneur $SYNDIC_CONTAINER_NAME arrêté et supprimé (volumes conservés)."
else log "Aucun conteneur $SYNDIC_CONTAINER_NAME."; fi
