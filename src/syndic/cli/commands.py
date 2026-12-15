"""Commandes déterministes appelées par les skills. Sortie : JSON sur stdout ; erreurs : JSON sur stderr, code 1."""
from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from syndic.services import accounting as acc
from syndic.services import config as cfgmod
from syndic.services import db
from syndic.services.recovery import recover
from syndic.services.search import search_documents
from syndic.services.state import StateStore
from syndic.workflows import assembly as asm
from syndic.services import assembly as asmsvc
from syndic.workflows.ingest_email import ingest_message_tracked
from syndic.workflows.notices import prepare_notices
from syndic.workflows.poll import run_poll
from syndic.workflows.outbound import create_reply_draft, send_draft

AG_DIR = "02_ASSEMBLEES_GENERALES"
VALIDATION_DIR = "05_HERMES/DOCUMENTS_A_VALIDER"


class CliError(Exception):
    pass


def _rows(rows) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


class Ctx:
    """Contexte d'exécution. DEV uniquement : adaptateurs locaux ; aucun module réseau n'est utilisé."""

    def __init__(self, data_dir: Path):
        self.mode = os.environ.get("SYNDIC_MODE", "DEV")
        self.data_dir = data_dir
        self._docs = self._mail = None
        self._lock = None
        self._state: StateStore | None = None

    def _adapters(self):
        if self._docs is None:
            from syndic.adapters.factory import AdapterError, build
            drive = None
            if self.mode == "PROD_SAFE":
                try:
                    drive = cfgmod.load("DRIVE.json", self.mode)
                except cfgmod.ConfigError as e:
                    raise CliError(str(e)) from e
            try:
                self._docs, self._mail = build(self.mode, self.data_dir, drive)
            except AdapterError as e:
                raise CliError(str(e)) from e

    @property
    def docs(self):
        self._adapters(); return self._docs

    @property
    def mail(self):
        self._adapters(); return self._mail

    def config(self) -> tuple[dict, dict]:
        return cfgmod.load("COPROPRIETE.json", self.mode), cfgmod.load("CONFIG.json", self.mode)

    def state(self) -> StateStore:
        if self._state is None:
            (self.data_dir / "state").mkdir(parents=True, exist_ok=True)
            self._lock = db.InstanceLock(self.data_dir / "state" / "syndic.lock", timeout=15).acquire()
            conn = db.connect(self.data_dir / "state" / "syndic.db")
            db.migrate(conn)
            self._state = StateStore(conn)
        return self._state

    def close(self):
        if self._lock:
            self._lock.release()


def _usable_config(ctx: Ctx) -> tuple[dict, dict]:
    copro, cfg = ctx.config()
    probs = cfgmod.problems(copro, cfg)
    if probs:
        raise CliError("configuration incomplète : " + " ; ".join(probs))
    return copro, cfg


# ---------------------------------------------------------------- système
def init_db(ctx, a):
    (ctx.data_dir / "state").mkdir(parents=True, exist_ok=True)
    conn = db.connect(ctx.data_dir / "state" / "syndic.db")
    return {"migrations_applied": db.migrate(conn), "version": db.current_version(conn)}
def do_recover(ctx, a): return recover(ctx.state(), ctx.mail, ctx.docs).__dict__
def poll(ctx, a):
    """Cycle périodique (cron Hermes, sans LLM). `--quiet-if-idle` : aucune sortie s'il n'y a rien à signaler."""
    try:
        _, cfg = ctx.config(); pc = cfg.get("polling") or {}
    except Exception:  # noqa: BLE001 — la configuration absente ne doit pas bloquer la reprise
        pc = {}
    mail = docs = err = None
    try:
        mail, docs = ctx.mail, ctx.docs
    except Exception as e:  # noqa: BLE001
        err = str(e)[:200]
    rep = run_poll(ctx.state(), mail, docs, query=pc.get("email_query"), max_messages=int(pc.get("max_messages", 50)),
                   adapters_error=err)
    return rep if (rep["attention"] or not a.quiet_if_idle) else None


