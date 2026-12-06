"""Reprise après crash (CLAUDE.md §9). À appeler au démarrage, sous le verrou d'instance.

Principe : le verrou garantit qu'aucune autre instance n'agit ; tout ce qui est IN_PROGRESS est donc orphelin.
Règle d'or : un résultat incertain ne déclenche JAMAIS un renvoi automatique ; il crée une anomalie humaine.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

from syndic.adapters.base import DocumentRepository, MailRepository
from syndic.models import status as S
from syndic.services import db
from syndic.services.state import StateStore


@dataclass
class RecoveryReport:
    schema_version: int = 0
    migrations_applied: list[int] = field(default_factory=list)
    tasks_requeued: list[str] = field(default_factory=list)
    tasks_failed: list[str] = field(default_factory=list)
    outbox_completed: list[str] = field(default_factory=list)
    outbox_requeued: list[str] = field(default_factory=list)
    anomalies: list[str] = field(default_factory=list)
    emails_discovered: list[str] = field(default_factory=list)
    emails_requeued: list[str] = field(default_factory=list)


def _anomaly(state: StateStore, key: str, title: str, detail: str, report: RecoveryReport, now) -> None:
    state.create_task(f"anomaly:{key}", title, kind="ANOMALY", detail=detail, priority=10,
                      source_type="outbox", source_ref=key, status=S.WAITING_APPROVAL, now=now)
    report.anomalies.append(key)


def recover(state: StateStore, mail: MailRepository, docs: DocumentRepository,
            now: datetime | None = None, discover_emails: bool = True) -> RecoveryReport:
    conn, rep = state.conn, RecoveryReport()
    db.integrity_check(conn)                                         # 1. intégrité
    rep.migrations_applied = db.migrate(conn)                        # 2. migrations compatibles
    rep.schema_version = db.current_version(conn)

    # 3. tâches laissées IN_PROGRESS -> relançables (ou FAILED si trop de tentatives)
    for t in conn.execute("SELECT * FROM tasks WHERE status='IN_PROGRESS'").fetchall():
        new = S.RETRYABLE_ERROR if t["attempts"] < state.max_attempts else S.FAILED
        with state.tx():
            conn.execute("UPDATE tasks SET status=?, lease_owner=NULL, lease_expires_at=NULL,"
                         " last_error='interrompue (reprise après arrêt)' WHERE id=?", (new, t["id"]))
            state.audit("recovery.task", subject=str(t["id"]), details={"status": new}, now=now)
        (rep.tasks_requeued if new == S.RETRYABLE_ERROR else rep.tasks_failed).append(t["idempotency_key"])

    # 4. opérations externes dont le résultat est incertain
    for ob in conn.execute("SELECT * FROM outbox WHERE status='IN_PROGRESS'").fetchall():
        key, payload = ob["idempotency_key"], json.loads(ob["payload"])
        back = S.WAITING_APPROVAL if ob["requires_approval"] else S.NEW   # 7. l'engageant redemande validation
        found: str | None = None
        authoritative = True
        if ob["kind"] == "gmail_draft":
            d = mail.find_draft(ob["correlation_id"].removeprefix("send-"))
            found = d.draft_id if d else None
        elif ob["kind"] == "gmail_send":
            found = mail.find_sent(payload["draft_correlation_id"])
            authoritative = mail.sent_lookup_is_authoritative
        elif ob["kind"] == "drive_write":
            sha = payload.get("sha256")
            found = payload["path"] if docs.exists(payload["path"]) and (
                sha is None or docs.get_metadata(payload["path"]).sha256 == sha) else None
        else:
            authoritative = False
        if found:
            state.outbox_confirm(key, found, now=now); rep.outbox_completed.append(key)
        elif authoritative:
            state.outbox_set_status(key, back, "interrompue avant l'action externe (vérifié)", now=now)
            rep.outbox_requeued.append(key)
        else:
            state.outbox_set_status(key, S.WAITING_EXTERNAL, "résultat incertain", now=now)
            _anomaly(state, key, f"Vérifier manuellement : {ob['kind']} {key}",
                     "Le résultat de l'action externe ne peut pas être établi ; ne pas renvoyer sans contrôle.", rep, now)

    # 5. événements Gmail : reprise des interrompus, découverte des nouveaux
    for e in conn.execute("SELECT gmail_message_id FROM email_events WHERE status IN ('IN_PROGRESS','RETRYABLE_ERROR')").fetchall():
        state.set_email_event_status(e["gmail_message_id"], S.NEW, error="repris après arrêt", now=now)
        rep.emails_requeued.append(e["gmail_message_id"])
    if discover_emails:
        for m in mail.list_messages():
            _, created = state.record_email_event(m.message_id, m.thread_id, m.date, now=now)
            if created:
                rep.emails_discovered.append(m.message_id)

    with state.tx():
        state.audit("recovery.done", details={k: v for k, v in rep.__dict__.items()}, now=now)
    return rep
