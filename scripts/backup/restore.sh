#!/usr/bin/env bash
# make restore BACKUP=<nom|latest|chemin> [CONFIRM=yes] [WITH_SECRETS=yes]
# Usage : restore.sh <sauvegarde|latest> [--yes] [--with-secrets] [--restore-settings]
# Ne supprime JAMAIS l'existant : il est renommé en `<dossier>.replaced-<horodatage>` (à supprimer manuellement une fois la reprise validée).
# Une sauvegarde de l'état courant (étiquette « prerestore ») est faite d'abord ; son échec interrompt la restauration.
. "$(dirname "$0")/../common/lib.sh"; . "$(dirname "$0")/lib.sh"
ref="${BACKUP:-}"; yes="${CONFIRM:-}"; secrets="${WITH_SECRETS:-}"; settings=""
for a in "$@"; do case "$a" in --yes) yes=yes;; --with-secrets) secrets=yes;; --restore-settings) settings=yes;; -*) fail "option inconnue : $a";; *) ref="$a";; esac; done
[[ -n "$ref" ]] || fail "usage : restore.sh <sauvegarde|latest> [--yes] [--with-secrets]"
load_settings; load_hermes_base; bk_init; bk_require_cert; bk_require_priv state; bk_require_priv hermes; bk_require_priv secrets
src="$(syn backup resolve --root "$SYNDIC_BACKUP_DIR" --ref "$ref" | python3 -c 'import json,sys;print(json.load(sys.stdin)["path"])')" || fail "sauvegarde introuvable : $ref"
log "Vérification de $src ..."; bk_verify "$src" >/dev/null || fail "sauvegarde invalide ou clé incorrecte : restauration annulée"
H="$SYNDIC_HERMES_DATA_DIR"; B="$SYNDIC_BUSINESS_DATA_DIR"; S="$SYNDIC_SECRETS_DIR"
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  docker ps -q --filter "name=^/${SYNDIC_CONTAINER_NAME}\$" | grep -q . && fail "le conteneur $SYNDIC_CONTAINER_NAME tourne : make stop d'abord"
  for d in "$H" "$B"; do [[ -z "$(docker ps -q --filter "volume=$d" 2>/dev/null)" ]] || fail "$d est monté par un conteneur en cours d'exécution"; done
else log "AVERTISSEMENT : docker indisponible, vérification des conteneurs en cours ignorée"; fi
if [[ "$yes" != yes ]]; then
  [[ -t 0 ]] || fail "confirmation requise : CONFIRM=yes (ou --yes)"
  read -r -p "Remplacer l'état de $H, $B${secrets:+, $S} par la sauvegarde $(basename "$src") ? [yes/NO] " a; [[ "$a" == yes ]] || fail "annulé."
fi
if [[ "$(id -u)" != 0 && "$(id -u)" != "$SYNDIC_UID" ]]; then fail "exécuter en tant que root ou en tant que l'uid $SYNDIC_UID (propriétaire des données)"; fi

# Sauvegarde de sécurité de l'état courant, s'il existe
if [[ -n "$(ls -A "$H" "$B" 2>/dev/null)" ]]; then
  log "Sauvegarde de l'état courant (prerestore) ..."
  "$REPO_ROOT/scripts/backup/backup.sh" prerestore >/dev/null || fail "sauvegarde préalable de l'état courant impossible : restauration annulée"
fi

ts="$(date -u +%Y%m%dT%H%M%SZ)"; work="$(mktemp -d "$(dirname "$H")/.restore-XXXXXX")"; _BK_CLEAN+=("$work"); chmod 700 "$work"
mkdir -p "$work/state-x" "$work/new-h" "$work/new-b/state"
bk_dec state "$src/state.tar.gz.cms" | tar -xzf - -C "$work/state-x" --no-same-owner
bk_dec hermes "$src/hermes.tar.gz.cms" | tar -xzf - -C "$work/new-h" --no-same-owner
[[ -f "$work/state-x/state/hermes-state.db" ]] && cp "$work/state-x/state/hermes-state.db" "$work/new-h/state.db"
[[ -f "$work/state-x/state/syndic.db" ]] && cp "$work/state-x/state/syndic.db" "$work/new-b/state/syndic.db"
[[ -d "$work/state-x/config" ]] && cp -a "$work/state-x/config" "$work/new-b/config"
if [[ "$secrets" == yes ]]; then
  mkdir "$work/new-s"; bk_dec secrets "$src/secrets.tar.gz.cms" | tar -xzf - -C "$work/new-s" --no-same-owner
  [[ -d "$work/new-s/hermes-secrets" ]] && { cp -a "$work/new-s/hermes-secrets/." "$work/new-h/"; rm -rf "$work/new-s/hermes-secrets"; }
else  # sans --with-secrets : on conserve les secrets Hermes actuels
  [[ -d "$H" ]] && (cd "$H" && find . -type f \( -name .env -o -name auth.json \) -print0 | tar --null -T - -cf -) | tar -xf - -C "$work/new-h"
fi
[[ -f "$work/new-b/state/syndic.db" ]] && { syn verify-db --db "$work/new-b/state/syndic.db" >/dev/null || fail "base restaurée invalide ou trop récente pour ce code : restauration annulée (rien n'a été modifié)"; }
if [[ "$(id -u)" == 0 ]]; then chown -R "$SYNDIC_UID:$SYNDIC_GID" "$work/new-h" "$work/new-b"; [[ -d "$work/new-s" ]] && chown -R "$SYNDIC_UID:$SYNDIC_GID" "$work/new-s"; fi
chmod 755 "$work/new-h" "$work/new-b"; [[ -d "$work/new-s" ]] && chmod 700 "$work/new-s"
[[ -d "$H" ]] && chmod --reference="$H" "$work/new-h"; [[ -d "$B" ]] && chmod --reference="$B" "$work/new-b"

# Échange (tout est prêt et vérifié) : l'existant est renommé, pas supprimé
swap() { local cur="$1" new="$2"; [[ -e "$cur" ]] && mv -- "$cur" "$cur.replaced-$ts"; mv -- "$new" "$cur"; }
mkdir -p "$(dirname "$H")" "$(dirname "$B")"
swap "$H" "$work/new-h"; swap "$B" "$work/new-b"; [[ -d "$work/new-s" ]] && swap "$S" "$work/new-s"
if [[ "$settings" == yes && -f "$work/state-x/settings/settings.env" && ! -f "$SYNDIC_SETTINGS_FILE" ]]; then
  mkdir -p "$(dirname "$SYNDIC_SETTINGS_FILE")"; cp "$work/state-x/settings/settings.env" "$SYNDIC_SETTINGS_FILE"; log "paramètres hôte restaurés : $SYNDIC_SETTINGS_FILE"
fi
log "Restauration terminée depuis $(basename "$src"). Anciens répertoires conservés : $(ls -d "$H".replaced-* "$B".replaced-* "$S".replaced-* 2>/dev/null | tr '\n' ' ')"
log "Démarrer : scripts/prod/run.sh (les migrations compatibles s'appliquent au démarrage)"
