# ADR 0002 — Skills livrés hors de /opt/data via `skills.external_dirs`

Statut : **validé** (phase 5, 2026-12-06) : image construite, skills chargées par le hook `03-syndic-config`, recréation du conteneur testée ;
validation partielle initiale en phase 4 — voir `docs/architecture/03-skills-et-cli.md`. Reste à valider dans l'image finale (phase 5). Voir `docs/architecture/00-audit-hermes.md` §5.

Les skills sont copiés dans l'image sous `/opt/syndic/skills` (root, lecture seule pour `hermes`) et déclarés
dans `skills.external_dirs`. Le volume `/opt/data` ne les masque donc pas, et ils suivent le commit de l'image.
Risque connu : un skill local de même nom dans `/opt/data/skills` prend la précédence.
