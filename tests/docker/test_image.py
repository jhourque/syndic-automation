"""Tests de l'image dans un vrai conteneur (SYNDIC_DOCKER_TESTS=1 ; `make image-test`).

Parcours PROD_SAFE complet avec des répertoires jetables : lancement par scripts/prod/run.sh, état, suppression et
recréation du conteneur, arrêt brutal, droits de fichiers, instance unique, absence de secrets dans l'image.
"""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENABLED = os.environ.get("SYNDIC_DOCKER_TESTS") == "1"
LOTS = [{"id": f"LOT-{i}", "proprietaire_ref": f"P{i}", "tantiemes": None, "email": f"lot{i}@copro.example"} for i in range(1, 5)]


def sh(*cmd, check=True, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=ROOT)
    if check and r.returncode:
        raise AssertionError(f"{' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r


@unittest.skipUnless(ENABLED, "SYNDIC_DOCKER_TESTS=1 requis")
class ImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="syndic-imgtest-"))
        for d, m in (("hermes-data", 0o755), ("business-data", 0o755), ("secrets", 0o700), ("backups", 0o700)):
            (cls.tmp / d).mkdir(mode=m); (cls.tmp / d).chmod(m)
        cfg = cls.tmp / "business-data" / "config" / "default"; cfg.mkdir(parents=True)
        (cfg / "COPROPRIETE.json").write_text(json.dumps({"nom": "Copropriété Exemple", "lots": LOTS}))
        cls.name = f"syndic-imgtest-{os.getpid()}"
        settings = cls.tmp / "settings.env"
        settings.write_text(f"SYNDIC_HOST_ROOT={cls.tmp}\nSYNDIC_CONTAINER_NAME={cls.name}\n"
                            f"SYNDIC_UID={os.getuid()}\nSYNDIC_GID={os.getgid()}\nSYNDIC_MIN_FREE_MB=100\n")
        cls.env = {**os.environ, "SYNDIC_SETTINGS": str(settings)}
        cls.image = sh("bash", "-c", ". scripts/common/lib.sh; image_tag").stdout.strip()
        try:
            sh("scripts/prod/run.sh", env=cls.env)
        except BaseException:
            cls.tearDownClass(); raise

    @classmethod
    def tearDownClass(cls):
        sh("docker", "rm", "-f", cls.name, check=False); sh("docker", "rm", "-f", cls.name + "-bis", check=False)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def x(self, *cmd, **kw): return sh("docker", "exec", self.name, *cmd, **kw)
    def syndic(self, *a): return json.loads(self.x("syndic", *a).stdout)

    def test_01_container_hardening_and_metadata(self):
        i = json.loads(sh("docker", "inspect", self.name).stdout)[0]
        self.assertEqual(i["HostConfig"]["RestartPolicy"]["Name"], "unless-stopped")
        self.assertEqual(i["HostConfig"]["PortBindings"] or {}, {}); self.assertEqual(i["NetworkSettings"]["Ports"] or {}, {})
        self.assertGreater(i["HostConfig"]["Memory"], 0)
        self.assertIn("SYNDIC_MODE=PROD_SAFE", i["Config"]["Env"])
        self.assertEqual(i["State"]["Health"]["Status"], "healthy")
        lab = json.loads(sh("docker", "image", "inspect", self.image).stdout)[0]["Config"]["Labels"]
        self.assertEqual(lab["org.opencontainers.image.version"], (ROOT / "VERSION").read_text().strip())
        self.assertRegex(lab["org.opencontainers.image.base.name"], r"@sha256:[0-9a-f]{64}$")
        self.assertRegex(lab["org.opencontainers.image.revision"], r"^[0-9a-f]{40}$")

    def test_02_skills_loaded_by_hermes_without_manual_step(self):
        out = self.x("hermes", "skills", "list").stdout
        for n in ("copro-admin", "copro-accounting", "copro-ag", "copro-documents", "copro-emails", "copro-followup"):
            self.assertIn(n, out)
        # l'agent tourne sous l'utilisateur hermes : il ne peut modifier ni les skills ni le code livrés
        for path in ("/opt/syndic/skills/copro-admin/SKILL.md", "/opt/syndic/src/syndic/__init__.py", "/opt/syndic/skills/x"):
            r = sh("docker", "exec", "-u", "hermes", self.name, "sh", "-c", f"echo x >> {path}", check=False)
            self.assertNotEqual(r.returncode, 0, path)

    def test_03_state_survives_container_deletion_and_recreation(self):
        r = self.syndic("accounting", "prepare-call", "--amount", "1000,01", "--period", "2026-T1", "--label", "Entretien")
        key = r["operation"]; self.assertEqual(r["shares_cents"]["LOT-4"], 25001)          # config effective superposée
        sh("scripts/prod/stop.sh", env=self.env)
        self.assertEqual(sh("docker", "ps", "-aq", "--filter", f"name=^/{self.name}$").stdout.strip(), "")
        sh("scripts/prod/run.sh", env=self.env)
        self.assertEqual(self.syndic("accounting", "show", "--key", key)["status"], "WAITING_APPROVAL")
        self.assertEqual(self.syndic("status")["version"], 2)

    def test_04_abrupt_kill_then_restart_keeps_state(self):
        key = self.syndic("accounting", "prepare-call", "--amount", "500", "--period", "2026-T2", "--label", "Kill")["operation"]
        sh("docker", "kill", self.name); sh("docker", "start", self.name)
        sh("bash", "-c", f"for i in $(seq 40); do [ \"$(docker inspect -f '{{{{.State.Health.Status}}}}' {self.name})\" = healthy ] && exit 0; sleep 3; done; exit 1")
        self.assertEqual(self.syndic("accounting", "show", "--key", key)["status"], "WAITING_APPROVAL")

    def test_05_no_root_owned_files_in_volumes(self):
        self.syndic("status")                                                              # lancé en root : doit redescendre
        bad = [str(p) for d in ("business-data", "hermes-data") for p in (self.tmp / d).rglob("*")
               if p.lstat().st_uid != os.getuid()]
        self.assertEqual(bad[:5], [])

    def test_06_single_instance_enforced(self):
        env = {**self.env, "SYNDIC_CONTAINER_NAME": self.name + "-bis"}
        r = sh("scripts/prod/run.sh", env=env, check=False)
        self.assertNotEqual(r.returncode, 0); self.assertIn("déjà monté", r.stdout + r.stderr)

    def test_07_no_secret_or_business_data_in_image(self):
        r = sh("docker", "run", "--rm", "--entrypoint", "sh", self.image, "-c",
               "find /opt/syndic -type f \\( -name '*.db' -o -name '.env*' -o -name '*.eml' -o -name '*.pem' -o -name 'token*' \\) | head; "
               "grep -rIl -E 'sk-or-[A-Za-z0-9]{10,}|GOCSPX-[A-Za-z0-9_-]{20,}|ya29\\.[A-Za-z0-9_-]{20,}|1//[0-9A-Za-z_-]{30,}|BEGIN (RSA )?PRIVATE KEY' /opt/syndic | head; echo END")
        self.assertEqual(r.stdout.strip(), "END")

    def test_08_prod_safe_refuses_actions_needing_google(self):
        r = self.x("syndic", "emails", "list", check=False)
        self.assertEqual(r.returncode, 1); self.assertIn("DRIVE.json", r.stderr)   # Google non configuré : refus explicite

    def test_09_periodic_job_in_hermes_cron_without_llm(self):
        hm = ("docker", "exec", "-u", "hermes", self.name, "hermes")
        def jobs(name="syndic-poll"):
            d = json.loads(sh("docker", "exec", self.name, "cat", "/opt/data/cron/jobs.json").stdout)
            return [j for j in (d["jobs"] if isinstance(d, dict) else d) if j.get("name") == name]
        self.assertEqual(len(jobs()), 1); self.assertEqual(len(jobs("syndic-backup")), 1)       # sauvegarde quotidienne vers Drive (ADR 0010)
        for script in ("syndic-poll.sh", "syndic-backup.sh"):
            sh("docker", "exec", self.name, "test", "-x", f"/opt/data/scripts/{script}")
        sh("scripts/prod/stop.sh", env=self.env); sh("scripts/prod/run.sh", env=self.env)       # le conteneur est jetable, la tâche persiste
        self.assertEqual(len(jobs()), 1); self.assertEqual(len(jobs("syndic-backup")), 1)                                                     # pas de doublon au redémarrage
        self.assertIn("running", sh(*hm, "cron", "status").stdout.lower())                   # le planificateur tourne dans la passerelle
        self.assertEqual(sh("docker", "port", self.name).stdout.strip(), "")                 # aucun port publié
        jid = jobs()[0]["id"]
        sh(*hm, "cron", "run", jid)
        sh("bash", "-c", f"for i in $(seq 40); do docker exec -u hermes {self.name} hermes cron runs 2>/dev/null | grep -q completed && exit 0; sleep 3; done; exit 1")


if __name__ == "__main__":
    unittest.main()
