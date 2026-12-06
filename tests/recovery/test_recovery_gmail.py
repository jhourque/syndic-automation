"""Reprise après crash avec l'adaptateur Gmail API (faux service) : jamais de double envoi, anomalie si résultat incertain."""
import tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from syndic.adapters.google.gmail import GmailApiAdapter
from syndic.adapters.google.http import HttpClient
from syndic.adapters.local_drive import LocalDriveAdapter
from syndic.services import db
from syndic.services.recovery import recover
from syndic.services.state import StateStore
from syndic.workflows.outbound import create_reply_draft, send_draft
from tests.fakes.google import FakeGoogle
from tests.recovery.test_recovery import Crash

T0 = datetime(2026, 5, 1, tzinfo=timezone.utc)
KEY = "send:reply-m1"


class Auth:
    def token(self): return "tok-0"
    def invalidate(self): pass


class GmailRecovery(unittest.TestCase):
    def setUp(self, keep_id=True):
        self.tmp = tempfile.TemporaryDirectory(); self.r = Path(self.tmp.name)
        self.fake = FakeGoogle(keep_message_id=True)
        self.fake.add_message("m1", "Fournisseur <f@x.example>", "s@c.example", "Facture", "voir pj")
        self.open()
    def tearDown(self): self.tmp.cleanup()

    def open(self):
        c = db.connect(self.r / "s.db"); db.migrate(c); self.state = StateStore(c)
        self.mail = GmailApiAdapter(HttpClient(self.fake, Auth(), sleep=lambda s: None), allow_send=True)
        self.docs = LocalDriveAdapter(self.r / "drive")

    def restart(self): self.state.conn.close(); self.open()
    def sends(self): return sum(1 for _, u, _ in self.fake.calls if u.endswith("/drafts/send"))
    def drafts_created(self): return sum(1 for m, u, _ in self.fake.calls if m == "POST" and u.endswith("/users/me/drafts"))

    def test_crash_after_draft_created_then_recovered_without_second_draft(self):
        with mock.patch.object(StateStore, "outbox_confirm", side_effect=Crash):
            with self.assertRaises(Crash): create_reply_draft(self.state, self.mail, "m1", "Merci", now=T0)
        self.restart()
        rep = recover(self.state, self.mail, self.docs, now=T0, discover_emails=False)
        self.assertEqual(rep.outbox_completed, ["draft:reply-m1"])
        create_reply_draft(self.state, self.mail, "m1", "Merci", now=T0)
        self.assertEqual((self.drafts_created(), len(self.fake.drafts)), (1, 1))

    def test_crash_after_send_when_gmail_keeps_message_id_is_reconciled_without_resend(self):
        create_reply_draft(self.state, self.mail, "m1", "Merci", now=T0)
        with mock.patch.object(StateStore, "outbox_confirm", side_effect=Crash):
            with self.assertRaises(Crash): send_draft(self.state, self.mail, "reply-m1", "Admin", now=T0)
        self.restart()
        rep = recover(self.state, self.mail, self.docs, now=T0, discover_emails=False)
        self.assertEqual((rep.outbox_completed, rep.anomalies), ([KEY], []))
        send_draft(self.state, self.mail, "reply-m1", "Admin", now=T0)
        self.assertEqual(self.sends(), 1)

    def test_crash_after_send_when_message_id_is_lost_becomes_human_anomaly(self):
        self.fake.keep_message_id = False                      # hypothèse défavorable : Gmail remplace le Message-ID
        create_reply_draft(self.state, self.mail, "m1", "Merci", now=T0)
        with mock.patch.object(StateStore, "outbox_confirm", side_effect=Crash):
            with self.assertRaises(Crash): send_draft(self.state, self.mail, "reply-m1", "Admin", now=T0)
        self.restart()
        rep = recover(self.state, self.mail, self.docs, now=T0, discover_emails=False)
        self.assertEqual((rep.anomalies, self.state.get_outbox(KEY)["status"]), ([KEY], "WAITING_EXTERNAL"))
        with self.assertRaises(RuntimeError): send_draft(self.state, self.mail, "reply-m1", "Admin", now=T0)
        self.assertEqual(self.sends(), 1)                      # jamais renvoyé

    def test_crash_before_send_is_also_an_anomaly_because_absence_is_not_proof(self):
        create_reply_draft(self.state, self.mail, "m1", "Merci", now=T0)
        with mock.patch.object(GmailApiAdapter, "send_message", side_effect=Crash):
            with self.assertRaises(Crash): send_draft(self.state, self.mail, "reply-m1", "Admin", now=T0)
        self.restart()
        rep = recover(self.state, self.mail, self.docs, now=T0, discover_emails=False)
        self.assertEqual((rep.anomalies, self.sends()), ([KEY], 0))


if __name__ == "__main__":
    unittest.main()
