---
name: copro-ag
description: Préparer et suivre une assemblée générale (ordre du jour, convocations en brouillons, présences, votes, projet de PV) et rechercher dans les PV.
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
- Cycle : préparation (`create`, `agenda-add`) → convocations en **brouillons** → envoi par l'humain (`mark-convoked`) → séance (`open`, `attendance`, `vote`) → `close` → projet de PV (`minutes`) → validation (`validate-minutes`).
- Les calculs (délai de convocation, quorum, majorités) sont faits par le code d'après `CONFIG.json` `assemblee` ; ces règles juridiques sont **à confirmer** par l'administrateur. Ne jamais calculer ou interpréter une majorité soi-même.
- **Ne valide pas** une décision : un résultat est « calculé » tant que l'administrateur n'a pas validé le PV. Ne qualifie pas juridiquement un vote.
- Recherche par nom et contenu dans `02_ASSEMBLEES_GENERALES/` (`.txt` et `.md` lus ; autres formats par leur nom seulement).
- Les PV originaux sont la source de vérité : citer le fichier et l'extrait trouvés.

## Entrées et sorties
- Entrées : date et lieu de l'AG, résolutions (titre, majorité `art24`/`art25`/`art26`), présences, votes par lot, date réelle d'envoi des convocations, nom de l'administrateur qui valide.
- Sorties : JSON (phase, brouillons de convocation, décomptes, résultat calculé, chemin du projet de PV).

## Procedure
1. Recherche : `syndic ag search --query "<mot-clé>"` ; citer le chemin et les `snippets` ; si le fichier est dans `not_searchable_by_content`, le dire.
2. Création : `syndic ag create --date <AAAA-MM-JJ> [--place <lieu>]` puis, pour chaque résolution, `syndic ag agenda-add --key <clé> --title "<titre>" --majority <art24|art25|art26>`. L'ordre du jour est figé une fois les convocations préparées.
3. Convocations : `syndic ag convocations --key <clé>` crée un brouillon par lot (rien n'est envoyé) ; si le délai est dépassé, la commande refuse : le signaler, ne pas contourner sans demande de l'administrateur.
4. Après envoi **par l'administrateur** : `syndic ag mark-convoked --key <clé> --on <date réelle> --approved-by "<nom de l'administrateur>"`. Une convocation hors délai est refusée : l'AG doit être reportée.
5. Séance : `syndic ag open --key <clé> --approved-by "<nom>"`, puis `syndic ag attendance --key <clé> --lot <LOT> --mode <present|represente|absent> --attendee "<personne>" --recorded-by "<nom>"` pour chaque lot, puis `syndic ag vote --key <clé> --item <n> --votes "LOT-1=pour,LOT-2=contre" --recorded-by "<nom>"`. Saisir uniquement ce que l'administrateur dicte.
6. Provisoire : `syndic ag tally --key <clé> --item <n>` (résultat non validé).
7. Clôture : `syndic ag close --key <clé> --approved-by "<nom>"`, puis `syndic ag minutes --key <clé>` (projet dans `05_HERMES/RAPPORTS/`), relecture par l'administrateur, enfin `syndic ag validate-minutes --key <clé> --approved-by "<nom>"` qui classe le PV dans `02_ASSEMBLEES_GENERALES/<année>/`.
8. Vue d'ensemble : `syndic ag show --key <clé>`.

## Règles de validation
- Aucune décision n'est « confirmée » sans le texte du PV : en l'absence d'extrait, répondre « non trouvé », pas une supposition.
- Les noms passés à `--approved-by` et `--recorded-by` sont ceux que l'administrateur a donnés dans cette conversation ; ne jamais en fournir un soi-même.
- Un vote déjà saisi ne se modifie pas silencieusement : en cas d'erreur, le dire à l'administrateur.

## Gestion des erreurs
- Aucun résultat : élargir la requête une fois ; sinon signaler l'absence de document.
- `AssemblyError` (phase incorrecte, délai dépassé, vote manquant, tantièmes absents) : rapporter le message tel quel et demander à l'administrateur.

## Pitfalls
- Un PDF scanné n'est pas lisible par la recherche de contenu : ne pas conclure à l'absence de décision.

## Verification
Chaque affirmation sur une décision est accompagnée d'un chemin de fichier et d'un extrait.

## Exemples de tests
- Recherche d'un mot présent dans un PV `.txt` → fichier et extrait renvoyés.
- Cycle complet (voir `tests/integration/test_assembly.py`) : convocations en brouillons, délai refusé si trop tard, majorités art. 24/25/26, PV classé seulement après validation.
- Recherche sans accent (`resolution`) trouve `résolution`.

## Règles communes (toutes les skills copro-*)
- Ne jamais inventer une donnée de copropriété, un montant, une date ou un nom : si l'information manque, le dire et demander.
- Tout calcul, classement ou écriture passe par la commande `syndic ...` ; ne jamais calculer ou classer « de tête ».
- Rien d'engageant sans validation humaine explicite donnée **dans cette conversation** : paiement, appel de fonds,
  dépense, décision d'AG, envoi d'email. Ne jamais fournir soi-même un nom dans `--approved-by` / `--by`.
- Les commandes écrivent du JSON sur stdout ; en cas d'échec : code 1 et JSON `{"error", "message"}` sur stderr.
- Gmail et Drive sont les sources de vérité : ne jamais supprimer ni modifier un original.
