#!/usr/bin/env bash
# make backup : sauvegarde chiffrée et vérifiée. Usage : backup.sh [étiquette]   (étiquette : lettres minuscules, ex. predeploy)
. "$(dirname "$0")/../common/lib.sh"; . "$(dirname "$0")/lib.sh"
load_settings; load_hermes_base
label="${1:-}"; [[ -z "$label" || "$label" =~ ^[a-z]+$ ]] || fail "étiquette invalide (lettres minuscules seulement)"
bk_init; bk_require_cert
H="$SYNDIC_HERMES_DATA_DIR"; B="$SYNDIC_BUSINESS_DATA_DIR"; S="$SYNDIC_SECRETS_DIR"
for d in "$H" "$B" "$S"; do [[ -r "$d" ]] || fail "répertoire illisible : $d (lancer en tant que l'uid $SYNDIC_UID ou root)"; done
mkdir -p "$SYNDIC_BACKUP_DIR"; chmod 700 "$SYNDIC_BACKUP_DIR" 2>/dev/null || true
free_mb=$(( $(df -Pk "$SYNDIC_BACKUP_DIR" | awk 'NR==2{print $4}') / 1024 ))
need_mb=$(( ($(du -sk "$H" "$B" 2>/dev/null | awk '{s+=$1} END{print s+0}') / 1024) / 2 + SYNDIC_MIN_FREE_MB ))
((free_mb >= need_mb)) || fail "espace insuffisant dans $SYNDIC_BACKUP_DIR : ${free_mb} Mo libres, ${need_mb} Mo requis"

name="$(date -u +%Y%m%dT%H%M%SZ)${label:+-$label}"; dest="$SYNDIC_BACKUP_DIR/$name"
[[ ! -e "$dest" ]] || fail "la sauvegarde $name existe déjà"
mkdir -m 700 "$dest"; _BK_CLEAN+=("$dest")          # supprimé en cas d'échec (retiré de la liste en cas de succès)
stage="$(mktemp -d "$SYNDIC_BACKUP_DIR/.stage-XXXXXX")"; _BK_CLEAN+=("$stage"); chmod 700 "$stage"

# 1. Bases SQLite : copie cohérente (API de sauvegarde), jamais une copie de fichier en cours d'écriture
mkdir "$stage/state"; schema=""
if [[ -f "$B/state/syndic.db" ]]; then
  syn backup-db --db "$B/state/syndic.db" --dest "$stage/state/syndic.db" >/dev/null
  schema="$(syn verify-db --db "$stage/state/syndic.db" | python3 -c 'import json,sys;print(json.load(sys.stdin).get("schema_version") or "")')"
else log "AVERTISSEMENT : pas de base métier ($B/state/syndic.db)"; fi
[[ -f "$H/state.db" ]] && syn backup-db --db "$H/state.db" --dest "$stage/state/hermes-state.db" >/dev/null

# 2. Paramètres hôte (chemins, limites : pas de secret) et secrets Hermes (.env, auth.json, y compris profils)
if [[ -f "$SYNDIC_SETTINGS_FILE" ]]; then mkdir "$stage/settings"; cp "$SYNDIC_SETTINGS_FILE" "$stage/settings/settings.env"; fi
mkdir "$stage/hermes-secrets"
(cd "$H" && find . -type f \( -name .env -o -name auth.json \) -print0 | tar --null -T - -cf -) | tar -xf - -C "$stage/hermes-secrets"

# 3. Archives chiffrées (flux direct tar -> openssl cms : pas de copie en clair sur disque)
tar_state=(-czf - -C "$stage" state); [[ -d "$stage/settings" ]] && tar_state+=(settings); [[ -d "$B/config" ]] && tar_state+=(-C "$B" config)
tar "${tar_state[@]}" | bk_enc state "$dest/state.tar.gz.cms"
excl=(--exclude=state.db --exclude=state.db-wal --exclude=state.db-shm --exclude=.env --exclude=auth.json
      --exclude=./cache --exclude=./image_cache --exclude=./audio_cache)
[[ "${SYNDIC_BACKUP_LOGS:-0}" == 1 ]] || excl+=(--exclude=./logs)
tar -czf - "${excl[@]}" -C "$H" . | bk_enc hermes "$dest/hermes.tar.gz.cms"
tar -czf - -C "$S" . -C "$stage" hermes-secrets | bk_enc secrets "$dest/secrets.tar.gz.cms"

# 4. Manifeste (versions, empreintes), vérification complète, rotation
running_image="$(command -v docker >/dev/null 2>&1 && docker inspect --format '{{.Config.Image}}' "$SYNDIC_CONTAINER_NAME" 2>/dev/null || true)"
syn backup manifest --dir "$dest" --git-revision "$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || echo unknown)" \
  --image "${running_image:-$SYNDIC_IMAGE}" --hermes-version "$HERMES_VERSION" --hermes-digest "$HERMES_DIGEST" \
  --cert-sha256 "$(bk_fingerprint "$SYNDIC_BACKUP_CERT")" --arch "$(host_arch)" ${label:+--label "$label"} ${schema:+--schema-version "$schema"} >/dev/null
mode="$(bk_verify "$dest")" || fail "la vérification de la sauvegarde $name a échoué : sauvegarde supprimée"
_BK_CLEAN=("$stage")                                 # succès : on conserve $dest
removed="$(syn backup prune --root "$SYNDIC_BACKUP_DIR" --keep "$SYNDIC_BACKUP_KEEP")"
log "Sauvegarde créée ($mode) : $dest  (générations conservées : $SYNDIC_BACKUP_KEEP ; supprimées : $(echo "$removed" | python3 -c "import json,sys;print(len(json.load(sys.stdin)[\"removed\"]))"))"
echo "$dest"
