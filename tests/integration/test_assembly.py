"""Cycle complet d'AG via la CLI : préparation -> convocations -> séance -> votes -> clôture -> PV validé. Sans réseau."""
import contextlib, io, json, os, socket, tempfile, unittest
from pathlib import Path
from unittest import mock

from syndic.cli.__main__ import main

LOTS = [{"id": f"LOT-{i}", "proprietaire_ref": f"P{i}", "tantiemes": t, "email": f"lot{i}@copro.example"}
        for i, t in ((1, 2500), (2, 2500), (3, 2500), (4, 2500))]
COPRO = {"nom": "Copropriété Exemple", "lots": LOTS}
MAJ = {"art24": {"libelle": "art24", "base": "exprimees", "num": 1, "den": 2, "strict": True, "majorite_des_membres": False},
       "art25": {"libelle": "art25", "base": "total", "num": 1, "den": 2, "strict": True, "majorite_des_membres": False},
       "art26": {"libelle": "art26", "base": "total", "num": 2, "den": 3, "strict": False, "majorite_des_membres": True}}
CFG = {"repartition": {"regle_par_defaut": "egalitaire", "nombre_lots": 4, "arrondi": {"methode": "ecart_sur_dernier_lot"}, "exceptions": []},
       "assemblee": {"delai_convocation_jours": 21, "lieu_par_defaut": "Salle test", "quorum_minimum_pourcent": 0, "majorites": MAJ}}


def _no_net(*a, **k): raise AssertionError("réseau interdit")


