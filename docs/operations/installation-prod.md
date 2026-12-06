# Installation PROD (Jetson Orin Nano Super ou tout hôte Linux amd64/arm64)

1. **Hôte** : Docker installé, utilisateur d'exploitation dans le groupe `docker`, mises à jour de sécurité, accès SSH restreint.
2. **Dépôt** : `git clone` puis `git checkout <révision ou tag>` (jamais de branche mouvante en production).
3. **Répertoires** (`/opt/syndic` par défaut) : `hermes-data`, `business-data` (propriétaire `SYNDIC_UID`), `secrets` (700), `backups` (700), `releases`.
   `scripts/prod/check.sh` (`make prod-check`) vérifie propriétaires, permissions et espace disque.
4. **Paramètres** : `cp config/default/settings.env.example config/prod/settings.env` puis adapter (ignoré par Git).
5. **Sauvegardes** : générer les clés **hors serveur** (`scripts/backup/keygen.sh`), installer `backup-cert.pem` sur l'hôte
   (`docs/operations/sauvegarde-restauration.md`).
6. **Configuration métier** : placer les fichiers réels (COPROPRIETE.json, CONFIG.json, DRIVE.json) dans
   `business-data/config/prod/` ; modèles dans `config/default/`. Aucune donnée réelle dans Git. Valider avec `syndic admin validate`.
7. **Google** : `google-oauth.md` (jetons dans `secrets/`). **LLM** : `llm.md`.
8. **Déploiement** : `make deploy` (construit, teste, sauvegarde, lance, vérifie). Premier déploiement : pas de sauvegarde préalable.
9. **Contrôle** : `make status`, `make logs`, `docker exec syndic-hermes syndic doctor`.
10. **Planification** : `make backup` quotidien et `make backup-verify` hebdomadaire (cron/systemd de l'hôte). Les traitements périodiques
    sont portés par le **cron de Hermes** (ADR 0008) : tâche `syndic-poll` créée au démarrage (`SYNDIC_POLL_SCHEDULE`, défaut `every 30m`,
    `off` pour la désactiver). Suivi : `docker exec -u hermes <c> hermes cron list|runs|incidents`. Sortie dans `hermes-data/cron/output/`.

Mode `PROD_SAFE` : lecture, analyse, classement contrôlé, brouillons ; l'envoi Gmail est désactivé dans le code.
Une seule instance par volumes : `run.sh` refuse un second conteneur.
