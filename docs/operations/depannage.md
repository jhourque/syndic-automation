# Dépannage

| Symptôme | Cause probable / action |
|---|---|
| `make prod-check` : « image absente » | `make build` (le tag contient commit et `-dirty` si l'arbre est modifié). |
| « déjà monté par un conteneur » | Une instance utilise ces volumes ; `make stop`. Jamais deux instances sur le même état. |
| Conteneur non sain | `make logs` ; `docker exec <c> syndic doctor` ; base plus récente que le code → image trop ancienne (`make rollback` / restauration). |
| `PermissionError` dans les volumes | `SYNDIC_UID/GID` différents du propriétaire des répertoires ; `make prod-check` les signale. |
| `emails list` : message sur `DRIVE.json` | Configuration Google absente (PROD_SAFE refuse sans identifiants de dossiers). Voir `google-oauth.md`. |
| Jeton Google expiré après 7 jours | Application OAuth en mode « Test » : passer en « Production ». |
| Tâche `ANOMALY` après crash | Envoi/brouillon Gmail incertain : chercher le message (en-tête `X-Syndic-Correlation-Id`) avant toute action. |
| Sauvegarde : « certificat … expire » | Régénérer la paire (`keygen.sh`), installer le nouveau certificat ; conserver l'ancienne clé privée pour les anciennes générations. |
| Restauration refusée | Conteneur en marche, clé privée absente, ou confirmation manquante (`CONFIRM=yes`). |
| `recover` : « le dépôt est à X » | `git checkout` la révision du manifeste ou `--allow-other-revision`. |
| Hors mémoire (Jetson) | Réduire le modèle local ou ajuster `SYNDIC_MEMORY_LIMIT` ; mesurer avec le modèle réel. |
