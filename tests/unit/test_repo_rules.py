"""Règles du dépôt vérifiables statiquement (CLAUDE.md §3.3, §5.1, §6, §12, ADR 0005)."""
import re, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = [p for d in ("scripts", "bin", "docker") for p in (ROOT / d).rglob("*") if p.is_file()] + [ROOT / "Makefile", ROOT / "Dockerfile"]


def base_env():
    return dict(re.findall(r'^(\w+)=(?:"([^"]*)"|(\S+))', (ROOT / "config/default/hermes-base.env").read_text(), re.M) and
                [(k, a or b) for k, a, b in re.findall(r'^(\w+)=(?:"([^"]*)"|(\S+))', (ROOT / "config/default/hermes-base.env").read_text(), re.M)])


class RepoRules(unittest.TestCase):
    def test_dockerfile_default_base_matches_pinned_env(self):
        e = base_env(); ref = f"{e['HERMES_IMAGE']}@{e['HERMES_DIGEST']}"
        self.assertIn(f"ARG HERMES_REF={ref}", (ROOT / "Dockerfile").read_text())
        self.assertRegex(e["HERMES_DIGEST"], r"^sha256:[0-9a-f]{64}$")

    def test_no_compose_no_latest_no_platform(self):
        self.assertEqual([p.name for p in ROOT.iterdir() if re.match(r"(docker-)?compose.*\.ya?ml$", p.name)], [])
        for p in SCRIPTS:
            t = re.sub(r"(?m)^\s*#.*", "", p.read_text("utf-8", errors="ignore"))   # commentaires exclus
            self.assertNotRegex(t, r"(?m)^\s*(sudo\s+)?docker(-compose| compose)\s+(up|down|run|build|pull|ps|-f)\b", f"{p}")
            self.assertNotRegex(t, r"--platform|linux/(arm64|amd64)|TARGETARCH", f"{p}")
            self.assertNotRegex(re.sub(r"#.*", "", t), r"(?<!\*):latest\b", f"{p}")  # `*:latest` = garde-fou de check.sh

    def test_dockerfile_keeps_official_entrypoint_and_publishes_no_port(self):
        t = (ROOT / "Dockerfile").read_text()
        self.assertNotRegex(t, r"(?m)^\s*(ENTRYPOINT|EXPOSE)\b"); self.assertNotIn("USER hermes", t)
        self.assertRegex(t, r"(?m)^HEALTHCHECK"); self.assertNotRegex(t, r"(?i)\b(password|secret|token)\s*=")

    def test_run_scripts_publish_no_port_and_never_use_latest(self):
        for f in ("scripts/common/container.sh", "scripts/prod/run.sh", "scripts/dev/run.sh"):
            t = (ROOT / f).read_text(); self.assertNotRegex(t, r"\s-p\s+[\d\[$]|--publish\b|\s-P\s", f)
        self.assertIn("--restart", (ROOT / "scripts/common/container.sh").read_text())

    def test_sensitive_paths_ignored_by_git_and_docker(self):
        for path in ("data/dev/state/syndic.db", ".env", "config/prod/settings.env", "secrets/x", "mail.eml"):
            r = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT); self.assertEqual(r.returncode, 0, path)
        di = (ROOT / ".dockerignore").read_text()
        for must in ("data", "secrets", ".env", "*.db", "tests", ".git"): self.assertIn(must, di.split())

    def test_skills_use_only_cli_not_internals(self):
        for p in (ROOT / "skills").rglob("SKILL.md"):
            self.assertNotRegex(p.read_text(), r"sqlite3|import syndic|PYTHONPATH")


if __name__ == "__main__":
    unittest.main()


class ShellSyntaxTests(unittest.TestCase):
    def test_all_shell_scripts_parse(self):
        import subprocess
        root = Path(__file__).resolve().parents[2]
        files = [*root.glob("scripts/**/*.sh"), *root.glob("docker/**/*.sh"), root / "docker/03-syndic-config", root / "docker/04-syndic-cron", root / "bin/syndic"]
        for f in files:
            r = subprocess.run(["bash", "-n", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{f}: {r.stderr}")
