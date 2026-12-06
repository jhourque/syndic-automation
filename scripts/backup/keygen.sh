#!/usr/bin/env bash
# Génère la paire de clés de sauvegarde. À exécuter sur le poste de l'administrateur, PAS sur le serveur.
#   keygen.sh <dossier-de-sortie>
# Produit backup-cert.pem (public : à copier sur le serveur) et backup-key.pem (privé, protégé par phrase de passe : à conserver
# hors du serveur, avec une copie de secours). Sans la clé privée, les sauvegardes sont irrécupérables.
set -euo pipefail
out="${1:?usage: keygen.sh <dossier-de-sortie>}"; mkdir -p "$out"; chmod 700 "$out"
[[ ! -e "$out/backup-key.pem" && ! -e "$out/backup-cert.pem" ]] || { echo "ERREUR : des clés existent déjà dans $out (aucun écrasement)" >&2; exit 1; }
umask 077
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -aes-256-cbc -out "$out/backup-key.pem"   # demande une phrase de passe
openssl req -new -x509 -key "$out/backup-key.pem" -out "$out/backup-cert.pem" -days 3650 -subj "/CN=syndic-backup"
chmod 600 "$out/backup-key.pem"; chmod 644 "$out/backup-cert.pem"
echo "Certificat : $out/backup-cert.pem  (empreinte SHA-256 : $(openssl x509 -in "$out/backup-cert.pem" -noout -fingerprint -sha256 | sed 's/.*=//'))"
echo "Copier backup-cert.pem sur le serveur ; ranger backup-key.pem et sa phrase de passe HORS du serveur (coffre, support chiffré)."
