#!/usr/bin/env bash
# make dev-check : contrôles de l'environnement DEV (aucune action externe).
. "$(dirname "$0")/../common/lib.sh"
load_hermes_base
ok=0
ARCH="$(host_arch)"
if [[ " $HERMES_SUPPORTED_ARCHES " == *" $ARCH "* ]]; then echo "OK architecture hôte : $ARCH"; else echo "KO architecture non supportée : $ARCH"; ok=1; fi
command -v docker >/dev/null || { echo "KO docker absent"; ok=1; }
command -v python3 >/dev/null || { echo "KO python3 absent"; ok=1; }
[[ "$HERMES_VERSION" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "KO version Hermes non épinglée : $HERMES_VERSION"; ok=1; }
[[ "$HERMES_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "KO digest Hermes invalide"; ok=1; }
if compgen -G "$REPO_ROOT/docker-compose*" >/dev/null || compgen -G "$REPO_ROOT/compose.y*" >/dev/null; then
  echo "KO fichier Docker Compose présent (interdit)"; ok=1; fi
if git -C "$REPO_ROOT" ls-files --error-unmatch .env >/dev/null 2>&1; then echo "KO .env versionné"; ok=1; fi
if IMG_ARCH="$(docker image inspect --format '{{.Architecture}}' "$HERMES_IMAGE@$HERMES_DIGEST" 2>/dev/null)"; then
  if [[ "$IMG_ARCH" == "$ARCH" ]]; then echo "OK image Hermes présente localement ($IMG_ARCH)"
  else echo "KO image Hermes locale en $IMG_ARCH, hôte en $ARCH : docker rmi puis docker pull"; ok=1; fi
else
  echo "INFO image Hermes absente (docker pull $HERMES_IMAGE@$HERMES_DIGEST au besoin)"
fi
[[ $ok -eq 0 ]] && echo "dev-check : OK" || echo "dev-check : ÉCHEC"
exit $ok
