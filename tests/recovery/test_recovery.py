"""Tests de résilience (CLAUDE.md §15.3) : crash simulé à chaque point sensible, reprise sans doublon."""
import os, subprocess, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from syndic.adapters.gmail_mock import GmailMockAdapter
from syndic.adapters.local_drive import LocalDriveAdapter
from syndic.services import db
from syndic.services.recovery import recover
from syndic.services.state import ApprovalRequired, StateStore
from syndic.workflows.ingest_email import ingest_message_tracked
from syndic.workflows.outbound import create_reply_draft, send_draft

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "gmail"
SRC = Path(__file__).resolve().parents[2] / "src"
T0 = datetime(2026, 5, 1, tzinfo=timezone.utc)
MSG = "msg-0001@fixture"


class Crash(BaseException):
    """Simule l'arrêt brutal du processus (BaseException : aucun `except Exception` ne l'attrape)."""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.r = Path(self.tmp.name)
        (self.r / "gmail" / "fixtures").mkdir(parents=True)
        for f in FIX.iterdir(): (self.r / "gmail" / "fixtures" / f.name).write_bytes(f.read_bytes())
        self.dbp = self.r / "s.db"; self.open()
    def tearDown(self): self.tmp.cleanup()

    def open(self):
        """(Ré)ouvre tout comme après un redémarrage : nouvelle connexion, nouveaux adaptateurs."""
        c = db.connect(self.dbp); db.migrate(c)
        self.state = StateStore(c); self.mail = GmailMockAdapter(self.r / "gmail"); self.docs = LocalDriveAdapter(self.r / "drive")

    def restart(self):
        self.state.conn.close(); self.open()

    def count(self, table, where="1"):
        return self.state.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]

    def sent(self): return list((self.r / "gmail" / "sent").iterdir())
    def drafts(self): return list((self.r / "gmail" / "drafts").iterdir())


class IngestResumeTests(Base):
    def test_tracked_ingest_creates_followup_and_is_idempotent(self):
        ingest_message_tracked(self.state, self.mail, self.docs, MSG, now=T0)
        self.assertEqual(self.state.get_email_event(MSG)["status"], "COMPLETED")
        self.assertEqual((self.count("documents"), self.count("tasks", "kind='FOLLOWUP'")), (1, 1))
        self.assertEqual(ingest_message_tracked(self.state, self.mail, self.docs, MSG, now=T0), [])  # déjà traité
        self.assertEqual((self.count("documents"), self.count("tasks"), self.count("email_events")), (1, 1, 1))

    def test_crash_during_ingest_then_resume_without_double_processing(self):
        with mock.patch.object(StateStore, "create_task", side_effect=Crash):   # après copie + enregistrement document
            with self.assertRaises(Crash): ingest_message_tracked(self.state, self.mail, self.docs, MSG, now=T0)
        self.restart()
        self.assertEqual(self.state.get_email_event(MSG)["status"], "IN_PROGRESS")
        rep = recover(self.state, self.mail, self.docs, now=T0)
        self.assertIn(MSG, rep.emails_requeued)
        ingest_message_tracked(self.state, self.mail, self.docs, MSG, now=T0)
        self.assertEqual(len(self.docs.list_files(".", {"recursive": True})), 1)          # une seule copie
        self.assertEqual((self.count("documents"), self.count("tasks"), self.count("email_events", "status='COMPLETED'")), (1, 1, 1))

    def test_recovery_discovers_new_emails_once(self):
        r1 = recover(self.state, self.mail, self.docs, now=T0); r2 = recover(self.state, self.mail, self.docs, now=T0)
        self.assertEqual((len(r1.emails_discovered), len(r2.emails_discovered)), (3, 0))


class TaskCrashTests(Base):
    def test_hard_kill_of_real_process_mid_task(self):
        self.state.create_task("k", "t", kind="PROCESSING", now=T0); self.state.conn.close()
        code = (f"import os,sys; sys.path.insert(0,{str(SRC)!r});"
                "from syndic.services import db; from syndic.services.state import StateStore;"
                f"s=StateStore(db.connect({str(self.dbp)!r})); t=s.claim_task('proc'); os._exit(9)")
        self.assertEqual(subprocess.run([sys.executable, "-c", code]).returncode, 9)
        self.open()
        self.assertEqual(self.state.get_task("k")["status"], "IN_PROGRESS")          # orpheline, bail posé
        rep = recover(self.state, self.mail, self.docs, now=T0)
        self.assertEqual(rep.tasks_requeued, ["k"])
        t = self.state.claim_task("proc2"); self.assertEqual((t["idempotency_key"], t["attempts"]), ("k", 2))

    def test_recovery_is_idempotent(self):
        self.state.create_task("k", "t", kind="PROCESSING", now=T0); self.state.claim_task("p", now=T0)
        recover(self.state, self.mail, self.docs, now=T0)
        r = recover(self.state, self.mail, self.docs, now=T0)
        self.assertEqual((r.tasks_requeued, r.outbox_completed, r.anomalies), ([], [], []))


