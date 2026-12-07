#!/usr/bin/env bash
# Dashboard Hermes en DEV (appelé par make dev-run) : http://127.0.0.1:<port>, authentification par mot de passe.
# Mot de passe : SYNDIC_DEV_DASHBOARD_PASSWORD, sinon généré une fois et conservé dans data/dev/dashboard-password.
. "$(dirname "$0")/../common/lib.sh"
NAME="${SYNDIC_DEV_CONTAINER:-syndic-hermes-dev}"
PORT="${SYNDIC_DEV_DASHBOARD_PORT:-9119}"
[[ "$PORT" != 0 ]] || { log "dashboard désactivé (SYNDIC_DEV_DASHBOARD_PORT=0)"; exit 0; }
docker inspect "$NAME" >/dev/null 2>&1 || fail "conteneur $NAME absent (make dev-run)"
[[ "${1:-}" != --stop ]] || { docker exec "$NAME" hermes dashboard --stop; exit; }
PWF="$REPO_ROOT/data/dev/dashboard-password"
if ! docker exec "$NAME" grep -q basic_auth /opt/data/config.yaml 2>/dev/null; then
  pw="${SYNDIC_DEV_DASHBOARD_PASSWORD:-$(cat "$PWF" 2>/dev/null || openssl rand -hex 12)}"
  (umask 077; printf '%s\n' "$pw" > "$PWF")
  printf '%s\n' "$pw" | docker exec -i "$NAME" hermes dashboard password --username admin --password-stdin >/dev/null 2>&1 \
    || fail "échec de la définition du mot de passe dashboard"
fi
docker exec -d "$NAME" hermes dashboard --host 0.0.0.0 --port 9119 --skip-build --no-open
for _ in $(seq 60); do
  curl --noproxy "*" -s -o /dev/null "http://127.0.0.1:$PORT/" -w "%{http_code}" 2>/dev/null | grep -qE "^(200|302)" && { log "Dashboard : http://127.0.0.1:$PORT  (utilisateur admin, mot de passe : $PWF)"; exit 0; }
  sleep 2
done
docker logs --tail 20 "$NAME" >&2; fail "dashboard injoignable sur 127.0.0.1:$PORT"
