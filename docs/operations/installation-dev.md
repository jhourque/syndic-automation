# Installation DEV

Prérequis : Docker, Python ≥ 3.9, OpenSSL, `make`, Git. Architecture amd64 ou arm64 (celle de l'hôte, ADR 0005).
DEV utilise la **même image officielle Hermes** que PROD (ADR 0001), mais en mode `DEV` : Drive et Gmail sont simulés
(`data/dev/drive`, `data/dev/gmail`), aucun envoi réel, aucun accès Google (variables `GOOGLE_*` refusées).

```bash
git clone <dépôt> && cd syndic-automation
make dev-check          # Docker, architecture, outils
make dev-init           # arborescence data/dev + base SQLite de test
make dev-test           # tests unitaires/intégration/reprise (sans Docker)
make build              # image locale syndic-hermes:<version>-<commit>
make image-test         # tests dans de vrais conteneurs (~10 min)
make dev-run            # conteneur DEV ; TUI : docker exec -it syndic-hermes-dev hermes
make dev-stop
make dev-reset CONFIRM=yes   # efface data/dev uniquement, jamais PROD
```
Le LLM se configure à la main (voir `llm.md`) ; sans LLM, `docker exec syndic-hermes-dev syndic <commande>` reste utilisable.
Fixtures email : `tests/fixtures/gmail/` (copier dans `data/dev/gmail/inbox/`).
Jeu de données fictif complet et scénarios manuels : `make dev-seed`, voir `scenarios-manuels-dev.md`.
