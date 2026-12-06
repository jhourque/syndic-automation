#!/usr/bin/env bash
# make recover BACKUP=<nom|latest|chemin> [CONFIRM=yes] : reconstruction complète sur une machine neuve (ou après destruction du conteneur/des données).
# Prérequis : dépôt cloné et positionné sur la révision de la sauvegarde ; clé privée (SYNDIC_BACKUP_PRIVATE_KEY) ; certificat public
# (SYNDIC_BACKUP_CERT) ; dossier des sauvegardes copié (SYNDIC_BACKUP_DIR). Produit un rapport dans $SYNDIC_RELEASES_DIR.
. "$(dirname "$0")/../common/lib.sh"; . "$(dirname "$0")/../common/container.sh"; . "$(dirname "$0")/../backup/lib.sh"
ref="${BACKUP:-latest}"; yes="${CONFIRM:-}"; other_rev=""
for a in "$@"; do case "$a" in --yes) yes=yes;; --allow-other-revision) other_rev=yes;; -*) fail "option inconnue : $a";; *) ref="$a";; esac; done
load_hermes_base; load_settings; bk_init
steps=(); overall=OK
step() { steps+=("$1|$2|$3"); log "[$2] $1 : $3"; [[ "$2" == KO ]] && overall=KO; [[ "$2" == WARN && "$overall" == OK ]] && overall=PARTIAL; return 0; }
finish() {
  mkdir -p "$SYNDIC_RELEASES_DIR"; local out="$SYNDIC_RELEASES_DIR/$(date -u +%Y%m%dT%H%M%SZ)-recover-report.json"
  printf '%s\n' "${steps[@]}" | python3 -c '
import json,sys,datetime
steps=[dict(zip(("step","status","detail"),l.rstrip("\n").split("|",2))) for l in sys.stdin if l.strip()]
print(json.dumps({"event":"recover-report","at":datetime.datetime.now(datetime.timezone.utc).isoformat(),"overall":sys.argv[1],"steps":steps},indent=2,ensure_ascii=False))' "$overall" > "$out"
  log "Rapport : $out (résultat : $overall)"
  [[ "$overall" != KO ]]
}
abort() { step "$1" KO "$2"; finish || true; exit 1; }

# 1. Docker et architecture
{ command -v docker >/dev/null && docker info >/dev/null 2>&1; } && step docker OK "disponible" || abort docker "Docker indisponible : l'installer puis relancer"
[[ " $HERMES_SUPPORTED_ARCHES " == *" $(host_arch) "* ]] && step architecture OK "$(host_arch)" || abort architecture "architecture non supportée : $(host_arch)"
# 2. Sauvegarde et révision Git
bk_require_cert 2>/dev/null && step certificat OK "présent et valide" || abort certificat "certificat de sauvegarde absent ou invalide (SYNDIC_BACKUP_CERT)"
src="$(syn backup resolve --root "$SYNDIC_BACKUP_DIR" --ref "$ref" 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin)["path"])')" || abort sauvegarde "introuvable : $ref dans $SYNDIC_BACKUP_DIR"
step sauvegarde OK "$(basename "$src")"
want_rev="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]+"/manifest.json")).get("git_revision",""))' "$src")"
have_rev="$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || echo unknown)"
if [[ -n "$want_rev" && "$want_rev" != unknown && "$want_rev" != "$have_rev" ]]; then
  [[ "$other_rev" == yes ]] && step révision WARN "dépôt à $have_rev, sauvegarde faite à $want_rev (--allow-other-revision)" \
    || abort révision "le dépôt est à $have_rev, la sauvegarde date de $want_rev : git checkout $want_rev (ou --allow-other-revision)"
else step révision OK "$have_rev"; fi
# 3. Confirmation
if [[ "$yes" != yes ]]; then
  [[ -t 0 ]] || abort confirmation "confirmation requise : CONFIRM=yes"
  read -r -p "Reconstruire l'état à partir de $(basename "$src") ? [yes/NO] " a; [[ "$a" == yes ]] || abort confirmation "annulé"
