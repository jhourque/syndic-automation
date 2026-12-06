# Mise à jour de Hermes

La version est épinglée par tag **et** digest dans `config/default/hermes-base.env`. Ne jamais utiliser `latest`/`stable`/`main`.

1. Lire les notes de version et vérifier : chemin `HERMES_HOME`, entrypoint, format des skills, `skills.external_dirs`, commande `hermes config set`
   (points listés dans `docs/architecture/00-audit-hermes.md`).
2. Récupérer le digest du manifeste multi-arch de la nouvelle version (Docker Hub) ; mettre à jour `HERMES_VERSION` et `HERMES_DIGEST` ensemble.
3. `make build && make dev-test && make image-test` (vérifie skills, droits, absence de secrets, reprise, reconstruction).
4. Essayer en DEV (`make dev-run`) ; contrôler `hermes skills list`.
5. Commiter, puis `make deploy` : sauvegarde `predeploy`, remplacement, contrôle de santé, retour arrière automatique en cas d'échec.
6. Si l'ancienne image refuse un `HERMES_HOME` migré : `make restore BACKUP=<predeploy> CONFIRM=yes` puis `make rollback`.
