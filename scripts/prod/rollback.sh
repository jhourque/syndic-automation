#!/usr/bin/env bash
# make rollback [IMAGE=<image>] : remet l'image précédente (par défaut `previous_image` du dernier déploiement).
# Si l'ancienne image refuse de démarrer parce que le schéma SQLite est plus récent, restaurer la sauvegarde `predeploy` :
#   scripts/backup/restore.sh <sauvegarde> --yes   (clé privée requise)
. "$(dirname "$0")/../common/lib.sh"; . "$(dirname "$0")/../common/container.sh"
load_hermes_base; load_settings
img="${IMAGE:-${1:-}}"
[[ -n "$img" ]] || img="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("previous_image",""))' "$SYNDIC_RELEASES_DIR/current.json" 2>/dev/null || true)"
[[ -n "$img" ]] || fail "aucune image précédente connue (préciser IMAGE=...)"
docker image inspect "$img" >/dev/null 2>&1 || fail "image introuvable localement : $img"
"$REPO_ROOT/scripts/prod/stop.sh"
SYNDIC_IMAGE="$img" "$REPO_ROOT/scripts/prod/run.sh" || fail "l'image $img ne démarre pas sainement (schéma plus récent ? voir l'en-tête de ce script)"
syn release record --dir "$SYNDIC_RELEASES_DIR" --field event=rollback --field status=OK --field "image=$img" >/dev/null
log "Retour à l'image $img effectué."
