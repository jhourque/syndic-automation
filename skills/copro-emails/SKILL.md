---
name: copro-emails
description: Analyser les emails du syndic, ingérer et classer les pièces jointes, préparer des brouillons de réponse.
version: 1.0.0
metadata:
  hermes:
    tags: [gmail, emails, pieces-jointes, brouillons]
    category: syndic
    requires_toolsets: [terminal]
---

# copro-emails

## When to Use
Traiter les emails entrants, classer leurs pièces jointes, répondre à un copropriétaire ou un prestataire.

## Périmètre et limites
- Lecture des messages, ingestion idempotente des pièces jointes, création de **brouillons**.
- Gmail reste la source de vérité : seules des références (identifiants, statut, résumé) sont stockées, jamais une copie intégrale.
- **Envoi** : réservé au mode DEV (simulé) et uniquement après validation humaine ; en `PROD_SAFE`, un humain envoie le brouillon depuis Gmail.

## Entrées et sorties
- Entrées : identifiant de message, dossier de chantier (pour devis/contrats), texte de réponse.
- Sorties : pièces jointes avec `status` (`STORED`, `DUPLICATE`, `TO_VALIDATE`), chemin de destination, identifiant de brouillon.

## Procedure
1. `syndic emails list [--query <mot>] [--label <libellé>]`, puis `syndic emails show --id <id>`.
2. Pièces jointes : `syndic emails ingest --id <id> [--dossier <chantier>]`. Pour un devis ou un contrat, demander le dossier de chantier ; sans lui la pièce va en validation. Un mail déjà ingéré n'est pas retraité : pour classer ensuite une pièce en validation, utiliser `documents classify` (skill `copro-documents`).
3. Réponse : proposer le texte à l'administrateur, puis `syndic emails draft-reply --id <id> --body-file <fichier>`. Le brouillon n'est pas envoyé.
4. Envoi (DEV uniquement) : seulement si l'administrateur a dit explicitement « envoie », avec son nom : `syndic emails send --correlation <correlation_id> --approved-by "<nom donné par l'administrateur>"`.

## Règles de validation
- Traiter un même message deux fois est sans effet (idempotence) ; ne pas contourner.
- Tout message sensible (appel de fonds, décision, relance) exige validation humaine du texte avant tout envoi.

## Gestion des erreurs
- `KeyError` (message ou brouillon introuvable) : vérifier l'identifiant avec `emails list`.
- `PermissionError` / envoi refusé : ne pas réessayer avec un autre nom ; signaler à l'administrateur.
- Résultat d'envoi incertain : une anomalie est créée (`followup anomalies`) ; ne jamais renvoyer.

## Pitfalls
- Ne pas résumer le contenu d'un email dans un document Drive : Gmail est la référence.

## Verification
Après `ingest`, `documents to-validate` ne liste que les pièces réellement ambiguës ; après `draft-reply`, `sent` vaut `false`.

## Exemples de tests
- Facture jointe → `03_COMPTABILITE/<année>/` et tâche de vérification ; même email relancé → aucun doublon.
- Pièce inconnue → `05_HERMES/DOCUMENTS_A_VALIDER` ; envoi sans validation valide → refusé.

## Règles communes (toutes les skills copro-*)
- Ne jamais inventer une donnée de copropriété, un montant, une date ou un nom : si l'information manque, le dire et demander.
- Tout calcul, classement ou écriture passe par la commande `syndic ...` ; ne jamais calculer ou classer « de tête ».
- Rien d'engageant sans validation humaine explicite donnée **dans cette conversation** : paiement, appel de fonds,
  dépense, décision d'AG, envoi d'email. Ne jamais fournir soi-même un nom dans `--approved-by` / `--by`.
- Les commandes écrivent du JSON sur stdout ; en cas d'échec : code 1 et JSON `{"error", "message"}` sur stderr.
- Gmail et Drive sont les sources de vérité : ne jamais supprimer ni modifier un original.
