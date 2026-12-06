#!/usr/bin/env bash
# make prod-check : répertoires, propriétaires, permissions, espace disque, Docker, image (sans rien modifier).
. "$(dirname "$0")/../common/lib.sh"
load_hermes_base; load_settings
bad=0; ko() { echo "KO  $*"; bad=1; }; ok() { echo "OK  $*"; }
command -v docker >/dev/null && docker info >/dev/null 2>&1 && ok "docker" || ko "docker indisponible"
if [[ " $HERMES_SUPPORTED_ARCHES " == *" $(host_arch) "* ]]; then ok "architecture $(host_arch)"; else ko "architecture non supportée"; fi
for d in "$SYNDIC_HERMES_DATA_DIR" "$SYNDIC_BUSINESS_DATA_DIR" "$SYNDIC_SECRETS_DIR" "$SYNDIC_BACKUP_DIR"; do
  if [[ ! -d "$d" ]]; then ko "répertoire absent : $d"; continue; fi
  owner="$(stat -c %u "$d")"; mode="$(stat -c %a "$d")"
  [[ "$owner" == "$SYNDIC_UID" || "$d" == "$SYNDIC_SECRETS_DIR" || "$d" == "$SYNDIC_BACKUP_DIR" ]] \
    && ok "$d propriétaire $owner" || ko "$d appartient à l'uid $owner (attendu $SYNDIC_UID)"
  free_mb=$(( $(df -Pk "$d" | awk 'NR==2{print $4}') / 1024 ))
  ((free_mb >= SYNDIC_MIN_FREE_MB)) && ok "$d espace libre ${free_mb} Mo" || ko "$d : ${free_mb} Mo libres (< $SYNDIC_MIN_FREE_MB)"
done
if [[ -d "$SYNDIC_SECRETS_DIR" ]]; then
  m="$(stat -c %a "$SYNDIC_SECRETS_DIR")"
  [[ "$m" =~ ^7[0-5]0$|^700$|^500$ ]] && ok "secrets : permissions $m" || ko "secrets : permissions $m trop larges (attendu 700)"
fi
[[ "$SYNDIC_HERMES_DATA_DIR" != "$SYNDIC_BUSINESS_DATA_DIR" ]] || ko "HERMES_HOME et données métier doivent être distincts"
docker image inspect "$SYNDIC_IMAGE" >/dev/null 2>&1 && ok "image $SYNDIC_IMAGE" || ko "image absente : $SYNDIC_IMAGE (make build)"
case "$SYNDIC_IMAGE" in *:latest|*:stable|*:main|*:canary*) ko "tag d'image interdit en production : $SYNDIC_IMAGE";; esac
exit $bad
