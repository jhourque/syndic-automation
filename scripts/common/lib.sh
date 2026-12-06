#!/usr/bin/env bash
# Fonctions partagées. À sourcer : . "$(dirname "$0")/../common/lib.sh"
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export REPO_ROOT
log()  { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
fail() { printf 'ERREUR : %s\n' "$*" >&2; exit 1; }
load_hermes_base() { # shellcheck disable=SC1091
  . "$REPO_ROOT/config/default/hermes-base.env"; }
