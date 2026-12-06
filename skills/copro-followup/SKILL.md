---
name: copro-followup
description: Suivre les tâches, échéances, anomalies et proposer des relances à valider.
version: 1.0.0
metadata:
  hermes:
    tags: [suivi, echeances, anomalies]
    category: syndic
    requires_toolsets: [terminal]
---

# copro-followup

## When to Use
Faire le point sur ce qui reste à faire, les retards, les anomalies à vérifier, ou clôturer une tâche terminée.

## Périmètre et limites
- Liste les tâches de suivi ouvertes, les retards et les anomalies ; clôture une tâche sur demande d'un humain nommé.
- Propose des relances (texte) mais ne les envoie pas : un brouillon passe par `copro-emails` et une validation.

## Entrées et sorties
- Entrées : aucune pour les listes ; clé de tâche et nom de la personne pour une clôture.
- Sorties : tâches (clé, titre, statut, priorité, échéance, détail).

## Procedure
1. `syndic followup list`, `syndic followup overdue`, `syndic followup anomalies`.
2. Présenter d'abord les anomalies (priorité haute), puis les retards, puis le reste.
3. Clôture : `syndic followup complete --key <clé> --by "<nom donné par l'humain>"` uniquement sur demande explicite.

## Règles de validation
- Une anomalie (ex. envoi à résultat incertain) se règle par une vérification humaine dans Gmail avant sa clôture ; ne jamais la clôturer sans cette confirmation.

## Gestion des erreurs
- `KeyError` : la clé n'existe pas ou n'est pas une tâche de suivi ; relister avant de réessayer.

## Pitfalls
- Ne pas inventer d'échéance : seules les dates enregistrées font foi.

## Verification
Après une clôture, la tâche n'apparaît plus dans `followup list`.

## Exemples de tests
- Facture ingérée → tâche de vérification listée ; règlement partiel → tâche de relance listée.
- Clôture sans nom → refusée.

## Règles communes (toutes les skills copro-*)
- Ne jamais inventer une donnée de copropriété, un montant, une date ou un nom : si l'information manque, le dire et demander.
- Tout calcul, classement ou écriture passe par la commande `syndic ...` ; ne jamais calculer ou classer « de tête ».
- Rien d'engageant sans validation humaine explicite donnée **dans cette conversation** : paiement, appel de fonds,
  dépense, décision d'AG, envoi d'email. Ne jamais fournir soi-même un nom dans `--approved-by` / `--by`.
- Les commandes écrivent du JSON sur stdout ; en cas d'échec : code 1 et JSON `{"error", "message"}` sur stderr.
- Gmail et Drive sont les sources de vérité : ne jamais supprimer ni modifier un original.
