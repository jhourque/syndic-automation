"""Calculs déterministes d'assemblée générale : délai de convocation, quorum, majorités (entiers, aucun flottant).

Les règles (délai, quorum, majorités) viennent de CONFIG.json `assemblee` : le code n'en contient aucune en dur.
Un résultat calculé n'est jamais une décision : la validation humaine reste requise (voir workflows/assembly.py).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

VOTES = ("POUR", "CONTRE", "ABSTENTION")


class AssemblyError(ValueError):
    pass


def rules(cfg: dict[str, Any]) -> dict[str, Any]:
    r = cfg.get("assemblee")
    if not isinstance(r, dict) or not isinstance(r.get("majorites"), dict) or not r["majorites"]:
        raise AssemblyError("CONFIG.json : section « assemblee.majorites » absente ; règles à fournir par l'administrateur")
    if not isinstance(r.get("delai_convocation_jours"), int) or r["delai_convocation_jours"] < 0:
        raise AssemblyError("CONFIG.json : assemblee.delai_convocation_jours invalide")
    for k, m in r["majorites"].items():
        if m.get("base") not in ("exprimees", "total") or not all(isinstance(m.get(x), int) and m[x] > 0 for x in ("num", "den")):
            raise AssemblyError(f"CONFIG.json : règle de majorité « {k} » invalide (base, num, den)")
    return r


def tantiemes(copro: dict[str, Any]) -> dict[str, int]:
    out = {l["id"]: l.get("tantiemes") for l in copro.get("lots", [])}
    if not out or not all(isinstance(v, int) and v > 0 for v in out.values()):
        raise AssemblyError("tantièmes entiers positifs requis pour chaque lot (COPROPRIETE.json) pour calculer les votes")
    return out  # type: ignore[return-value]


def convocation_deadline(held_on: date, cfg: dict[str, Any]) -> date:
    return held_on - timedelta(days=rules(cfg)["delai_convocation_jours"])


def convocation_regular(held_on: date, convoked_on: date, cfg: dict[str, Any]) -> bool:
    return convoked_on <= convocation_deadline(held_on, cfg)


def quorum(present_voix: int, total_voix: int, cfg: dict[str, Any]) -> dict[str, Any]:
    pct = rules(cfg).get("quorum_minimum_pourcent", 0)
    return {"required_percent": pct, "present_voix": present_voix, "total_voix": total_voix,
            "reached": present_voix * 100 >= pct * total_voix}


def evaluate(rule_key: str, votes: dict[str, str], voix: dict[str, int], cfg: dict[str, Any]) -> dict[str, Any]:
    """`votes` : lot -> POUR|CONTRE|ABSTENTION (lots présents ou représentés ayant voté) ; `voix` : tous les lots."""
    rule = rules(cfg)["majorites"].get(rule_key)
    if rule is None:
        raise AssemblyError(f"règle de majorité inconnue : {rule_key}")
    tot = sum(voix.values())
    pour = sum(voix[l] for l, v in votes.items() if v == "POUR")
    contre = sum(voix[l] for l, v in votes.items() if v == "CONTRE")
    abst = sum(voix[l] for l, v in votes.items() if v == "ABSTENTION")
    base = pour + contre if rule["base"] == "exprimees" else tot
    left, right = pour * rule["den"], rule["num"] * base
    ok = base > 0 and (left > right if rule.get("strict", True) else left >= right)
    lots_pour = sum(1 for v in votes.values() if v == "POUR")
    members_ok = (lots_pour * 2 > len(voix)) if rule.get("majorite_des_membres") else None
    adopted = ok and members_ok is not False
    return {"rule": rule_key, "label": rule.get("libelle", rule_key), "pour_voix": pour, "contre_voix": contre,
            "abstention_voix": abst, "total_voix": tot, "base_voix": base, "threshold": f"{rule['num']}/{rule['den']}",
            "voix_condition": ok, "membres_condition": members_ok, "adopted": adopted,
            "outcome": "ADOPTEE" if adopted else "REJETEE"}