@mock.patch.object(socket.socket, "connect", _no_net)
class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = Path(self.tmp.name); self.r = r
        (r / "config" / "default").mkdir(parents=True)
        (r / "config" / "default" / "COPROPRIETE.json").write_text(json.dumps(COPRO))
        (r / "config" / "default" / "CONFIG.json").write_text(json.dumps(CFG))
        env = mock.patch.dict(os.environ, {"SYNDIC_CONFIG_DIR": str(r / "config"), "SYNDIC_MODE": "DEV"})
        env.start(); self.addCleanup(env.stop)

    def tearDown(self): self.tmp.cleanup()

    def cli(self, *args, ok=True):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["--data-dir", str(self.r / "data"), *args])
        self.assertEqual(code == 0, ok, err.getvalue() or out.getvalue())
        return json.loads(out.getvalue() if ok else err.getvalue())

    def prepare(self, date="2026-05-16"):
        key = self.cli("ag", "create", "--date", date)["assembly"]
        self.cli("ag", "agenda-add", "--key", key, "--title", "Budget", "--majority", "art24")
        self.cli("ag", "agenda-add", "--key", key, "--title", "Portail", "--majority", "art25")
        self.cli("ag", "agenda-add", "--key", key, "--title", "Gros travaux", "--majority", "art26")
        return key

    def session(self, key, present=("LOT-1", "LOT-2", "LOT-3", "LOT-4")):
        self.cli("ag", "convocations", "--key", key, "--as-of", "2026-04-01")
        self.cli("ag", "mark-convoked", "--key", key, "--on", "2026-04-10", "--approved-by", "Admin")
        self.cli("ag", "open", "--key", key, "--approved-by", "Admin")
        for l in ("LOT-1", "LOT-2", "LOT-3", "LOT-4"):
            self.cli("ag", "attendance", "--key", key, "--lot", l, "--recorded-by", "Admin",
                     *(("--mode", "present", "--attendee", f"P{l[-1]}") if l in present else ("--mode", "absent")))

    def test_full_cycle_with_deterministic_majorities(self):
        key = self.prepare()
        c = self.cli("ag", "convocations", "--key", key, "--as-of", "2026-04-01")
        self.assertEqual((len(c["drafts"]), c["sent"], c["late"], c["deadline"]), (4, 0, False, "2026-04-25"))
        self.assertEqual(len(list((self.r / "data" / "gmail" / "drafts").iterdir())), 4)
        self.assertEqual(len(self.cli("ag", "convocations", "--key", key, "--as-of", "2026-04-01")["drafts"]), 4)
        self.assertEqual(len(list((self.r / "data" / "gmail" / "drafts").iterdir())), 4)   # idempotent
        self.cli("ag", "agenda-add", "--key", key, "--title", "Tardif", "--majority", "art24", ok=False)  # ordre du jour figé
        self.cli("ag", "open", "--key", key, "--approved-by", "Admin", ok=False)                         # pas convoquée
        self.cli("ag", "mark-convoked", "--key", key, "--on", "2026-04-26", "--approved-by", "Admin", ok=False)  # < 21 jours
        self.cli("ag", "mark-convoked", "--key", key, "--on", "2026-04-10", "--approved-by", " ", ok=False)
        self.cli("ag", "mark-convoked", "--key", key, "--on", "2026-04-10", "--approved-by", "Admin")
        self.cli("ag", "open", "--key", key, "--approved-by", "Admin")
        # LOT-4 absent : 3 lots votent
        for l in ("LOT-1", "LOT-2", "LOT-3"):
            self.cli("ag", "attendance", "--key", key, "--lot", l, "--mode", "present", "--attendee", f"P{l[-1]}", "--recorded-by", "Admin")
        self.cli("ag", "close", "--key", key, "--approved-by", "Admin", ok=False)                        # présence incomplète
        self.cli("ag", "attendance", "--key", key, "--lot", "LOT-4", "--mode", "absent", "--recorded-by", "Admin")
        self.cli("ag", "vote", "--key", key, "--item", "1", "--recorded-by", "Admin", "--votes", "LOT-4=pour", ok=False)  # absent
        self.cli("ag", "vote", "--key", key, "--item", "1", "--recorded-by", "Admin", "--votes", "LOT-1=pour,LOT-2=pour,LOT-3=contre")
        self.cli("ag", "vote", "--key", key, "--item", "1", "--recorded-by", "Admin", "--votes", "LOT-1=contre", ok=False)   # pas de modification
        self.cli("ag", "vote", "--key", key, "--item", "2", "--recorded-by", "Admin", "--votes", "LOT-1=pour,LOT-2=pour,LOT-3=abstention")
        self.cli("ag", "vote", "--key", key, "--item", "3", "--recorded-by", "Admin", "--votes", "LOT-1=pour,LOT-2=pour,LOT-3=pour")
        t = self.cli("ag", "tally", "--key", key, "--item", "2")
        self.assertEqual((t["pour_voix"], t["abstention_voix"], t["adopted"]), (5000, 2500, False))   # 5000/10000 : pas > 1/2 du total
        r = self.cli("ag", "close", "--key", key, "--approved-by", "Admin")
        out = {x["position"]: x["outcome"] for x in r["results"]}
        # art24 : 5000 pour / 7500 exprimées -> adoptée ; art25 : rejetée ; art26 : 7500/10000 = 3/4 >= 2/3 et 3 lots sur 4 -> adoptée
        self.assertEqual(out, {1: "ADOPTEE", 2: "REJETEE", 3: "ADOPTEE"})
        self.cli("ag", "vote", "--key", key, "--item", "1", "--recorded-by", "Admin", "--votes", "LOT-1=pour", ok=False)  # séance close
        self.cli("ag", "validate-minutes", "--key", key, "--approved-by", "Admin", ok=False)             # pas de projet
        m = self.cli("ag", "minutes", "--key", key)
        self.assertTrue((self.r / "data" / "drive" / m["draft_path"]).exists())
        self.assertFalse((self.r / "data" / "drive" / "02_ASSEMBLEES_GENERALES").exists() and
                          any((self.r / "data" / "drive" / "02_ASSEMBLEES_GENERALES").rglob("PV_AG_*")))   # rien de définitif avant validation
        self.cli("ag", "validate-minutes", "--key", key, "--approved-by", "", ok=False)
        v = self.cli("ag", "validate-minutes", "--key", key, "--approved-by", "Admin")
        self.assertEqual(v["minutes_path"], "02_ASSEMBLEES_GENERALES/2026/PV_AG_2026-05-16.md")
        self.assertIn("ADOPTÉE", (self.r / "data" / "drive" / v["minutes_path"]).read_text("utf-8"))
        self.assertEqual(self.cli("ag", "search", "--query", "Portail")["hits"][0]["path"], v["minutes_path"])
        titles = [t["title"] for t in self.cli("followup", "list")["tasks"]]
        self.assertFalse(any("convocations" in t for t in titles))                                       # tâche d'échéance fermée
        self.assertEqual(sum("suivre la résolution" in t for t in titles), 2)                           # 2 résolutions adoptées
        self.assertEqual(self.cli("ag", "show", "--key", key)["assembly"]["phase"], "PV_VALIDE")
        self.assertEqual(list((self.r / "data" / "gmail" / "sent").iterdir()), [])                       # jamais d'envoi

    def test_late_convocation_refused_unless_explicit(self):
        key = self.prepare("2026-05-16")
        e = self.cli("ag", "convocations", "--key", key, "--as-of", "2026-05-01", ok=False)
        self.assertIn("délai de convocation dépassé", e["message"])
        late = self.cli("ag", "convocations", "--key", key, "--as-of", "2026-05-01", "--even-if-late")
        self.assertTrue(late["late"]); self.assertEqual(late["sent"], 0)

    def test_close_requires_all_votes_and_quorum(self):
        key = self.prepare(); self.session(key, present=("LOT-1", "LOT-2"))
        e = self.cli("ag", "close", "--key", key, "--approved-by", "Admin", ok=False)
        self.assertIn("votes manquants", e["message"])

    def test_rules_come_from_config_and_are_validated(self):
        bad = {**CFG, "assemblee": {**CFG["assemblee"], "delai_convocation_jours": -1}}
        (self.r / "config" / "default" / "CONFIG.json").write_text(json.dumps(bad))
        e = self.cli("ag", "create", "--date", "2026-05-16", "--place", "X", ok=False)
        self.assertIn("delai_convocation_jours", e["message"])
        (self.r / "config" / "default" / "CONFIG.json").write_text(json.dumps({**CFG, "assemblee": {**CFG["assemblee"], "delai_convocation_jours": 30}}))
        self.assertEqual(self.cli("ag", "create", "--date", "2026-05-16", "--place", "X")["convocation_deadline"], "2026-04-16")

    def test_votes_need_tantiemes(self):
        (self.r / "config" / "default" / "COPROPRIETE.json").write_text(json.dumps(
            {**COPRO, "lots": [{**l, "tantiemes": None} for l in LOTS]}))
        key = self.prepare(); self.session(key)
        e = self.cli("ag", "tally", "--key", key, "--item", "1", ok=False)
        self.assertIn("tantièmes", e["message"])

if __name__ == "__main__":
    unittest.main()
