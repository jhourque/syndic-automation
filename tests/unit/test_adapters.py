import tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path

from syndic.adapters.local_drive import LocalDriveAdapter
from syndic.adapters.gmail_mock import GmailMockAdapter
from syndic.models.types import Approval
from syndic.security.paths import PathEscapeError, safe_filename

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "gmail"


class LocalDriveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.d = LocalDriveAdapter(Path(self.tmp.name))
    def tearDown(self): self.tmp.cleanup()

    def test_write_read_metadata(self):
        m = self.d.write_file("03_COMPTABILITE/2026/a.pdf", b"x", {"k": "v"})
        self.assertEqual(self.d.read_file(m.path), b"x"); self.assertEqual(m.custom, {"k": "v"})
        self.assertTrue(self.d.exists("03_COMPTABILITE/2026/a.pdf"))
        self.assertEqual([f.name for f in self.d.list_files("03_COMPTABILITE/2026")], ["a.pdf"])  # sidecar masqué

    def test_no_overwrite_of_originals(self):
        self.d.write_file("a.txt", b"1")
        with self.assertRaises(FileExistsError): self.d.write_file("a.txt", b"2")
        self.assertEqual(self.d.read_file("a.txt"), b"1")

    def test_path_escape_refused(self):
        for bad in ("../x", "/etc/passwd", "a/../../x"):
            with self.assertRaises(PathEscapeError): self.d.write_file(bad, b"x")
        self.assertFalse(self.d.exists("../x"))

    def test_copy_move_search_filters(self):
        self.d.write_file("a/f.pdf", b"abc", {"s": 1})
        self.d.copy_file("a/f.pdf", "b/f.pdf"); self.d.move_file("a/f.pdf", "c/g.pdf")
        self.assertFalse(self.d.exists("a/f.pdf"))
        self.assertEqual(self.d.get_metadata("c/g.pdf").custom, {"s": 1})
        sha = self.d.get_metadata("b/f.pdf").sha256
        self.assertEqual(len(self.d.search("", {"sha256": sha})), 2)
        self.assertEqual([m.name for m in self.d.search("g.p")], ["g.pdf"])
        self.assertEqual(len(self.d.list_files(".", {"recursive": True, "extension": ".PDF"})), 2)

    def test_safe_filename(self):
        self.assertEqual(safe_filename("../../x/évil:name?.pdf"), "évil_name_.pdf")


class GmailMockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name)
        (root / "fixtures").mkdir()
        for f in FIX.iterdir(): (root / "fixtures" / f.name).write_bytes(f.read_bytes())
        self.m = GmailMockAdapter(root); self.root = root
    def tearDown(self): self.tmp.cleanup()

    def test_read_eml_and_json(self):
        self.assertEqual(len(self.m.list_messages()), 3)
        msg = self.m.get_message("msg-0001@fixture")
        self.assertEqual(msg.attachments[0].filename, "facture_2026-03.pdf")
        self.assertTrue(self.m.get_attachment(msg.message_id, msg.attachments[0].attachment_id).startswith(b"%PDF"))
        self.assertEqual(self.m.get_message("msg-0002@fixture").thread_id, "thr-0002")
        self.assertEqual(len(self.m.list_messages(query="toiture")), 1)

    def test_labels_persist(self):
        self.m.add_label("msg-0001@fixture", "A_TRAITER"); self.m.add_label("msg-0001@fixture", "A_TRAITER")
        again = GmailMockAdapter(self.root)
        self.assertEqual(again.get_message("msg-0001@fixture").labels, ("A_TRAITER",))
        again.remove_label("msg-0001@fixture", "A_TRAITER")
        self.assertEqual(again.list_messages(label="A_TRAITER"), [])

    def test_draft_idempotent_and_send_needs_approval(self):
        d1 = self.m.create_draft(["a@x.example"], "S", "B", "corr-1")
        self.assertEqual(self.m.create_draft(["a@x.example"], "S", "B", "corr-1"), d1)
        ok = Approval("admin", datetime.now(timezone.utc), f"send:{d1.draft_id}")
        for bad in (None, Approval("", datetime.now(timezone.utc), f"send:{d1.draft_id}"),
                    Approval("admin", datetime.now(timezone.utc), "send:autre")):
            with self.assertRaises(PermissionError): self.m.send_message(d1.draft_id, bad)
        self.assertEqual(list((self.root / "sent").iterdir()), [])
        self.m.send_message(d1.draft_id, ok); self.m.send_message(d1.draft_id, ok)
        self.assertEqual([f.name for f in (self.root / "sent").iterdir()], ["sent-corr-1.json"])
        self.assertEqual(list((self.root / "drafts").iterdir()), [])   # brouillon consommé, comme sur Gmail
        self.assertIsNone(self.m.find_draft("corr-1")); self.assertEqual(self.m.find_sent("corr-1"), "sent-corr-1")


if __name__ == "__main__":
    unittest.main()
