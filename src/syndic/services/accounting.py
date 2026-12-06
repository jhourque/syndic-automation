"""Calculs financiers déterministes, en centimes entiers (aucun flottant). Jamais d'estimation par le LLM."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any


class AccountingError(ValueError):
    pass


def parse_amount_cents(text: str) -> int:
    """'1234,56' ou '1234.56' -> 123456. Plus de 2 décimales, négatif ou nul : refusé (pas d'arrondi silencieux)."""
    t = text.strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", t):
        raise AccountingError(f"montant invalide : {text!r} (attendu : nombre positif, 2 décimales max)")
    try:
        cents = int((Decimal(t) * 100).to_integral_exact())
    except InvalidOperation as e:
        raise AccountingError(f"montant invalide : {text!r}") from e
    if cents <= 0:
        raise AccountingError("le montant doit être strictement positif")
    return cents


def fmt(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def split(total_cents: int, weights: dict[str, int], rounding: str) -> dict[str, int]:
    """Répartit `total_cents` au prorata de `weights` ; la somme des parts est EXACTEMENT le total."""
    if total_cents <= 0 or not weights or any((not isinstance(w, int)) or w <= 0 for w in weights.values()):
        raise AccountingError("total positif et poids entiers positifs requis")
    sw = sum(weights.values())
    shares = {k: total_cents * w // sw for k, w in weights.items()}
    rest = total_cents - sum(shares.values())
    keys = list(weights)
    if rounding == "ecart_sur_dernier_lot":
        shares[keys[-1]] += rest
    elif rounding == "plus_grand_reste":
        order = sorted(range(len(keys)), key=lambda i: (-(total_cents * weights[keys[i]] % sw), i))
        for i in order[:rest]:
            shares[keys[i]] += 1
    else:
        raise AccountingError(f"méthode d'arrondi inconnue : {rounding}")
    if sum(shares.values()) != total_cents:  # garde-fou : ne doit jamais arriver
        raise AccountingError("répartition incohérente")
    return shares


def rule_for(cfg: dict[str, Any], op_type: str | None) -> tuple[str, dict[str, int] | None, str]:
    """(règle, poids explicites éventuels, source) : exception documentée pour ce type d'opération, sinon défaut."""
    rep = cfg["repartition"]
    for exc in rep.get("exceptions", []):
        if op_type and exc.get("type") == op_type:
            if exc.get("regle") == "explicite":
                return "explicite", {k: int(v) for k, v in exc["parts"].items()}, f"exception:{exc.get('reference', op_type)}"
            return exc["regle"], None, f"exception:{exc.get('reference', op_type)}"
    return rep["regle_par_defaut"], None, "defaut"


def call_for_funds(total_cents: int, copro: dict[str, Any], cfg: dict[str, Any], op_type: str | None = None) -> dict[str, Any]:
    lots = copro["lots"]
    rule, explicit, source = rule_for(cfg, op_type)
    if rule == "egalitaire":
        weights = {l["id"]: 1 for l in lots}
    elif rule == "tantiemes":
        weights = {l["id"]: l["tantiemes"] for l in lots}
    elif rule == "explicite":
        if set(explicit or {}) != {l["id"] for l in lots}:
            raise AccountingError("l'exception explicite doit couvrir exactement les lots de la copropriété")
        weights = explicit
    else:
        raise AccountingError(f"règle de répartition inconnue : {rule}")
    shares = split(total_cents, weights, cfg["repartition"]["arrondi"]["methode"])
    return {"total_cents": total_cents, "rule": rule, "rule_source": source,
            "rounding": cfg["repartition"]["arrondi"]["methode"], "shares_cents": shares,
            "shares": {k: fmt(v) for k, v in shares.items()}, "total": fmt(total_cents)}


def reconcile(expected: dict[str, int], payments: list[dict[str, Any]]) -> dict[str, Any]:
    """Rapproche des règlements (`lot`, `amount_cents`, ...) des montants attendus par lot.

    PAID = somme exacte ; PARTIAL = 0 < somme < attendu ; OVERPAID = somme > attendu ; UNPAID = rien.
    Un règlement sans lot connu est listé en `unmatched` (jamais affecté au hasard).
    """
    paid: dict[str, int] = {k: 0 for k in expected}
    unmatched = []
    for p in payments:
        cents, lot = p.get("amount_cents"), p.get("lot")
        if not isinstance(cents, int) or cents <= 0:
            raise AccountingError(f"règlement invalide : {p!r}")
        if lot in paid:
            paid[lot] += cents
        else:
            unmatched.append(p)
    lots = {}
    for k, exp in expected.items():
        got = paid[k]
        st = "UNPAID" if got == 0 else "PAID" if got == exp else "PARTIAL" if got < exp else "OVERPAID"
        lots[k] = {"expected_cents": exp, "received_cents": got, "balance_cents": exp - got, "status": st}
    return {"lots": lots, "unmatched": unmatched,
            "all_paid": all(v["status"] == "PAID" for v in lots.values())}
