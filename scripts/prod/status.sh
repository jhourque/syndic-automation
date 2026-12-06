#!/usr/bin/env bash
# make status : état du conteneur, santé, image, base.
. "$(dirname "$0")/../common/lib.sh"; load_settings
docker ps -a --filter "name=^/${SYNDIC_CONTAINER_NAME}\$" --format 'conteneur : {{.Names}}  {{.Status}}  image={{.Image}}'
docker inspect --format 'santé : {{if .State.Health}}{{.State.Health.Status}}{{else}}n/a{{end}}  restart={{.HostConfig.RestartPolicy.Name}}  ports={{len .NetworkSettings.Ports}}' "$SYNDIC_CONTAINER_NAME" 2>/dev/null || exit 1
docker exec "$SYNDIC_CONTAINER_NAME" syndic status
