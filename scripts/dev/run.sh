#!/usr/bin/env bash
# make dev-run : conteneur Hermes DEV (même image qu'en PROD), mode DEV, données sous data/. Aucun identifiant Google.
. "$(dirname "$0")/../common/lib.sh"
. "$(dirname "$0")/../common/container.sh"
load_hermes_base; require_supported_arch
NAME="${SYNDIC_DEV_CONTAINER:-syndic-hermes-dev}"
IMAGE="${SYNDIC_IMAGE:-$(image_tag)}"
docker image inspect "$IMAGE" >/dev/null 2>&1 || fail "image absente : $IMAGE (make build)"
"$REPO_ROOT/scripts/dev/init.sh" >/dev/null
HDIR="$REPO_ROOT/data/dev-hermes-home"; mkdir -p "$HDIR"
envf=-
if [[ -f "$REPO_ROOT/.env" ]]; then
  grep -qE '^[[:space:]]*(export[[:space:]]+)?GOOGLE_' "$REPO_ROOT/.env" && fail ".env contient des variables GOOGLE_* : interdit en DEV"
  envf="$REPO_ROOT/.env"
fi
SYNDIC_MEMORY_LIMIT="${SYNDIC_MEMORY_LIMIT:-2g}"; SYNDIC_CPUS="${SYNDIC_CPUS:-2}"
assert_dirs_unused "$NAME" "$HDIR" "$REPO_ROOT/data/dev"
run_container DEV "$NAME" "$HDIR" "$REPO_ROOT/data/dev" - "$envf" "$(id -u)" "$(id -g)" "$IMAGE" no
wait_healthy "$NAME"
log "DEV prêt. TUI : docker exec -it $NAME hermes   |   CLI : docker exec $NAME syndic status   |   arrêt : make dev-stop"
"$REPO_ROOT/scripts/dev/webapp.sh"
"$REPO_ROOT/scripts/dev/dashboard.sh"
