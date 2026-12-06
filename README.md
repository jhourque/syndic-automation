# syndic-automation

Assistant de préparation et de suivi pour une copropriété de quatre maisons, orchestré par un agent
[Hermes](https://github.com/NousResearch/hermes-agent) (image officielle épinglée). Le cahier des charges
complet est dans [`CLAUDE.md`](CLAUDE.md).

**État : phases 0 à 8 réalisées.** Adaptateurs Google non validés contre un compte réel ; LLM non configuré ; pas encore testé sur Jetson. Voir `docs/operations/sauvegarde-restauration.md`.

## Principes
- Code, skills et configuration par défaut dans Git ; documents dans Drive ; emails dans Gmail ; état dans SQLite.
- Le conteneur est jetable. Aucun secret, donnée réelle ou base SQLite dans Git ou dans l'image.
- Aucune action engageante sans validation humaine. Pas de Docker Compose.
- Multi-architecture : se construit et se lance sur l'architecture de l'hôte (amd64 ou arm64), voir ADR 0005.
- Interaction avec l'agent : `docker exec` en TUI ou en ligne de commande (décision D1).

## Skills
Six skills dans `skills/` (`copro-admin`, `-accounting`, `-ag`, `-documents`, `-emails`, `-followup`) appelant `bin/syndic`. Voir `docs/architecture/03-skills-et-cli.md`.

## Image et lancement
`make build`, `make dev-run`, `make image-test` ; PROD via `scripts/prod/run.sh` (`docker run`, sans Compose). Voir `docs/architecture/04-image-et-conteneur.md`.

## Commandes
`make dev-check dev-init dev-test dev-run dev-reset` et `make build prod-check deploy status logs stop backup restore recover`.

## Documentation
- `docs/architecture/00-audit-hermes.md` : audit de Hermes v0.23.6 et décisions D1 à D4.
- `docs/decisions/` : ADR.
- `docs/operations/` : installation DEV et PROD, Google OAuth, LLM, sauvegarde/restauration, mise à jour de Hermes, validation humaine, dépannage.
- `docs/architecture/06-limites.md` : décisions, écarts et limites restantes.
