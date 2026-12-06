# ADR 0004 — Fournisseur LLM non figé dans le dépôt

Statut : accepté (2026-12-06). Le fournisseur et le modèle sont configurés à la main par l'administrateur
(pistes : Bedrock en DEV, OpenRouter en PROD) dans le `config.yaml`/`.env` persistants, hors Git et hors image.
À vérifier : support de Bedrock par Hermes v0.23.6.
