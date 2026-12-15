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

## Sauvegarde quotidienne vers Drive (ADR 0010)
Tâche cron Hermes `syndic-backup` (02:30 UTC par défaut ; `SYNDIC_BACKUP_SCHEDULE`, `off` pour désactiver ; réglages dans `CONFIG.json` → `sauvegarde_cloud`,
`generations` = 14). Dépose `05_HERMES/SAUVEGARDES/syndic-AAAAMMJJ.tar.gz.cms` : base SQLite + configuration, **chiffrées** avec le certificat public ; **sans secrets**.
Prérequis : `SYNDIC_BACKUP_CERT` (le même certificat que `make backup`) est monté automatiquement par `run.sh` s'il existe.
Les sauvegardes au-delà de 14 jours sont mises à la **corbeille** Drive (récupérables ~30 jours) ; rien d'autre n'est jamais supprimé.
Suivi : `docker exec syndic-hermes hermes cron list` / `hermes cron incidents` ; un échec crée une anomalie (`syndic followup anomalies`).
Lancement manuel : `docker exec syndic-hermes syndic backup-cloud`.

**Restauration depuis Drive** (conteneur arrêté, clé privée requise ; ne remplace pas `make restore`, qui traite aussi `HERMES_HOME` et les secrets) :
```bash
make stop
# télécharger syndic-AAAAMMJJ.tar.gz.cms depuis Drive (05_HERMES/SAUVEGARDES), puis sur le serveur :
mkdir -m 700 /tmp/restore && openssl cms -decrypt -binary -inform DER -in syndic-AAAAMMJJ.tar.gz.cms \
  -inkey backup-key.pem -recip backup-cert.pem | tar -xzf - -C /tmp/restore --no-same-owner
PYTHONPATH=src SYNDIC_MODE=DEV python3 -m syndic.cli verify-db --db /tmp/restore/state/syndic.db   # intégrité + version du schéma
B=/opt/syndic/business-data; ts=$(date -u +%Y%m%dT%H%M%SZ)
mv $B/state $B/state.replaced-$ts; mv $B/config $B/config.replaced-$ts          # on renomme, on ne supprime pas
install -d -o 10000 -g 10000 $B/state && cp /tmp/restore/state/syndic.db $B/state/ && cp -a /tmp/restore/config $B/config
chown -R 10000:10000 $B/state $B/config; scripts/prod/run.sh                     # (uid/gid : SYNDIC_UID/SYNDIC_GID)
rm -rf /tmp/restore
```
Au démarrage, `syndic recover` applique les migrations et réconcilie. Les secrets ne sont pas dans cette archive : les récupérer de `make backup`
(`WITH_SECRETS=1`) ou refaire le consentement Google. **Cette copie est dans le même compte Google que les documents** : elle ne remplace pas
une copie hors Google de `make backup`.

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
