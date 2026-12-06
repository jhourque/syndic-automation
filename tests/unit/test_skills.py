"""Les skills doivent être valides pour Hermes et n'appeler que des commandes qui existent vraiment."""
import re, shlex, unittest
from pathlib import Path

from syndic.cli.__main__ import build_parser

SKILLS = Path(__file__).resolve().parents[2] / "skills"
NAMES = ["copro-admin", "copro-accounting", "copro-ag", "copro-documents", "copro-emails", "copro-followup"]
SECTIONS = ["When to Use", "Périmètre et limites", "Entrées et sorties", "Procedure", "Règles de validation",
            "Gestion des erreurs", "Pitfalls", "Verification", "Exemples de tests"]


def frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "frontmatter absent"
    return m.group(1)


class SkillTests(unittest.TestCase):
    def test_six_skills_present(self):
        self.assertEqual(sorted(p.name for p in SKILLS.iterdir() if p.is_dir()), sorted(NAMES))

    def test_format_hermes_et_rubriques(self):
        for n in NAMES:
            text = (SKILLS / n / "SKILL.md").read_text("utf-8"); fm = frontmatter(text)
            self.assertRegex(fm, rf"(?m)^name: {n}$"); self.assertRegex(fm, r"(?m)^description: .{20,}")
            self.assertRegex(fm, r"(?m)^version: \d+\.\d+\.\d+$")
            for s in SECTIONS: self.assertIn(f"\n## {s}\n", text, f"{n}: rubrique « {s} » manquante")
            self.assertIn("validation humaine", text)
            self.assertLess(len(text), 24000)  # limite de lisibilité documentée par Hermes (~24k)

    def test_every_documented_command_is_valid(self):
        parser, seen = build_parser(), 0
        for n in NAMES:
            for snippet in re.findall(r"`(syndic [^`]+)`", (SKILLS / n / "SKILL.md").read_text("utf-8")):
                if "..." in snippet: continue                           # mention générique
                cmd = re.sub(r"\[[^\]]*\]", "", snippet)               # options facultatives
                cmd = re.sub(r"<[^>]*>", "X", cmd)                      # espaces réservés
                args = shlex.split(cmd)[1:]
                try: parser.parse_args(args)
                except SystemExit: self.fail(f"{n}: commande invalide : {snippet}")
                seen += 1
        self.assertGreater(seen, 15)

    def test_no_skill_contains_secrets_or_real_looking_data(self):
        for n in NAMES:
            t = (SKILLS / n / "SKILL.md").read_text("utf-8")
            self.assertNotRegex(t, r"sk-[A-Za-z0-9]{10,}|@gmail\.com|\b\d{2} \d{2} \d{2} \d{2} \d{2}\b")


if __name__ == "__main__":
    unittest.main()