def backup_cloud(ctx, a):
    """Sauvegarde chiffrée de l'état vers Drive (ADR 0010). Cron Hermes quotidien, sans LLM. Échec : anomalie + code 1."""
    from syndic.services import cloud_backup as cb
    try:
        _, cfg = ctx.config()
    except cfgmod.ConfigError:
        cfg = {}
    sc = cfg.get("sauvegarde_cloud") or {}
    if not sc.get("actif", True):
        return None if a.quiet_if_ok else {"status": "DISABLED"}
    cert = Path(os.environ.get("SYNDIC_BACKUP_CERT") or cb.DEFAULT_CERT)
    if ctx.mode == "DEV" and not cert.is_file():       # DEV sans certificat : pas d'erreur (aucune donnée réelle à protéger)
        return None if a.quiet_if_ok else {"status": "SKIPPED", "reason": f"certificat absent ({cert})"}
    cfg_dir = os.environ.get("SYNDIC_CONFIG_DIR")
    try:
        rep = cb.run(ctx.state(), ctx.docs, cert=cert, config_dir=Path(cfg_dir) if cfg_dir else None,
                     keep=int(sc.get("generations", cb.DEFAULT_KEEP)))
    except cb.CloudBackupError as e:
        raise CliError(str(e)) from e
    return None if (a.quiet_if_ok and rep["status"] == "ALREADY_DONE") else rep


def status(ctx, a):
    s = ctx.state(); db.integrity_check(s.conn)
    return {"version": db.current_version(s.conn), "mode": ctx.mode,
            "tasks": {r["status"]: r["n"] for r in s.conn.execute("SELECT status, COUNT(*) n FROM tasks GROUP BY status")}}


def backup_db(ctx, a):
    """Copie cohérente (API de sauvegarde SQLite, compatible WAL) d'une base vers un nouveau fichier, puis contrôle d'intégrité."""
    src = db.connect(a.db)
    try:
        db.backup_database(src, Path(a.dest))
    finally:
        src.close()
    return {"dest": a.dest, "ok": True}
def verify_db(ctx, a):
    """Contrôle un fichier SQLite (intégrité) ; pour la base syndic, vérifie aussi que le schéma n'est pas plus récent que le code."""
    import sqlite3
    c = sqlite3.connect(f"file:{a.db}?mode=ro&immutable=1", uri=True); c.row_factory = sqlite3.Row
    try:
        rows = [r[0] for r in c.execute("PRAGMA integrity_check")]
        if rows != ["ok"]: raise CliError(f"intégrité SQLite compromise : {rows[:3]}")
        has = c.execute("SELECT 1 FROM sqlite_master WHERE name='schema_migrations'").fetchone()
        v = c.execute("SELECT COALESCE(MAX(version),0) FROM schema_migrations").fetchone()[0] if has else None
    finally:
        c.close()
    known = len(db._available(db.MIGRATIONS_DIR))
    if v is not None and v > known: raise CliError(f"schéma {v} plus récent que le code ({known}) : utiliser une image plus récente")
    return {"ok": True, "schema_version": v, "code_version": known}
def bk_manifest(ctx, a):
    from syndic.services import backup
    meta = {k: v for k, v in (("git_revision", a.git_revision), ("image", a.image), ("hermes_version", a.hermes_version),
                              ("hermes_digest", a.hermes_digest), ("cert_sha256", a.cert_sha256), ("label", a.label), ("architecture", a.arch),
                              ("schema_version", a.schema_version and int(a.schema_version))) if v}
    return backup.write_manifest(Path(a.dir), meta)
def bk_verify(ctx, a):
    from syndic.services import backup
    p = backup.verify_manifest(Path(a.dir))
    if p: raise CliError("sauvegarde altérée : " + " ; ".join(p))
    return {"ok": True, "dir": a.dir}
def bk_prune(ctx, a):
    from syndic.services import backup
    return {"removed": backup.prune(Path(a.root), int(a.keep))}
