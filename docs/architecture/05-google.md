# Adaptateurs Google (phase 6)

Code : `src/syndic/adapters/google/` (`http.py`, `auth.py`, `drive.py`, `gmail.py`, `consent.py`), `adapters/factory.py`.
**Stdlib uniquement** (urllib) : aucune bibliothèque Google, aucune dépendance native, donc rien de spécifique à une architecture et une image inchangée en taille.

## Sélection par mode
`factory.build(mode)` : `DEV` → local/mock **sans importer le paquet Google** (testé en sous-processus : ni `syndic.adapters.google`, ni `urllib.request`,
`http.client`, `ssl` ne sont chargés) ; `PROD_SAFE` → Google ; autre mode refusé. En défense en profondeur, `UrllibTransport` refuse de s'instancier hors
`SYNDIC_MODE=PROD_SAFE`.

## Client HTTP
HTTPS uniquement, hôtes `oauth2.googleapis.com`, `www.googleapis.com`, `gmail.googleapis.com` ; reprises (429, 5xx, erreurs réseau, quotas 403) avec backoff
exponentiel plafonné à 60 s + gigue, `Retry-After` respecté, un seul rejeu après 401 ; messages d'erreur courts, sans jeton ni contenu.

## Drive (`GoogleDriveAdapter`)
Implémente `DocumentRepository` ; mêmes tests de contrat que `LocalDriveAdapter`. Identifiants des dossiers de premier niveau dans `DRIVE.json`
(configuration effective, hors Git) ; sous-dossiers par nom, créés au besoin ; pagination suivie ; nom ambigu refusé ; aucun écrasement ;
recherche limitée à l'arborescence configurée ; SHA-256 recherché exactement via `appProperties` (fichiers créés par l'application).
Limites : envoi simple (multipart) jusqu'à 25 Mo (non testé en grandeur nature) ; les doublons de fichiers déposés à la main ne sont détectés par hash que
via un parcours ; Google Docs natifs non gérés.

Suppression : une seule opération, `delete_generated_file` (ADR 0010) = **mise à la corbeille** d'un fichier généré par l'application, enfant direct de
`05_HERMES/SAUVEGARDES`, portant `kind=syndic-backup` et `appProperties.sha256`. Jamais de suppression définitive ni de suppression d'un original.

## Gmail (`GmailApiAdapter`)
Implémente `MailRepository`. Lecture, pièces jointes (identifiant stable = `partId`), fils, brouillons idempotents. **Envoi et libellés désactivés** (ADR 0006).
Corrélation : `Message-ID` déterministe + en-tête `X-Syndic-Correlation-Id` ; `find_draft`/`find_sent` cherchent par `rfc822msgid:`.
`sent_lookup_is_authoritative = False` : un envoi dont le résultat est incertain devient une **anomalie humaine**, jamais un renvoi (testé).

## Tests
Faux services en mémoire (`tests/fakes/google.py`) derrière l'interface `Transport` : aucun réseau. Contrats communs DEV/PROD, reprise avec Gmail, isolation des modes,
garde-fous (envoi, scopes, hôtes) vérifiés par mutation. **Ce ne sont pas des tests contre Google** : ils prouvent la logique, pas la conformité aux vrais services.

## À valider dès qu'un compte réel existe (non fait)
1. Les requêtes Drive (échappement des noms, `appProperties has`, `addParents`, `sha256Checksum`) et Gmail (`rfc822msgid:` sur brouillons) donnent les résultats attendus.
2. **Gmail conserve-t-il le `Message-ID` fourni après `drafts.send` ?** Si oui, `find_sent` fonctionne ; sinon les envois incertains resteront des anomalies (comportement sûr).
3. Un brouillon créé par l'API a bien le `Message-ID` et l'en-tête de corrélation ; `drafts.list q=rfc822msgid:` le retrouve.
4. Quotas et temps de réponse sur une vraie boîte ; comportement avec pièces jointes volumineuses.
5. Sauvegarde quotidienne (ADR 0010) : `drive.file` autorise-t-il la création dans `05_HERMES/SAUVEGARDES` (dossier créé par l'application ou non) et la mise à la corbeille d'un fichier qu'elle a créé ?
6. Le jeton refusé (`invalid_grant`) produit bien un message exploitable ; durée de vie du refresh token (application en mode « test » : 7 jours).
