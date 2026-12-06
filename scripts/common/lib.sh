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
