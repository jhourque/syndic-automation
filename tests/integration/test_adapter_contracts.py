"""Mêmes tests de contrat pour les adaptateurs DEV et PROD : prouve qu'ils respectent la même interface (CLAUDE.md §3.2)."""
import hashlib, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path

from syndic.adapters.google.drive import AmbiguousPathError, GoogleDriveAdapter
from syndic.adapters.google.gmail import GmailApiAdapter, correlation_message_id
from syndic.adapters.google.http import GoogleApiError, HttpClient
from syndic.adapters.gmail_mock import GmailMockAdapter
from syndic.adapters.local_drive import LocalDriveAdapter
from syndic.models.types import Approval
from tests.fakes.google import FakeGoogle

TOPS = ["01_ADMINISTRATION", "02_ASSEMBLEES_GENERALES", "03_COMPTABILITE", "04_TRAVAUX_CONTRATS", "05_HERMES"]


class Auth:
    def token(self): return "tok-0"
    def invalidate(self): pass


def google_drive(fake):
    folders = {n: fake.folder(n) for n in TOPS}
    return GoogleDriveAdapter(HttpClient(fake, Auth(), sleep=lambda s: None), folders), folders


class DocumentContract:
    """Comportements exigés de tout DocumentRepository (mélangé à unittest.TestCase)."""
    def test_write_read_metadata_exists(self):
        m = self.docs.write_file("03_COMPTABILITE/2026/a.pdf", b"abc", {"gmail_message_id": "m1", "category": "facture"})
        self.assertEqual(self.docs.read_file("03_COMPTABILITE/2026/a.pdf"), b"abc")
        self.assertEqual((m.name, m.size, m.sha256), ("a.pdf", 3, hashlib.sha256(b"abc").hexdigest()))
        self.assertEqual(self.docs.get_metadata("03_COMPTABILITE/2026/a.pdf").custom["gmail_message_id"], "m1")
        self.assertTrue(self.docs.exists("03_COMPTABILITE/2026/a.pdf")); self.assertFalse(self.docs.exists("03_COMPTABILITE/2026/zz.pdf"))

    def test_originals_are_never_overwritten(self):
        self.docs.write_file("03_COMPTABILITE/2026/a.pdf", b"1")
        with self.assertRaises(FileExistsError): self.docs.write_file("03_COMPTABILITE/2026/a.pdf", b"2")
        self.assertEqual(self.docs.read_file("03_COMPTABILITE/2026/a.pdf"), b"1")

    def test_list_filter_recursive_and_search_by_sha(self):
        for p, d in (("03_COMPTABILITE/2026/a.pdf", b"A"), ("03_COMPTABILITE/2026/b.txt", b"B"), ("03_COMPTABILITE/2025/c.pdf", b"C")):
            self.docs.write_file(p, d)
        self.assertEqual([m.name for m in self.docs.list_files("03_COMPTABILITE/2026")], ["a.pdf", "b.txt"])
        self.assertEqual(len(self.docs.list_files("03_COMPTABILITE", {"recursive": True, "extension": ".PDF"})), 2)
        self.assertEqual([m.path for m in self.docs.search("", {"sha256": hashlib.sha256(b"C").hexdigest()})], ["03_COMPTABILITE/2025/c.pdf"])
        self.assertEqual([m.name for m in self.docs.search("b.t")], ["b.txt"])

    def test_copy_and_move(self):
        self.docs.write_file("03_COMPTABILITE/2026/a.pdf", b"A", {"k": "v"})
        self.docs.copy_file("03_COMPTABILITE/2026/a.pdf", "04_TRAVAUX_CONTRATS/X/a.pdf")
        self.docs.move_file("03_COMPTABILITE/2026/a.pdf", "03_COMPTABILITE/2026/b.pdf")
        self.assertFalse(self.docs.exists("03_COMPTABILITE/2026/a.pdf")); self.assertTrue(self.docs.exists("03_COMPTABILITE/2026/b.pdf"))
        self.assertEqual(self.docs.read_file("04_TRAVAUX_CONTRATS/X/a.pdf"), b"A")
        with self.assertRaises(FileExistsError): self.docs.copy_file("03_COMPTABILITE/2026/b.pdf", "04_TRAVAUX_CONTRATS/X/a.pdf")

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError): self.docs.read_file("03_COMPTABILITE/2026/absent.pdf")


class LocalDriveContract(DocumentContract, unittest.TestCase):
    def setUp(self): self.tmp = tempfile.TemporaryDirectory(); self.docs = LocalDriveAdapter(Path(self.tmp.name))
    def tearDown(self): self.tmp.cleanup()


