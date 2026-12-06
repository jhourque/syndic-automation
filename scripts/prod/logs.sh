#!/usr/bin/env bash
# make logs : derniers journaux du conteneur (LOG_LINES, défaut 100).
. "$(dirname "$0")/../common/lib.sh"; load_settings
exec docker logs --tail "${LOG_LINES:-100}" "$SYNDIC_CONTAINER_NAME"
