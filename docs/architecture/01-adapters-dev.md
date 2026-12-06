# Interfaces et adaptateurs DEV (phase 2)

Interfaces : `src/syndic/adapters/base.py` (`DocumentRepository`, `MailRepository`).
Les skills et workflows ne dépendent que de ces interfaces.

## LocalDriveAdapter (DEV) vs GoogleDriveAdapter (PROD, phase 6)
| Aspect | Local | Google Drive |
|---|---|---|
| Identifiant | chemin relatif | identifiant opaque Drive |
| Métadonnées perso | fichier `<nom>.meta.json` masqué | `properties` Drive |
| Permissions, versions, liens | non émulés | natifs |
| Écrasement | refusé (`FileExistsError`) | à refuser aussi |
| Chemins | confinés à la racine (`security/paths.py`) | identifiants de dossiers configurés hors code |

## GmailMockAdapter (DEV)
Entrées : `.eml` ou JSON dans `gmail/inbox` et `gmail/fixtures` (schéma JSON : voir `tests/fixtures/gmail/devis_toiture.json`).
Libellés : `gmail/labels.json`. Brouillons : `gmail/drafts/`. Envoyés : `gmail/sent/`. Aucun module réseau importé.
`send_message` exige un `Approval` nominatif dont la portée est `send:<draft_id>` ; sinon `PermissionError`.
`create_draft` est idempotent par `correlation_id`.

## Workflow `ingest_message`
Hash SHA-256, recherche de doublon, classement selon `services/classification.py` (règles §7.3 ; ambiguïté,
absence de règle ou dossier travaux manquant → `05_HERMES/DOCUMENTS_A_VALIDER`), métadonnées de traçabilité Gmail.

## Limites connues (phase 2)
- Pas de persistance d'état : idempotence par hash uniquement. La tâche de suivi, l'audit et l'idempotence par
  événement Gmail relèvent de la phase 3 (SQLite). **Le critère « création d'une tâche de suivi » (§15.1) n'est donc pas encore couvert.**
- Aucun test de bout en bout via Hermes : prévu en phase 4/5.
- `make dev-run` reste non implémenté (nécessite l'image et les skills).
