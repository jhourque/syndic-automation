"""Règles de classement initiales des pièces jointes (CLAUDE.md §7.3). Déterministe, sans LLM."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

VALIDATION_DIR = "05_HERMES/DOCUMENTS_A_VALIDER"


@dataclass(frozen=True)
class Classification:
    category: str            # facture | releve_bancaire | ag | travaux_contrat | a_valider
    folder: str              # dossier de destination relatif au référentiel
    reason: str
    definitive: bool         # False : zone de validation, pas de classement définitif


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[_.\-]+", " ", t)  # `_` est un caractère de mot : sans cela `\bfacture\b` rate `facture_2026`


_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("releve_bancaire", re.compile(r"\breleve\b.*\b(bancaire|compte)\b|\breleve de compte\b")),
    ("facture", re.compile(r"\bfacture\b|\binvoice\b")),
    ("ag", re.compile(r"\bassemblee\b|\bproces verbal\b|\bpv\b|\bconvocation\b")),
    ("travaux_contrat", re.compile(r"\bdevis\b|\bcontrat\b|\battestation\b|\bgarantie\b")),
]


def classify(filename: str, subject: str, year: int, dossier: str | None = None) -> Classification:
    """Classe d'après le nom du fichier puis, à défaut, l'objet du message.

    Le nom du fichier prime ; une ambiguïté ou une absence de règle envoie en zone de validation.
    """
    for label, text in (("nom du fichier", filename), ("objet du message", subject)):
        hits = {cat for cat, rx in _RULES if rx.search(_norm(text))}
        if len(hits) > 1:
            return Classification("a_valider", VALIDATION_DIR, f"ambigu ({label}) : {sorted(hits)}", False)
        if hits:
            cat = hits.pop()
            if cat in ("facture", "releve_bancaire"):
                return Classification(cat, f"03_COMPTABILITE/{year}", f"règle {cat} ({label})", True)
            if cat == "ag":
                return Classification(cat, f"02_ASSEMBLEES_GENERALES/{year}", f"règle ag ({label})", True)
            if not dossier:
                return Classification("a_valider", VALIDATION_DIR,
                                      f"{cat} reconnu mais dossier/chantier non fourni", False)
            return Classification(cat, f"04_TRAVAUX_CONTRATS/{dossier}", f"règle {cat} ({label})", True)
    return Classification("a_valider", VALIDATION_DIR, "aucune règle applicable", False)