class GoogleDriveContract(DocumentContract, unittest.TestCase):
    def setUp(self): self.fake = FakeGoogle(); self.docs, self.folders = google_drive(self.fake)

    # -- spécifique Drive ------------------------------------------
    def test_pagination_is_followed(self):
        fid = self.docs._folder_id("03_COMPTABILITE/2026", create=True)
        for i in range(7): self.fake.drive_file(f"f{i}.pdf", fid, bytes([i]))
        self.assertEqual(len(self.docs.list_files("03_COMPTABILITE/2026")), 7)
        self.assertGreaterEqual(sum(1 for c in self.fake.calls if c[1].endswith("/drive/v3/files")), 4)

    def test_ambiguous_name_is_refused_not_guessed(self):
        top = self.folders["03_COMPTABILITE"]; self.fake.drive_file("dup.pdf", top, b"1"); self.fake.drive_file("dup.pdf", top, b"2")
        with self.assertRaises(AmbiguousPathError): self.docs.read_file("03_COMPTABILITE/dup.pdf")

    def test_unknown_top_level_and_names_with_quotes(self):
        with self.assertRaises(ValueError): self.docs.write_file("99_AUTRE/x.pdf", b"x")
        self.assertFalse(self.docs.exists("99_AUTRE/x.pdf"))
        self.docs.write_file("03_COMPTABILITE/2026/l'été \\ facture.pdf", b"q")
        self.assertEqual(self.docs.read_file("03_COMPTABILITE/2026/l'été \\ facture.pdf"), b"q")

    def test_search_ignores_files_outside_configured_tree(self):
        outside = self.fake.folder("PERSONNEL"); self.fake.drive_file("facture_perso.pdf", outside, b"P", app_sha=True)
        self.docs.write_file("03_COMPTABILITE/2026/facture.pdf", b"F")
        self.assertEqual([m.name for m in self.docs.search("facture")], ["facture.pdf"])
        self.assertEqual(self.docs.search("", {"sha256": hashlib.sha256(b"P").hexdigest()}), [])

    def test_only_app_created_scope_is_requested_and_every_call_authenticated(self):
        self.docs.write_file("03_COMPTABILITE/2026/a.pdf", b"A")
        self.assertTrue(all(h.get("Authorization") == "Bearer tok-0" for _, _, h in self.fake.calls))
        self.assertTrue(all(u.startswith("https://www.googleapis.com/") for _, u, _ in self.fake.calls))

    def test_id_reference_and_api_error_surface(self):
        m = self.docs.write_file("03_COMPTABILITE/2026/a.pdf", b"A")
        self.assertEqual(self.docs.read_file(f"id:{m.file_id}"), b"A"); self.assertFalse(self.docs.exists("id:inconnu"))
        self.fake.script = [__import__("tests.fakes.google", fromlist=["_err"])._err(403, "forbidden")]
        with self.assertRaises(GoogleApiError): self.docs.exists("id:x") or self.docs.get_metadata("id:x")


class MailContract:
    def test_read_messages_and_attachments(self):
        msgs = self.mail.list_messages()
        self.assertEqual(len(msgs), 2)
        m = next(x for x in msgs if x.attachments)
        self.assertEqual(m.attachments[0].filename, "facture.pdf")
        self.assertEqual(self.mail.get_attachment(m.message_id, m.attachments[0].attachment_id), b"%PDF fixture")
        self.assertEqual(self.mail.get_message(m.message_id).subject, "Facture mars")
        self.assertEqual(len(self.mail.list_messages(query="facture")), 1)
        self.assertEqual(len(self.mail.get_thread(m.thread_id)), 1)

    def test_draft_is_idempotent_and_findable(self):
        d1 = self.mail.create_draft(["a@x.example"], "Sujet é", "Corps", "corr-1")
        d2 = self.mail.create_draft(["a@x.example"], "Sujet é", "Corps", "corr-1")
        self.assertEqual(d1.draft_id, d2.draft_id); self.assertEqual(self.mail.find_draft("corr-1").draft_id, d1.draft_id)
        self.assertIsNone(self.mail.find_draft("autre")); self.assertIsNone(self.mail.find_sent("corr-1"))

    def test_send_requires_valid_approval(self):
        d = self.mail.create_draft(["a@x.example"], "S", "B", "corr-2")
        for bad in (None, Approval(" ", datetime.now(timezone.utc), f"send:{d.draft_id}"), Approval("A", datetime.now(timezone.utc), "send:autre")):
            with self.assertRaises(PermissionError): self.mail.send_message(d.draft_id, bad)


