# ADR 0005 — Application agnostique de l'architecture de l'hôte

Statut : accepté (2026-12-06). **Assouplit CLAUDE.md §2/§4.2/§6.1** (« production sur Jetson, ARM64 »).
Le Jetson ARM64 reste une cible possible, pas une obligation.

## Décision
L'application se construit et se lance sur l'architecture de la machine hôte (amd64 ou arm64).
- Le code applicatif est du Python pur (stdlib) : aucune dépendance native, donc aucune dépendance d'architecture.
- L'image de base est référencée par le digest du **manifeste multi-architecture** `v0.23.6` : `docker pull`/`docker build`
  sélectionnent automatiquement la variante de l'hôte.
- Aucun script, Dockerfile ou test ne doit contenir `--platform`, `linux/arm64`, `linux/amd64`, ni `TARGETARCH` figé.
  Toute dépendance système ajoutée au Dockerfile doit exister sur les deux architectures.
- `scripts/common/lib.sh` fournit `host_arch` ; `make dev-check` vérifie que l'architecture est supportée
  (`HERMES_SUPPORTED_ARCHES`) et que l'image Hermes locale correspond à l'hôte.
- Une autre architecture (ex. ppc64le) n'est pas supportée : l'image officielle n'est publiée qu'en amd64 et arm64.

## Conséquences
- Une image construite sur une machine ne se déplace pas telle quelle vers une autre architecture : on reconstruit
  sur la cible (`make build`), à partir du même commit et du même digest de base.
- Le critère « reconstruction sur une autre machine ARM64 » (§15.3) devient « reconstruction sur une autre machine,
  quelle que soit son architecture supportée ».
- Les mesures de mémoire propres au Jetson ne sont nécessaires que si le Jetson est effectivement utilisé.
