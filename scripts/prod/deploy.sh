#!/usr/bin/env bash
# make deploy : arbre propre -> build -> tests -> sauvegarde predeploy -> remplacement du conteneur -> santé -> (échec : retour arrière).
# Options : --allow-dirty (sans confirmation). Variables : SYNDIC_DEPLOY_IMAGE (image déjà construite), SKIP_TESTS=yes (déconseillé),
# RUN_IMAGE_TESTS=1 (ajoute les tests d'image, ≈ 3 min).
. "$(dirname "$0")/../common/lib.sh"; . "$(dirname "$0")/../common/container.sh"
load_hermes_base; load_settings
allow_dirty=""; [[ "${1:-}" == --allow-dirty ]] && allow_dirty=yes
cd "$REPO_ROOT"
if [[ -n "$(git status --porcelain 2>/dev/null)" && -z "${SYNDIC_DEPLOY_IMAGE:-}" ]]; then
  if [[ "$allow_dirty" != yes ]]; then
    [[ -t 0 ]] || fail "arbre Git modifié : commiter, ou relancer avec --allow-dirty"
    git status --short; read -r -p "L'arbre Git contient des changements non commités. Déployer quand même ? [yes/NO] " a; [[ "$a" == yes ]] || fail "annulé."
  fi
fi
if [[ -n "${SYNDIC_DEPLOY_IMAGE:-}" ]]; then new="$SYNDIC_DEPLOY_IMAGE"; docker image inspect "$new" >/dev/null 2>&1 || fail "image introuvable : $new"
else "$REPO_ROOT/scripts/prod/build.sh"; new="$(image_tag)"; fi
if [[ "${SKIP_TESTS:-}" != yes ]]; then
  log "Tests pré-déploiement ..."; "$REPO_ROOT/scripts/dev/test.sh" >/dev/null 2>&1 || fail "tests en échec : déploiement annulé (relancer make dev-test pour le détail)"
  [[ "${RUN_IMAGE_TESTS:-}" == 1 ]] && { "$REPO_ROOT/scripts/dev/image-test.sh" >/dev/null 2>&1 || fail "tests d'image en échec : déploiement annulé"; }
else log "AVERTISSEMENT : tests pré-déploiement ignorés (SKIP_TESTS=yes)"; fi
export SYNDIC_IMAGE="$new"
"$REPO_ROOT/scripts/prod/check.sh" >/dev/null || { "$REPO_ROOT/scripts/prod/check.sh" || true; fail "contrôles préalables en échec"; }
prev="$(docker inspect --format '{{.Config.Image}}' "$SYNDIC_CONTAINER_NAME" 2>/dev/null || true)"
backup=""
if [[ -n "$(ls -A "$SYNDIC_BUSINESS_DATA_DIR" "$SYNDIC_HERMES_DATA_DIR" 2>/dev/null)" ]]; then
  log "Sauvegarde predeploy ..."
  backup="$("$REPO_ROOT/scripts/backup/backup.sh" predeploy | tail -1)" || fail "sauvegarde préalable impossible : déploiement annulé (aucune modification faite)"
else log "Premier déploiement : pas d'état à sauvegarder."; fi
rev="$(git rev-parse HEAD 2>/dev/null || echo unknown)"
rec() { syn release record --dir "$SYNDIC_RELEASES_DIR" --field event="$1" --field status="$2" --field "image=$new" --field "previous_image=$prev" \
          --field "backup=$(basename "${backup:-none}")" --field "git_revision=$rev" --field "hermes_version=$HERMES_VERSION" --field "hermes_digest=$HERMES_DIGEST" >/dev/null; }
"$REPO_ROOT/scripts/prod/stop.sh"
if "$REPO_ROOT/scripts/prod/run.sh"; then rec deploy OK; log "Déploiement réussi : $new (précédent : ${prev:-aucun})"; exit 0; fi
log "ÉCHEC du démarrage de $new : retour arrière"
docker rm -f "$SYNDIC_CONTAINER_NAME" >/dev/null 2>&1 || true
rec deploy FAILED
if [[ -n "$prev" ]] && docker image inspect "$prev" >/dev/null 2>&1; then
  if SYNDIC_IMAGE="$prev" "$REPO_ROOT/scripts/prod/run.sh"; then
    syn release record --dir "$SYNDIC_RELEASES_DIR" --field event=rollback --field status=OK --field "image=$prev" --field "failed_image=$new" >/dev/null
    fail "déploiement de $new annulé ; image précédente $prev remise en service (état intact)"
  fi
  docker rm -f "$SYNDIC_CONTAINER_NAME" >/dev/null 2>&1 || true
  fail "ni $new ni $prev ne démarrent. Si le schéma SQLite a été migré : scripts/backup/restore.sh ${backup:+$(basename "$backup")} --yes puis IMAGE=$prev make rollback"
fi
fail "déploiement de $new échoué et aucune image précédente à remettre"