def bk_resolve(ctx, a):
    from syndic.services import backup
    try: return {"path": str(backup.resolve_backup(Path(a.root), a.ref))}
    except backup.BackupError as e: raise CliError(str(e)) from e
def release_record(ctx, a):
    from syndic.services import backup
    rec = dict(kv.split("=", 1) for kv in a.field)
    return {"written": str(backup.record_release(Path(a.dir), rec))}
def doctor(ctx, a):
    """Contrôles de bout en bout (lecture seule). Les appels LLM ne sont pas testés : statut NOT_VERIFIED."""
    checks = []
    def chk(name, fn):
        try: checks.append({"check": name, "status": "OK", "detail": fn()})
        except Exception as e: checks.append({"check": name, "status": "KO", "detail": f"{type(e).__name__}: {str(e)[:200]}"})
    chk("configuration", lambda: (lambda p: (_ for _ in ()).throw(CliError("; ".join(p))) if p else "exploitable")(cfgmod.problems(*ctx.config())))
    chk("base_sqlite", lambda: health(ctx, a))
    chk("drive", lambda: f"{len(ctx.docs.list_files('05_HERMES', {'recursive': False}))} élément(s) lisibles dans 05_HERMES")
    chk("gmail", lambda: f"{len(ctx.mail.list_messages())} message(s) lisibles")
    checks.append({"check": "llm", "status": "NOT_VERIFIED", "detail": "aucun appel au modèle n'est effectué par `doctor`"})
    return {"mode": ctx.mode, "ok": all(c["status"] in ("OK", "NOT_VERIFIED") for c in checks), "checks": checks}


def health(ctx, a):
    """Sonde de santé : lecture seule, sans verrou, sans création de fichier (utilisable par HEALTHCHECK)."""
    import sqlite3
    probs = []
    p = ctx.data_dir / "state" / "syndic.db"
    expected = len(db._available(db.MIGRATIONS_DIR))
    if not p.exists():
        probs.append("base absente (syndic init-db)")
    else:
        try:
            c = sqlite3.connect(f"file:{p}?mode=ro&immutable=1", uri=True)
            v = c.execute("SELECT COALESCE(MAX(version),0) FROM schema_migrations").fetchone()[0]
            if v != expected: probs.append(f"schéma en version {v}, attendu {expected}")
        except sqlite3.Error as e:
            probs.append(f"base illisible : {e}")
    skills = Path(os.environ.get("SYNDIC_SKILLS_DIR", Path(__file__).resolve().parents[3] / "skills"))
    if len(list(skills.glob("copro-*/SKILL.md"))) != 6: probs.append("skills copro-* absentes")
    if probs: raise CliError("; ".join(probs))
    return {"ok": True, "mode": ctx.mode, "schema": expected}


# ---------------------------------------------------------------- admin
def admin_show(ctx, a):
    copro, cfg = ctx.config()
    return {"copropriete": copro, "config": cfg, "problems": cfgmod.problems(copro, cfg)}
def admin_validate(ctx, a):
    p = cfgmod.problems(*ctx.config()); return {"ok": not p, "problems": p}


# ---------------------------------------------------------------- comptabilité
def acc_prepare(ctx, a):
    copro, cfg = _usable_config(ctx)
    total = acc.parse_amount_cents(a.amount)
    calc = acc.call_for_funds(total, copro, cfg, a.type)
    key = f"call:{a.type or 'courant'}:{a.period}:{total}"
    op, created = ctx.state().upsert_operation(key, "appel_de_fonds", {**calc, "label": a.label, "period": a.period, "type": a.type})
    if not created and json.loads(op["payload"]).get("shares_cents") != calc["shares_cents"]:
        raise CliError(f"{key} existe avec une autre répartition (configuration modifiée ?) : annulation humaine requise")
    return {"operation": key, "status": op["status"], "created": created, **calc,
            "next": "VALIDATION HUMAINE REQUISE avant toute notification ; rien n'a été envoyé."}
