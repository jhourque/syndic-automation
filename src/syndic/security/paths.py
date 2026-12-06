"""Résolution de chemins sûre : aucun accès hors de la racine autorisée."""
from __future__ import annotations

import re
from pathlib import Path


class PathEscapeError(ValueError):
    pass


def resolve_inside(root: Path, relative: str) -> Path:
    """Résout `relative` sous `root`, refuse chemins absolus, `..` et liens sortants."""
    root = root.resolve()
    if not relative or Path(relative).is_absolute():
        raise PathEscapeError(f"chemin invalide : {relative!r}")
    target = (root / relative).resolve()
    if target != root and root not in target.parents:
        raise PathEscapeError(f"chemin hors de la racine : {relative!r}")
    return target


def safe_filename(name: str) -> str:
    """Nom de fichier sans séparateur ni caractère de contrôle."""
    base = name.replace("\\", "/").split("/")[-1].strip()
    base = re.sub(r"[\x00-\x1f<>:\"|?*]", "_", base).lstrip(".")
    return base or "sans_nom"