class OutboundCrashTests(Base):
    def test_crash_after_draft_created_before_confirm(self):
        with mock.patch.object(StateStore, "outbox_confirm", side_effect=Crash):
            with self.assertRaises(Crash): create_reply_draft(self.state, self.mail, MSG, "Merci", now=T0)
        self.restart()
        self.assertEqual((len(self.drafts()), self.state.get_outbox(f"draft:reply-{MSG}")["status"]), (1, "IN_PROGRESS"))
        rep = recover(self.state, self.mail, self.docs, now=T0)
        self.assertEqual(rep.outbox_completed, [f"draft:reply-{MSG}"])
        d = create_reply_draft(self.state, self.mail, MSG, "Merci", now=T0)           # rejoué : pas de 2e brouillon
        self.assertEqual((len(self.drafts()), self.state.get_outbox(f"draft:reply-{MSG}")["external_id"]), (1, d.draft_id))

    def test_send_requires_recorded_approval(self):
        create_reply_draft(self.state, self.mail, MSG, "Merci", now=T0)
        key = f"send:reply-{MSG}"
        self.state.outbox_enqueue(key, "gmail_send", {"draft_correlation_id": f"reply-{MSG}"}, "send-x", requires_approval=True, now=T0)
        with self.assertRaises(ApprovalRequired): self.state.outbox_begin(key, now=T0)   # statut WAITING_APPROVAL
        with self.assertRaises(ValueError): self.state.record_approval(key, "  ", "send:x")
        self.assertEqual(self.sent(), [])

    def test_crash_after_send_before_confirm_no_double_send(self):
        create_reply_draft(self.state, self.mail, MSG, "Merci", now=T0)
        with mock.patch.object(StateStore, "outbox_confirm", side_effect=Crash):
            with self.assertRaises(Crash): send_draft(self.state, self.mail, f"reply-{MSG}", "admin", now=T0)
        self.assertEqual(len(self.sent()), 1)
        self.restart()
        rep = recover(self.state, self.mail, self.docs, now=T0)
        self.assertEqual(rep.outbox_completed, [f"send:reply-{MSG}"])
        sid = send_draft(self.state, self.mail, f"reply-{MSG}", "admin", now=T0)       # rejoué après reprise
        self.assertEqual((len(self.sent()), sid), (1, self.state.get_outbox(f"send:reply-{MSG}")["external_id"]))
        self.assertEqual(self.count("audit_log", "event='outbox.completed'") >= 2, True)

    def test_crash_before_send_executed_requires_fresh_approval(self):
        create_reply_draft(self.state, self.mail, MSG, "Merci", now=T0)
        with mock.patch.object(GmailMockAdapter, "send_message", side_effect=Crash):
            with self.assertRaises(Crash): send_draft(self.state, self.mail, f"reply-{MSG}", "admin", now=T0)
        self.restart()
        rep = recover(self.state, self.mail, self.docs, now=T0)
        key = f"send:reply-{MSG}"
        self.assertEqual((rep.outbox_requeued, self.state.get_outbox(key)["status"]), ([key], "WAITING_APPROVAL"))
        self.assertEqual(self.sent(), [])                                   # la reprise n'envoie jamais seule
        send_draft(self.state, self.mail, f"reply-{MSG}", "admin2", now=T0)  # nouvelle validation humaine
        self.assertEqual(len(self.sent()), 1)
        self.assertEqual(self.count("approvals", "decision='APPROVED'"), 2)

    def test_uncertain_send_becomes_human_anomaly_never_resent(self):
        create_reply_draft(self.state, self.mail, MSG, "Merci", now=T0)
        with mock.patch.object(GmailMockAdapter, "send_message", side_effect=Crash):
            with self.assertRaises(Crash): send_draft(self.state, self.mail, f"reply-{MSG}", "admin", now=T0)
        self.restart()
        self.mail.sent_lookup_is_authoritative = False                      # comme Gmail réel : absence ≠ preuve
        rep = recover(self.state, self.mail, self.docs, now=T0)
        key = f"send:reply-{MSG}"
        self.assertEqual((rep.anomalies, self.state.get_outbox(key)["status"]), ([key], "WAITING_EXTERNAL"))
        self.assertEqual(self.state.get_task(f"anomaly:{key}")["kind"], "ANOMALY")
        with self.assertRaises(RuntimeError): send_draft(self.state, self.mail, f"reply-{MSG}", "admin", now=T0)
        self.assertEqual(self.sent(), [])

    def test_state_survives_reopen_and_audit_traces_approval(self):
        create_reply_draft(self.state, self.mail, MSG, "Merci", now=T0)
        send_draft(self.state, self.mail, f"reply-{MSG}", "admin", now=T0)
        self.restart()  # équivalent à supprimer/recréer le conteneur : seul le fichier SQLite persiste
        self.assertEqual(self.state.get_outbox(f"send:reply-{MSG}")["status"], "COMPLETED")
        ev = [r["event"] for r in self.state.conn.execute("SELECT event FROM audit_log ORDER BY id")]
        self.assertTrue({"approval.recorded", "outbox.begin", "outbox.completed"} <= set(ev))


if __name__ == "__main__":
    unittest.main()
