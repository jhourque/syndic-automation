# Phase 0 — Audit technique Hermes Agent

Date de l'audit : 2026-12-06. Sources : API Docker Hub, API GitHub, et fichiers du dépôt
`NousResearch/hermes-agent` au tag `v0.23.6` (Dockerfile, `docker/*.sh`,
`website/docs/user-guide/docker.md`, `features/skills.md`, `configuration.md`).

Légende : **[CONFIRMÉ]** lu dans la source ou la doc. **[HYPOTHÈSE]** déduit, à valider par un test
avant de s'y fier.

## 1. Version à épingler

| Élément | Valeur | Statut |
|---|---|---|
| Dernière release stable | `v0.23.6` (publiée le 2026-12-02, licence MIT) | CONFIRMÉ |
| Image Docker | `nousresearch/hermes-agent:v0.23.6` | CONFIRMÉ |
| Digest du manifeste multi-arch | `sha256:0baca7f8fc79c3cac0b06d3537e8d2e98b5ee1283f2d7d73a763d42cabfa579b` | CONFIRMÉ |
| Architectures | `amd64` et `arm64` | CONFIRMÉ |
| Tags à éviter | `latest`, `stable`, `main`, `canary.*`, `rc.*` | CONFIRMÉ (règle du projet) |

La doc indique aussi des tags `X.Y.Z` (sans `v`) pour les images stables. Seul `v0.23.6` a été
vu sur Docker Hub : épingler par digest plutôt que par tag.

Le `Dockerfile` du dépôt Hermes est basé sur `debian:trixie-20261020`, épinglé par digest.

## 2. Compatibilité d'architecture (amd64 et arm64)

> Décision 2026-12-06 (ADR 0005) : l'application suit l'architecture de l'hôte ; ARM64/Jetson est une possibilité, non une obligation.

- Le manifeste `v0.23.6` contient une entrée `arm64`. CONFIRMÉ.
- La doc précise que le workflow construit et teste amd64 et arm64. CONFIRMÉ.
- **Non vérifié** : le fonctionnement réel sur un Jetson Orin Nano Super (JetPack, noyau, mémoire), s'il est utilisé.
  La machine de développement actuelle est `amd64`. Les tests sont à rejouer sur chaque architecture réellement utilisée.
- **Point de vigilance** : l'image est lourde (Python 3.14, Node 26, Chromium complet, FFmpeg,
  webapp et dashboard préconstruits). Un Jetson (si utilisé) a de la mémoire limitée. La doc annonce 1 Go minimum
  et 2 à 4 Go recommandés, plus `--shm-size=1g` si Chromium est utilisé. Nous n'avons pas besoin de
  navigateur : **désactiver les outils navigateur** et fixer `--memory`. À mesurer.

## 3. Démarrage et ENTRYPOINT

- `ENTRYPOINT ["/opt/hermes/docker/entrypoint-dispatch.sh"]`, `CMD []`. CONFIRMÉ.
- Sous PID 1, le dispatcher passe la main à `s6-overlay` (`/init`) puis à
  `main-wrapper.sh`. Hors PID 1 (par exemple `docker run --init`), il exécute le hook de
  bootstrap puis `main-wrapper.sh` directement, sans supervision. CONFIRMÉ.
- Le hook de bootstrap (`docker/stage2-hook.sh`, installé en `/etc/cont-init.d/01-hermes-setup`,
  exécuté en root) fait : remappage UID/GID optionnel, correction des droits du volume, **création de
  `.env`, `config.yaml` et `SOUL.md` au premier démarrage**, migrations de schéma de configuration,
  synchronisation des skills fournis avec Hermes. CONFIRMÉ.
- Les processus tournent sous l'utilisateur `hermes` (UID 10000 par défaut). `HERMES_UID`/`HERMES_GID`
  (alias `PUID`/`PGID`) permettent de s'aligner sur le propriétaire du volume hôte. CONFIRMÉ.
- `entrypoint.sh` est un shim déprécié. **Ne pas surcharger l'ENTRYPOINT** dans notre Dockerfile. CONFIRMÉ.
- Mode serveur : `docker run ... nousresearch/hermes-agent gateway run`. Le CMD `gateway run` reste
  actif comme heartbeat, et s6 supervise le vrai processus gateway (redémarrage automatique). CONFIRMÉ.
- `--no-supervise` ou `HERMES_GATEWAY_NO_SUPERVISE=1` désactive la supervision. CONFIRMÉ.
- Healthcheck : la doc n'en décrit pas d'intégré (elle suggère `docker logs`, `--version`). Le
  `Dockerfile` n'a pas de `HEALTHCHECK` dans les directives relevées. **À écrire par nous**
  (`hermes --version` et un contrôle SQLite/reprise). HYPOTHÈSE à confirmer en construisant l'image.

### Question ouverte majeure : quel mode de fonctionnement ?

