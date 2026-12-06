"""Sauvegarde / restauration par les vrais scripts, dans une arborescence temporaire (sans Docker)."""
import os, shutil, sqlite3, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SECRET = "SECRETPLAINTEXT-123"


def sh(script, *args, env=None, check=False):
    return subprocess.run([str(ROOT / script), *args], capture_output=True, text=True, env=env, cwd=ROOT, input="")


@unittest.skipUnless(shutil.which("openssl"), "openssl absent")
class BackupScripts(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="syn-bk."))
        t = self.t
        for d in ("hermes-data", "business-data/state", "secrets", "backups"):
            (t / d).mkdir(parents=True)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", t / "priv.pem", "-out", t / "backup-cert.pem",
                        "-days", "30", "-subj", "/CN=test"], check=True, capture_output=True)
        (t / "hermes-data/.env").write_text(f"KEY={SECRET}\n")
        (t / "hermes-data/memory.md").write_text("mem-v1")
        (t / "secrets/token.json").write_text(SECRET)
        e = dict(os.environ, PYTHONPATH=str(ROOT / "src"), SYNDIC_MODE="DEV", SYNDIC_DATA_DIR=str(t / "business-data"))
        subprocess.run(["python3", "-m", "syndic.cli", "init-db"], check=True, capture_output=True, env=e, cwd=ROOT)
        db = sqlite3.connect(t / "business-data/state/syndic.db")
        db.execute("create table x(a)"); db.execute("insert into x values (1)"); db.commit(); db.close()
        (t / "settings.env").write_text(f"SYNDIC_HOST_ROOT={t}\nSYNDIC_UID={os.getuid()}\nSYNDIC_GID={os.getgid()}\nSYNDIC_BACKUP_KEEP=2\n")
        self.env = dict(os.environ, SYNDIC_SETTINGS=str(t / "settings.env"), SYNDIC_MIN_FREE_MB="1", SYNDIC_BACKUP_CERT=str(t / "backup-cert.pem"))
        self.env.pop("SYNDIC_BACKUP_PRIVATE_KEY", None)
        self.envk = dict(self.env, SYNDIC_BACKUP_PRIVATE_KEY=str(t / "priv.pem"))

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def backups(self):
        return sorted(p for p in (self.t / "backups").iterdir() if not p.name.startswith("."))

    def test_backup_encrypts_and_verifies(self):
        r = sh("scripts/backup/backup.sh", env=self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (b,) = self.backups()
        for f in b.iterdir():
            self.assertNotIn(SECRET.encode(), f.read_bytes(), f.name)
        self.assertTrue((b / "manifest.json").exists())
        partial = sh("scripts/backup/verify.sh", env=self.env)
        self.assertEqual(partial.returncode, 0, partial.stderr)
        self.assertIn("partielle", partial.stdout + partial.stderr)
        full = sh("scripts/backup/verify.sh", env=self.envk)
        self.assertEqual(full.returncode, 0, full.stdout + full.stderr)
        self.assertNotIn("partielle", full.stdout + full.stderr)

    def test_tamper_detected(self):
        sh("scripts/backup/backup.sh", env=self.env)
        (b,) = self.backups()
        arc = next(b.glob("state.tar.gz.cms")); data = bytearray(arc.read_bytes()); data[len(data) // 2] ^= 0xFF; arc.write_bytes(bytes(data))
        self.assertNotEqual(sh("scripts/backup/verify.sh", env=self.env).returncode, 0)
        self.assertNotEqual(sh("scripts/backup/verify.sh", env=self.envk).returncode, 0)

    def test_rotation_keeps_n_generations(self):
        import time
        for _ in range(4):
            self.assertEqual(sh("scripts/backup/backup.sh", env=self.env).returncode, 0); time.sleep(1.1)
        self.assertEqual(len(self.backups()), 2)

    def test_restore_requires_confirmation_and_key(self):
        sh("scripts/backup/backup.sh", env=self.env)
        r = sh("scripts/backup/restore.sh", "latest", env=self.envk)
        self.assertNotEqual(r.returncode, 0); self.assertIn("confirmation", r.stdout + r.stderr)
        self.assertNotEqual(sh("scripts/backup/restore.sh", "latest", "--yes", env=self.env).returncode, 0)  # sans clé privée
        self.assertEqual((self.t / "hermes-data/memory.md").read_text(), "mem-v1")

    def test_restore_replaces_state_without_deleting_and_keeps_secrets(self):
        sh("scripts/backup/backup.sh", env=self.env)
        (self.t / "hermes-data/memory.md").write_text("mem-v2-corrompu")
        (self.t / "hermes-data/.env").write_text("KEY=NEWSECRET\n")
        r = sh("scripts/backup/restore.sh", "latest", "--yes", env=self.envk)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.t / "hermes-data/memory.md").read_text(), "mem-v1")
        self.assertIn("NEWSECRET", (self.t / "hermes-data/.env").read_text())  # sans --with-secrets
        olds = list(self.t.glob("hermes-data.replaced-*")); self.assertEqual(len(olds), 1)
        self.assertEqual((olds[0] / "memory.md").read_text(), "mem-v2-corrompu")
        self.assertTrue(any("prerestore" in p.name for p in self.backups()))
        con = sqlite3.connect(self.t / "business-data/state/syndic.db")
        self.assertEqual(con.execute("select a from x").fetchall(), [(1,)]); con.close()

    def test_restore_with_secrets(self):
        sh("scripts/backup/backup.sh", env=self.env)
        (self.t / "hermes-data/.env").write_text("KEY=NEWSECRET\n")
        self.assertEqual(sh("scripts/backup/restore.sh", "latest", "--yes", "--with-secrets", env=self.envk).returncode, 0)
        self.assertIn(SECRET, (self.t / "hermes-data/.env").read_text())


if __name__ == "__main__":
    unittest.main()
