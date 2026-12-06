#!/usr/bin/env bash
# Sauvegarde/restauration : tar + chiffrement OpenSSL CMS (AES-256-GCM authentifié, destinataire = certificat public).
# Le serveur ne détient QUE le certificat : une machine compromise ne permet pas de déchiffrer les sauvegardes passées.
# La clé privée est conservée hors du serveur (scripts/backup/keygen.sh) et n'est fournie qu'au moment de vérifier/restaurer :
#   SYNDIC_BACKUP_PRIVATE_KEY=<fichier> [SYNDIC_BACKUP_KEY_PASS_FILE=<fichier contenant la phrase de passe>]
# Archive des secrets : même mécanisme, certificat distinct possible (SYNDIC_BACKUP_SECRETS_CERT / ..._SECRETS_PRIVATE_KEY).
# Aucune donnée en clair dans le dossier des sauvegardes hors du dossier de travail `.stage-*` (700), supprimé en sortie.

_BK_CLEAN=()
bk_cleanup() { local d; for d in "${_BK_CLEAN[@]:-}"; do [[ -n "$d" && -e "$d" ]] && rm -rf -- "$d"; done; return 0; }
bk_init() {
  command -v openssl >/dev/null || fail "openssl est requis pour le chiffrement des sauvegardes"
  command -v python3 >/dev/null || fail "python3 est requis"
  trap bk_cleanup EXIT
}

_bk_cert() { case "$1" in secrets) echo "${SYNDIC_BACKUP_SECRETS_CERT:-$SYNDIC_BACKUP_CERT}";; *) echo "$SYNDIC_BACKUP_CERT";; esac; }
_bk_priv() { case "$1" in secrets) echo "${SYNDIC_BACKUP_SECRETS_PRIVATE_KEY:-${SYNDIC_BACKUP_PRIVATE_KEY:-}}";; *) echo "${SYNDIC_BACKUP_PRIVATE_KEY:-}";; esac; }

# Certificat présent, valide et non expiré ; auto-test de chiffrement (le chiffrement choisi doit être géré par cet openssl).
bk_require_cert() {
  local k c
  for k in state secrets; do
    c="$(_bk_cert "$k")"
    [[ -f "$c" ]] || fail "certificat de sauvegarde absent : $c (le générer HORS du serveur : scripts/backup/keygen.sh, puis copier le certificat public)"
    openssl x509 -in "$c" -noout 2>/dev/null || fail "certificat illisible : $c"
    openssl x509 -in "$c" -noout -checkend 0 >/dev/null || fail "certificat de sauvegarde expiré : $c"
    openssl x509 -in "$c" -noout -checkend $((90*86400)) >/dev/null || log "AVERTISSEMENT : le certificat $c expire dans moins de 90 jours"
  done
  echo selftest | openssl cms -encrypt -binary -"$SYNDIC_BACKUP_CIPHER" -outform DER -recip "$SYNDIC_BACKUP_CERT" >/dev/null 2>&1 \
    || fail "chiffrement $SYNDIC_BACKUP_CIPHER non supporté par cet openssl : essayer SYNDIC_BACKUP_CIPHER=aes-256-cbc (non authentifié)"
}
bk_fingerprint() { openssl x509 -in "$1" -noout -fingerprint -sha256 | sed 's/.*=//; s/://g'; }
bk_require_priv() { # <state|secrets>
  local p; p="$(_bk_priv "$1")"
  [[ -n "$p" && -f "$p" ]] || fail "clé privée de sauvegarde requise (SYNDIC_BACKUP_PRIVATE_KEY=<fichier>) : elle est conservée hors du serveur"
}

bk_enc() { # <state|hermes|secrets> <fichier de sortie> ; lit l'entrée standard
  openssl cms -encrypt -binary -stream -"$SYNDIC_BACKUP_CIPHER" -outform DER -out "$2" -recip "$(_bk_cert "$1")"
}
bk_dec() { # <state|hermes|secrets> <fichier> ; écrit sur la sortie standard
  local pw=(); [[ -n "${SYNDIC_BACKUP_KEY_PASS_FILE:-}" ]] && pw=(-passin "file:$SYNDIC_BACKUP_KEY_PASS_FILE")
  openssl cms -decrypt -binary -inform DER -in "$2" -inkey "$(_bk_priv "$1")" -recip "$(_bk_cert "$1")" "${pw[@]}"
}

# Vérifie une génération. Toujours : empreintes (manifeste) et structure CMS. Si la clé privée est fournie :
# déchiffrement authentifié de chaque archive, lisibilité du tar, intégrité et version des bases SQLite.
# Renvoie 0 ; affiche « complète » ou « partielle (clé privée absente) ».
bk_verify() { # <dossier>
  local d="$1" f t full=1
  syn backup verify --dir "$d" >/dev/null || return 1
  for f in state hermes secrets; do
    [[ -f "$d/$f.tar.gz.cms" ]] || { echo "archive absente : $f" >&2; return 1; }
    openssl asn1parse -inform DER -in "$d/$f.tar.gz.cms" >/dev/null 2>&1 || { echo "structure CMS invalide : $f" >&2; return 1; }
    [[ -n "$(_bk_priv "$f")" && -f "$(_bk_priv "$f")" ]] || full=0
  done
  if ((full)); then
    for f in state hermes secrets; do
      bk_dec "$f" "$d/$f.tar.gz.cms" | tar -tzf - >/dev/null || { echo "déchiffrement impossible ou archive altérée : $f" >&2; return 1; }
    done
    t="$(mktemp -d "$SYNDIC_BACKUP_DIR/.verify-XXXXXX")"; _BK_CLEAN+=("$t"); chmod 700 "$t"
    bk_dec state "$d/state.tar.gz.cms" | tar -xzf - -C "$t" --no-same-owner
    [[ -f "$t/state/syndic.db" ]] && { syn verify-db --db "$t/state/syndic.db" >/dev/null || return 1; }
    [[ -f "$t/state/hermes-state.db" ]] && { syn verify-db --db "$t/state/hermes-state.db" >/dev/null || return 1; }
    rm -rf -- "$t"; echo "vérification complète"
  else
    echo "vérification partielle (clé privée absente : empreintes et structure seulement)"
  fi
}
