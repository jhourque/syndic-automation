#!/usr/bin/env bash
# Construction et lancement du conteneur (partagé DEV/PROD). À sourcer après lib.sh.
# Jamais de Docker Compose, jamais de --platform, jamais de port publié (seule exception : dashboard DEV sur 127.0.0.1), jamais deux conteneurs sur le même HERMES_HOME.

# Refuse de démarrer si un AUTRE conteneur monte déjà l'un de ces répertoires (CLAUDE.md §6.3).
assert_dirs_unused() { # <nom-conteneur> <répertoire>...
  local name="$1" d ids; shift
  for d in "$@"; do
    ids="$(docker ps -q --filter "volume=$d")"
    [[ -z "$ids" ]] || fail "le répertoire $d est déjà monté par un conteneur en cours d'exécution ($ids) : une seule instance autorisée"
  done
  if docker ps -aq --filter "name=^/${name}\$" | grep -q .; then
    fail "le conteneur $name existe déjà : make stop (ou stop-dev) d'abord"
  fi
}

# run_container <mode> <nom> <hermes_dir> <business_dir> <secrets_dir|-> <env_file|-> <uid> <gid> <image> <restart>
run_container() {
  local mode="$1" name="$2" hdir="$3" bdir="$4" sdir="$5" envf="$6" uid="$7" gid="$8" image="$9" restart="${10}"
  local args=(run -d --name "$name" --restart "$restart"
    --memory "$SYNDIC_MEMORY_LIMIT" --cpus "$SYNDIC_CPUS"
    --log-opt max-size=10m --log-opt max-file=3
    --add-host host.docker.internal:host-gateway
    -e "HERMES_UID=$uid" -e "HERMES_GID=$gid" -e "SYNDIC_MODE=$mode"
    -e "SYNDIC_POLL_SCHEDULE=${SYNDIC_POLL_SCHEDULE:-every 30m}"
    -e "SYNDIC_BACKUP_SCHEDULE=${SYNDIC_BACKUP_SCHEDULE:-30 2 * * *}"
    -e "OLLAMA_BASE_URL=${OLLAMA_BASE_URL:-http://host.docker.internal:11434}"
    -v "$hdir:/opt/data" -v "$bdir:/var/lib/syndic")
  # Dashboard Hermes : DEV uniquement, publié sur 127.0.0.1 seulement (jamais en PROD). Port 0 = désactivé.
  if [[ "$mode" == DEV && "${SYNDIC_DEV_DASHBOARD_PORT:-9119}" != 0 ]]; then
    args+=(-p "127.0.0.1:${SYNDIC_DEV_DASHBOARD_PORT:-9119}:9119")
  fi
  # Webapp Hermes (gateway, distinct du dashboard) : DEV uniquement, 127.0.0.1 seulement. Port 0 = désactivé.
  if [[ "$mode" == DEV && "${SYNDIC_DEV_WEBAPP_PORT:-9120}" != 0 ]]; then
    args+=(-p "127.0.0.1:${SYNDIC_DEV_WEBAPP_PORT:-9120}:9120")
  fi
  # Certificat PUBLIC de sauvegarde (lecture seule) : la sauvegarde quotidienne vers Drive chiffre avec lui (ADR 0010).
  # La clé privée n'est jamais montée. Sans certificat : la tâche échoue en PROD (anomalie), est ignorée en DEV.
  if [[ -n "${SYNDIC_BACKUP_CERT:-}" && -f "$SYNDIC_BACKUP_CERT" ]]; then
    args+=(-v "$SYNDIC_BACKUP_CERT:/run/syndic/backup-cert.pem:ro")
  fi
  [[ "$sdir" == "-" ]] || args+=(-v "$sdir:/run/secrets/syndic:ro")
  [[ "$envf" == "-" ]] || args+=(--env-file "$envf")
  args+=("$image" hermes gateway run)
  log "docker ${args[*]}"
  docker "${args[@]}" >/dev/null
}

# Attend le statut `healthy` (HEALTHCHECK de l'image), jusqu'à <timeout> secondes.
wait_healthy() { # <nom> [timeout]
  local name="$1" t="${2:-${SYNDIC_HEALTH_TIMEOUT:-180}}" s
  while ((t > 0)); do
    s="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$name" 2>/dev/null || echo gone)"
    [[ "$s" == healthy ]] && return 0
    [[ "$s" == gone ]] && fail "le conteneur $name a disparu (docker logs impossible)"
    [[ "$s" == unhealthy ]] && break
    sleep 3; t=$((t - 3))
  done
  docker logs --tail 30 "$name" >&2 || true
  fail "le conteneur $name n'est pas devenu sain (statut : $s)"
}