def acc_show(ctx, a):
    op = ctx.state().get_operation(a.key)
    if op is None: raise CliError(f"opération introuvable : {a.key}")
    return {**dict(op), "payload": json.loads(op["payload"]), "result": json.loads(op["result"]) if op["result"] else None}
def acc_reconcile(ctx, a):
    s = ctx.state(); op = s.get_operation(a.key)
    if op is None: raise CliError(f"opération introuvable : {a.key}")
    payments = json.loads(Path(a.payments).read_text("utf-8"))
    res = acc.reconcile(json.loads(op["payload"])["shares_cents"], payments)
    s.set_operation_result(a.key, res)
    for lot, v in res["lots"].items():
        if v["status"] in ("PARTIAL", "UNPAID", "OVERPAID"):
            s.create_task(f"reconcile:{a.key}:{lot}:{v['received_cents']}",
                          f"{lot} : règlement {v['status']} (solde {acc.fmt(v['balance_cents'])} €)", kind="FOLLOWUP",
                          priority=2, source_type="operation", source_ref=a.key)
    return res
def acc_notices(ctx, a):
    copro, _ = _usable_config(ctx)
    return prepare_notices(ctx.state(), ctx.mail, a.key, copro, a.label, a.due)


# ---------------------------------------------------------------- AG / documents
def ag_search(ctx, a): return search_documents(ctx.docs, AG_DIR, a.query)
def _day(v: str | None) -> date:
    return date.fromisoformat(v) if v else date.today()
def ag_create(ctx, a):
    _, cfg = _usable_config(ctx); return asm.create(ctx.state(), cfg, a.date, a.place, a.kind.upper())
def ag_show(ctx, a): return asm.show(ctx.state(), a.key)
def ag_agenda_add(ctx, a):
    _, cfg = _usable_config(ctx)
    return asm.add_item(ctx.state(), cfg, a.key, a.title, a.description, a.majority, int(a.position) if a.position else None)
def ag_convocations(ctx, a):
    copro, cfg = _usable_config(ctx)
    return asm.prepare_convocations(ctx.state(), ctx.mail, copro, cfg, a.key, _day(a.as_of), a.even_if_late)
def ag_mark_convoked(ctx, a):
    _, cfg = _usable_config(ctx); return asm.mark_convoked(ctx.state(), cfg, a.key, a.on, a.approved_by)
def ag_open(ctx, a): return asm.open_session(ctx.state(), a.key, a.approved_by)
def ag_attendance(ctx, a):
    copro, _ = _usable_config(ctx)
    return asm.record_attendance(ctx.state(), copro, a.key, a.lot, a.mode, a.attendee, a.recorded_by)
def ag_vote(ctx, a):
    votes = {}
    for part in a.votes.split(","):
        lot, _, v = part.partition("=")
        if not v: raise CliError("--votes attend LOT-1=pour,LOT-2=contre,...")
        votes[lot.strip()] = v.strip()
    return asm.record_votes(ctx.state(), a.key, int(a.item), votes, a.recorded_by)
def ag_tally(ctx, a):
    copro, cfg = _usable_config(ctx); return asm.tally(ctx.state(), copro, cfg, a.key, int(a.item))
def ag_close(ctx, a):
    copro, cfg = _usable_config(ctx); return asm.close_session(ctx.state(), copro, cfg, a.key, a.approved_by)
def ag_minutes(ctx, a):
    copro, cfg = _usable_config(ctx); return asm.make_minutes(ctx.state(), ctx.docs, copro, cfg, a.key)
def ag_validate_minutes(ctx, a): return asm.validate_minutes(ctx.state(), ctx.docs, a.key, a.approved_by)
def doc_search(ctx, a):
    if a.sha256: return {"hits": [m.path for m in ctx.docs.search("", {"sha256": a.sha256})]}
    return search_documents(ctx.docs, a.folder or ".", a.query or "")
