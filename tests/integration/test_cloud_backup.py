"""Sauvegarde quotidienne chiffrée vers Drive (ADR 0010) : contenu, idempotence, crash, rotation limitée, garde-fous."""
import io, json, shutil, subprocess, tarfile, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from syndic.adapters.local_drive import LocalDriveAdapter
from syndic.services import cloud_backup as cb, db
from syndic.services.state import StateStore
from tests.fakes.google import FakeGoogle
from tests.integration.test_adapter_contracts import google_drive

T0 = datetime(2026, 12, 14, 2, 30, tzinfo=timezone.utc)
SECRET = "ADRESSE-CONFIDENTIELLE-XYZ"


@unittest.skipUnless(shutil.which("openssl"), "openssl absent")
class CloudBackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.r = Path(self.tmp.name)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", self.r / "priv.pem",
                        "-out", self.r / "cert.pem", "-days", "30", "-subj", "/CN=test"], check=True, capture_output=True)
        conn = db.connect(self.r / "syndic.db"); db.migrate(conn); self.state = StateStore(conn)
        self.state.create_task("t1", f"tâche {SECRET}", kind="FOLLOWUP", now=T0)
        (self.r / "config").mkdir(); (self.r / "config" / "COPROPRIETE.json").write_text(json.dumps({"nom": SECRET}))
        self.docs = LocalDriveAdapter(self.r / "drive")
    def tearDown(self): self.tmp.cleanup()

    def run_at(self, day_offset=0, docs=None, **kw):
        kw.setdefault("cert", self.r / "cert.pem"); kw.setdefault("config_dir", self.r / "config")
        return cb.run(self.state, docs or self.docs, now=T0 + timedelta(days=day_offset), **kw)

    def decrypt(self, blob):
        return subprocess.run(["openssl", "cms", "-decrypt", "-binary", "-inform", "DER", "-inkey", self.r / "priv.pem",
                               "-recip", self.r / "cert.pem"], input=blob, capture_output=True, check=True).stdout

    # -- contenu -------------------------------------------------
    def test_archive_is_encrypted_and_restorable(self):
        rep = self.run_at()
        self.assertEqual(rep["status"], "DONE"); self.assertEqual(rep["path"], "05_HERMES/SAUVEGARDES/syndic-20261214.tar.gz.cms")
        blob = self.docs.read_file(rep["path"])
        self.assertNotIn(SECRET.encode(), blob)                       # rien en clair sur Drive
        tar = tarfile.open(fileobj=io.BytesIO(self.decrypt(blob)), mode="r:gz")
        self.assertEqual(sorted(tar.getnames())[:2], ["config", "config/COPROPRIETE.json"])
        db_bytes = tar.extractfile("state/syndic.db").read(); (self.r / "restored.db").write_bytes(db_bytes)
        c = db.connect(self.r / "restored.db"); db.integrity_check(c)
        self.assertEqual(c.execute("SELECT title FROM tasks WHERE idempotency_key='t1'").fetchone()[0], f"tâche {SECRET}")
        meta = self.docs.get_metadata(rep["path"]).custom
        self.assertEqual((meta["kind"], meta["schema_version"]), (cb.KIND, db.current_version(self.state.conn)))
        self.assertEqual(self.state.get_outbox("cloud-backup:20261214")["status"], "COMPLETED")

    # -- idempotence et reprise ---------------------------------
    def test_one_backup_per_day(self):
        self.run_at()
        self.assertEqual(self.run_at()["status"], "ALREADY_DONE")
        self.assertEqual(len(cb.list_generations(self.docs)), 1)
        self.assertEqual(self.run_at(1)["status"], "DONE"); self.assertEqual(len(cb.list_generations(self.docs)), 2)

    def test_crash_after_upload_is_reconciled_without_rewrite(self):
        self.run_at()
        key = "cloud-backup:20261214"
        self.state.conn.execute("UPDATE outbox SET status='IN_PROGRESS' WHERE idempotency_key=?", (key,)); self.state.conn.commit()
        before = self.docs.get_metadata("05_HERMES/SAUVEGARDES/syndic-20261214.tar.gz.cms")
        rep = self.run_at()
        self.assertTrue(rep["reconciled"]); self.assertEqual(self.state.get_outbox(key)["status"], "COMPLETED")
        self.assertEqual(self.docs.get_metadata(before.path).sha256, before.sha256)

    def test_crash_before_upload_retries(self):
        self.state.outbox_enqueue("cloud-backup:20261214", "drive_write", {"path": "x"}, "cloud-backup-20261214", now=T0)
        self.state.outbox_begin("cloud-backup:20261214", now=T0)           # IN_PROGRESS, rien d'écrit
        self.assertEqual(self.run_at()["status"], "DONE")
        self.assertEqual(len(cb.list_generations(self.docs)), 1)

    # -- échecs visibles ----------------------------------------
    def test_missing_cert_creates_anomaly_then_success_closes_it(self):
        with self.assertRaises(cb.CloudBackupError): self.run_at(cert=self.r / "absent.pem")
        t = self.state.get_task("cloud-backup-failed:20261214")
        self.assertEqual((t["kind"], t["status"]), ("ANOMALY", "NEW")); self.assertEqual(cb.list_generations(self.docs), [])
        self.assertEqual(self.run_at()["status"], "DONE")
        self.assertEqual(self.state.get_task("cloud-backup-failed:20261214")["status"], "COMPLETED")

    def test_drive_failure_is_retried_next_run(self):
        class Boom(LocalDriveAdapter):
            fail = True
            def write_file(self, *a, **k):
                if self.fail: raise OSError("réseau coupé")
                return super().write_file(*a, **k)
        d = Boom(self.r / "drive2")
        with self.assertRaises(cb.CloudBackupError): self.run_at(docs=d)
        self.assertEqual(self.state.get_outbox("cloud-backup:20261214")["status"], "RETRYABLE_ERROR")
        d.fail = False
        self.assertEqual(self.run_at(docs=d)["status"], "DONE")

    # -- rotation limitée ---------------------------------------
    def test_rotation_trashes_only_old_app_generated_backups(self):
        # fichiers voisins qui ne doivent JAMAIS être touchés
        self.docs.write_file("05_HERMES/SAUVEGARDES/syndic-20200101.tar.gz.cms", b"manuel")        # bon nom, pas de métadonnée kind
        self.docs.write_file("05_HERMES/SAUVEGARDES/notes.txt", b"n", {"kind": cb.KIND})              # métadonnée, mauvais nom
        self.docs.write_file("03_COMPTABILITE/2026/f.pdf", b"facture")
        for i in range(5): self.run_at(i, keep=3)
        gens = cb.list_generations(self.docs)
        self.assertEqual([g[-19:-11] for g in gens], ["20261218", "20261217", "20261216"])
        for p in ("05_HERMES/SAUVEGARDES/syndic-20200101.tar.gz.cms", "05_HERMES/SAUVEGARDES/notes.txt", "03_COMPTABILITE/2026/f.pdf"):
            self.assertTrue(self.docs.exists(p), p)
        self.assertTrue(any(r["event"] == "cloud_backup.rotated" for r in self.state.conn.execute("SELECT event FROM audit_log")))

    def test_delete_guard_refuses_originals_and_other_folders(self):
        self.docs.write_file("03_COMPTABILITE/2026/f.pdf", b"facture", {"kind": cb.KIND})
        self.docs.write_file("05_HERMES/SAUVEGARDES/a.bin", b"x")
        self.docs.write_file("05_HERMES/SAUVEGARDES/sub/b.bin", b"x", {"kind": cb.KIND})
        for p in ("03_COMPTABILITE/2026/f.pdf", "05_HERMES/SAUVEGARDES/a.bin", "05_HERMES/SAUVEGARDES/sub/b.bin"):
            with self.assertRaises(PermissionError, msg=p): self.docs.delete_generated_file(p, kind=cb.KIND, under=cb.BACKUP_DIR)
            self.assertTrue(self.docs.exists(p))

    def test_rotation_skipped_if_todays_backup_not_visible(self):
        self.run_at(0, keep=1)
        from unittest import mock
        with mock.patch.object(cb, "list_generations", return_value=["05_HERMES/SAUVEGARDES/syndic-20200101.tar.gz.cms"]):
            rep = self.run_at(1, keep=1)
        self.assertEqual(rep["removed"], [])


