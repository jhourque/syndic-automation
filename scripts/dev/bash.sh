#!/usr/bin/env bash
# make dev-bash : shell interactif dans le conteneur DEV en cours d'exécution.
. "$(dirname "$0")/../common/lib.sh"
NAME="${SYNDIC_DEV_CONTAINER:-syndic-hermes-dev}"
[[ "$(docker inspect --format '{{.State.Running}}' "$NAME" 2>/dev/null)" == true ]] || fail "le conteneur $NAME ne tourne pas (make dev-run)"
exec docker exec -it "$NAME" bash
