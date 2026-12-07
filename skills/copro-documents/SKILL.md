---
name: copro-documents
description: Rechercher des documents, contrôler les doublons (SHA-256) et lister les pièces à valider.
version: 1.0.0
metadata:
  hermes:
    tags: [documents, drive, doublons]
    category: syndic
    requires_toolsets: [terminal]
---

# copro-documents

## When to Use
Retrouver une facture, un devis ou un justificatif ; savoir si un document existe déjà ; traiter la zone « documents à valider ».

## Périmètre et limites
- Recherche, métadonnées, contrôle de doublon par empreinte, liste de `05_HERMES/DOCUMENTS_A_VALIDER`.
- Le classement automatique est réalisé à l'ingestion des emails (skill `copro-emails`) ; une pièce non identifiée n'est jamais classée définitivement sans humain.
- Ne supprime, ne modifie et n'écrase jamais un document.

## Entrées et sorties
- Entrées : mot-clé, dossier, empreinte SHA-256 ou chemin.
- Sorties : chemins, métadonnées (taille, SHA-256, message Gmail source, raison du classement).

## Procedure
1. Recherche : `syndic documents search --query "<mot>" [--folder <dossier>]`.
2. Doublon : `syndic documents search --sha256 <empreinte>`.
3. À valider : `syndic documents to-validate`, puis présenter chaque pièce avec sa raison et demander la destination à l'administrateur.
3b. Classement : après réponse explicite de l'administrateur (jamais de sa propre initiative),
   `syndic documents classify --path <pièce> --folder <ex. 04_TRAVAUX_CONTRATS/TOITURE_2026> --approved-by "<nom de l'administrateur>" [--type devis]`.
   Le dossier de chantier est créé par la commande : ne jamais créer de dossier ni déplacer de fichier au shell.
   Ne pas relancer `emails ingest` pour classer : un mail déjà traité n'est pas retraité.
4. Détail : `syndic documents metadata --path <chemin>`.

## Règles de validation
- Deux fichiers de même SHA-256 sont le même contenu, quel que soit leur nom ; les nommer comme doublon sans les supprimer.

## Gestion des erreurs
- `FileNotFoundError` : le chemin n'existe pas ; relancer une recherche plutôt que deviner.

## Pitfalls
- La recherche de contenu ne lit que `.txt`/`.md` ; un PDF n'est trouvé que par son nom.

## Verification
Les chemins cités existent (réponse de `metadata`).

## Exemples de tests
- Une facture ingérée deux fois (deux emails) n'existe qu'une fois dans Drive ; `search --sha256` la retrouve.

## Règles communes (toutes les skills copro-*)
- Ne jamais inventer une donnée de copropriété, un montant, une date ou un nom : si l'information manque, le dire et demander.
- Tout calcul, classement ou écriture passe par la commande `syndic ...` ; ne jamais calculer ou classer « de tête ».
- Rien d'engageant sans validation humaine explicite donnée **dans cette conversation** : paiement, appel de fonds,
  dépense, décision d'AG, envoi d'email. Ne jamais fournir soi-même un nom dans `--approved-by` / `--by`.
- Les commandes écrivent du JSON sur stdout ; en cas d'échec : code 1 et JSON `{"error", "message"}` sur stderr.
- Gmail et Drive sont les sources de vérité : ne jamais supprimer ni modifier un original.
