# ADR 0008 — Déclencheur périodique : cron intégré de Hermes, tâche `--no-agent`

Statut : accepté (2026-12-06), à la demande de l'administrateur (utiliser le cron de Hermes plutôt qu'un planificateur de l'hôte).

## Décision
- Le CMD du conteneur devient `hermes gateway run` : la passerelle héberge le planificateur cron de Hermes. Aucune plateforme de
  messagerie n'est configurée et aucun port n'est publié (compatible avec la décision D1).
- Le hook `docker/04-syndic-cron` (idempotent) recopie `syndic-poll.sh` dans `HERMES_HOME/scripts/` à chaque démarrage et crée la tâche
  `syndic-poll` si elle n'existe pas : `hermes cron create "every 30m" --no-agent --script syndic-poll.sh --deliver local`.
- `--no-agent` : le script **est** la tâche, aucun appel LLM ; la sortie vide reste silencieuse.
- Le script appelle `syndic poll --quiet-if-idle` : reprise (`recover`), relève et ingestion des nouveaux emails (idempotente), synthèse
  des échéances dépassées et anomalies. Une étape en échec n'empêche pas les autres ; l'échec d'un message devient une tâche `ANOMALY`.
  Aucun envoi, aucune validation, aucun paiement. Réglages : `CONFIG.json` → `polling.email_query`, `polling.max_messages`.

## Conséquences
- Les tâches Hermes vivent dans `HERMES_HOME/cron` (volume sauvegardé) ; la définition de référence reste versionnée dans Git (hook).
- Rythme : `SYNDIC_POLL_SCHEDULE` (défaut `every 30m`), lu **à la création** seulement ; ensuite `hermes cron edit`. `off` : pas de tâche.
- Résultats : `hermes cron runs`, `hermes cron incidents`, fichiers `HERMES_HOME/cron/output/<job>/` (livraison `local`, pas de notification).
- Limite (D3) : dans la passerelle, l'agent dispose d'un outil de planification et pourrait ajouter des tâches ; à restreindre avec D3.
- Non vérifié : comportement du cron après une panne prolongée (rattrapage `--catch-up`), sur Jetson, et avec un vrai Gmail.
