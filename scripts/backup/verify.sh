#!/usr/bin/env bash
# make backup-verify [BACKUP=latest] : vérifie une génération. Avec SYNDIC_BACKUP_PRIVATE_KEY : déchiffrement authentifié et lecture
# complète (test de restauration à planifier périodiquement) ; sans : empreintes et structure seulement.
. "$(dirname "$0")/../common/lib.sh"; . "$(dirname "$0")/lib.sh"
load_settings; bk_init
src="$(syn backup resolve --root "$SYNDIC_BACKUP_DIR" --ref "${1:-${BACKUP:-latest}}" | python3 -c 'import json,sys;print(json.load(sys.stdin)["path"])')" || fail "sauvegarde introuvable"
mode="$(bk_verify "$src")" || fail "ÉCHEC de la vérification de $src"
log "$(basename "$src") : $mode"
