# ADR 0010 — Sauvegarde quotidienne chiffrée vers Drive, rotation par mise à la corbeille

Statut : accepté (2026-12-15), à la demande de l'administrateur (sauvegardes quotidiennes via le cron Hermes, stockées dans Google Drive,
avec suppression limitée).

## Décision
- Tâche cron Hermes `syndic-backup` (`--no-agent`, aucun LLM, `--catch-up on`, défaut `30 2 * * *`, `SYNDIC_BACKUP_SCHEDULE`, `off` pour
  désactiver) → `syndic backup-cloud`. Créée par le hook `04-syndic-cron`, comme `syndic-poll` (ADR 0008).
- Contenu : copie cohérente de `syndic.db` (API de sauvegarde SQLite) + `config/` effective. **Aucun secret** (jetons OAuth, clés LLM,
  `auth.json`) : un jeton donnant accès à Drive ne doit pas être stocké dans ce même Drive, même chiffré. `HERMES_HOME` n'est pas inclus.
- Chiffrement : OpenSSL CMS (AES-256-GCM) vers le **certificat public** (le même que `make backup`), monté en lecture seule dans le conteneur
  (`/run/syndic/backup-cert.pem`). La clé privée n'est jamais sur le serveur.
- Destination : `05_HERMES/SAUVEGARDES/syndic-AAAAMMJJ.tar.gz.cms`, métadonnées `kind=syndic-backup`. Une sauvegarde par jour (UTC) :
  clé d'outbox `cloud-backup:AAAAMMJJ` (`drive_write`), réconciliation après crash par existence du fichier, jamais d'écrasement.
- Échec (certificat absent/expiré, Drive injoignable, archive > 24 Mo) : outbox `RETRYABLE_ERROR`, tâche `ANOMALY` du jour, code de sortie 1
  (visible dans `hermes cron incidents`). Réessayé à l'exécution suivante ; l'anomalie se clôt seule au succès.
- DEV : même code sur `LocalDriveAdapter` ; sans certificat, la tâche est ignorée (pas d'erreur).

## Suppression limitée (exception explicite à « aucune suppression d'un original »)
`DocumentRepository.delete_generated_file(path, kind, under)` est la **seule** opération de suppression de l'application. Elle exige :
1. un enfant direct de `05_HERMES/SAUVEGARDES` (pas de sous-dossier, pas de `..`) ;
2. la métadonnée `kind=syndic-backup`, posée à l'écriture par l'application ;
3. Drive : `appProperties.sha256`, présent seulement sur les fichiers créés par l'application ;
4. côté rotation : un nom `syndic-AAAAMMJJ.tar.gz.cms`, au-delà des `generations` dernières (défaut 14), et seulement si la sauvegarde du
   jour est constatée dans la liste.
Sur Drive, c'est une **mise à la corbeille** (récupérable environ 30 jours), jamais une suppression définitive. Chaque rotation est inscrite
dans `audit_log`. Un échec de rotation n'invalide pas la sauvegarde (signalé dans le rapport).

## Conséquences et limites
- Protège contre la perte du Jetson, **pas** contre la perte ou la suspension du compte Google : `make backup` (hôte, secrets, `HERMES_HOME`)
  reste nécessaire et doit être copié hors du Jetson.
- Les secrets ne sont pas restaurables depuis Drive : après reconstruction, restaurer l'archive des secrets de `make backup` ou refaire le consentement OAuth.
- Envoi simple Drive limité à 25 Mo ; au-delà, anomalie (envoi résumable à développer si la base grossit).
- Non vérifié avec un vrai compte : création dans un dossier existant avec `drive.file`, mise à la corbeille d'un fichier créé par l'application,
  comportement du cron après arrêt prolongé, restauration depuis Drive sur un Jetson.
