---
name: copro-accounting
description: Préparer un appel de fonds, ses brouillons de notification, et rapprocher les règlements, avec calcul déterministe.
version: 1.0.0
metadata:
  hermes:
    tags: [comptabilite, appel-de-fonds, rapprochement]
    category: syndic
    requires_toolsets: [terminal]
---

# copro-accounting

## When to Use
Préparer un appel de fonds, répartir une dépense entre les lots, rapprocher des règlements reçus, repérer des règlements partiels ou en trop.

## Périmètre et limites
- Calculs en centimes entiers, règle de répartition lue dans la configuration (exception documentée par type d'opération).
- Prépare l'opération en statut `WAITING_APPROVAL` et des **brouillons** de notification ; **n'envoie rien**, ne valide aucun appel de fonds, n'initie aucun paiement.
- Les règlements à rapprocher sont fournis dans un fichier JSON ; aucun accès bancaire n'est implémenté.

## Entrées et sorties
- Entrées : montant (ex. `1234,56`), période, libellé, type d'opération éventuel ; fichier JSON de règlements `[{"lot": "LOT-1", "amount_cents": 2500}]`.
- Sorties : répartition par lot (centimes et euros), clé d'opération, statut par lot (`PAID`, `PARTIAL`, `OVERPAID`, `UNPAID`), règlements non affectés.

## Procedure
1. `syndic admin validate` doit être OK, sinon s'arrêter.
2. `syndic accounting prepare-call --amount <montant> --period <période> --label "<libellé>" [--type <type>]` ; relire à l'administrateur le total, la règle (`rule`, `rule_source`) et les parts.
3. Attendre la validation humaine explicite des montants. Seulement ensuite : `syndic accounting notices --key <clé> --label "<libellé>" --due <AAAA-MM-JJ>` (crée des brouillons, aucun envoi).
4. Rapprochement : `syndic accounting reconcile --key <clé> --payments <fichier.json>` ; présenter les lots `PARTIAL`, `OVERPAID`, `UNPAID` et les règlements `unmatched`. Des tâches de suivi sont créées automatiquement.

## Règles de validation
- Le montant est exact à 2 décimales ; la somme des parts égale toujours le total (garanti par le code, à ne pas recalculer).
- Un règlement sans lot connu n'est jamais affecté au hasard : le signaler à l'administrateur.
- L'appel de fonds reste `WAITING_APPROVAL` tant qu'un humain ne l'a pas validé ; les notifications partent d'un brouillon validé.

## Gestion des erreurs
- `AccountingError` (montant invalide, règle inconnue) : relire le message à l'administrateur, ne pas corriger de soi-même.
- Opération existante avec une autre répartition : la configuration a changé ; demander une décision humaine.
- Lot sans email : il est listé dans `skipped` ; ne pas deviner d'adresse.

## Pitfalls
- Ne pas arrondir à la main : utiliser la répartition renvoyée.
- Ne pas confondre `shares_cents` (centimes) et `shares` (euros).

## Verification
La somme des `shares_cents` est égale à `total_cents` et `sent` vaut 0 après `notices`.

## Exemples de tests
- 10 001 centimes sur 4 lots égaux → 2500, 2500, 2500, 2501.
- Règlement complet → `PAID` ; règlement partiel → `PARTIAL` avec solde ; double envoi de `prepare-call` → même clé, `created: false`.

## Règles communes (toutes les skills copro-*)
- Ne jamais inventer une donnée de copropriété, un montant, une date ou un nom : si l'information manque, le dire et demander.
- Tout calcul, classement ou écriture passe par la commande `syndic ...` ; ne jamais calculer ou classer « de tête ».
- Rien d'engageant sans validation humaine explicite donnée **dans cette conversation** : paiement, appel de fonds,
  dépense, décision d'AG, envoi d'email. Ne jamais fournir soi-même un nom dans `--approved-by` / `--by`.
- Les commandes écrivent du JSON sur stdout ; en cas d'échec : code 1 et JSON `{"error", "message"}` sur stderr.
- Gmail et Drive sont les sources de vérité : ne jamais supprimer ni modifier un original.
