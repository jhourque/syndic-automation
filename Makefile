# Le Makefile ne contient aucune logique : chaque cible appelle un script versionné.
.PHONY: dev-dashboard rollback backup-verify dev-stop dev-seed dev-bash image-test dev-check dev-init dev-test dev-run dev-reset build prod-check deploy status logs stop backup restore recover

dev-check:  ; @scripts/dev/check.sh
dev-init:   ; @scripts/dev/init.sh
dev-test:   ; @scripts/dev/test.sh
dev-run:    ; @scripts/dev/run.sh
dev-reset:  ; @scripts/dev/reset.sh $(CONFIRM)
dev-dashboard: ; @scripts/dev/dashboard.sh
dev-stop:   ; @scripts/dev/stop.sh
dev-bash:   ; @scripts/dev/bash.sh
dev-seed:   ; @scripts/dev/seed.sh
image-test: ; @scripts/dev/image-test.sh

build:      ; @scripts/prod/build.sh
prod-check: ; @scripts/prod/check.sh
deploy:     ; @scripts/prod/deploy.sh
status:     ; @scripts/prod/status.sh
logs:       ; @scripts/prod/logs.sh
stop:       ; @scripts/prod/stop.sh
backup:     ; @scripts/backup/backup.sh
restore:    ; @scripts/backup/restore.sh
recover:    ; @scripts/prod/recover.sh
rollback:   ; @scripts/prod/rollback.sh
backup-verify: ; @scripts/backup/verify.sh
