"""Scénarios métier de bout en bout via la CLI (ce que les skills appellent), sans réseau."""
import contextlib, io, json, os, socket, tempfile, unittest
from pathlib import Path
from unittest import mock

from syndic.cli.__main__ import main

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "gmail"
LOTS = [{"id": f"LOT-{i}", "proprietaire_ref": f"P{i}", "tantiemes": None, "email": f"lot{i}@copro.example"} for i in range(1, 5)]
COPRO = {"nom": "Copropriété Exemple", "lots": LOTS}
CFG = {"repartition": {"regle_par_defaut": "egalitaire", "nombre_lots": 4,
                       "arrondi": {"methode": "ecart_sur_dernier_lot"}, "exceptions": []}}


def _no_net(*a, **k): raise AssertionError("réseau interdit")


@mock.patch.object(socket.socket, "connect", _no_net)
class CliScenarios(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = Path(self.tmp.name); self.r = r
        (r / "config" / "default").mkdir(parents=True)
        (r / "config" / "default" / "COPROPRIETE.json").write_text(json.dumps(COPRO))
        (r / "config" / "default" / "CONFIG.json").write_text(json.dumps(CFG))
        (r / "data" / "gmail" / "fixtures").mkdir(parents=True)
        for f in FIX.iterdir(): (r / "data" / "gmail" / "fixtures" / f.name).write_bytes(f.read_bytes())
        env = mock.patch.dict(os.environ, {"SYNDIC_CONFIG_DIR": str(r / "config"), "SYNDIC_MODE": "DEV"})
        env.start(); self.addCleanup(env.stop)

    def tearDown(self): self.tmp.cleanup()

    def run_cli(self, *args, ok=True):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["--data-dir", str(self.r / "data"), *args])
        self.assertEqual(code == 0, ok, err.getvalue() or out.getvalue())
        return json.loads(out.getvalue() if ok else err.getvalue())

    def test_classify_pending_document_creates_folder_and_closes_task(self):
        self.run_cli("emails", "ingest", "--id", "msg-0002@fixture")        # devis sans dossier -> validation
        pend = self.run_cli("documents", "to-validate")["documents"]
        self.assertEqual(len(pend), 1); path = pend[0]["path"]
        self.assertEqual(self.run_cli("emails", "ingest", "--id", "msg-0002@fixture", "--dossier", "X")["attachments"], [])
        self.run_cli("documents", "classify", "--path", path, "--folder", "04_TRAVAUX_CONTRATS/../x", "--approved-by", "Admin", ok=False)
        self.run_cli("documents", "classify", "--path", path, "--folder", "99_AUTRE", "--approved-by", "Admin", ok=False)
        self.run_cli("documents", "classify", "--path", path, "--folder", "04_TRAVAUX_CONTRATS/TOITURE_2026", "--approved-by", " ", ok=False)
        r = self.run_cli("documents", "classify", "--path", path, "--folder", "04_TRAVAUX_CONTRATS/TOITURE_2026",
                         "--approved-by", "Admin", "--type", "devis")
        self.assertEqual(r["to"], "04_TRAVAUX_CONTRATS/TOITURE_2026/devis_toiture.pdf")
        self.assertTrue((self.r / "data" / "drive" / r["to"]).exists())
        self.assertEqual(self.run_cli("documents", "to-validate")["documents"], [])
        self.assertEqual([t for t in self.run_cli("followup", "list")["tasks"] if t["title"].startswith("Classer")], [])
        self.assertEqual(self.run_cli("documents", "metadata", "--path", r["to"])["custom"]["gmail_message_id"], "msg-0002@fixture")

    def test_call_for_funds_flow_and_traceability(self):
        r = self.run_cli("accounting", "prepare-call", "--amount", "1000,01", "--period", "2026-T1", "--label", "Entretien")
        self.assertEqual((list(r["shares_cents"].values()), r["status"]), ([25000, 25000, 25000, 25001], "WAITING_APPROVAL"))
        key = r["operation"]
        again = self.run_cli("accounting", "prepare-call", "--amount", "1000.01", "--period", "2026-T1", "--label", "Entretien")
        self.assertFalse(again["created"])
        n = self.run_cli("accounting", "notices", "--key", key, "--label", "Entretien", "--due", "2026-04-15")
        self.assertEqual((len(n["drafts"]), n["sent"]), (4, 0))
        self.assertEqual(len(list((self.r / "data" / "gmail" / "sent").iterdir())), 0)   # rien envoyé
        self.assertEqual(len(self.run_cli("accounting", "notices", "--key", key, "--label", "Entretien", "--due", "2026-04-15")["drafts"]), 4)
        self.assertEqual(len(list((self.r / "data" / "gmail" / "drafts").iterdir())), 4)  # sans doublon

    def test_reconcile_creates_followups(self):
        key = self.run_cli("accounting", "prepare-call", "--amount", "100", "--period", "p", "--label", "x")["operation"]
        pay = self.r / "pay.json"
        pay.write_text(json.dumps([{"lot": "LOT-1", "amount_cents": 2500}, {"lot": "LOT-2", "amount_cents": 1000}]))
        res = self.run_cli("accounting", "reconcile", "--key", key, "--payments", str(pay))
        self.assertEqual([v["status"] for v in res["lots"].values()], ["PAID", "PARTIAL", "UNPAID", "UNPAID"])
        titles = [t["title"] for t in self.run_cli("followup", "list")["tasks"]]
        self.assertTrue(any("LOT-2" in t and "PARTIAL" in t for t in titles))

    def test_unusable_config_blocks_calculation(self):
        (self.r / "config" / "default" / "COPROPRIETE.json").write_text(json.dumps({**COPRO, "nom": "A_RENSEIGNER"}))
        e = self.run_cli("accounting", "prepare-call", "--amount", "100", "--period", "p", "--label", "x", ok=False)
        self.assertIn("configuration incomplète", e["message"])
        self.assertFalse(self.run_cli("admin", "validate")["ok"])

    def test_invoice_flow_duplicate_followup_and_human_closure(self):
        self.run_cli("emails", "ingest", "--id", "msg-0001@fixture")
        # même pièce reçue dans un 2e email : doublon, rien de recopié, pas de 2e tâche
        dup = json.loads((FIX / "devis_toiture.json").read_text()); src = json.loads((FIX / "devis_toiture.json").read_text())
        import base64
        pdf = base64.b64encode(b"%PDF-1.4 FIXTURE FACTURE 0001").decode()
        dup.update(id="msg-dup@fixture", subject="Facture mars (relance)", attachments=[{"filename": "facture_2026-03.pdf", "content_b64": pdf}])
        (self.r / "data" / "gmail" / "fixtures" / "dup.json").write_text(json.dumps(dup))
        r = self.run_cli("emails", "ingest", "--id", "msg-dup@fixture")
        self.assertEqual(r["attachments"][0]["status"], "DUPLICATE")
        tasks = self.run_cli("followup", "list")["tasks"]; self.assertEqual(len(tasks), 1)
        found = self.run_cli("documents", "search", "--sha256", r["attachments"][0]["sha256"])["hits"]
        self.assertEqual(found, ["03_COMPTABILITE/2026/facture_2026-03.pdf"])
        self.run_cli("followup", "complete", "--key", tasks[0]["idempotency_key"], "--by", "Admin Exemple")
        self.assertEqual(self.run_cli("followup", "list")["tasks"], [])
        self.run_cli("followup", "complete", "--key", tasks[0]["idempotency_key"], "--by", " ", ok=False)

    def test_unknown_attachment_goes_to_validation_and_is_listed(self):
        self.run_cli("emails", "ingest", "--id", "msg-0003@fixture")
        docs = self.run_cli("documents", "to-validate")["documents"]
        self.assertEqual(len(docs), 1); self.assertIn("aucune règle", docs[0]["reason"])

    def test_ag_search_pv_and_decision(self):
        d = self.r / "data" / "drive" / "02_ASSEMBLEES_GENERALES" / "2026"; d.mkdir(parents=True)
        (d / "PV_AG_2026.txt").write_text("Résolution 4 : réfection de la toiture, répartition selon tantièmes.\nRésolution 5 : divers.", "utf-8")
        (d / "convocation.pdf").write_bytes(b"%PDF")
        r = self.run_cli("ag", "search", "--query", "resolution 4")
        self.assertEqual([h["path"] for h in r["hits"]], ["02_ASSEMBLEES_GENERALES/2026/PV_AG_2026.txt"])
        self.assertIn("toiture", r["hits"][0]["snippets"][0])
        self.assertIn("02_ASSEMBLEES_GENERALES/2026/convocation.pdf", r["not_searchable_by_content"])

    def test_notice_prepared_then_validated_then_traced(self):
        self.run_cli("emails", "draft-reply", "--id", "msg-0001@fixture", "--body", "Bien reçu.")
        self.run_cli("emails", "send", "--correlation", "reply-msg-0001@fixture", "--approved-by", " ", ok=False)
        self.assertEqual(len(list((self.r / "data" / "gmail" / "sent").iterdir())), 0)
        self.run_cli("emails", "send", "--correlation", "reply-msg-0001@fixture", "--approved-by", "Admin Exemple")
        self.assertEqual(len(list((self.r / "data" / "gmail" / "sent").iterdir())), 1)
        import sqlite3
        c = sqlite3.connect(self.r / "data" / "state" / "syndic.db")
        self.assertEqual(c.execute("SELECT approved_by, decision FROM approvals").fetchall(), [("Admin Exemple", "APPROVED")])

    def test_non_dev_mode_refused_and_send_disabled_in_prod_safe(self):
        with mock.patch.dict(os.environ, {"SYNDIC_MODE": "PROD_SAFE"}):
            self.assertTrue(self.run_cli("admin", "validate")["ok"])                       # sans adaptateur : permis
            self.assertIn("DRIVE.json", self.run_cli("emails", "list", ok=False)["message"])   # PROD_SAFE : config Drive absente
            self.assertIn("envoi désactivé", self.run_cli("emails", "send", "--correlation", "x",
                                                         "--approved-by", "Admin", ok=False)["message"])


if __name__ == "__main__":
    unittest.main()
