# Image Docker et lancement (phase 5)

## Image
`Dockerfile` dérivé de `nousresearch/hermes-agent@sha256:0baca7f8…` (v0.23.6, manifeste multi-architecture : Docker prend la
variante de l'hôte). Contenu ajouté, sous `/opt/syndic` (root, lecture seule pour l'utilisateur `hermes`, **hors du volume `/opt/data`**) :
`src/`, `skills/`, `database/`, `config/default/`, `bin/syndic` (lien `/usr/local/bin/syndic`). L'ENTRYPOINT et le démarrage officiels
(s6-overlay) sont conservés ; le CMD `sleep infinity` garde le conteneur actif pour `docker exec` (décision D1). Aucun port, aucun `USER`
imposé (l'image officielle démarre en root et fait descendre ses services à `hermes`, UID remappable par `HERMES_UID`/`HERMES_GID`).
Labels OCI : version, révision Git, image de base ; `fr.syndic.hermes.version`. Tag local : `syndic-hermes:<VERSION>-<git12>[-dirty]`.

### Hook de démarrage `docker/03-syndic-config`
Installé dans `/etc/cont-init.d/` après le bootstrap officiel (01, 02), exécuté à **chaque** démarrage :
1. applique `config/default/hermes-config.txt` au profil persistant via `hermes config set` (aujourd'hui : `skills.external_dirs`),
   ce qui rend les skills visibles sans étape manuelle et les remet à la bonne version à chaque redéploiement ;
2. exécute `syndic init-db` (migrations SQLite compatibles) sous l'utilisateur `hermes`.
Un échec arrête le démarrage (fermé plutôt que mal configuré). Le reste de `config.yaml`/`.env` (LLM, clés) reste à l'administrateur, persistant, hors Git.

### Santé
`HEALTHCHECK` = `syndic health` : base présente et au bon schéma (ouverture **lecture seule immuable**, sans verrou ni création de fichier :
une sonde lancée en root ne peut pas laisser de fichiers root dans les volumes), six skills présentes. Ne teste pas encore le LLM, Gmail ni Drive (phase 6/7).

### Droits
`bin/syndic` redescend à `hermes` quand il est lancé en root (`docker exec`), sinon les fichiers créés dans les volumes appartiendraient à root.
`SYNDIC_AS_ROOT=1` désactive ce comportement (débogage seulement).

## Volumes et configuration
| Hôte (configurable) | Conteneur | Contenu |
|---|---|---|
| `SYNDIC_HERMES_DATA_DIR` | `/opt/data` | `HERMES_HOME` : config, sessions, mémoire |
| `SYNDIC_BUSINESS_DATA_DIR` | `/var/lib/syndic` | `state/syndic.db`, `config/` effective (couche au-dessus de `config/default` livrée) |
| `SYNDIC_SECRETS_DIR` (700) | `/run/secrets/syndic` (ro) | secrets ; `hermes.env` éventuel passé en `--env-file` |

Paramètres hôte : `config/prod/settings.env` (ignoré par Git) ou `SYNDIC_SETTINGS=<fichier>` ; modèle : `config/default/settings.env.example`.
La config métier effective (`COPROPRIETE.json`, `CONFIG.json`) se place dans `<business-data>/config/{default,prod}/` ; elle recouvre le modèle livré.

## Scripts
| Commande | Script | Rôle |
|---|---|---|
| `make build` | `scripts/prod/build.sh` | `docker build` pour l'hôte, vérifie l'architecture de l'image |
| `make prod-check` | `scripts/prod/check.sh` | répertoires, propriétaires, permissions des secrets, espace disque, image, tag interdit |
| (appelé par deploy) | `scripts/prod/run.sh` | `check` → refus si instance existante ou répertoire déjà monté → `docker run -d --restart unless-stopped --memory --cpus` → attente `healthy` → tentative de reprise |
| `make stop` | `scripts/prod/stop.sh` | `docker stop` + `docker rm` ; les volumes sont intacts |
| `make status` / `make logs` | `status.sh`, `logs.sh` | santé, politique de redémarrage, ports, `syndic status` ; journaux |
| `make dev-run` / `dev-stop` | `scripts/dev/run.sh`, `stop.sh` | même image en mode `DEV`, données sous `data/dev` et `data/dev-hermes-home`, refuse un `.env` contenant `GOOGLE_*` |
| `make image-test` | `scripts/dev/image-test.sh` | construit l'image, exécute `tests/docker` |

`deploy`, `recover`, `backup`, `restore` restent à faire (phase 7).

## Résultats de test (machine amd64, Docker 25)
`make image-test` : 8 tests réussis (≈ 200 s). Ils démontrent : politique `unless-stopped`, aucun port publié, limite mémoire, mode `PROD_SAFE`, santé
`healthy`, labels OCI ; six skills listées par Hermes sans étape manuelle et non modifiables par l'utilisateur `hermes` ; **état conservé après suppression puis
recréation du conteneur** et après `docker kill` + `docker start` ; aucun fichier root dans les volumes ; refus d'une seconde instance sur les mêmes répertoires ;
aucun secret/base/email dans l'image ; refus des actions nécessitant Google en `PROD_SAFE`.

## Limites et points ouverts
- **Taille** : l'image fait ≈ 3,2 Go (base Hermes avec Chromium, Node, FFmpeg). Mémoire au repos mesurée : ≈ 9 Mio (sans session) ; l'usage d'une session TUI
  avec un modèle n'est **pas mesuré**. Les limites par défaut (2 Go, 2 CPU) sont des hypothèses à ajuster, notamment sur Jetson.
- **Reprise au démarrage** : `run.sh` tente `syndic recover` ; en `PROD_SAFE` elle est refusée tant que les adaptateurs Google n'existent pas (phase 6) et un avertissement est affiché.
  Après un redémarrage automatique de l'hôte (`--restart`), seules les migrations sont rejouées par le hook ; la reprise complète est à brancher en phase 6/7.
- **Durcissement** : pas de `--read-only`, ni `--cap-drop` (le bootstrap officiel a besoin de `chown`/`setuid`). À étudier.
- **D3** : la restriction des modifications de skills/config par l'agent en `PROD_SAFE` n'est pas encore appliquée ; les 39 skills intégrés restent chargés.
- **Non testé** : arrêt/redémarrage de l'hôte réel, Jetson ARM64, et toute exécution avec un modèle LLM.
