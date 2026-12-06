#!/usr/bin/env bash
# Fonctions partagées. À sourcer : . "$(dirname "$0")/../common/lib.sh"
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export REPO_ROOT
log()  { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
fail() { printf 'ERREUR : %s\n' "$*" >&2; exit 1; }
load_hermes_base() { # shellcheck disable=SC1091
  . "$REPO_ROOT/config/default/hermes-base.env"; }

# Architecture de l'hôte, au vocabulaire Docker (amd64, arm64). Aucune plateforme n'est jamais imposée
# par `--platform` : build et run se font pour l'hôte courant.
host_arch() {
  case "$(uname -m)" in
    x86_64|amd64)  echo amd64 ;;
    aarch64|arm64) echo arm64 ;;
    *) uname -m ;;
  esac
}
require_supported_arch() { # nécessite load_hermes_base
  local a; a="$(host_arch)"
  [[ " $HERMES_SUPPORTED_ARCHES " == *" $a "* ]] || fail "architecture hôte non supportée : $a (supportées : $HERMES_SUPPORTED_ARCHES)"
}

# Tag de l'image locale : version applicative + révision Git (+ "-dirty" si arbre modifié). Jamais `latest`.
image_tag() {
  local v sha dirty=""
  v="$(tr -d '[:space:]' < "$REPO_ROOT/VERSION")"
  sha="$(git -C "$REPO_ROOT" rev-parse --short=12 HEAD 2>/dev/null || echo nogit)"
  [[ -z "$(git -C "$REPO_ROOT" status --porcelain 2>/dev/null)" ]] || dirty="-dirty"
  echo "syndic-hermes:${v}-${sha}${dirty}"
}

# Paramètres PROD locaux (non versionnés). Défaut : config/prod/settings.env ; surcharge : SYNDIC_SETTINGS.
load_settings() {
  local f="${SYNDIC_SETTINGS:-$REPO_ROOT/config/prod/settings.env}"
  SYNDIC_SETTINGS_FILE="$f"
  if [[ -f "$f" ]]; then
    # shellcheck disable=SC1090
    . "$f"
  elif [[ -n "${SYNDIC_SETTINGS:-}" ]]; then
    fail "fichier de paramètres introuvable : $f"
  fi
  SYNDIC_HOST_ROOT="${SYNDIC_HOST_ROOT:-/opt/syndic}"
  SYNDIC_HERMES_DATA_DIR="${SYNDIC_HERMES_DATA_DIR:-$SYNDIC_HOST_ROOT/hermes-data}"
  SYNDIC_BUSINESS_DATA_DIR="${SYNDIC_BUSINESS_DATA_DIR:-$SYNDIC_HOST_ROOT/business-data}"
  SYNDIC_SECRETS_DIR="${SYNDIC_SECRETS_DIR:-$SYNDIC_HOST_ROOT/secrets}"
  SYNDIC_BACKUP_DIR="${SYNDIC_BACKUP_DIR:-$SYNDIC_HOST_ROOT/backups}"
  SYNDIC_CONTAINER_NAME="${SYNDIC_CONTAINER_NAME:-syndic-hermes}"
  SYNDIC_UID="${SYNDIC_UID:-10000}"; SYNDIC_GID="${SYNDIC_GID:-10000}"
  SYNDIC_MEMORY_LIMIT="${SYNDIC_MEMORY_LIMIT:-2g}"; SYNDIC_CPUS="${SYNDIC_CPUS:-2}"
  SYNDIC_MIN_FREE_MB="${SYNDIC_MIN_FREE_MB:-1024}"
  SYNDIC_IMAGE="${SYNDIC_IMAGE:-$(image_tag)}"
  SYNDIC_BACKUP_KEEP="${SYNDIC_BACKUP_KEEP:-7}"
  SYNDIC_BACKUP_CERT="${SYNDIC_BACKUP_CERT:-$SYNDIC_HOST_ROOT/backup-cert.pem}"          # clé PUBLIQUE : seule présente sur le serveur
  SYNDIC_BACKUP_CIPHER="${SYNDIC_BACKUP_CIPHER:-aes-256-gcm}"
  SYNDIC_RELEASES_DIR="${SYNDIC_RELEASES_DIR:-$SYNDIC_HOST_ROOT/releases}"
}

# CLI syndic côté hôte (Python de l'hôte, mode DEV par défaut : n'utilise aucun adaptateur Google).
syn() { PYTHONPATH="$REPO_ROOT/src" SYNDIC_MODE=DEV python3 -m syndic.cli "$@"; }
