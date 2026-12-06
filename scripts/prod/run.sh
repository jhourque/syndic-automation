#!/usr/bin/env bash
# Lance le conteneur PROD (mode PROD_SAFE) par `docker run`. Voir scripts/common/container.sh.
. "$(dirname "$0")/../common/lib.sh"
. "$(dirname "$0")/../common/container.sh"
load_hermes_base; load_settings
"$REPO_ROOT/scripts/prod/check.sh" || fail "contrôles préalables en échec (voir ci-dessus)"
assert_dirs_unused "$SYNDIC_CONTAINER_NAME" "$SYNDIC_HERMES_DATA_DIR" "$SYNDIC_BUSINESS_DATA_DIR"
envf=-; [[ -f "$SYNDIC_SECRETS_DIR/hermes.env" ]] && envf="$SYNDIC_SECRETS_DIR/hermes.env"
run_container PROD_SAFE "$SYNDIC_CONTAINER_NAME" "$SYNDIC_HERMES_DATA_DIR" "$SYNDIC_BUSINESS_DATA_DIR" \
  "$SYNDIC_SECRETS_DIR" "$envf" "$SYNDIC_UID" "$SYNDIC_GID" "$SYNDIC_IMAGE" unless-stopped
wait_healthy "$SYNDIC_CONTAINER_NAME"
if docker exec "$SYNDIC_CONTAINER_NAME" syndic recover >/dev/null 2>&1; then log "reprise après arrêt : OK"
else log "AVERTISSEMENT : reprise non exécutée (adaptateurs Google PROD non disponibles : phase 6)"; fi
log "Conteneur $SYNDIC_CONTAINER_NAME prêt (image $SYNDIC_IMAGE). Session : docker exec -it $SYNDIC_CONTAINER_NAME hermes"
