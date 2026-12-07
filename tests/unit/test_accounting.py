import unittest
from syndic.services import accounting as A
from syndic.services import config as C

COPRO = {"nom": "X", "lots": [{"id": f"LOT-{i}", "tantiemes": t} for i, t in enumerate((100, 200, 300, 400), 1)]}
CFG = {"repartition": {"regle_par_defaut": "egalitaire", "nombre_lots": 4,
                       "arrondi": {"methode": "ecart_sur_dernier_lot"}, "exceptions": []}}


class AmountTests(unittest.TestCase):
    def test_parse(self):
        for t, c in (("100", 10000), ("1234,56", 123456), ("1 234.5", 123450), ("0.01", 1)):
            self.assertEqual(A.parse_amount_cents(t), c)
        for bad in ("", "-5", "0", "12.345", "abc", "1e3", "1,2,3"):
            with self.assertRaises(A.AccountingError): A.parse_amount_cents(bad)


class SplitTests(unittest.TestCase):
    def test_equal_split_exact_total(self):
        r = A.call_for_funds(10000, COPRO, CFG)
        self.assertEqual(list(r["shares_cents"].values()), [2500] * 4)
        r = A.call_for_funds(10001, COPRO, CFG)          # reste de 1 centime sur le dernier lot
        self.assertEqual(list(r["shares_cents"].values()), [2500, 2500, 2500, 2501])
        self.assertEqual(r["shares"]["LOT-4"], "25.01")

    def test_sum_always_equals_total(self):
        for rounding in ("ecart_sur_dernier_lot", "plus_grand_reste"):
            for total in (1, 3, 99, 100001, 123457, 999999):
                for w in ({"a": 1, "b": 1, "c": 1, "d": 1}, {"a": 100, "b": 200, "c": 300, "d": 400}, {"a": 1, "b": 6}):
                    self.assertEqual(sum(A.split(total, w, rounding).values()), total)

    def test_tantiemes_and_largest_remainder(self):
        cfg = {"repartition": {"regle_par_defaut": "tantiemes", "arrondi": {"methode": "plus_grand_reste"}, "exceptions": []}}
        self.assertEqual(list(A.call_for_funds(10000, COPRO, cfg)["shares_cents"].values()), [1000, 2000, 3000, 4000])
        self.assertEqual(A.split(100, {"a": 1, "b": 1, "c": 1}, "plus_grand_reste"), {"a": 34, "b": 33, "c": 33})

    def test_documented_exception_replaces_default_only_for_its_type(self):
        cfg = {"repartition": {**CFG["repartition"], "exceptions": [
            {"type": "toiture", "regle": "explicite", "reference": "PV AG 2026 résolution 4",
             "parts": {"LOT-1": 1, "LOT-2": 1, "LOT-3": 0 + 2, "LOT-4": 0 + 2}}]}}
        r = A.call_for_funds(6000, COPRO, cfg, "toiture")
        self.assertEqual((list(r["shares_cents"].values()), r["rule_source"]), ([1000, 1000, 2000, 2000], "exception:PV AG 2026 résolution 4"))
        self.assertEqual(A.call_for_funds(6000, COPRO, cfg, "entretien")["rule"], "egalitaire")

    def test_invalid_inputs(self):
        for args in ((0, {"a": 1}), (10, {}), (10, {"a": 0}), (10, {"a": 1.5})):
            with self.assertRaises(A.AccountingError): A.split(*args, "plus_grand_reste")
        with self.assertRaises(A.AccountingError): A.split(10, {"a": 1}, "au_hasard")


class ReconcileTests(unittest.TestCase):
    EXP = {"LOT-1": 2500, "LOT-2": 2500, "LOT-3": 2500, "LOT-4": 2501}

    def test_complete_partial_over_unpaid_unmatched(self):
        r = A.reconcile(self.EXP, [{"lot": "LOT-1", "amount_cents": 2500},
                                   {"lot": "LOT-2", "amount_cents": 1000}, {"lot": "LOT-2", "amount_cents": 1000},
                                   {"lot": "LOT-3", "amount_cents": 3000}, {"lot": "INCONNU", "amount_cents": 500}])
        st = {k: v["status"] for k, v in r["lots"].items()}
        self.assertEqual(st, {"LOT-1": "PAID", "LOT-2": "PARTIAL", "LOT-3": "OVERPAID", "LOT-4": "UNPAID"})
        self.assertEqual(r["lots"]["LOT-2"]["balance_cents"], 500)
        self.assertEqual(len(r["unmatched"]), 1); self.assertFalse(r["all_paid"])

    def test_all_paid_and_bad_payment(self):
        r = A.reconcile(self.EXP, [{"lot": k, "amount_cents": v} for k, v in self.EXP.items()])
        self.assertTrue(r["all_paid"])
        with self.assertRaises(A.AccountingError): A.reconcile(self.EXP, [{"lot": "LOT-1", "amount_cents": -1}])


class ConfigValidationTests(unittest.TestCase):
    def test_template_is_flagged_not_silently_accepted(self):
        roots = [C.builtin_root()]  # modèle livré seul : ni surcharge DEV fictive, ni SYNDIC_CONFIG_DIR
        copro, cfg = C.load("COPROPRIETE.json", "PROD_SAFE", roots), C.load("CONFIG.json", "PROD_SAFE", roots)
        self.assertTrue(any("nom" in p for p in C.problems(copro, cfg)))

    def test_consistent_config(self):
        self.assertEqual(C.problems(COPRO, CFG), [])
        self.assertTrue(C.problems({**COPRO, "lots": COPRO["lots"][:3]}, CFG))


if __name__ == "__main__":
    unittest.main()
