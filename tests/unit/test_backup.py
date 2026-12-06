import json, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path

from syndic.services import backup as B, db


def make(root, name, files=None):
    d = root / name; d.mkdir(parents=True)
    for n, c in (files or {"a.gpg": b"x", "b.gpg": b"y"}).items(): (d / n).write_bytes(c)
    B.write_manifest(d, {"git_revision": "abc"}); return d


class ManifestTests(unittest.TestCase):
    def setUp(self): self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()

    def test_intact_backup_verifies(self):
        d = make(self.root, "20260101T000000Z"); self.assertEqual(B.verify_manifest(d), [])
        self.assertEqual(json.loads((d / "manifest.json").read_text())["git_revision"], "abc")

    def test_tamper_missing_and_extra_files_detected(self):
        d = make(self.root, "20260101T000000Z")
        (d / "a.gpg").write_bytes(b"x!"); self.assertTrue(any("a.gpg" in p for p in B.verify_manifest(d)))
        (d / "a.gpg").write_bytes(b"z"); self.assertTrue(any("différente" in p for p in B.verify_manifest(d)))  # même taille, autre contenu
        (d / "b.gpg").unlink(); self.assertTrue(any("manquant" in p for p in B.verify_manifest(d)))
        (d / "c.bin").write_bytes(b"?"); self.assertTrue(any("inattendu" in p for p in B.verify_manifest(d)))
        (d / "manifest.json").unlink(); self.assertEqual(B.verify_manifest(d), ["manifest.json absent"])

    def test_prune_keeps_newest_and_only_touches_recognized_backups(self):
        for n in ("20260101T000000Z", "20260102T000000Z", "20260103T000000Z-predeploy", "20260104T000000Z"): make(self.root, n)
        (self.root / "autre_dossier").mkdir(); (self.root / "autre_dossier" / "precieux.txt").write_text("garde")
        (self.root / "20250101T000000Z").mkdir()                       # nom valide mais sans manifeste : intouchable
        (self.root / "20240101T000000Z-x").mkdir(); (self.root / "20240101T000000Z-x" / "f").write_text("x")
        self.assertEqual(B.prune(self.root, 2), ["20260102T000000Z", "20260101T000000Z"])
        self.assertEqual([p.name for p in B.list_backups(self.root)], ["20260104T000000Z", "20260103T000000Z-predeploy"])
        for keep in ("autre_dossier/precieux.txt", "20250101T000000Z", "20240101T000000Z-x/f"): self.assertTrue((self.root / keep).exists())
        with self.assertRaises(B.BackupError): B.prune(self.root, 0)

    def test_prune_never_follows_symlinks(self):
        outside = self.root / "dehors"; outside.mkdir(); (outside / "manifest.json").write_text("{}")
        bk = self.root / "bk"; bk.mkdir(); make(bk, "20260101T000000Z"); (bk / "20250101T000000Z").symlink_to(outside, target_is_directory=True)
        B.prune(bk, 1); self.assertTrue((outside / "manifest.json").exists())

    def test_resolve(self):
        a, b = make(self.root, "20260101T000000Z"), make(self.root, "20260102T000000Z-manual")
        self.assertEqual(B.resolve_backup(self.root, "latest"), b); self.assertEqual(B.resolve_backup(self.root, a.name), a)
        self.assertEqual(B.resolve_backup(self.root, str(a)), a)
        with self.assertRaises(B.BackupError): B.resolve_backup(self.root, "inexistante")

    def test_release_record_and_current(self):
        p = B.record_release(self.root / "rel", {"event": "deploy", "status": "OK", "image": "x:1"}, datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(p.name.endswith("-deploy.json")); self.assertEqual(json.loads((self.root / "rel" / "current.json").read_text())["image"], "x:1")
        B.record_release(self.root / "rel", {"event": "deploy", "status": "KO", "image": "y:2"}); self.assertEqual(json.loads((self.root / "rel" / "current.json").read_text())["image"], "x:1")


class DbBackupTests(unittest.TestCase):
    def test_backup_is_consistent_while_wal_has_uncommitted_pages_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); c = db.connect(d / "s.db"); db.migrate(c)
            c.execute("INSERT INTO tasks(idempotency_key,title,created_at,updated_at) VALUES('k','t','x','x')")   # dans le WAL
            db.backup_database(c, d / "bak.db"); r = db.connect(d / "bak.db")
            self.assertEqual(r.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 1); db.integrity_check(r)
            with self.assertRaises(FileExistsError): db.backup_database(c, d / "bak.db")


if __name__ == "__main__":
    unittest.main()
