#!/usr/bin/env bash
# make build : construit l'image pour l'architecture de l'hôte, taguée version + révision Git.
. "$(dirname "$0")/../common/lib.sh"
load_hermes_base; require_supported_arch
tag="$(image_tag)"
[[ "$tag" != *-dirty ]] || log "AVERTISSEMENT : arbre Git modifié, image taguée -dirty (non déployable en production)"
# Proxy : transmis au build seulement si défini dans l'environnement (jamais écrit dans l'image).
proxy_args=()
for v in HTTP_PROXY HTTPS_PROXY NO_PROXY http_proxy https_proxy no_proxy; do
  [[ -z "${!v:-}" ]] || proxy_args+=(--build-arg "$v=${!v}")
done
docker build \
  "${proxy_args[@]}" \
  --build-arg "HERMES_REF=${HERMES_IMAGE}@${HERMES_DIGEST}" \
  --build-arg "HERMES_VERSION=${HERMES_VERSION}" \
  --build-arg "SYNDIC_VERSION=$(tr -d '[:space:]' < "$REPO_ROOT/VERSION")" \
  --build-arg "GIT_REVISION=$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || echo unknown)" \
  -t "$tag" "$REPO_ROOT"
img_arch="$(docker image inspect --format '{{.Architecture}}' "$tag")"
[[ "$img_arch" == "$(host_arch)" ]] || fail "image construite en $img_arch, hôte en $(host_arch)"
log "Image construite : $tag ($img_arch)"
