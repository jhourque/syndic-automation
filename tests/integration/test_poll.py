"""Cycle périodique déterministe : idempotence, isolation des erreurs, silence quand rien à signaler."""
import tempfile, unittest
from pathlib import Path
from unittest import mock

from syndic.adapters.gmail_mock import GmailMockAdapter
from syndic.adapters.local_drive import LocalDriveAdapter
from syndic.services import db
from syndic.services.state import StateStore
from syndic.workflows.poll import run_poll

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "gmail"


class PollTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = Path(self.tmp.name)
        (r / "gmail" / "fixtures").mkdir(parents=True)
        for f in FIX.iterdir(): (r / "gmail" / "fixtures" / f.name).write_bytes(f.read_bytes())
        self.mail = GmailMockAdapter(r / "gmail"); self.docs = LocalDriveAdapter(r / "drive")
        conn = db.connect(r / "syndic.db"); db.migrate(conn); self.state = StateStore(conn)
    def tearDown(self): self.tmp.cleanup()

    def test_first_cycle_ingests_second_is_idle(self):
        a = run_poll(self.state, self.mail, self.docs)
        self.assertEqual(len(a["ingested"]), 3); self.assertEqual(a["errors"], []); self.assertTrue(a["attention"])
        n = len(self.docs.list_files(".", {"recursive": True}))
        b = run_poll(self.state, self.mail, self.docs)
        self.assertEqual(b["ingested"], []); self.assertEqual(len(self.docs.list_files(".", {"recursive": True})), n)
        self.assertEqual(self.state.get_checkpoint("poll", "last")["ingested"], 0)

    def test_one_failing_message_does_not_block_others_and_becomes_anomaly(self):
        real = __import__("syndic.workflows.poll", fromlist=["x"]).ingest_message_tracked
        def flaky(state, mail, docs, mid, **k):
            if mid == "msg-0002@fixture": raise RuntimeError("boom")
            return real(state, mail, docs, mid, **k)
        with mock.patch("syndic.workflows.poll.ingest_message_tracked", flaky):
            r = run_poll(self.state, self.mail, self.docs)
        self.assertEqual(len(r["ingested"]), 2); self.assertEqual(len(r["errors"]), 1)
        self.assertEqual(self.state.get_task("poll-error:msg-0002@fixture")["kind"], "ANOMALY")
        run_poll(self.state, self.mail, self.docs)  # le message est relancé au cycle suivant, sans doublon de tâche
        self.assertEqual(len(self.state.list_tasks(kinds=("ANOMALY",))), 1)

    def test_adapters_unavailable_still_reports_followup(self):
        r = run_poll(self.state, None, None, adapters_error="DRIVE.json absent")
        self.assertTrue(r["attention"]); self.assertIn("adapters indisponibles", r["errors"][0])


if __name__ == "__main__":
    unittest.main()