Le cahier des charges prévoit « développement local sans interface web » et aucun port publié. Hermes
propose un mode `gateway` (Telegram, Discord, Slack, email, etc.), une API HTTP optionnelle (port 8642,
`API_SERVER_ENABLED`) et un dashboard/webapp (désactivés par défaut). **Il faut décider comment
l'administrateur parle à l'agent** (canal de chat, ou `docker exec -it ... hermes` en session TUI/CLI) et comment
les traitements périodiques sont déclenchés (cron intégré à Hermes, ou planification externe). Voir
section 9, décision D1.

## 4. HERMES_HOME et volume `/opt/data`

- `ENV HERMES_HOME=/opt/data`, `ENV HERMES_WRITE_SAFE_ROOT=/opt/data`, `VOLUME ["/opt/data"]`. CONFIRMÉ.
- Contenu mutable sous `/opt/data` : `config.yaml`, `.env`, `SOUL.md`, profils, `skills/`, `memories/`,
  sessions, logs, plugins. CONFIRMÉ.
- `/opt/hermes` (application) est root et en lecture seule pour l'utilisateur `hermes`. CONFIRMÉ.
- Hermes garde ses sessions dans `/opt/data/state.db` en mode WAL. Les montages VM
  (virtiofs, 9p) peuvent corrompre un WAL ; sur un hôte Linux (Jetson) avec bind mount natif, c'est sans
  objet, mais **ne pas mettre `/opt/data` sur NFS/CIFS** sans réglage (`database.journal_mode`). CONFIRMÉ.
- Ne jamais lancer deux conteneurs sur le même `HERMES_HOME`. CONFIRMÉ (rejoint la règle du projet).
- Les CLI qui stockent des identifiants sous `~` voient `HOME=/opt/data/home` dans les appels d'outils. CONFIRMÉ.
- Une installation faite *dans* le conteneur (hors `/opt/data`) est perdue à la recréation. CONFIRMÉ.

## 5. Format des skills et stratégie d'installation

### Format

Chaque skill est un répertoire contenant un `SKILL.md` obligatoire, avec un frontmatter YAML :

```yaml
---
name: copro-admin
description: ...
version: 1.0.0
platforms: [linux]          # optionnel
metadata:
  hermes:
    tags: [...]
    category: ...
    requires_toolsets: [terminal]   # optionnel
    config: [...]                   # optionnel
---
# Titre
## When to Use
## Procedure
## Pitfalls
## Verification
```

CONFIRMÉ (`features/skills.md`). Des fichiers annexes (`references/`, scripts) sont possibles dans le
répertoire du skill. Les sections « When to Use / Procedure / Pitfalls / Verification » sont le gabarit
documenté. Il faudra les compléter par les rubriques exigées par notre cahier des charges (périmètre,
entrées/sorties, validation, erreurs, exemples de tests).

### Stratégie retenue (proposition, à valider par test) : option 3 « répertoire externe officiel »

Hermes documente `skills.external_dirs` dans `config.yaml`. Les répertoires listés sont
analysés comme les skills locaux. Ils supportent `~` et `${VAR}`, et les chemins inexistants sont ignorés
sans erreur. CONFIRMÉ.

Plan :

1. Le Dockerfile copie `skills/` dans `/opt/syndic/skills` (**hors de `/opt/data`**, donc jamais masqué par le volume).
2. La configuration par défaut versionnée déclare `skills.external_dirs: [/opt/syndic/skills]`.
3. Les skills livrés correspondent donc exactement au commit de l'image, sans copie ni synchronisation
   à faire au déploiement. Un redéploiement remplace automatiquement la version.
4. `/opt/syndic` appartient à root, donc non modifiable par l'utilisateur `hermes`. La doc prévient que
   `external_dirs` n'est **pas** une frontière de protection en écriture si le répertoire est inscriptible. Ici
   il ne l'est pas. Les modifications manuelles de l'agent doivent aller dans `/opt/data/skills`.
5. Précédence documentée : `project → local (~/.hermes/skills) → create_dir → external_dirs`. **Un skill local de même
   nom masquerait le skill versionné** (un avertissement est journalisé). Le contrôle de déploiement doit
   détecter et signaler ce cas.

À valider par test : (a) que le chemin externe est bien pris en compte dans le conteneur (`hermes skills list`),
(b) qu'une écriture de l'agent dans ce répertoire échoue, (c) le comportement après recréation du conteneur
avec un volume vide puis plein.

## 6. Configuration et profils

