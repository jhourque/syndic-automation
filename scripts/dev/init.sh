#!/usr/bin/env bash
# make dev-init : crée l'arborescence DEV (CLAUDE.md §4.1) et copie les fixtures. Idempotent.
# La base SQLite DEV sera initialisée en phase 3.
. "$(dirname "$0")/../common/lib.sh"
D="$REPO_ROOT/data/dev"
for d in drive/01_ADMINISTRATION drive/02_ASSEMBLEES_GENERALES drive/03_COMPTABILITE drive/04_TRAVAUX_CONTRATS \
         drive/05_HERMES/DOCUMENTS_A_VALIDER drive/05_HERMES/RAPPORTS gmail/inbox gmail/sent gmail/drafts gmail/fixtures \
         state logs tmp; do mkdir -p "$D/$d"; done
cp -n "$REPO_ROOT"/tests/fixtures/gmail/* "$D/gmail/fixtures/"
log "Arborescence DEV prête : $D"
PYTHONPATH="$REPO_ROOT/src" python3 -m syndic.cli --data-dir "$D" init-db
