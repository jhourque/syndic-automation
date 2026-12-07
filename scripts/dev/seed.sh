#!/usr/bin/env bash
# make dev-seed : charge le jeu de données fictif des scénarios manuels (tests/fixtures/dev-scenarios) dans data/dev.
# Ne remplace aucun fichier existant (cp -n). Données entièrement fictives ; DEV uniquement.
. "$(dirname "$0")/../common/lib.sh"
S="$REPO_ROOT/tests/fixtures/dev-scenarios"; D="$REPO_ROOT/data/dev"
[[ -d "$D" ]] || fail "data/dev absent : make dev-init d'abord"
mkdir -p "$D/bank" "$D/gmail/inbox"
cp -rn "$S/drive/." "$D/drive/"
cp -rn "$S/bank/."  "$D/bank/"
cp -n  "$S"/gmail/*.eml "$D/gmail/inbox/"
log "Jeu de données fictif chargé dans $D (relevés : /var/lib/syndic/bank/ dans le conteneur)."
