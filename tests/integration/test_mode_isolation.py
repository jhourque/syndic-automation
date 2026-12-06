"""DEV ne peut jamais joindre Google ; PROD_SAFE utilise les adaptateurs Google, sans envoi (CLAUDE.md §15.4)."""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

from syndic.adapters import factory
from syndic.adapters.google.http import Response
from syndic.cli.__main__ import main
from tests.fakes.google import FakeGoogle

ROOT = Path(__file__).resolve().parents[2]
TOPS = ["01_ADMINISTRATION", "02_ASSEMBLEES_GENERALES", "03_COMPTABILITE", "04_TRAVAUX_CONTRATS", "05_HERMES"]
SC = "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/drive.file https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.compose"


class DevIsolation(unittest.TestCase):
    def test_dev_cli_never_imports_google_or_network_modules(self):
        with tempfile.TemporaryDirectory() as d:
            code = ("import sys; from syndic.cli.__main__ import main\n"
                    f"main(['--data-dir', {d!r}, 'emails', 'list']); main(['--data-dir', {d!r}, 'documents', 'to-validate'])\n"
                    "bad=[m for m in sys.modules if m.startswith('syndic.adapters.google') or m in ('urllib.request','http.client','ssl')]\n"
                    "print(bad)")
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT,
                               env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "SYNDIC_MODE": "DEV"})
            self.assertEqual(r.stdout.strip().splitlines()[-1], "[]", r.stderr)

    def test_dev_factory_never_builds_google_adapters(self):
        with tempfile.TemporaryDirectory() as d:
            docs, mail = factory.build("DEV", Path(d))
            self.assertEqual((type(docs).__name__, type(mail).__name__), ("LocalDriveAdapter", "GmailMockAdapter"))
        with self.assertRaises(factory.AdapterError): factory.build("PROD", Path("."))


class ProdSafeWiring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = Path(self.tmp.name); self.r = r
        (r / "secrets").mkdir(); (r / "cfg" / "prod").mkdir(parents=True); (r / "data").mkdir()
        (r / "secrets" / "google_client.json").write_text(json.dumps({"installed": {"client_id": "i", "client_secret": "s"}}))
        (r / "secrets" / "google_token.json").write_text(json.dumps({"refresh_token": "rt", "scope": SC}))
        self.fake = FakeGoogle()
        self.fake.add_message("m1", "F <f@x.example>", "s@c.example", "Facture mars", "voir pj", [("facture.pdf", b"%PDF")])
        self.ids = {n: self.fake.folder(n) for n in TOPS}
        self.fake.drive_file("PV_2026.txt", self.fake.folder("2026", self.ids["02_ASSEMBLEES_GENERALES"]), "Résolution 4 : toiture".encode())
        (r / "cfg" / "prod" / "DRIVE.json").write_text(json.dumps({"folders": self.ids}))
        env = mock.patch.dict(os.environ, {"SYNDIC_MODE": "PROD_SAFE", "SYNDIC_SECRETS_DIR": str(r / "secrets"),
                                           "SYNDIC_CONFIG_DIR": str(r / "cfg")})
        env.start(); self.addCleanup(env.stop)
        p = mock.patch("syndic.adapters.google.http.UrllibTransport", lambda: self.fake); p.start(); self.addCleanup(p.stop)

    def tearDown(self): self.tmp.cleanup()

    def cli(self, *a, ok=True):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["--data-dir", str(self.r / "data"), *a])
        self.assertEqual(code == 0, ok, err.getvalue() or out.getvalue())
        return json.loads(out.getvalue() if ok else err.getvalue())

    def test_read_paths_use_google_adapters(self):
        self.assertEqual(self.cli("emails", "list")["messages"][0]["subject"], "Facture mars")
        hits = self.cli("ag", "search", "--query", "resolution 4")["hits"]
        self.assertEqual([h["path"] for h in hits], ["02_ASSEMBLEES_GENERALES/2026/PV_2026.txt"])

    def test_ingest_files_invoice_in_drive_and_creates_followup_but_sends_nothing(self):
        r = self.cli("emails", "ingest", "--id", "m1")
        self.assertEqual(r["attachments"][0]["destination"], "03_COMPTABILITE/2026/facture.pdf")
        self.assertEqual(len(self.cli("followup", "list")["tasks"]), 1)
        self.cli("emails", "draft-reply", "--id", "m1", "--body", "Bien reçu")
        self.assertEqual(len(self.fake.drafts), 1)
        self.assertIn("envoi désactivé", self.cli("emails", "send", "--correlation", "reply-m1", "--approved-by", "Admin", ok=False)["message"])
        self.assertFalse(any(u.endswith("/drafts/send") for _, u, _ in self.fake.calls))
        self.assertEqual(self.cli("emails", "ingest", "--id", "m1")["attachments"], [])      # idempotent

    def test_recover_now_runs_in_prod_safe(self):
        rep = self.cli("recover"); self.assertEqual(rep["emails_discovered"], ["m1"])

    def test_misconfiguration_is_reported_clearly(self):
        (self.r / "cfg" / "prod" / "DRIVE.json").write_text(json.dumps({"folders": {**self.ids, "05_HERMES": "A_RENSEIGNER"}}))
        self.assertIn("05_HERMES", self.cli("emails", "list", ok=False)["message"])
        (self.r / "cfg" / "prod" / "DRIVE.json").write_text(json.dumps({"folders": self.ids}))
        (self.r / "secrets" / "google_token.json").unlink()
        self.assertIn("authentification", self.cli("emails", "list", ok=False)["message"])
        (self.r / "secrets" / "google_token.json").write_text(json.dumps({"refresh_token": "rt", "scope": SC + " https://mail.google.com/"}))
        self.assertIn("scopes non autorisés", self.cli("emails", "list", ok=False)["message"])


if __name__ == "__main__":
    unittest.main()
