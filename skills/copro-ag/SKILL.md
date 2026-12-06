---
name: copro-ag
description: Rechercher dans les procès-verbaux et documents d'assemblée générale, et préparer le suivi des décisions.
version: 1.0.0
metadata:
  hermes:
    tags: [assemblee-generale, pv, decisions]
    category: syndic
    requires_toolsets: [terminal]
---

# copro-ag

## When to Use
Retrouver un PV, une résolution ou une décision d'AG ; vérifier ce qui a été voté avant une dépense ou une répartition particulière.

## Périmètre et limites
- Recherche par nom de fichier et par contenu dans `02_ASSEMBLEES_GENERALES/` (fichiers `.txt` et `.md` lus ; autres formats cherchés par leur nom seulement).
- **Ne rédige pas, ne valide pas** une décision d'AG et ne qualifie pas juridiquement un vote.
- Les PV originaux sont la source de vérité : citer le fichier et l'extrait trouvés.

## Entrées et sorties
- Entrée : mot-clé ou référence (ex. `résolution 4`, `toiture`).
- Sortie : liste de fichiers (chemin, SHA-256), extraits, et `not_searchable_by_content` (fichiers non lus).

## Procedure
1. `syndic ag search --query "<mot-clé>"`.
2. Citer le chemin et les `snippets` ; si le fichier figure dans `not_searchable_by_content`, dire que son contenu n'a pas été lu et demander à l'administrateur de le consulter.
3. Pour une nouvelle décision à suivre, proposer à l'administrateur une tâche de suivi ; ne pas l'enregistrer comme décision.

## Règles de validation
- Aucune décision n'est « confirmée » sans le texte du PV : en l'absence d'extrait, répondre « non trouvé », pas une supposition.

## Gestion des erreurs
- Aucun résultat : élargir la requête une fois ; sinon signaler l'absence de document.

## Pitfalls
- Un PDF scanné n'est pas lisible par la recherche de contenu : ne pas conclure à l'absence de décision.

## Verification
Chaque affirmation sur une décision est accompagnée d'un chemin de fichier et d'un extrait.

## Exemples de tests
- Recherche d'un mot présent dans un PV `.txt` → fichier et extrait renvoyés.
- Recherche sans accent (`resolution`) trouve `résolution`.

## Règles communes (toutes les skills copro-*)
- Ne jamais inventer une donnée de copropriété, un montant, une date ou un nom : si l'information manque, le dire et demander.
- Tout calcul, classement ou écriture passe par la commande `syndic ...` ; ne jamais calculer ou classer « de tête ».
- Rien d'engageant sans validation humaine explicite donnée **dans cette conversation** : paiement, appel de fonds,
  dépense, décision d'AG, envoi d'email. Ne jamais fournir soi-même un nom dans `--approved-by` / `--by`.
- Les commandes écrivent du JSON sur stdout ; en cas d'échec : code 1 et JSON `{"error", "message"}` sur stderr.
- Gmail et Drive sont les sources de vérité : ne jamais supprimer ni modifier un original.