def doc_to_validate(ctx, a):
    return {"documents": [{"path": m.path, "reason": m.custom.get("classification_reason"),
                           "source_message": m.custom.get("gmail_message_id")} for m in ctx.docs.list_files(VALIDATION_DIR, {"recursive": True})]}
CLASSIFY_ROOTS = ("01_ADMINISTRATION", "02_ASSEMBLEES_GENERALES", "03_COMPTABILITE", "04_TRAVAUX_CONTRATS")
def doc_classify(ctx, a):
    """Classe une pièce de la zone de validation vers un dossier métier, sur décision humaine nommée."""
    if not a.approved_by.strip():
        raise CliError("--approved-by : nom de l'administrateur qui valide le classement (obligatoire)")
    if Path(a.path).parent.as_posix() != VALIDATION_DIR:
        raise CliError(f"seules les pièces directement dans {VALIDATION_DIR}/ peuvent être classées")
    folder = a.folder.strip("/")
    if ".." in Path(folder).parts or folder.split("/")[0] not in CLASSIFY_ROOTS:
        raise CliError(f"dossier de destination invalide : doit commencer par {', '.join(CLASSIFY_ROOTS)}")
    meta = ctx.docs.get_metadata(a.path)
    dest = f"{folder}/{Path(a.path).name}"
    if ctx.docs.exists(dest):
        raise CliError(f"destination existante, rien n'est écrasé : {dest}")
    state = ctx.state()
    ctx.docs.move_file(a.path, dest)  # les dossiers manquants sont créés par l'adaptateur
    state.relocate_document(meta.sha256, dest, a.type, a.approved_by)
    return {"from": a.path, "to": dest, "approved_by": a.approved_by}
def doc_metadata(ctx, a):
    m = ctx.docs.get_metadata(a.path); return {"path": m.path, "size": m.size, "sha256": m.sha256, "custom": m.custom}


# ---------------------------------------------------------------- emails
def _msg(m, body=False):
    d = {"id": m.message_id, "thread": m.thread_id, "from": m.sender, "subject": m.subject, "date": m.date.isoformat(),
         "labels": list(m.labels), "attachments": [x.filename for x in m.attachments]}
    if body: d["body"] = m.body
    return d
def em_list(ctx, a): return {"messages": [_msg(m) for m in ctx.mail.list_messages(a.query, a.label)]}
def em_show(ctx, a): return _msg(ctx.mail.get_message(a.id), body=True)
def em_ingest(ctx, a):
    res = ingest_message_tracked(ctx.state(), ctx.mail, ctx.docs, a.id, a.dossier)
    return {"message": a.id, "attachments": [r.__dict__ for r in res]}
def em_draft(ctx, a):
    body = Path(a.body_file).read_text("utf-8") if a.body_file else a.body
    if not body: raise CliError("--body ou --body-file requis")
    d = create_reply_draft(ctx.state(), ctx.mail, a.id, body)
    return {"draft_id": d.draft_id, "correlation_id": d.correlation_id, "to": list(d.to), "subject": d.subject, "sent": False}
def em_send(ctx, a):
    if ctx.mode != "DEV":
        raise CliError("envoi désactivé hors DEV : le brouillon est envoyé par un humain")
    return {"sent_id": send_draft(ctx.state(), ctx.mail, a.correlation, a.approved_by), "approved_by": a.approved_by}


# ---------------------------------------------------------------- suivi
def _t(rows): return [{k: r[k] for k in ("idempotency_key", "kind", "title", "status", "priority", "due_date", "detail")} for r in rows]
def fu_list(ctx, a): return {"tasks": _t(ctx.state().list_tasks())}
def fu_overdue(ctx, a): return {"tasks": _t(ctx.state().list_tasks(overdue_before=date.today().isoformat()))}
def fu_anomalies(ctx, a): return {"tasks": _t(ctx.state().list_tasks(kinds=("ANOMALY",)))}
def fu_complete(ctx, a):
    ctx.state().complete_followup(a.key, a.by); return {"completed": a.key, "by": a.by}
