#!/usr/bin/env bash
# make dev-reset CONFIRM=yes : supprime UNIQUEMENT le contenu de data/dev. Ne peut pas viser PROD.
. "$(dirname "$0")/../common/lib.sh"
TARGET="$REPO_ROOT/data/dev"
[[ -d "$TARGET" ]] || { log "Rien à réinitialiser."; exit 0; }
[[ ! -L "$TARGET" ]] || fail "data/dev est un lien symbolique : refus."
[[ "$(cd "$TARGET" && pwd -P)" == "$(cd "$REPO_ROOT" && pwd -P)/data/dev" ]] || fail "chemin inattendu : refus."
if [[ "${1:-}" != "yes" ]]; then
  [[ -t 0 ]] || fail "confirmation requise : make dev-reset CONFIRM=yes"
  read -r -p "Supprimer tout le contenu de $TARGET ? [yes/NO] " a; [[ "$a" == "yes" ]] || fail "annulé."
fi
find "$TARGET" -mindepth 1 -delete
log "data/dev réinitialisé. Relancer : make dev-init"
