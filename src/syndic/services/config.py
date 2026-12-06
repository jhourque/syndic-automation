"""Chargement et validation de la configuration de la copropriété (COPROPRIETE.json, CONFIG.json).

Couches : `config/` livré (default puis mode), puis `SYNDIC_CONFIG_DIR` (default puis mode).
Les valeurs « A_RENSEIGNER » signifient que l'administrateur n'a rien fourni : jamais de valeur inventée.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

PLACEHOLDER = "A_RENSEIGNER"


class ConfigError(ValueError):
    pass


def _deep_merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def builtin_root() -> Path:
    """Configuration livrée avec le code (dépôt ou image) : `config/default` et `config/<mode>`."""
    return Path(__file__).resolve().parents[3] / "config"


def config_roots() -> list[Path]:
    """Couches, de la plus faible à la plus forte : livrée, puis `SYNDIC_CONFIG_DIR` (effective, non versionnée)."""
    env = os.environ.get("SYNDIC_CONFIG_DIR")
    return [builtin_root()] + ([Path(env)] if env else [])


def load(name: str, mode: str = "DEV", roots: list[Path] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for root in roots or config_roots():
        for sub in ("default", mode.lower().replace("_safe", "")):
            p = root / sub / name
            if p.exists():
                data = _deep_merge(data, json.loads(p.read_text("utf-8")))
    if not data:
        raise ConfigError(f"configuration introuvable : {name}")
    return data


def problems(copro: dict[str, Any], cfg: dict[str, Any]) -> list[str]:
    """Liste lisible des manques ou incohérences ; vide si exploitable."""
    out: list[str] = []
    lots = copro.get("lots") or []
    if not lots:
        out.append("aucun lot défini dans COPROPRIETE.json")
    ids = [l.get("id") for l in lots]
    if len(set(ids)) != len(ids):
        out.append("identifiants de lots en double")
    rep = cfg.get("repartition", {})
    if rep.get("regle_par_defaut") not in ("egalitaire", "tantiemes"):
        out.append("repartition.regle_par_defaut doit valoir 'egalitaire' ou 'tantiemes'")
    if rep.get("regle_par_defaut") == "egalitaire" and rep.get("nombre_lots") != len(lots):
        out.append(f"repartition.nombre_lots ({rep.get('nombre_lots')}) != nombre de lots ({len(lots)})")
    if rep.get("regle_par_defaut") == "tantiemes" and not all(isinstance(l.get("tantiemes"), int) and l["tantiemes"] > 0 for l in lots):
        out.append("tantièmes entiers positifs requis pour chaque lot")
    if rep.get("arrondi", {}).get("methode") not in ("ecart_sur_dernier_lot", "plus_grand_reste"):
        out.append("repartition.arrondi.methode invalide")
    for f in ("nom",):
        if copro.get(f) in (None, "", PLACEHOLDER):
            out.append(f"COPROPRIETE.{f} non renseigné")
    return out