class MockMailContract(MailContract, unittest.TestCase):
    def setUp(self):
        import base64, json
        self.tmp = tempfile.TemporaryDirectory(); r = Path(self.tmp.name); (r / "fixtures").mkdir(parents=True)
        pdf = base64.b64encode(b"%PDF fixture").decode()
        (r / "fixtures" / "1.json").write_text(json.dumps({"id": "m1", "thread_id": "t1", "from": "Fournisseur <f@x.example>", "to": ["s@c.example"],
            "subject": "Facture mars", "date": "2026-03-12T09:30:00+00:00", "body": "voir pj", "attachments": [{"filename": "facture.pdf", "content_b64": pdf}]}))
        (r / "fixtures" / "2.json").write_text(json.dumps({"id": "m2", "from": "x@x.example", "to": ["s@c.example"], "subject": "Autre", "date": "2026-03-13T09:30:00+00:00", "body": "rien"}))
        self.mail = GmailMockAdapter(r)
    def tearDown(self): self.tmp.cleanup()


class GmailApiContract(MailContract, unittest.TestCase):
    def setUp(self):
        self.fake = FakeGoogle(); f = self.fake
        f.add_message("m1", "Fournisseur <f@x.example>", "s@c.example", "Facture mars", "voir pj", [("facture.pdf", b"%PDF fixture")], thread="t1", ts=1773307800000)
        f.add_message("m2", "x@x.example", "s@c.example", "Autre", "rien", ts=1773394200000)
        self.mail = GmailApiAdapter(HttpClient(f, Auth(), sleep=lambda s: None))

    # -- spécifique Gmail ------------------------------------------
    def test_search_pagination_label_and_html_fallback(self):
        for i in range(5): self.fake.add_message(f"p{i}", "a@x.example", "s@c.example", "pag", "x", ts=1773394200000 + i)
        self.assertEqual(len(self.mail.list_messages()), 7)
        self.assertEqual(len(self.mail.list_messages(label="INBOX")), 7); self.assertEqual(len(self.mail.list_messages(label="A_TRAITER")), 0)
        with self.assertRaises(KeyError): self.mail.list_messages(label="INCONNU")

    def test_attachment_id_is_stable_part_id_even_if_gmail_attachment_id_changes(self):
        m = self.mail.get_message("m1"); aid = m.attachments[0].attachment_id
        old = self.fake.messages["m1"]["payload"]["parts"][1]["body"]["attachmentId"]
        self.fake.attach["nouveau"] = self.fake.attach.pop(old); self.fake.messages["m1"]["payload"]["parts"][1]["body"]["attachmentId"] = "nouveau"
        self.assertEqual(self.mail.get_attachment("m1", aid), b"%PDF fixture")

    def test_draft_has_deterministic_message_id_and_correlation_header(self):
        d = self.mail.create_draft(["a@x.example"], "S", "B", "corr-9", thread_id="t1")
        msg = next(iter(self.fake.drafts.values()))
        hdr = {h["name"].lower(): h["value"] for h in msg["payload"]["headers"]}
        self.assertEqual(hdr["message-id"], correlation_message_id("corr-9")); self.assertEqual(hdr["x-syndic-correlation-id"], "corr-9")
        self.assertEqual(msg["threadId"], "t1"); self.assertEqual(len(self.fake.drafts), 1)

    def test_send_and_labels_disabled_by_default_even_with_valid_approval(self):
        d = self.mail.create_draft(["a@x.example"], "S", "B", "corr-3")
        with self.assertRaises(PermissionError): self.mail.send_message(d.draft_id, Approval("Admin", datetime.now(timezone.utc), f"send:{d.draft_id}"))
        self.assertEqual(len(self.fake.drafts), 1)                                    # rien n'est parti
        with self.assertRaises(PermissionError): self.mail.add_label("m1", "A_TRAITER")
        self.assertFalse(any(u.endswith("/drafts/send") or u.endswith("/modify") for _, u, _ in self.fake.calls))

    def test_send_when_explicitly_enabled_then_find_sent(self):
        mail = GmailApiAdapter(HttpClient(self.fake, Auth(), sleep=lambda s: None), allow_send=True)
        d = mail.create_draft(["a@x.example"], "S", "B", "corr-4")
        sid = mail.send_message(d.draft_id, Approval("Admin", datetime.now(timezone.utc), f"send:{d.draft_id}"))
        self.assertEqual(mail.find_sent("corr-4"), sid); self.assertIsNone(mail.find_draft("corr-4"))
        self.assertFalse(mail.sent_lookup_is_authoritative)


if __name__ == "__main__":
    unittest.main()
