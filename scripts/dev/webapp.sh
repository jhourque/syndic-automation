#!/usr/bin/env bash
# Webapp Hermes en DEV (appelé par make dev-run) : http://127.0.0.1:<port>, authentification par mot de passe.
# Distinct du dashboard (scripts/dev/dashboard.sh) : le Webapp est servi par la gateway (webapp.enabled), port interne 9120.
# Identifiants partagés avec le dashboard (dashboard.basic_auth) : mot de passe dans data/dev/dashboard-password.
. "$(dirname "$0")/../common/lib.sh"
NAME="${SYNDIC_DEV_CONTAINER:-syndic-hermes-dev}"
PORT="${SYNDIC_DEV_WEBAPP_PORT:-9120}"
[[ "$PORT" != 0 ]] || { log "webapp désactivé (SYNDIC_DEV_WEBAPP_PORT=0)"; exit 0; }
docker inspect "$NAME" >/dev/null 2>&1 || fail "conteneur $NAME absent (make dev-run)"
hx() { docker exec "$NAME" hermes "$@"; }
[[ "${1:-}" != --stop ]] || { hx config set webapp.enabled false >/dev/null && hx gateway restart >/dev/null; exit; }
PWF="$REPO_ROOT/data/dev/dashboard-password"
if ! docker exec "$NAME" grep -q basic_auth /opt/data/config.yaml 2>/dev/null; then
  pw="${SYNDIC_DEV_DASHBOARD_PASSWORD:-$(cat "$PWF" 2>/dev/null || openssl rand -hex 12)}"
  (umask 077; printf '%s\n' "$pw" > "$PWF")
  # Quelques essais : juste après le démarrage, Hermes peut encore tenir config.yaml (le message d'erreur est affiché).
  for i in 1 2 3 4 5; do
    err="$(printf '%s\n' "$pw" | hx webapp password --username admin --password-stdin 2>&1)" && break
    [[ "$i" != 5 ]] || { printf '%s\n' "$err" >&2; fail "échec de la définition du mot de passe du webapp"; }
    sleep 5
  done
fi
for kv in "webapp.enabled true" "webapp.host 0.0.0.0" "webapp.port 9120"; do
  # shellcheck disable=SC2086
  hx config set $kv >/dev/null 2>&1 || fail "échec : hermes config set $kv"
done
code() { curl --noproxy "*" -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:$PORT/" 2>/dev/null; }
# La gateway ne relit pas webapp.* à chaud : redémarrage si le webapp ne répond pas déjà.
code | grep -qE "^(200|302)" || hx gateway restart >/dev/null 2>&1 || true
for _ in $(seq 60); do
  code | grep -qE "^(200|302)" && { log "Webapp : http://127.0.0.1:$PORT  (utilisateur admin, mot de passe : $PWF)"; exit 0; }
  sleep 2
done
docker logs --tail 20 "$NAME" >&2; fail "webapp injoignable sur 127.0.0.1:$PORT"
