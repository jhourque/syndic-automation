# Sauvegarde, restauration, déploiement, reconstruction

## Préparation (une fois, sur le poste de l'administrateur)
`scripts/backup/keygen.sh ~/syndic-keys` → copier `backup-cert.pem` sur le serveur (`/opt/syndic/backup-cert.pem`) ; conserver
`backup-key.pem` et sa phrase de passe **hors du serveur** (coffre + copie de secours). Sauvegarder aussi les documents Drive critiques
indépendamment de Drive (hors périmètre du code).

## Commandes
| Action | Commande |
|---|---|
| Sauvegarde (état, Hermes, secrets séparés) | `make backup` (quotidien via cron hôte ; `SYNDIC_BACKUP_KEEP`, défaut 7 générations) |
| Vérification | `make backup-verify [BACKUP=latest]` (+ `SYNDIC_BACKUP_PRIVATE_KEY` pour le test complet) |
| Restauration | `make restore BACKUP=<nom\|latest> CONFIRM=yes [WITH_SECRETS=1]` — conteneur arrêté, clé privée requise |
| Déploiement | `make deploy` (arbre propre, tests, sauvegarde `predeploy`, remplacement, santé, retour arrière auto) |
| Retour à l'image précédente | `make rollback [IMAGE=...]` |
| Reconstruction complète | `make recover BACKUP=latest CONFIRM=yes` |

## Garanties
- La restauration sauvegarde d'abord l'état courant (`prerestore`), puis **renomme** (`*.replaced-<date>`) sans jamais supprimer.
- Sans `WITH_SECRETS`, les `.env`/`auth.json` actuels sont conservés.
- `deploy` : si la sauvegarde `predeploy` échoue, rien n'est modifié ; si la nouvelle image n'est pas saine, l'ancienne est relancée
  avec le même état. Si une migration a déjà fait évoluer le schéma et que l'ancienne image le refuse : restaurer `predeploy`.
- `recover` : vérifie la révision Git (celle du manifeste, sinon `--allow-other-revision`), restaure, construit l'image si absente,
  contrôle répertoires/permissions/secrets/base, lance, exécute `syndic doctor` et `syndic recover`, écrit un rapport JSON dans
  `releases/` (`OK`, `PARTIAL` si Google/LLM non vérifiables, `KO`).

## Limites
Non testé sur un vrai Jetson ni avec de vrais comptes Google/LLM ; la reconstruction « sur une autre machine » est validée ici par
suppression des volumes et du conteneur sur la même machine.
