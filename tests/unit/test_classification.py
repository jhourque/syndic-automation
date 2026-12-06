import unittest
from syndic.services.classification import classify, VALIDATION_DIR


class ClassificationTests(unittest.TestCase):
    def test_rules(self):
        c = classify("facture_2026-03.pdf", "x", 2026); self.assertEqual((c.category, c.folder), ("facture", "03_COMPTABILITE/2026"))
        c = classify("Relevé bancaire mars.pdf", "x", 2026); self.assertEqual(c.category, "releve_bancaire")
        c = classify("PV_AG_2026.pdf", "x", 2026); self.assertEqual(c.folder, "02_ASSEMBLEES_GENERALES/2026")
        c = classify("devis.pdf", "x", 2026, "TOITURE_2026"); self.assertEqual(c.folder, "04_TRAVAUX_CONTRATS/TOITURE_2026")

    def test_subject_fallback_and_validation_zone(self):
        self.assertEqual(classify("scan001.pdf", "Facture mars", 2026).category, "facture")
        for args in (("scan001.pdf", "Document", 2026), ("devis.pdf", "x", 2026),
                     ("facture_devis.pdf", "x", 2026, "D")):
            c = classify(*args); self.assertEqual((c.category, c.folder, c.definitive), ("a_valider", VALIDATION_DIR, False))


if __name__ == "__main__":
    unittest.main()
