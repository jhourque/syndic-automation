#!/usr/bin/env bash
# make dev-check : contrôles de l'environnement DEV (aucune action externe).
. "$(dirname "$0")/../common/lib.sh"
load_hermes_base
ok=0
command -v docker >/dev/null || { echo "KO docker absent"; ok=1; }
command -v python3 >/dev/null || { echo "KO python3 absent"; ok=1; }
[[ "$HERMES_VERSION" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "KO version Hermes non épinglée : $HERMES_VERSION"; ok=1; }
[[ "$HERMES_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "KO digest Hermes invalide"; ok=1; }
if compgen -G "$REPO_ROOT/docker-compose*" >/dev/null || compgen -G "$REPO_ROOT/compose.y*" >/dev/null; then
  echo "KO fichier Docker Compose présent (interdit)"; ok=1; fi
if git -C "$REPO_ROOT" ls-files --error-unmatch .env >/dev/null 2>&1; then echo "KO .env versionné"; ok=1; fi
if docker image inspect "$HERMES_IMAGE@$HERMES_DIGEST" >/dev/null 2>&1; then
  echo "OK image Hermes présente localement"
else
  echo "INFO image Hermes absente (docker pull $HERMES_IMAGE@$HERMES_DIGEST au besoin)"
fi
[[ $ok -eq 0 ]] && echo "dev-check : OK" || echo "dev-check : ÉCHEC"
exit $ok
