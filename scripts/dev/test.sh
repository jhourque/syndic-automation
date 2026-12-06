#!/usr/bin/env bash
# make dev-test : tests unitaires et d'intégration (stdlib, sans réseau, sans Google).
. "$(dirname "$0")/../common/lib.sh"
cd "$REPO_ROOT"
PYTHONPATH=src exec python3 -m unittest discover -s tests -t . -v
