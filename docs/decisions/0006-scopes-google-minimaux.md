# ADR 0006 — Scopes Google minimaux et envoi désactivé par le code

Statut : accepté (2026-12-06).

## Décision
Scopes autorisés (liste blanche dans `adapters/google/auth.py`, un jeton contenant autre chose est refusé) :
`drive.readonly` (lire les documents existants), `drive.file` (créer/modifier seulement les fichiers créés par l'application),
`gmail.readonly`, `gmail.compose` (brouillons).

Exclus : `gmail.send`, `gmail.modify`, `mail.google.com`, `drive` (complet).

## Conséquences
- Google n'offre aucun scope « brouillons seulement » : `gmail.compose` permet techniquement d'envoyer. L'interdiction d'envoyer est donc
  **appliquée par le code** (`allow_send=False`, refus de la CLI hors DEV) et non par le jeton. Un attaquant qui volerait le jeton pourrait
  envoyer des emails : le fichier de jeton doit rester dans le volume des secrets (600/700) et être révoqué en cas de doute.
- Libellés Gmail impossibles (exigent `gmail.modify`) : le suivi de traitement est fait dans SQLite, pas dans Gmail.
- `drive.file` : l'application ne peut pas déplacer ni modifier un fichier déposé à la main dans Drive ; elle peut le lire.
- Toute extension de droits exige un nouvel ADR, une mise à jour de la liste blanche et des tests.
