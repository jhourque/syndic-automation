# Image syndic : image officielle Hermes épinglée par digest (manifeste multi-architecture) + code, skills et
# schémas versionnés. Aucun secret, aucune donnée. Build pour l'architecture de l'hôte (jamais de --platform).
# La valeur par défaut doit rester identique à config/default/hermes-base.env (vérifié par les tests).
ARG HERMES_REF=nousresearch/hermes-agent@sha256:0baca7f8fc79c3cac0b06d3537e8d2e98b5ee1283f2d7d73a763d42cabfa579b
FROM ${HERMES_REF}

ARG SYNDIC_VERSION=0.0.0
ARG GIT_REVISION=unknown
ARG HERMES_VERSION=unknown
ARG HERMES_REF
USER root

# Éditeur pour les interventions manuelles (docker exec / make dev-bash). Derrière un proxy, build.sh transmet
# HTTP(S)_PROXY / NO_PROXY via --build-arg (arguments prédéfinis de Docker : non conservés dans l'image finale).
RUN apt-get update && apt-get install -y --no-install-recommends vim \
 && rm -rf /var/lib/apt/lists/*

# Livrables immuables (root, lecture seule pour l'utilisateur hermes), hors du volume /opt/data qui masquerait le contenu.
COPY src/            /opt/syndic/src/
COPY skills/         /opt/syndic/skills/
COPY database/       /opt/syndic/database/
COPY config/default/ /opt/syndic/config/default/
COPY config/dev/     /opt/syndic/config/dev/
COPY bin/syndic      /opt/syndic/bin/syndic
COPY docker/03-syndic-config /etc/cont-init.d/03-syndic-config
COPY docker/04-syndic-cron /etc/cont-init.d/04-syndic-cron
COPY docker/hermes-scripts/ /opt/syndic/docker/hermes-scripts/
RUN chmod -R go-w,a+rX /opt/syndic && chmod 0755 /opt/syndic/bin/syndic /etc/cont-init.d/03-syndic-config /etc/cont-init.d/04-syndic-cron \
 && ln -s /opt/syndic/bin/syndic /usr/local/bin/syndic

# SYNDIC_MODE : valeur sûre par défaut ; DEV n'est choisi que par scripts/dev/run.sh.
ENV SYNDIC_MODE=PROD_SAFE \
    SYNDIC_DATA_DIR=/var/lib/syndic \
    SYNDIC_CONFIG_DIR=/var/lib/syndic/config

VOLUME ["/var/lib/syndic"]

LABEL org.opencontainers.image.title="syndic-hermes" \
      org.opencontainers.image.version="${SYNDIC_VERSION}" \
      org.opencontainers.image.revision="${GIT_REVISION}" \
      org.opencontainers.image.base.name="${HERMES_REF}" \
      org.opencontainers.image.description="Assistant de syndic de copropriété (Hermes Agent), sans données ni secrets" \
      fr.syndic.hermes.version="${HERMES_VERSION}"

# Pas de port publié. Le processus principal est celui d'Hermes (s6, utilisateur hermes pour les services) ;
# on conserve l'ENTRYPOINT officiel ; le CMD `hermes gateway run` héberge le planificateur cron de Hermes (aucune plateforme de messagerie configurée, aucun port).
# `syndic health` n'ouvre la base qu'en lecture seule immuable : aucun fichier root ne peut être créé dans le volume.
HEALTHCHECK --interval=60s --timeout=20s --start-period=90s --retries=3 CMD ["syndic", "health"]
CMD ["hermes", "gateway", "run"]
