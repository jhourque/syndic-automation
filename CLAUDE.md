---
date: 6 décembre 2026
subtitle: Spécification de réalisation pour Claude Code
title: Cahier des charges technique --- Syndic automatisé avec Hermes
  Agent
version: 1.0
---

# 1. Objet du projet

Développer une application d'assistance à la gestion d'une petite
copropriété française de quatre maisons, orchestrée par **Hermes
Agent**, avec un fonctionnement reproductible et restaurable.

Le projet doit permettre de préparer et suivre les opérations courantes
du syndic :

-   gestion des informations de la copropriété et des copropriétaires ;
-   préparation des appels de fonds ;
-   suivi des règlements à partir d'un accès bancaire en consultation
    seule (intégration bancaire à prévoir, sans supposer de fournisseur
    ni d'API avant validation) ;
-   classement et consultation des factures, devis, procès-verbaux et
    justificatifs ;
-   analyse et suivi des échanges Gmail ;
-   préparation de notifications et de réponses ;
-   suivi des actions, échéances et anomalies.

Le système est un **assistant de préparation et de suivi**. Il ne doit
pas prendre seul de décision juridique ou comptable engageante,
effectuer un paiement, ni envoyer une communication sensible sans
validation humaine explicite.

## 1.1 Objectif de résilience

L'installation Hermes doit être remplaçable. Après une panne du Jetson,
une suppression du conteneur ou une réinstallation complète,
l'administrateur doit pouvoir reconstruire l'environnement depuis le
dépôt Git, restaurer les données persistantes et reprendre les
traitements sans perte ni doublon.

Principe directeur :

> Le code et la configuration reproductible sont versionnés dans Git.
> Les documents et emails restent dans Google. L'état opérationnel est
> persisté hors du conteneur. Le conteneur Hermes est reconstructible.

Ne pas confondre « stateless » et « sans état » : le runtime est
jetable, mais l'état métier doit être durable, sauvegardé et
restaurable.

# 2. Contexte et décisions déjà retenues

-   Copropriété de quatre maisons.
-   Les copropriétaires gèrent eux-mêmes l'entretien courant.
-   Les appels de fonds et notifications sont les principaux processus
    récurrents.
-   La répartition courante des charges est simple, divisée en quatre,
    sauf règle particulière documentée.
-   Notifications par email.
-   Gmail est la boîte de correspondance du syndic.
-   Google Drive est le référentiel des documents.
-   Hermes Agent : un seul agent avec plusieurs skills métier.
-   Développement local, sans interface web.
-   Production sur Jetson Orin Nano Super, sous Linux ARM64.
-   Docker est utilisé en production, mais **Docker Compose n'est pas
    souhaité**. Le lancement doit se faire avec `docker run`.
-   Ollama local est envisagé pour les modèles locaux ; OpenRouter peut
    être utilisé pour certains modèles distants. Le fournisseur et le
    modèle doivent être configurables.
-   Google Drive et Gmail sont accessibles via leurs API officielles.
-   L'accès bancaire envisagé est en consultation seule. Ne jamais
    stocker de mot de passe bancaire dans le dépôt ou dans les fichiers
    de données.

Les informations de copropriété, coordonnées, règles de répartition,
banque et prestataires doivent être fournies par l'administrateur. Ne
pas inventer de données réelles.

# 3. Principes d'architecture

## 3.1 Séparation des responsabilités

1.  **Git** : source de vérité du code, des skills, des scripts, des
    schémas, des tests et des configurations par défaut.
2.  **Hermes Agent** : orchestration, raisonnement, appel des skills et
    interaction avec l'administrateur.
3.  **Code Python déterministe** : accès aux API, validation, calculs,
    classement, persistance, idempotence, sauvegarde et reprise.
4.  **Gmail** : source de vérité des conversations et messages.
5.  **Google Drive** : source de vérité des documents officiels et
    pièces justificatives.
6.  **SQLite** : état opérationnel local persistant (tâches, événements
    traités, opérations, checkpoints, références documentaires et
    journal d'audit).
7.  **Stockage persistant de Hermes** : configuration runtime, sessions,
    mémoire et authentifications Hermes si nécessaires. Il est
    sauvegardé, mais ne doit pas être l'unique endroit où réside une
    information métier.
8.  **Jetson/Docker** : environnement d'exécution. Le conteneur peut
    être supprimé et recréé sans perdre l'état.

## 3.2 Architecture logique

``` text
                    DEPOT GIT
       code / skills / scripts / tests / Dockerfile
                         |
             +-----------+-----------+
             |                       |
          DEV LOCAL               PROD JETSON
       Hermes natif             Image Docker dérivée
             |                       |
      LocalDriveAdapter        GoogleDriveAdapter
      GmailMockAdapter         GmailApiAdapter
             |                       |
       data/dev/drive            Google Drive
       data/dev/gmail            Gmail
       data/dev/state            SQLite persistante
             |                       |
             +-----------+-----------+
                         |
                Même logique métier
```

Les adaptateurs DEV et PROD doivent respecter les mêmes interfaces. Les
skills ne doivent pas contenir de logique conditionnelle spécifique à un
chemin local ou à une API Google : ils appellent les services communs.

## 3.3 Pas de Docker Compose

Ne pas créer de `docker-compose.yml`, `compose.yaml` ou dépendance à
Docker Compose.

Le déploiement est réalisé par scripts shell utilisant explicitement :

-   `docker build` ;
-   `docker run` ;
-   `docker stop` ;
-   `docker rm` ;
-   `docker image inspect` ;
-   `docker logs` ;
-   `docker exec` si nécessaire.

Ollama peut rester installé sur l'hôte Jetson. Le conteneur Hermes doit
pouvoir joindre Ollama via une URL configurable. Ne pas inclure Ollama
dans l'image Hermes.

# 4. Environnements DEV et PROD

## 4.1 Environnement DEV local

Hermes est installé et lancé directement sur la machine de
développement, sans conteneur applicatif obligatoire.

Le dépôt doit fournir les scripts permettant de :

-   vérifier la présence et la version de Hermes CLI ;
-   préparer un profil Hermes dédié au projet, sans écraser la
    configuration personnelle de l'utilisateur ;
-   rendre les skills du dépôt accessibles à Hermes, via la méthode
    officiellement supportée par la version retenue (copie contrôlée ou
    lien symbolique si compatible) ;
-   sélectionner une configuration DEV ;
-   initialiser une base SQLite de test ;
-   créer une arborescence locale simulant Google Drive ;
-   utiliser des emails `.eml` ou fixtures JSON comme boîte Gmail
    simulée ;
-   simuler les envois d'emails : aucun message ne doit être envoyé
    réellement en DEV ;
-   réinitialiser les données de test sans toucher aux données PROD.

Arborescence de données DEV attendue :

``` text
data/
└── dev/
    ├── drive/
    │   ├── 01_ADMINISTRATION/
    │   ├── 02_ASSEMBLEES_GENERALES/
    │   ├── 03_COMPTABILITE/
    │   ├── 04_TRAVAUX_CONTRATS/
    │   └── 05_HERMES/
    ├── gmail/
    │   ├── inbox/
    │   ├── sent/
    │   └── fixtures/
    ├── state/
    │   └── syndic.db
    ├── logs/
    └── tmp/
```

Le contenu de `data/dev/` est exclu de Git, à l'exception éventuelle de
fixtures anonymisées et explicitement prévues dans `tests/fixtures/`.

Commandes DEV souhaitées :

``` bash
make dev-check
make dev-init
make dev-test
make dev-run
make dev-reset
```

`dev-reset` doit demander confirmation ou exiger un paramètre explicite.
Il ne doit jamais pouvoir cibler les données PROD.

## 4.2 Environnement PROD sur Jetson

-   Image Docker personnalisée construite depuis une version officielle
    Hermes précisément épinglée.
-   Architecture cible ARM64 ; vérifier la compatibilité effective de
    l'image de base et des dépendances.
-   Lancement par `docker run`, sans Compose.
-   Redémarrage automatique du conteneur après redémarrage de l'hôte.
-   Aucun secret dans l'image.
-   Aucune donnée métier essentielle dans la couche inscriptible du
    conteneur.
-   Volumes hôte explicites pour l'état Hermes et les données métier.
-   Ollama reste un service de l'hôte, sauf décision ultérieure
    documentée.
-   Les chemins hôte sont configurables dans un fichier de paramètres
    local non versionné.

Exemple de structure hôte indicative :

``` text
/opt/syndic/
├── hermes-data/       # HERMES_HOME persistant
├── business-data/    # SQLite, état métier, logs applicatifs
├── secrets/          # secrets et jetons, permissions restrictives
├── backups/          # sauvegardes locales temporaires
└── releases/         # métadonnées des versions déployées
```

Le script de déploiement doit vérifier les répertoires, propriétaires,
permissions et espace disque avant de lancer le conteneur.

# 5. Dépôt Git attendu

Créer un dépôt nommé `syndic-automation` avec une structure initiale
proche de celle-ci. Claude Code peut l'adapter si la documentation
Hermes ou les contraintes techniques l'imposent, mais doit documenter
toute modification.

``` text
syndic-automation/
├── README.md
├── CLAUDE.md
├── Makefile
├── Dockerfile
├── .dockerignore
├── .gitignore
├── .env.example
├── config/
│   ├── default/
│   ├── dev/
│   └── prod/
├── skills/
│   ├── copro-admin/
│   ├── copro-accounting/
│   ├── copro-ag/
│   ├── copro-documents/
│   ├── copro-emails/
│   └── copro-followup/
├── src/
│   └── syndic/
│       ├── adapters/
│       ├── services/
│       ├── workflows/
│       ├── models/
│       ├── security/
│       └── cli/
├── database/
│   ├── schema.sql
│   └── migrations/
├── scripts/
│   ├── dev/
│   ├── prod/
│   ├── backup/
│   └── common/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── recovery/
│   └── fixtures/
├── docs/
│   ├── architecture/
│   ├── operations/
│   └── decisions/
└── data/
    └── .gitkeep
```

## 5.1 Règles Git

-   Ne jamais committer `data/`, bases SQLite, emails réels, documents
    de copropriété, tokens OAuth, fichiers `.env`, clés ou secrets.
-   Fournir `.env.example` avec uniquement des noms de variables et des
    valeurs factices.
-   Fournir `.gitignore` et `.dockerignore` stricts.
-   Utiliser des versions et tags d'image explicites, jamais `latest` en
    production.
-   Prévoir un fichier de version applicative et une information sur la
    version Hermes de base.
-   Les migrations SQL et les scripts de déploiement sont versionnés.
-   Les changements d'architecture importants sont consignés dans
    `docs/decisions/` sous forme d'ADR simples.

# 6. Image Docker Hermes personnalisée

## 6.1 Exigences

Créer un Dockerfile dérivé de l'image officielle
`nousresearch/hermes-agent`, après vérification de la documentation et
du registre officiels au moment du développement.

Ne pas supposer que les chemins, l'utilisateur, l'entrypoint ou la
structure des skills restent identiques d'une version à l'autre.

Le Dockerfile doit :

-   épingler une version stable exacte de l'image de base ; utiliser un
    digest lorsque c'est possible ;
-   installer uniquement les dépendances système et Python
    indispensables ;
-   intégrer le code applicatif et les skills métier versionnés ;
-   intégrer les schémas SQL, migrations et scripts ;
-   ne contenir aucun secret, donnée de copropriété ou fichier de
    production ;
-   fonctionner sur ARM64 ;
-   conserver le mécanisme de démarrage officiel Hermes lorsque cela est
    possible ;
-   éviter d'exécuter le processus principal en root ;
-   définir des labels OCI : version, révision Git, image de base ;
-   produire une image reproductible autant que possible.

## 6.2 Point de vigilance majeur : HERMES_HOME et `/opt/data`

La documentation Hermes Docker indique que les données mutables de
Hermes sont conservées sous son répertoire de données monté dans
`/opt/data` (configuration, secrets, sessions, mémoire, skills, logs,
etc.). Un volume monté sur `/opt/data` masque le contenu de ce
répertoire dans l'image.

En conséquence, **ne pas simplement copier les skills dans
`/opt/data/skills` pendant le build et supposer qu'ils seront présents
en production**.

Claude Code doit examiner la version exacte de Hermes et choisir une
stratégie explicite et testée parmi les options compatibles :

1.  stocker les skills versionnés dans un répertoire applicatif immuable
    de l'image, puis les synchroniser vers le répertoire de skills du
    profil Hermes au déploiement ;
2.  monter les skills versionnés depuis un répertoire hôte en lecture
    seule à l'emplacement officiellement pris en charge ;
3.  utiliser une autre méthode officiellement documentée et démontrée
    par un test.

La stratégie retenue doit garantir que : - les skills livrés
correspondent au commit Git et à l'image déployée ; - un redéploiement
réinstalle la bonne version des skills ; - les modifications manuelles
en production ne sont pas silencieusement écrasées sans procédure ; -
les skills ne sont pas perdus lors du montage du volume Hermes ; - le
runtime ne dépend pas d'une installation manuelle après démarrage.

Même exigence pour la configuration Hermes : distinguer clairement
configuration par défaut versionnée et configuration/secrets effectifs
persistants.

## 6.3 Commande de lancement

Fournir un script `scripts/prod/run.sh` qui construit la commande
`docker run` de façon lisible et sûre.

Le conteneur doit recevoir au minimum :

-   un nom stable ;
-   `--restart unless-stopped` ;
-   les montages persistants nécessaires ;
-   le fichier de secrets ou les variables d'environnement nécessaires ;
-   l'accès réseau requis à Google et au fournisseur LLM ;
-   l'accès à Ollama sur l'hôte, si le modèle local est activé ;
-   des limites de ressources raisonnables pour le Jetson ;
-   un utilisateur et des permissions cohérents avec l'image officielle.

Ne pas publier de port réseau si aucun service Hermes n'en a besoin. Si
un port est nécessaire, le lier à `127.0.0.1` par défaut et documenter
le besoin.

Ne jamais lancer deux instances Hermes simultanément avec le même
`HERMES_HOME` ou la même base SQLite.

# 7. Intégrations et adaptateurs

## 7.1 Interface documentaire commune

Créer une interface abstraite `DocumentRepository` avec au minimum les
opérations suivantes :

-   `list_files(path, filters=None)`
-   `read_file(file_id_or_path)`
-   `write_file(path, content, metadata=None)`
-   `copy_file(source, destination)`
-   `move_file(source, destination)`
-   `search(query, filters=None)`
-   `get_metadata(file_id_or_path)`
-   `exists(file_id_or_path)`

Les signatures exactes peuvent être adaptées, mais elles doivent être
documentées et testées.

Implémentations :

-   `LocalDriveAdapter` pour DEV ;
-   `GoogleDriveAdapter` pour PROD.

L'adaptateur local doit reproduire les comportements utiles de Drive
sans prétendre émuler toutes les fonctionnalités Google Drive.
Documenter les différences (identifiants, permissions, versions, liens,
métadonnées).

L'adaptateur Google Drive doit utiliser l'API officielle, gérer la
pagination, les erreurs temporaires, les quotas, les reprises avec
backoff et les identifiants Drive. Éviter les recherches coûteuses ou
répétées.

## 7.2 Interface Gmail commune

Créer une interface `MailRepository` :

-   lister/rechercher les messages ;
-   lire le contenu et les métadonnées ;
-   lire les pièces jointes ;
-   retrouver un thread ;
-   appliquer/retirer un libellé lorsque les droits le permettent ;
-   créer un brouillon ;
-   envoyer un message uniquement via une fonction explicitement
    protégée par validation.

Implémentations :

-   `GmailMockAdapter` pour DEV ;
-   `GmailApiAdapter` pour PROD.

En DEV, les messages entrants proviennent de fixtures `.eml` ou JSON.
Les messages sortants sont écrits dans `data/dev/gmail/sent/` ; aucun
appel réseau Gmail n'est permis.

En PROD, utiliser Gmail API et OAuth 2.0. Commencer avec les
autorisations minimales nécessaires. Le mode initial doit privilégier la
lecture seule et la création de brouillons. Toute extension de droits
doit être justifiée et documentée.

Ne jamais stocker une copie intégrale de tous les emails dans Drive.
Gmail reste la source de vérité des conversations. Stocker dans SQLite
les références Gmail (message ID, thread ID, dates, état de traitement,
catégorie et résumé utile), pas des duplications inutiles du contenu.

## 7.3 Pièces jointes

Règles de classement initiales :

-   facture : `03_COMPTABILITE/<année>/` ;
-   relevé bancaire : `03_COMPTABILITE/<année>/` ;
-   document d'assemblée générale : `02_ASSEMBLEES_GENERALES/<année>/` ;
-   devis, contrat, attestation ou garantie :
    `04_TRAVAUX_CONTRATS/<dossier>/` ;
-   pièce jointe non identifiée : zone de validation, sans classement
    automatique définitif.

Avant copie, calculer un hash SHA-256 et rechercher un doublon.
Conserver l'identifiant du message/thread Gmail source et les
métadonnées utiles. Ne jamais supprimer la pièce jointe originale du
mail.

## 7.4 Google Drive : arborescence métier

Arborescence simple convenue :

``` text
SYNDIC_COPROPRIETE/
├── 01_ADMINISTRATION/
├── 02_ASSEMBLEES_GENERALES/
│   └── <année>/
├── 03_COMPTABILITE/
│   └── <année>/
├── 04_TRAVAUX_CONTRATS/
│   └── <dossier ou chantier>/
└── 05_HERMES/
    ├── DOCUMENTS_A_VALIDER/
    └── RAPPORTS/
```

La correspondance courante reste dans Gmail. Ne créer dans Drive que les
documents qui ont une valeur de conservation ou de suivi : pièces
jointes utiles, courriers officiels envoyés, documents générés et
justificatifs.

Les identifiants des dossiers Google Drive doivent être configurés en
dehors du code source. Ne pas dépendre uniquement des noms de dossiers
pour identifier les emplacements en production.

# 8. État métier et SQLite

## 8.1 Principes

SQLite est la source de vérité locale pour l'état des workflows, pas
pour les documents originaux ni les emails originaux.

Base située sur un volume hôte persistant, par exemple :

`/var/lib/syndic/syndic.db`

Utiliser le mode WAL si adapté, les transactions, les clés étrangères,
des contraintes d'unicité et des migrations versionnées. Prévoir les
tests de verrouillage et de restauration.

## 8.2 Tables minimales

Claude Code doit concevoir et documenter un schéma relationnel
comprenant au minimum :

-   `schema_migrations` : version du schéma ;
-   `email_events` : messages découverts et état de traitement ;
-   `tasks` : tâches à effectuer, statut, échéance, priorité et
    références source ;
-   `operations` : opérations métier et leur état ;
-   `documents` : références Drive, hash, type, chemin, source et statut
    ;
-   `checkpoints` : progression des workflows ;
-   `audit_log` : événements importants append-only ;
-   `approvals` : validations humaines et horodatage ;
-   `outbox` : actions externes préparées mais pas encore confirmées.

Les champs et relations exacts doivent être proposés dans une migration
SQL et expliqués dans la documentation.

## 8.3 Statuts normalisés

Définir un vocabulaire commun, par exemple :

-   `NEW`
-   `IN_PROGRESS`
-   `WAITING_APPROVAL`
-   `WAITING_EXTERNAL`
-   `RETRYABLE_ERROR`
-   `FAILED`
-   `COMPLETED`
-   `CANCELLED`

Ne pas multiplier les statuts ad hoc dans chaque skill.

## 8.4 Idempotence et opérations externes

Chaque traitement doit disposer d'une clé d'idempotence stable. Les
contraintes d'unicité en base doivent empêcher le double traitement d'un
même événement Gmail ou d'une même opération métier.

Pour les actions externes (envoi Gmail, création Drive, modification de
libellé) :

1.  enregistrer l'intention dans SQLite avant l'appel externe ;
2.  exécuter l'action ;
3.  enregistrer l'identifiant externe et le résultat ;
4.  en cas de crash ou de résultat incertain, réconcilier avec le
    service distant avant toute nouvelle tentative.

Ne jamais conclure qu'une action a échoué simplement parce que le
processus s'est arrêté avant d'enregistrer son résultat.

Pour les emails sortants, privilégier la création d'un brouillon et une
validation humaine. Éviter les envois automatiques tant que la procédure
de réconciliation et de déduplication n'est pas testée.

# 9. Reprise après crash

Mettre en place un mécanisme de reprise explicite, indépendant de la
mémoire conversationnelle Hermes.

Au démarrage :

1.  vérifier l'intégrité et la version de la base ;
2.  appliquer les migrations compatibles ;
3.  identifier les tâches laissées en `IN_PROGRESS` ;
4.  inspecter les opérations externes dont le résultat est incertain ;
5.  réconcilier les événements Gmail et documents Drive ;
6.  remettre en file les tâches réellement relançables ;
7.  laisser en attente de validation les actions engageantes ;
8.  reprendre le polling ou le traitement normal.

Les tâches doivent être conçues en petites étapes persistées. Un
workflow ne doit pas dépendre d'une longue conversation Hermes conservée
en mémoire.

Prévoir des verrous ou leases avec expiration pour éviter qu'une tâche
soit exécutée deux fois. Une seule instance active doit traiter la base.

Cas particulier : crash après envoi Gmail mais avant mise à jour SQLite.
Le système doit rechercher le brouillon/message envoyé ou utiliser un
identifiant externe de corrélation avant de décider de renvoyer. Si le
résultat ne peut être établi, créer une anomalie à vérifier par un
humain plutôt que renvoyer aveuglément.

# 10. Skills Hermes

Créer un seul agent Hermes, organisé autour de skills spécialisés.

## 10.1 Skills prévus

1.  `copro-admin` : informations de la copropriété, copropriétaires,
    lots et paramètres.
2.  `copro-accounting` : préparation des appels de fonds, rapprochements
    et suivi des règlements.
3.  `copro-ag` : préparation et classement des assemblées générales et
    décisions.
4.  `copro-documents` : recherche, extraction de métadonnées, classement
    et contrôle des documents.
5.  `copro-emails` : analyse des emails, catégorisation, pièces jointes
    et préparation de brouillons.
6.  `copro-followup` : suivi des tâches, échéances, relances proposées
    et anomalies.

Chaque skill doit inclure : - un `SKILL.md` conforme au format
réellement attendu par la version Hermes retenue ; - périmètre et
limites ; - données d'entrée et sorties attendues ; - règles de
validation ; - appels aux scripts/services déterministes ; - gestion des
erreurs ; - exemples de tests.

Les calculs financiers et les opérations de classement ne doivent pas
être laissés à une estimation libre du LLM. Les calculs doivent être
réalisés par du code déterministe et vérifiable.

## 10.2 Mémoire Hermes

La mémoire conversationnelle Hermes peut améliorer le confort, mais elle
n'est pas le stockage officiel des décisions, des tâches ou des soldes.

Tout fait métier important doit être enregistré dans SQLite ou dans un
document Drive validé. Après réinstallation, l'agent doit pouvoir
reprendre le travail sans dépendre de ses anciennes sessions.

# 11. Configuration de la copropriété

Créer des modèles de configuration sans données personnelles réelles :

-   `COPROPRIETE.json` : identité et coordonnées générales ;
-   `CONFIG.json` : règles métier, calendrier, paramètres de traitement
    ;
-   éventuellement un fichier structuré pour copropriétaires, lots et
    tantièmes si le volume justifie leur séparation.

Ces fichiers sont des données de référence. Les documents officiels
(règlement de copropriété, procès-verbaux, décisions, factures) restent
les sources juridiques et documentaires de vérité.

Ne pas inscrire de données personnelles réelles dans Git. Les données de
configuration de production sont conservées hors du dépôt, avec
sauvegarde et contrôle d'accès.

# 12. Sécurité et validation humaine

Exigences obligatoires :

-   secrets hors Git et hors image ;
-   permissions restrictives sur les répertoires secrets ;
-   OAuth avec scopes minimaux ;
-   accès bancaire strictement en consultation seule ;
-   aucun paiement initié par Hermes ;
-   aucune modification ou suppression d'un original ;
-   pas d'envoi d'email sensible sans validation humaine ;
-   pas de validation autonome d'une dépense, d'un appel de fonds ou
    d'une décision d'AG ;
-   journalisation des actions et validations ;
-   masquage des données sensibles dans les logs ;
-   sauvegardes chiffrées ;
-   contrôle d'accès au Jetson et mises à jour de sécurité.

Prévoir des modes de sécurité :

-   `DEV` : toutes les actions externes simulées ;
-   `PROD_SAFE` : lecture, analyse, classement contrôlé et brouillons ;
    aucune action engageante automatique ;
-   toute évolution vers davantage d'automatisation exige une décision
    explicite et des tests.

# 13. Sauvegarde et restauration

## 13.1 Sauvegarde

Créer `scripts/backup/backup.sh` et une commande `make backup`.

Sauvegarder au minimum :

-   SQLite via l'API de sauvegarde SQLite ou une méthode cohérente avec
    WAL ;
-   `HERMES_HOME` (configuration, profils, skills installés,
    sessions/mémoires utiles, logs selon politique) ;
-   configuration métier de production ;
-   métadonnées de version et de déploiement ;
-   secrets et jetons OAuth dans une archive chiffrée distincte, jamais
    en clair dans la sauvegarde ordinaire.

Les documents officiels restent dans Google Drive ; une stratégie de
sauvegarde indépendante de Drive doit être documentée pour les documents
critiques.

Prévoir plusieurs générations de sauvegarde, vérification d'intégrité et
test périodique de restauration. La fréquence doit être configurable ;
proposer une sauvegarde quotidienne et avant chaque déploiement, avec
une sauvegarde SQLite plus fréquente si l'activité le justifie.

## 13.2 Restauration et reconstruction

Créer `scripts/backup/restore.sh` et `scripts/prod/recover.sh`.

La procédure de reconstruction doit :

1.  installer/préparer Docker et vérifier l'architecture ;
2.  récupérer le dépôt Git à une révision connue ;
3.  construire ou récupérer l'image correspondante ;
4.  restaurer les répertoires persistants depuis une sauvegarde vérifiée
    ;
5.  vérifier les permissions et secrets ;
6.  vérifier l'intégrité SQLite et appliquer les migrations ;
7.  lancer le conteneur ;
8.  vérifier Hermes, l'accès LLM, Gmail et Drive ;
9.  exécuter le contrôle de reprise des tâches ;
10. produire un rapport de restauration.

Ne jamais restaurer une sauvegarde en écrasant des données existantes
sans confirmation et sans sauvegarde préalable de l'état courant.

# 14. Déploiement sans Compose

Fournir un Makefile avec des commandes simples, notamment :

``` bash
make dev-check
make dev-init
make dev-test
make dev-run
make dev-reset

make build
make prod-check
make deploy
make status
make logs
make stop
make backup
make restore
make recover
```

Les commandes doivent appeler des scripts versionnés. Le Makefile ne
doit pas contenir de logique complexe.

`deploy` doit : - vérifier que l'arbre Git est propre ou demander
confirmation si des changements non commités existent ; - construire une
image taguée avec version et commit ; - lancer les tests pré-déploiement
; - sauvegarder l'état avant changement ; - arrêter l'ancien conteneur
proprement ; - recréer le conteneur avec les volumes existants ; -
vérifier le health check ; - conserver la possibilité de revenir à
l'image précédente.

Ne jamais lancer deux conteneurs Hermes avec le même répertoire de
données.

# 15. Tests et critères d'acceptation

Le projet ne sera pas considéré comme terminé tant que les tests
suivants ne sont pas démontrés.

## 15.1 Tests DEV

-   installation locale documentée ;
-   initialisation de l'arborescence Drive simulée ;
-   ingestion d'un email fixture ;
-   extraction d'une pièce jointe ;
-   classement d'une facture ;
-   création d'une tâche de suivi ;
-   génération d'un brouillon simulé ;
-   vérification qu'aucun appel Gmail ou Drive réel n'est effectué ;
-   réinitialisation DEV sans impact sur PROD.

## 15.2 Tests métier

-   appel de fonds calculé selon les règles de configuration ;
-   montants arrondis et totaux vérifiés ;
-   rapprochement d'un règlement complet ;
-   détection d'un règlement partiel ;
-   détection d'un doublon de facture ;
-   recherche d'un PV et d'une décision d'AG ;
-   traçabilité d'une notification préparée et validée.

Ne pas présumer que toutes les charges sont toujours divisées en quatre
: appliquer la règle configurée et documentée pour l'opération
concernée.

## 15.3 Tests de résilience

-   suppression et recréation du conteneur sans perte d'état ;
-   redémarrage brutal pendant une tâche ;
-   crash après création d'un brouillon ;
-   crash après action Gmail avec résultat incertain ;
-   restauration SQLite depuis sauvegarde ;
-   reconstruction sur une autre machine ARM64 ;
-   reprise sans double traitement d'un email ;
-   reprise sans double envoi d'un message ;
-   migration d'une version du schéma SQLite à la suivante.

## 15.4 Critères finaux

-   un seul processus actif accède à la base de production ;
-   aucun secret ou document réel dans Git ou l'image ;
-   DEV ne peut pas appeler les API Google réelles ;
-   PROD utilise les adaptateurs réels ;
-   la configuration et les skills sont reproductibles depuis Git ;
-   l'état métier survit à la suppression du conteneur ;
-   une procédure de récupération complète est documentée et testée ;
-   les opérations engageantes restent soumises à validation humaine.

# 16. Méthode de réalisation demandée à Claude Code

Ne pas essayer de tout construire en une seule passe. Procéder par
étapes, avec validation et tests à chaque étape.

## Phase 0 --- Audit technique Hermes

Avant d'écrire le Dockerfile :

1.  consulter la documentation officielle Hermes et le dépôt officiel ;
2.  identifier la version stable à épingler ;
3.  vérifier la compatibilité ARM64 ;
4.  vérifier les commandes de démarrage et l'entrypoint ;
5.  vérifier le chemin `HERMES_HOME`, le montage `/opt/data`, le format
    des skills et la méthode d'installation des skills ;
6.  vérifier les mécanismes de configuration et profils ;
7.  rédiger une note d'architecture avec les choix confirmés et les
    points restant à valider.

Ne pas inventer de commande Hermes, de chemin ou de format de
configuration. Toute hypothèse doit être signalée et validée par un
test.

## Phase 1 --- Squelette du dépôt

Créer la structure, les conventions, `.gitignore`, `.dockerignore`,
README, Makefile, configuration exemple et documentation.

## Phase 2 --- Couche métier et adaptateurs DEV

Développer les interfaces `DocumentRepository` et `MailRepository`, les
adaptateurs locaux, les fixtures et les tests. Prouver qu'un workflow
complet fonctionne sans Google.

## Phase 3 --- SQLite et reprise

Créer le schéma, les migrations, les services de persistance, les
statuts, l'idempotence, l'outbox et le mécanisme de reprise. Ajouter les
tests de crash simulé.

## Phase 4 --- Skills Hermes

Créer et tester les six skills. Les skills doivent appeler les fonctions
déterministes développées dans `src/`.

## Phase 5 --- Image Docker

Construire l'image personnalisée, intégrer les skills selon une
stratégie compatible avec `/opt/data`, vérifier ARM64 et lancer Hermes
avec `docker run`.

## Phase 6 --- Adaptateurs Google

Implémenter Google Drive et Gmail API avec OAuth, scopes minimaux,
gestion des erreurs et tests contrôlés. Commencer par lecture seule et
brouillons.

## Phase 7 --- Sauvegarde, restauration et déploiement

Créer les scripts, effectuer une restauration complète dans un
environnement isolé et démontrer la reprise des tâches.

## Phase 8 --- Documentation d'exploitation

Fournir : - installation DEV ; - installation PROD sur Jetson ; -
configuration OAuth Google ; - configuration Ollama/OpenRouter ; -
sauvegarde et restauration ; - mise à jour Hermes ; - dépannage ; -
procédure de validation des emails et opérations comptables.

À chaque phase : - fournir le code ; - exécuter les tests disponibles
; - signaler les tests non exécutés et pourquoi ; - mettre à jour la
documentation ; - ne pas passer à la phase suivante si un critère
bloquant échoue.

# 17. Livrables attendus

1.  Dépôt complet `syndic-automation`.
2.  Dockerfile fonctionnel et image ARM64 construisible.
3.  Environnement DEV local fonctionnel.
4.  Adaptateurs local et Google pour Drive.
5.  Adaptateurs mock et Gmail API.
6.  Base SQLite et migrations.
7.  Six skills Hermes.
8.  Scripts de build, run, deploy, backup, restore et recover.
9.  Tests unitaires, intégration et résilience.
10. Documentation complète d'installation et d'exploitation.
11. Rapport des décisions techniques et des limites restantes.

# 18. Règles de travail pour Claude Code

-   Commencer par lire ce cahier des charges intégralement.
-   Inspecter le dépôt existant avant toute modification.
-   Ne pas remplacer une configuration utilisateur existante sans
    sauvegarde.
-   Ne pas créer de données personnelles fictives présentées comme
    réelles.
-   Ne pas committer de secrets.
-   Ne pas utiliser Docker Compose.
-   Ne pas utiliser `latest` en production.
-   Ne pas coder contre une API Hermes supposée : vérifier la
    documentation et la version.
-   Préférer une solution simple et maintenable à une architecture
    distribuée.
-   Garder le nombre de dépendances faible, en particulier sur le
    Jetson.
-   Ne pas ajouter de serveur web ou d'interface graphique : aucun
    besoin n'a été exprimé.
-   Ne pas automatiser les paiements.
-   Ne pas envoyer de vrais emails pendant les tests.
-   Demander une décision humaine lorsqu'une ambiguïté métier, juridique
    ou comptable ne peut pas être résolue à partir des documents de
    référence.
-   Documenter toute déviation par rapport au présent cahier des
    charges.

**Résultat attendu :** une application de syndic légère, pilotée par un
seul Hermes Agent, développable localement, exécutable dans une image
Docker personnalisée sur Jetson, et entièrement reconstructible sans
dépendre de la mémoire conversationnelle ou du système de fichiers
éphémère du conteneur.
