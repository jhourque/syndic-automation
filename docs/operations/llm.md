# Fournisseur LLM (Ollama / OpenRouter / autre)

Rien n'est figé dans le dépôt (ADR 0004, décision D4). Le fournisseur et le modèle se configurent dans le `HERMES_HOME` persistant,
pas dans Git.

- **Interactif** : `docker exec -it <conteneur> hermes model` (ou `hermes setup`) pour choisir fournisseur et modèle ; la configuration
  est écrite dans `hermes-data/config.yaml`, les clés dans `hermes-data/.env`. À contrôler avec `hermes --help` sur la version épinglée.
- **OpenRouter** : clé API dans `hermes-data/.env` (ou `secrets/hermes.env`, fichier passé à `docker run --env-file` s'il existe).
- **Ollama (hôte)** : le conteneur reçoit `OLLAMA_BASE_URL` (défaut `http://host.docker.internal:11434`, `--add-host host-gateway`).
  Ollama doit écouter une adresse joignable depuis le conteneur (`OLLAMA_HOST=0.0.0.0` côté hôte, pare-feu limité).
  Mesurer la mémoire avec le modèle réel : la limite par défaut du conteneur est `SYNDIC_MEMORY_LIMIT=2g`.
- **Bedrock** (envisagé en DEV) : support dans Hermes v0.23.6 **non vérifié**.
- Le calcul comptable ne dépend jamais du LLM (code déterministe). La clé et le modèle n'apparaissent jamais dans les sauvegardes
  ordinaires : `.env` et `auth.json` sont dans l'archive `secrets`.
- `syndic doctor` indique `llm: NOT_VERIFIED` : le test du LLM reste manuel (poser une question dans `hermes`).