@unittest.skipUnless(shutil.which("openssl"), "openssl absent")
class CloudBackupOnGoogleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.r = Path(self.tmp.name)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", self.r / "priv.pem",
                        "-out", self.r / "cert.pem", "-days", "30", "-subj", "/CN=test"], check=True, capture_output=True)
        conn = db.connect(self.r / "syndic.db"); db.migrate(conn); self.state = StateStore(conn)
        self.fake = FakeGoogle(); self.docs, self.folders = google_drive(self.fake)
    def tearDown(self): self.tmp.cleanup()

    def run_at(self, i, keep=2): return cb.run(self.state, self.docs, cert=self.r / "cert.pem", keep=keep, now=T0 + timedelta(days=i))

    def test_upload_and_rotation_use_trash_not_delete(self):
        for i in range(4): self.run_at(i)
        self.assertEqual(len(cb.list_generations(self.docs)), 2)
        self.assertEqual(len(self.fake.trashed_ids), 2)
        self.assertFalse(any(m == "DELETE" for m, _, _ in self.fake.calls))   # jamais de suppression définitive
        self.assertTrue(all(self.fake.files[i]["trashed"] for i in self.fake.trashed_ids))

    def test_guard_refuses_hand_dropped_file(self):
        self.run_at(0)
        parent = self.docs._folder_id("05_HERMES/SAUVEGARDES")
        self.fake.drive_file("syndic-20200101.tar.gz.cms", parent, b"a la main", description=json.dumps({"kind": cb.KIND}))  # pas d'appProperties
        with self.assertRaises(PermissionError):
            self.docs.delete_generated_file("05_HERMES/SAUVEGARDES/syndic-20200101.tar.gz.cms", kind=cb.KIND, under=cb.BACKUP_DIR)
        self.assertFalse(getattr(self.fake, "trashed_ids", []))


if __name__ == "__main__":
    unittest.main()
