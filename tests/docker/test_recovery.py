"""Reconstruction complète (recover.sh) et retour arrière du déploiement, avec un vrai conteneur (SYNDIC_DOCKER_TESTS=1)."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENABLED = os.environ.get("SYNDIC_DOCKER_TESTS") == "1"
LOTS = [{"id": f"LOT-{i}", "proprietaire_ref": f"P{i}", "tantiemes": None, "email": f"lot{i}@copro.example"} for i in range(1, 5)]


def sh(*cmd, check=True, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=ROOT, input="")
    if check and r.returncode:
        raise AssertionError(f"{' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r


@unittest.skipUnless(ENABLED, "SYNDIC_DOCKER_TESTS=1 requis")
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="syndic-rectest-"))
        for d, m in (("hermes-data", 0o755), ("business-data", 0o755), ("secrets", 0o700), ("backups", 0o700)):
            (self.tmp / d).mkdir(mode=m); (self.tmp / d).chmod(m)
        cfg = self.tmp / "business-data" / "config" / "default"; cfg.mkdir(parents=True)
        (cfg / "COPROPRIETE.json").write_text(json.dumps({"nom": "Copropriété Exemple", "lots": LOTS}))
        sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(self.tmp / "priv.pem"),
           "-out", str(self.tmp / "backup-cert.pem"), "-days", "30", "-subj", "/CN=test")
        self.name = f"syndic-rectest-{os.getpid()}"
        (self.tmp / "settings.env").write_text(
            f"SYNDIC_HOST_ROOT={self.tmp}\nSYNDIC_CONTAINER_NAME={self.name}\nSYNDIC_UID={os.getuid()}\nSYNDIC_GID={os.getgid()}\n"
            "SYNDIC_MIN_FREE_MB=100\nSYNDIC_HEALTH_TIMEOUT=90\n")
        self.env = {**os.environ, "SYNDIC_SETTINGS": str(self.tmp / "settings.env")}
        self.envk = {**self.env, "SYNDIC_BACKUP_PRIVATE_KEY": str(self.tmp / "priv.pem")}
        self.image = sh("bash", "-c", ". scripts/common/lib.sh; image_tag").stdout.strip()
        self.addCleanup(lambda: (sh("docker", "rm", "-f", self.name, check=False), shutil.rmtree(self.tmp, ignore_errors=True)))

    def syndic(self, *a): return json.loads(sh("docker", "exec", self.name, "syndic", *a).stdout)

    def test_full_recovery_from_backup_after_total_loss(self):
        sh("scripts/prod/run.sh", env=self.env)
        key = self.syndic("accounting", "prepare-call", "--amount", "1000,01", "--period", "2026-T1", "--label", "Entretien")["operation"]
        sh("scripts/backup/backup.sh", env=self.env)
        # perte totale : conteneur et volumes
        sh("scripts/prod/stop.sh", env=self.env)
        for d in ("hermes-data", "business-data"):
            shutil.rmtree(self.tmp / d); (self.tmp / d).mkdir()
        sh("scripts/prod/recover.sh", env={**self.envk, "CONFIRM": "yes", "BACKUP": "latest"})
        self.assertEqual(self.syndic("accounting", "show", "--key", key)["status"], "WAITING_APPROVAL")
        reports = sorted((self.tmp / "releases").glob("*-recover-report.json")); self.assertTrue(reports)
        rep = json.loads(reports[-1].read_text()); self.assertIn(rep["overall"], ("OK", "PARTIAL"))
        self.assertTrue((self.tmp / "releases" / "current.json").exists())

    def test_deploy_rolls_back_when_new_image_unhealthy(self):
        sh("scripts/prod/run.sh", env=self.env)
        key = self.syndic("accounting", "prepare-call", "--amount", "500", "--period", "2026-T2", "--label", "Avant")["operation"]
        bad = f"syndic-hermes:badtest-{os.getpid()}"
        df = self.tmp / "Dockerfile.bad"; df.write_text(f"FROM {self.image}\nHEALTHCHECK --interval=2s --retries=1 --start-period=1s CMD false\n")
        sh("docker", "build", "-q", "-f", str(df), "-t", bad, str(self.tmp))
        self.addCleanup(lambda: sh("docker", "rmi", "-f", bad, check=False))
        r = sh("scripts/prod/deploy.sh", env={**self.env, "SYNDIC_DEPLOY_IMAGE": bad, "SKIP_TESTS": "yes", "SYNDIC_HEALTH_TIMEOUT": "40"}, check=False)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sh("docker", "inspect", "-f", "{{.Config.Image}}", self.name).stdout.strip(), self.image)
        self.assertEqual(self.syndic("accounting", "show", "--key", key)["status"], "WAITING_APPROVAL")
        self.assertTrue(any("predeploy" in p.name for p in (self.tmp / "backups").iterdir()))


if __name__ == "__main__":
    unittest.main()
