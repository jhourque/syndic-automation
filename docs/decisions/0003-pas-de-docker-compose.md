# ADR 0003 — Pas de Docker Compose

Statut : accepté (exigence CLAUDE.md §3.3). Déploiement par scripts shell (`docker build/run/stop/rm/logs/exec`).
`make dev-check` échoue si un fichier Compose est présent.
