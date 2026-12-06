---
name: copro-admin
description: Consulter et contrôler les informations de la copropriété, des lots et des règles de répartition configurées.
version: 1.0.0
metadata:
  hermes:
    tags: [copropriete, configuration]
    category: syndic
    requires_toolsets: [terminal]
---

# copro-admin

## When to Use
Questions sur la copropriété, les lots, les règles de répartition, ou avant un calcul pour vérifier que la configuration est exploitable.

## Périmètre et limites
- Lecture et contrôle de `COPROPRIETE.json` et `CONFIG.json`.
- **Ne modifie pas** la configuration : la modification est faite par l'administrateur, hors de l'agent.
- Ne remplace pas le règlement de copropriété, source juridique de vérité.

## Entrées et sorties
- Entrée : aucune (ou une question de l'administrateur).
- Sortie : résumé de la copropriété, liste des lots, règle de répartition, liste des **problèmes** de configuration.

## Procedure
1. `syndic admin validate` : si `ok` est faux, lister les `problems` tels quels et demander à l'administrateur de les corriger.
2. `syndic admin show` pour répondre à une question (lots, règle de répartition, exceptions).
3. Une valeur égale à `A_RENSEIGNER` n'est pas renseignée : ne jamais la remplacer par une supposition.

## Règles de validation
- Une règle de répartition ne s'applique qu'à l'opération concernée ; ne jamais supposer « divisé par quatre » si la configuration dit autre chose.

## Gestion des erreurs
- `ConfigError` / configuration introuvable : indiquer le chemin attendu (`SYNDIC_CONFIG_DIR`), ne pas créer de fichier.

## Pitfalls
- Les données réelles ne doivent jamais être recopiées dans le dépôt Git ni dans un résumé persistant hors SQLite/Drive.

## Verification
`syndic admin validate` renvoie `{"ok": true}` avant tout calcul.

## Exemples de tests
- Configuration modèle (valeurs `A_RENSEIGNER`) : `validate` signale `COPROPRIETE.nom non renseigné`.
- Nombre de lots différent de `repartition.nombre_lots` : problème signalé.

## Règles communes (toutes les skills copro-*)
- Ne jamais inventer une donnée de copropriété, un montant, une date ou un nom : si l'information manque, le dire et demander.
- Tout calcul, classement ou écriture passe par la commande `syndic ...` ; ne jamais calculer ou classer « de tête ».
- Rien d'engageant sans validation humaine explicite donnée **dans cette conversation** : paiement, appel de fonds,
  dépense, décision d'AG, envoi d'email. Ne jamais fournir soi-même un nom dans `--approved-by` / `--by`.
- Les commandes écrivent du JSON sur stdout ; en cas d'échec : code 1 et JSON `{"error", "message"}` sur stderr.
- Gmail et Drive sont les sources de vérité : ne jamais supprimer ni modifier un original.
