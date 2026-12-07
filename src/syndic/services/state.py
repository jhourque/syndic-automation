"""Persistance de l'état opérationnel : idempotence, tâches avec bail, outbox, approbations, audit.

Toutes les écritures passent par `tx()` (BEGIN IMMEDIATE) ; l'horloge est injectée (`now`) pour les tests.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from syndic.models import status as S


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ApprovalRequired(PermissionError):
    pass


class StateStore:
    def __init__(self, conn: sqlite3.Connection, max_attempts: int = 5):
        self.conn = conn
        self.max_attempts = max_attempts

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    # -- audit (append-only) ----------------------------------------
    def audit(self, event: str, actor: str = "system", subject: str | None = None,
              details: dict[str, Any] | None = None, now: datetime | None = None) -> None:
        self.conn.execute("INSERT INTO audit_log(at,actor,event,subject,details) VALUES(?,?,?,?,?)",
                          (_iso(now or _now()), actor, event, subject, json.dumps(details or {}, ensure_ascii=False)))

    # -- événements email -------------------------------------------
    def record_email_event(self, message_id: str, thread_id: str, received_at: datetime | None = None,
                           now: datetime | None = None) -> tuple[sqlite3.Row, bool]:
        """Idempotent : un message Gmail = un seul événement. Renvoie (ligne, créé?)."""
        t = _iso(now or _now())
        with self.tx():
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO email_events(gmail_message_id,gmail_thread_id,received_at,created_at,updated_at)"
                " VALUES(?,?,?,?,?)", (message_id, thread_id, _iso(received_at) if received_at else None, t, t))
            created = cur.rowcount == 1
            if created:
                self.audit("email_event.discovered", subject=message_id, now=now)
        return self.get_email_event(message_id), created

    def get_email_event(self, message_id: str) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM email_events WHERE gmail_message_id=?", (message_id,)).fetchone()

    def set_email_event_status(self, message_id: str, status: str, category: str | None = None,
                               summary: str | None = None, error: str | None = None,
                               now: datetime | None = None) -> None:
        with self.tx():
            self.conn.execute(
                "UPDATE email_events SET status=?, category=COALESCE(?,category), summary=COALESCE(?,summary),"
                " last_error=?, attempts=attempts+(?='IN_PROGRESS'), updated_at=? WHERE gmail_message_id=?",
                (status, category, summary, error, status, _iso(now or _now()), message_id))
            self.audit("email_event.status", subject=message_id, details={"status": status}, now=now)

    # -- tâches -----------------------------------------------------
    def create_task(self, key: str, title: str, kind: str = "FOLLOWUP", detail: str | None = None,
                    priority: int = 0, due_date: str | None = None, source_type: str | None = None,
                    source_ref: str | None = None, status: str = S.NEW, now: datetime | None = None) -> sqlite3.Row:
        """Idempotent par `key` : recréer la même tâche ne produit rien."""
        t = _iso(now or _now())
        with self.tx():
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO tasks(idempotency_key,kind,title,detail,status,priority,due_date,source_type,"
                "source_ref,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (key, kind, title, detail, status, priority, due_date, source_type, source_ref, t, t))
            if cur.rowcount == 1:
                self.audit("task.created", subject=key, details={"kind": kind, "title": title}, now=now)
        return self.get_task(key)

    def get_task(self, key: str) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM tasks WHERE idempotency_key=?", (key,)).fetchone()

    def claim_task(self, owner: str, lease_seconds: int = 300, kinds: tuple[str, ...] = ("PROCESSING",),
                   now: datetime | None = None) -> sqlite3.Row | None:
        """Prend atomiquement une tâche relançable (NEW, RETRYABLE_ERROR, ou bail expiré) et pose un bail."""
        now = now or _now()
        marks = ",".join("?" * len(kinds))
        with self.tx():
            row = self.conn.execute(
                f"SELECT id FROM tasks WHERE kind IN ({marks}) AND (status IN ('NEW','RETRYABLE_ERROR') OR "
                "(status='IN_PROGRESS' AND lease_expires_at < ?)) ORDER BY priority DESC, id LIMIT 1",
                (*kinds, _iso(now))).fetchone()
            if row is None:
                return None
            self.conn.execute(
                "UPDATE tasks SET status='IN_PROGRESS', lease_owner=?, lease_expires_at=?, attempts=attempts+1,"
                " updated_at=? WHERE id=?", (owner, _iso(now + timedelta(seconds=lease_seconds)), _iso(now), row["id"]))
            self.audit("task.claimed", actor=owner, subject=str(row["id"]), now=now)
        return self.conn.execute("SELECT * FROM tasks WHERE id=?", (row["id"],)).fetchone()

    def finish_task(self, task_id: int, owner: str, ok: bool = True, error: str | None = None,
                    retryable: bool = True, now: datetime | None = None) -> str:
        """Clôture une tâche détenue par `owner`. Un bail perdu (autre propriétaire) est refusé."""
        now = now or _now()
        with self.tx():
            t = self.conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if t is None or t["status"] != S.IN_PROGRESS or t["lease_owner"] != owner:
                raise PermissionError(f"tâche {task_id} non détenue par {owner}")
            if ok:
                new = S.COMPLETED
            elif retryable and t["attempts"] < self.max_attempts:
                new = S.RETRYABLE_ERROR
            else:
                new = S.FAILED
            self.conn.execute("UPDATE tasks SET status=?, last_error=?, lease_owner=NULL, lease_expires_at=NULL,"
                              " updated_at=? WHERE id=?", (new, error, _iso(now), task_id))
            self.audit("task.finished", actor=owner, subject=str(task_id), details={"status": new}, now=now)
        return new

    # -- documents --------------------------------------------------
    def register_document(self, drive_file_id: str, path: str, sha256: str, doc_type: str | None,
                          source_message_id: str | None, status: str = S.COMPLETED,
                          now: datetime | None = None) -> bool:
        """Idempotent par SHA-256. Renvoie True si la référence est nouvelle."""
        with self.tx():
            ev = self.conn.execute("SELECT id FROM email_events WHERE gmail_message_id=?", (source_message_id,)).fetchone()
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO documents(drive_file_id,path,sha256,doc_type,source_message_id,email_event_id,"
                "status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (drive_file_id, path, sha256, doc_type, source_message_id, ev["id"] if ev else None, status,
                 _iso(now or _now())))
            if cur.rowcount == 1:
                self.audit("document.registered", subject=path, details={"sha256": sha256}, now=now)
            return cur.rowcount == 1

    def relocate_document(self, sha256: str, new_path: str, doc_type: str | None, actor: str,
                          now: datetime | None = None) -> None:
        """Classement validé par un humain nommé : met à jour la référence et clôt la tâche `validate-doc`."""
        if not actor or not actor.strip():
            raise ValueError("validation anonyme refusée")
        with self.tx():
            cur = self.conn.execute("UPDATE documents SET path=?, drive_file_id=?, doc_type=? WHERE sha256=?",
                                    (new_path, new_path, doc_type, sha256))
            if cur.rowcount != 1:
                raise KeyError(f"document inconnu (sha256 {sha256[:12]}…)")
            self.audit("document.classified", actor=actor, subject=new_path, details={"sha256": sha256}, now=now)
        t = self.get_task(f"validate-doc:{sha256}")
        if t is not None and t["status"] != S.COMPLETED:
            self.complete_followup(f"validate-doc:{sha256}", actor, now=now)

    # -- checkpoints ------------------------------------------------
    def set_checkpoint(self, workflow: str, key: str, state: dict[str, Any], now: datetime | None = None) -> None:
        with self.tx():
            self.conn.execute(
                "INSERT INTO checkpoints(workflow,key,state,updated_at) VALUES(?,?,?,?)"
                " ON CONFLICT(workflow,key) DO UPDATE SET state=excluded.state, updated_at=excluded.updated_at",
                (workflow, key, json.dumps(state), _iso(now or _now())))

    def get_checkpoint(self, workflow: str, key: str) -> dict[str, Any] | None:
        r = self.conn.execute("SELECT state FROM checkpoints WHERE workflow=? AND key=?", (workflow, key)).fetchone()
        return json.loads(r["state"]) if r else None

    # -- outbox et approbations (§8.4) ------------------------------
    def outbox_enqueue(self, key: str, kind: str, payload: dict[str, Any], correlation_id: str,
                       requires_approval: bool = False, now: datetime | None = None) -> sqlite3.Row:
        """Enregistre l'intention AVANT l'appel externe. Idempotent par `key`."""
        t = _iso(now or _now())
        status = S.WAITING_APPROVAL if requires_approval else S.NEW
        with self.tx():
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO outbox(idempotency_key,correlation_id,kind,payload,requires_approval,status,"
                "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                (key, correlation_id, kind, json.dumps(payload), int(requires_approval), status, t, t))
            if cur.rowcount == 1:
                self.audit("outbox.enqueued", subject=key, details={"kind": kind}, now=now)
        return self.get_outbox(key)

    def get_outbox(self, key: str) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM outbox WHERE idempotency_key=?", (key,)).fetchone()

    def record_approval(self, key: str, approved_by: str, scope: str, approve: bool = True,
                        now: datetime | None = None) -> None:
        """Enregistre une décision humaine ; une approbation fait passer WAITING_APPROVAL -> NEW."""
        if not approved_by or not approved_by.strip():
            raise ValueError("approbation anonyme refusée")
        t = _iso(now or _now())
        with self.tx():
            ob = self.get_outbox(key)
            if ob is None:
                raise KeyError(key)
            self.conn.execute("INSERT INTO approvals(outbox_id,scope,decision,approved_by,approved_at) VALUES(?,?,?,?,?)",
                              (ob["id"], scope, "APPROVED" if approve else "REJECTED", approved_by, t))
            if ob["status"] == S.WAITING_APPROVAL:
                self.conn.execute("UPDATE outbox SET status=?, updated_at=? WHERE id=?",
                                  (S.NEW if approve else S.CANCELLED, t, ob["id"]))
            self.audit("approval.recorded", actor=approved_by, subject=key,
                       details={"scope": scope, "approved": approve}, now=now)

    def outbox_begin(self, key: str, now: datetime | None = None) -> None:
        """Passe l'action en IN_PROGRESS avant l'appel externe. Refuse si approbation requise et absente."""
        t = _iso(now or _now())
        with self.tx():
            ob = self.get_outbox(key)
            if ob["requires_approval"] and not self.conn.execute(
                    "SELECT 1 FROM approvals WHERE outbox_id=? AND decision='APPROVED'", (ob["id"],)).fetchone():
                raise ApprovalRequired(f"validation humaine requise pour {key}")
            if ob["status"] != S.NEW:
                raise RuntimeError(f"outbox {key} en statut {ob['status']}, attendu NEW")
            self.conn.execute("UPDATE outbox SET status='IN_PROGRESS', started_at=?, updated_at=? WHERE id=?",
                              (t, t, ob["id"]))
            self.audit("outbox.begin", subject=key, now=now)

    def outbox_confirm(self, key: str, external_id: str, now: datetime | None = None) -> None:
        with self.tx():
            self.conn.execute("UPDATE outbox SET status='COMPLETED', external_id=?, last_error=NULL, updated_at=?"
                              " WHERE idempotency_key=?", (external_id, _iso(now or _now()), key))
            self.audit("outbox.completed", subject=key, details={"external_id": external_id}, now=now)

    def outbox_set_status(self, key: str, status: str, error: str | None = None, now: datetime | None = None) -> None:
        with self.tx():
            self.conn.execute("UPDATE outbox SET status=?, last_error=?, updated_at=? WHERE idempotency_key=?",
                              (status, error, _iso(now or _now()), key))
            self.audit("outbox.status", subject=key, details={"status": status, "error": error}, now=now)

    # -- opérations métier ------------------------------------------
    def upsert_operation(self, key: str, kind: str, payload: dict[str, Any], status: str = S.WAITING_APPROVAL,
                         now: datetime | None = None) -> tuple[sqlite3.Row, bool]:
        """Idempotent par `key`. Renvoie (ligne, créée?). Ne modifie jamais une opération existante."""
        t = _iso(now or _now())
        with self.tx():
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO operations(idempotency_key,kind,status,payload,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?)", (key, kind, status, json.dumps(payload, sort_keys=True), t, t))
            if cur.rowcount == 1:
                self.audit("operation.prepared", subject=key, details={"kind": kind, "status": status}, now=now)
        return self.get_operation(key), cur.rowcount == 1

    def get_operation(self, key: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM operations WHERE idempotency_key=?", (key,)).fetchone()

    def set_operation_result(self, key: str, result: dict[str, Any], now: datetime | None = None) -> None:
        with self.tx():
            self.conn.execute("UPDATE operations SET result=?, updated_at=? WHERE idempotency_key=?",
                              (json.dumps(result, sort_keys=True), _iso(now or _now()), key))
            self.audit("operation.result", subject=key, now=now)

    # -- suivi ------------------------------------------------------
    def list_tasks(self, kinds: tuple[str, ...] = ("FOLLOWUP", "ANOMALY"), open_only: bool = True,
                   overdue_before: str | None = None) -> list[sqlite3.Row]:
        marks = ",".join("?" * len(kinds))
        sql = f"SELECT * FROM tasks WHERE kind IN ({marks})"
        args: list[Any] = list(kinds)
        if open_only:
            sql += " AND status NOT IN ('COMPLETED','CANCELLED','FAILED')"
        if overdue_before:
            sql += " AND due_date IS NOT NULL AND due_date < ?"
            args.append(overdue_before)
        return self.conn.execute(sql + " ORDER BY priority DESC, due_date IS NULL, due_date, id", args).fetchall()

    def complete_followup(self, key: str, actor: str, now: datetime | None = None) -> None:
        """Clôture une tâche de suivi/anomalie par un humain nommé. Les tâches PROCESSING sont exclues."""
        if not actor or not actor.strip():
            raise ValueError("acteur obligatoire")
        with self.tx():
            t = self.get_task(key)
            if t is None or t["kind"] == "PROCESSING":
                raise KeyError(f"tâche de suivi introuvable : {key}")
            self.conn.execute("UPDATE tasks SET status='COMPLETED', updated_at=? WHERE id=?",
                              (_iso(now or _now()), t["id"]))
            self.audit("task.completed_by_human", actor=actor, subject=key, now=now)