fi
# 4. Répertoires, 5. restauration (état courant sauvegardé puis renommé, jamais supprimé)
for d in "$SYNDIC_HERMES_DATA_DIR" "$SYNDIC_BUSINESS_DATA_DIR" "$SYNDIC_SECRETS_DIR" "$SYNDIC_BACKUP_DIR"; do mkdir -p "$d"; done
chmod 700 "$SYNDIC_SECRETS_DIR" "$SYNDIC_BACKUP_DIR"
if [[ "$(id -u)" == 0 ]]; then chown "$SYNDIC_UID:$SYNDIC_GID" "$SYNDIC_HERMES_DATA_DIR" "$SYNDIC_BUSINESS_DATA_DIR" "$SYNDIC_SECRETS_DIR"; fi
if "$REPO_ROOT/scripts/backup/restore.sh" "$src" --yes --with-secrets --restore-settings >/dev/null 2>"${TMPDIR:-/tmp}/restore.err.$$"; then step restauration OK "données, secrets et paramètres restaurés"
else abort restauration "$(tr '\n' ' ' < "${TMPDIR:-/tmp}/restore.err.$$" | cut -c1-300)"; fi
rm -f "${TMPDIR:-/tmp}/restore.err.$$"
# 6. Image
if docker image inspect "$SYNDIC_IMAGE" >/dev/null 2>&1; then step image OK "$SYNDIC_IMAGE (déjà présente)"
elif "$REPO_ROOT/scripts/prod/build.sh" >/dev/null 2>&1; then step image OK "$SYNDIC_IMAGE construite"
else abort image "construction impossible (make build pour le détail)"; fi
# 7. Permissions, secrets, espace ; 8. base
"$REPO_ROOT/scripts/prod/check.sh" >/dev/null 2>&1 && step contrôles OK "répertoires, propriétaires, secrets, espace" || { "$REPO_ROOT/scripts/prod/check.sh" 2>&1 | grep KO | tr '\n' ' ' | { read -r l; step contrôles KO "$l"; }; finish || true; exit 1; }
syn verify-db --db "$SYNDIC_BUSINESS_DATA_DIR/state/syndic.db" >/dev/null 2>&1 && step base_sqlite OK "intégrité et version de schéma compatibles" \
  || { [[ -f "$SYNDIC_BUSINESS_DATA_DIR/state/syndic.db" ]] && abort base_sqlite "base invalide ou plus récente que ce code" || step base_sqlite WARN "aucune base dans la sauvegarde"; }
# 9. Lancement, 10. vérifications
if "$REPO_ROOT/scripts/prod/run.sh" >/dev/null 2>&1; then step conteneur OK "$SYNDIC_CONTAINER_NAME sain (migrations appliquées au démarrage)"; else abort conteneur "ne devient pas sain (make logs)"; fi
v="$(docker exec "$SYNDIC_CONTAINER_NAME" hermes --version 2>/dev/null | head -1)" || true; [[ -n "$v" ]] && step hermes OK "$v" || step hermes WARN "version non lue"
doc="$(docker exec "$SYNDIC_CONTAINER_NAME" syndic doctor 2>/dev/null || true)"
echo "$doc" | python3 -c '
import json,sys
try: d=json.load(sys.stdin)
except Exception: print("doctor|WARN|doctor sans réponse"); sys.exit()
for c in d["checks"]:
    st={"OK":"OK","NOT_VERIFIED":"WARN"}.get(c["status"],"WARN" if c["check"] in ("drive","gmail") else "KO")
    print(f"{c[\"check\"]}|{st}|{c[\"detail\"]}")' | while IFS='|' read -r n s d; do steps+=("$n|$s|$d"); log "[$s] $n : $d"; [[ "$s" == KO ]] && overall=KO || { [[ "$s" == WARN && "$overall" == OK ]] && overall=PARTIAL; }; done || true
# les modifications de `overall` dans le sous-shell du while sont perdues : on le recalcule depuis les étapes
for s in "${steps[@]}"; do case "$s" in *"|KO|"*) overall=KO;; esac; done
[[ "$overall" == OK ]] && for s in "${steps[@]}"; do case "$s" in *"|WARN|"*) overall=PARTIAL;; esac; done
rc="$(docker exec "$SYNDIC_CONTAINER_NAME" syndic recover 2>&1)" && step reprise OK "contrôle de reprise des tâches exécuté" \
  || step reprise WARN "non exécuté : $(echo "$rc" | tr -d '\n' | cut -c1-200)"
for s in "${steps[@]}"; do case "$s" in *"|WARN|"*) [[ "$overall" == OK ]] && overall=PARTIAL;; esac; done
syn release record --dir "$SYNDIC_RELEASES_DIR" --field event=recover --field status="$([[ $overall == KO ]] && echo KO || echo OK)" --field image="$SYNDIC_IMAGE" \
  --field "backup=$(basename "$src")" --field "git_revision=$have_rev" --field "hermes_version=$HERMES_VERSION" >/dev/null
finish
