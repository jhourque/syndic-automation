# Skills Hermes et CLI déterministe (phase 4)

Les six skills (`skills/copro-*/SKILL.md`) ne contiennent aucune logique : elles appellent `bin/syndic <groupe> <commande>`
(`python -m syndic.cli`), qui renvoie du JSON. Format conforme à Hermes v0.23.6 (frontmatter `name`, `description`,
`version`, `metadata.hermes`) avec les rubriques Hermes (When to Use, Procedure, Pitfalls, Verification) et celles du
cahier des charges (périmètre, entrées/sorties, validation, erreurs, exemples de tests).

| Skill | Commandes |
|---|---|
| `copro-admin` | `admin show`, `admin validate` |
| `copro-accounting` | `accounting prepare-call`, `show`, `reconcile`, `notices` |
| `copro-ag` | `ag search`, `create`, `show`, `agenda-add`, `convocations`, `mark-convoked`, `open`, `attendance`, `vote`, `tally`, `close`, `minutes`, `validate-minutes` (ADR 0009) |
| `copro-documents` | `documents search`, `to-validate`, `metadata` |
| `copro-emails` | `emails list`, `show`, `ingest`, `draft-reply`, `send` (DEV seulement) |
| `copro-followup` | `followup list`, `overdue`, `anomalies`, `complete` |

Système : `init-db`, `recover`, `status`. Les options globales : `--data-dir` (ou `SYNDIC_DATA_DIR`), `SYNDIC_MODE`, `SYNDIC_CONFIG_DIR`.

## Calculs (`services/accounting.py`)
Centimes entiers, aucun flottant. Montant refusé s'il a plus de 2 décimales (pas d'arrondi silencieux). Règles : `egalitaire`,
`tantiemes`, `explicite` (exception documentée par type d'opération, avec sa référence) ; arrondi `ecart_sur_dernier_lot` ou
`plus_grand_reste`. La somme des parts égale toujours le total (test sur de nombreuses combinaisons). Un appel de fonds est
enregistré en `WAITING_APPROVAL` dans `operations` ; `notices` ne crée que des brouillons, par lot, avec l'email configuré.
Rapprochement : `PAID`, `PARTIAL`, `OVERPAID`, `UNPAID`, règlements non affectés listés ; tâches de suivi créées pour les écarts.

## Garde-fous
- `emails send` exige un nom non vide, une approbation enregistrée en base, et est refusé hors DEV (en `PROD_SAFE` l'envoi est humain).
- **Limite assumée** : l'agent a accès à un terminal, donc rien n'empêche techniquement qu'il fournisse lui-même un nom
  dans `--approved-by`. La protection est dans les consignes des skills et l'audit (`approvals`, `audit_log`). Une validation
  par un canal que l'agent ne contrôle pas (ex. jeton à usage unique saisi par l'humain) est à étudier avant tout
  assouplissement de `PROD_SAFE`.
- Mode autre que `DEV` : la CLI refuse de s'exécuter tant que les adaptateurs Google n'existent pas (phase 6).
- Chaque appel CLI qui touche la base prend le verrou d'instance (attente bornée à 15 s).

## Validation avec Hermes v0.23.6 (sans LLM)
Dans l'image officielle épinglée, avec un `HERMES_HOME` jetable, `skills.external_dirs: [/opt/syndic/skills]` dans `config.yaml`
et le dossier `skills/` monté en lecture seule : `hermes skills list` affiche les six skills (source « local », activées). Une écriture
dans le dossier monté échoue (système de fichiers en lecture seule). Cela valide les points (a) et en partie (b) de l'ADR 0002.
**Non testé** : le comportement de l'agent (aucun modèle configuré, décision D4), et l'effet de la recréation du conteneur.

## Points ouverts
- Hermes synchronise 44 skills fournis dans `/opt/data/skills` (39 intégrés) : ils restent visibles de l'agent. À restreindre
  en `PROD_SAFE` (décision D3 : mécanisme exact à identifier).
- Le `docker exec` doit disposer de `bin/syndic` dans le `PATH` et de `SYNDIC_*` : à prévoir dans l'image (phase 5).
- Les règlements à rapprocher viennent d'un fichier JSON ; l'intégration bancaire est à valider avec l'administrateur.
- Recherche de contenu limitée à `.txt`/`.md` (pas de lecture PDF, pour éviter une dépendance).