- `config.yaml` et `.env` sont **créés au premier démarrage** puis migrés par le conteneur à chaque
  mise à jour (sauvegardes horodatées automatiques ; `HERMES_SKIP_CONFIG_MIGRATION=1` pour l'éviter). CONFIRMÉ.
- Conséquence : on ne peut pas simplement « monter » notre `config.yaml` versionné sans interférer avec les
  migrations. **Stratégie proposée** : la configuration par défaut versionnée (`config/default/`) est
  fusionnée par un script de déploiement dans le `config.yaml` persistant, ou bien on s'appuie sur des variables
  d'environnement quand elles existent. Le mécanisme précis de fusion n'est pas encore validé. HYPOTHÈSE.
- Profils : `hermes profile ...` crée des sous-répertoires indépendants (SOUL, skills, mémoire, identifiants).
  Une seule image peut en héberger plusieurs. CONFIRMÉ. Pour le DEV, un profil dédié empêche d'écraser la
  configuration personnelle (exigence 4.1). Le nom de la commande et ses options exactes sont à lire dans
  `reference/profile-commands.md` (non encore lu).
- Fournisseurs de modèles : OpenRouter via `OPENROUTER_API_KEY` ; endpoint compatible OpenAI personnalisé
  via `base_url` (la doc cite Ollama pour les endpoints personnalisés). CONFIRMÉ en général, **syntaxe exacte du
  fournisseur principal à vérifier** (le grep n'a montré que la section des modèles auxiliaires).
- Accès à Ollama de l'hôte depuis le conteneur : adresse à configurer par variable
  (par exemple `--add-host=host.docker.internal:host-gateway`). HYPOTHÈSE, à tester sur le Jetson.

## 7. Installation de Hermes en DEV

- `hermes` n'est **pas installé** sur la machine actuelle (`which hermes` : absent). Docker 25.0.18 est présent, Python 3.11.
- L'image utilise Python 3.14. Pour le DEV natif, il faut lire `website/docs/getting-started/installation.md`
  (non encore lu) afin de choisir la méthode supportée. À faire avant la Phase 1/2.
- Alternative DEV : lancer l'image officielle `amd64` avec le dépôt monté. Cela contredit l'esprit « Hermes natif »
  du cahier des charges et reste à arbitrer (D2).

## 8. Risques de sécurité relevés dans la doc

- Les dashboards et API exposés sans authentification ont servi à une campagne d'attaque (juin 2026).
  Notre configuration : **aucun port publié**, aucun dashboard, aucune API tant qu'un besoin n'est pas
  décidé ; si besoin, `127.0.0.1` uniquement avec authentification.
- Le conteneur sait modifier ses propres skills, sa mémoire et sa configuration sous `/opt/data`
  (« auto-amélioration »). En `PROD_SAFE`, il faut décider si on **désactive** cette capacité (par exemple le curator
  et `skill_manage`). Voir D3.

## 9. Décisions à prendre (humain)

| # | Question | Recommandation |
|---|---|---|
| D1 | Comment l'administrateur interagit-il avec l'agent en PROD ? | **TRANCHÉ (2026-12-06)** : pour commencer, via `docker exec` en TUI ou en ligne de commande (`hermes chat`), sans passerelle de chat. Aucun port publié. Le déclenchement périodique reste à décider (planificateur hôte appelant une commande `syndic` déterministe, recommandé). |
| D2 | DEV : Hermes natif (Python 3.14) ou image Docker officielle en local ? | **TRANCHÉ (2026-12-06)** : image Docker officielle épinglée (`v0.23.6`, par digest), pour être dans le même contexte qu'en PROD. **Déviation du CLAUDE.md §4.1** (« Hermes natif, sans conteneur obligatoire ») à consigner dans un ADR. Conséquences : `make dev-*` utilise `docker run` avec des montages sur `data/dev/`, un `HERMES_HOME` DEV distinct (jamais celui de PROD), et les adaptateurs DEV (Drive local, Gmail mock) ; aucune clé Google dans l'environnement DEV. |
| D3 | En `PROD_SAFE`, interdire à l'agent de modifier skills et configuration ? | **TRANCHÉ (2026-12-06)** : oui. Le mécanisme exact (désactiver `skill_manage`, le curator, etc.) reste à identifier dans la doc et à tester. |
| D4 | Modèle LLM de départ (Ollama local ou OpenRouter) et sa taille sur Orin Nano ? | **TRANCHÉ (2026-12-06)** : configuré à la main ultérieurement par l'administrateur, choix non fait. Pistes : AWS Bedrock en DEV, OpenRouter en PROD. Le dépôt ne fige aucun fournisseur : la config LLM vit uniquement dans le `config.yaml` / `.env` persistants et non versionnés. Reste à vérifier que Hermes `v0.23.6` supporte Bedrock. |

## 10. Points restant à valider

1. Lire `getting-started/installation.md` et `reference/profile-commands.md` (installation DEV, profils).
2. Tester `skills.external_dirs` dans un conteneur `amd64` jetable (section 5).
3. Déterminer la fusion de la configuration par défaut avec le `config.yaml` persistant.
4. Mesurer la mémoire du conteneur sur le Jetson et décider des outils à désactiver.
5. Écrire et tester un `HEALTHCHECK`.
6. Vérifier la configuration exacte du fournisseur principal (OpenRouter et Ollama).

## 11. Critère de passage à la Phase 1

La Phase 0 est terminée sur le plan documentaire. Le passage à la Phase 1 (squelette du dépôt) n'est pas
bloqué techniquement, mais **D1 et D2 conditionnent** le contenu de `scripts/dev/` et de la section
d'exploitation. Le squelette peut être créé en parallèle, en laissant ces scripts en attente.
