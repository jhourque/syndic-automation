# Décisions, écarts et limites restantes

## Écarts par rapport à CLAUDE.md
- DEV utilise l'image Docker officielle comme PROD (ADR 0001) au lieu d'une installation native.
- Skills exposés via `skills.external_dirs` (ADR 0002) ; architecture hôte amd64/arm64 (ADR 0005).
- Adaptateurs Google en stdlib, sans bibliothèques Google ; envoi Gmail et libellés désactivés dans le code (ADR 0006).
- Sauvegardes : OpenSSL CMS à clé publique au lieu de gpg (ADR 0007).

## Non vérifié
- Comptes Google réels : conservation du Message-ID après `drafts.send`, syntaxe des requêtes (`docs/architecture/05-google.md`).
- Jetson/arm64 réel, OpenSSL 3.0 CMS-GCM sur JetPack, consommation mémoire avec un modèle actif.
- LLM : aucun configuré ; support Bedrock non vérifié.
- Intégration bancaire : aucun fournisseur choisi.
- Reconstruction sur une autre machine : validée seulement par suppression des volumes sur la même machine.

## Points ouverts
- D3 : empêcher l'agent de modifier skills/config en PROD_SAFE (skills et code livrés sont déjà en lecture seule pour l'utilisateur `hermes` ; les 39 skills intégrés restent chargés).
- Déclencheur périodique : réalisé par le cron de Hermes (ADR 0008) ; rattrapage après panne et notification de l'administrateur non définis.
- Documents Drive critiques : stratégie de sauvegarde indépendante de Drive à définir par l'administrateur.
