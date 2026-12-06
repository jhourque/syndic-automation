# Configuration Google (Drive + Gmail) — procédure administrateur

À faire une fois, sur un poste avec navigateur. Rien de ceci n'a pu être testé contre Google : suivre aussi la liste « À valider » de `docs/architecture/05-google.md`.

1. **Projet Google Cloud** : créer un projet, activer *Google Drive API* et *Gmail API*.
2. **Écran de consentement OAuth** : type « Externe » ou « Interne » (Workspace) ; ajouter uniquement les scopes de l'ADR 0006 ; ajouter le compte du syndic comme utilisateur
   de test. En mode « Test », le jeton de rafraîchissement expire après 7 jours : passer en « Production » (compte personnel : avertissement « application non vérifiée » acceptable).
3. **Identifiants** : créer un « ID client OAuth » de type *Application de bureau*, télécharger le JSON → `google_client.json`.
4. **Consentement** : `PYTHONPATH=src python3 -m syndic.adapters.google.consent --client google_client.json --out google_token.json` ; ouvrir l'URL, autoriser avec le compte du syndic.
   L'outil refuse tout scope hors liste blanche et ne s'exécute pas en DEV réel : il force `PROD_SAFE` pour lui seul.
5. **Secrets** : copier `google_client.json` et `google_token.json` dans `$SYNDIC_SECRETS_DIR` du serveur (dossier 700, fichiers 600, propriétaire = `SYNDIC_UID`). Ne jamais les committer.
6. **Dossiers Drive** : créer l'arborescence `SYNDIC_COPROPRIETE/` (01_ADMINISTRATION … 05_HERMES), noter l'identifiant de chaque dossier de premier niveau (dernier segment de l'URL du dossier).
7. **`DRIVE.json` effectif** : `<business-data>/config/prod/DRIVE.json` = `{"folders": {"01_ADMINISTRATION": "<id>", ...}}` (modèle : `config/default/DRIVE.json`).
8. **Vérification** : `make prod-check`, lancer, puis `docker exec <conteneur> syndic emails list` (lecture seule) et `syndic ag search --query test`.

Révocation : <https://myaccount.google.com/permissions> (retirer l'application), puis supprimer `google_token.json`.
