#!/usr/bin/env bash
# make image-test : construit l'image puis exécute tests/docker (conteneurs jetables, répertoires temporaires).
. "$(dirname "$0")/../common/lib.sh"
"$REPO_ROOT/scripts/prod/build.sh"
cd "$REPO_ROOT"
SYNDIC_DOCKER_TESTS=1 PYTHONPATH=src exec python3 -m unittest tests.docker.test_image tests.docker.test_recovery -v
