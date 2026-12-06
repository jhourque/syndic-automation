# ADR 0007 — Sauvegardes chiffrées par OpenSSL CMS (clé publique), et non gpg symétrique

Statut : accepté (2026-12-06). Écart par rapport à CLAUDE.md §13.1 : « sauvegardes chiffrées » est respecté ; seul l'outil est précisé.

## Décision
Les archives sont chiffrées avec `openssl cms -encrypt` (AES-256-GCM, authentifié, en flux) pour un **certificat public**.
Le serveur ne détient que `backup-cert.pem` : une compromission du Jetson ne révèle pas les anciennes sauvegardes.
La clé privée (`scripts/backup/keygen.sh`, générée hors serveur, protégée par phrase de passe) est fournie à la restauration via
`SYNDIC_BACKUP_PRIVATE_KEY`. **Sa perte rend les sauvegardes irrécupérables.**

## Pourquoi pas gpg
gpg symétrique exige gpg-agent (absent des images minimales, échec constaté sur Amazon Linux 2023) et une phrase de passe stockée
sur le serveur pour automatiser la sauvegarde quotidienne.

## Conséquences
- Trois archives par génération : `state` (SQLite, config, paramètres), `hermes` (HERMES_HOME hors secrets/caches), `secrets` (distincte).
- Sans clé privée, `make backup-verify` est partiel (empreintes du manifeste + structure CMS) ; avec, déchiffrement authentifié
  complet et `verify-db` : à planifier périodiquement (test de restauration).
- Repli `SYNDIC_BACKUP_CIPHER=aes-256-cbc` si OpenSSL local ne supporte pas CMS-GCM (auto-test à chaque sauvegarde).
- Non vérifié : OpenSSL 3.0 d'Ubuntu/JetPack (arm64) ; à contrôler au premier déploiement.
