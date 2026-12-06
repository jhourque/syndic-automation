"""Scénario complet DEV, avec toute connexion réseau interdite (CLAUDE.md §15.1)."""
import socket, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from syndic.adapters.gmail_mock import GmailMockAdapter
from syndic.adapters.local_drive import LocalDriveAdapter
from syndic.models.types import Approval
from syndic.workflows.ingest_email import DUPLICATE, STORED, TO_VALIDATE, ingest_message
from syndic.workflows.prepare_reply import prepare_reply_draft

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "gmail"


def _no_network(*a, **k):
    raise AssertionError("accès réseau interdit en DEV")


@mock.patch.object(socket.socket, "connect", _no_network)
@mock.patch("socket.create_connection", _no_network)
@mock.patch("socket.getaddrinfo", _no_network)
class DevWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = Path(self.tmp.name)
        (r / "gmail" / "fixtures").mkdir(parents=True)
        for f in FIX.iterdir(): (r / "gmail" / "fixtures" / f.name).write_bytes(f.read_bytes())
        self.mail = GmailMockAdapter(r / "gmail"); self.docs = LocalDriveAdapter(r / "drive"); self.r = r
    def tearDown(self): self.tmp.cleanup()

    def test_invoice_classified_and_traced(self):
        (res,) = ingest_message(self.mail, self.docs, "msg-0001@fixture")
        self.assertEqual((res.status, res.destination), (STORED, "03_COMPTABILITE/2026/facture_2026-03.pdf"))
        meta = self.docs.get_metadata(res.destination)
        self.assertEqual(meta.custom["gmail_message_id"], "msg-0001@fixture")
        self.assertEqual(meta.sha256, res.sha256)
        self.assertEqual(len(self.mail.list_messages()), 3)  # le mail d'origine n'est pas touché

    def test_idempotent_second_run_detects_duplicate(self):
        ingest_message(self.mail, self.docs, "msg-0001@fixture")
        (res,) = ingest_message(self.mail, self.docs, "msg-0001@fixture")
        self.assertEqual(res.status, DUPLICATE)
        self.assertEqual(len(self.docs.list_files(".", {"recursive": True})), 1)

    def test_unknown_goes_to_validation_and_contract_needs_dossier(self):
        (res,) = ingest_message(self.mail, self.docs, "msg-0003@fixture")
        self.assertEqual((res.status, res.destination.split("/")[1]), (TO_VALIDATE, "DOCUMENTS_A_VALIDER"))
        (res,) = ingest_message(self.mail, self.docs, "msg-0002@fixture")
        self.assertEqual(res.status, TO_VALIDATE)
        self.docs_fresh = LocalDriveAdapter(self.r / "drive2")
        (res,) = ingest_message(self.mail, self.docs_fresh, "msg-0002@fixture", dossier="TOITURE_2026")
        self.assertEqual(res.destination, "04_TRAVAUX_CONTRATS/TOITURE_2026/devis_toiture.pdf")

    def test_simulated_draft_then_validated_send_written_to_sent(self):
        d = prepare_reply_draft(self.mail, "msg-0001@fixture", "Bien reçu, merci.")
        self.assertEqual(d.subject, "Re: Facture mars 2026")
        self.assertEqual(list((self.r / "gmail" / "sent").iterdir()), [])
        self.mail.send_message(d.draft_id, Approval("admin", datetime.now(timezone.utc), f"send:{d.draft_id}"))
        self.assertEqual(len(list((self.r / "gmail" / "sent").iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
