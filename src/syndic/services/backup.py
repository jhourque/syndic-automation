"""Sauvegarde : manifeste, vérification d'intégrité, rotation des générations, enregistrement des versions déployées.

Le chiffrement et l'archivage sont faits par scripts/backup/*.sh (tar + gpg). Ici : tout ce qui doit être testable
et sûr (ne supprimer que des sauvegardes reconnues, jamais autre chose).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

NAME_RE = re.compile(r"^(\d{8}T\d{6}Z)(-[a-z]+)?$")
MANIFEST = "manifest.json"
FORMAT = 1


class BackupError(RuntimeError):
    pass


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_manifest(directory: Path, meta: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    directory = Path(directory)
    files = {p.name: {"sha256": sha256_file(p), "size": p.stat().st_size}
             for p in sorted(directory.iterdir()) if p.is_file() and p.name != MANIFEST}
    if not files:
        raise BackupError("aucun fichier à inscrire dans le manifeste")
    m = {"format": FORMAT, "created_at": (now or datetime.now(timezone.utc)).isoformat(), "files": files, **meta}
    (directory / MANIFEST).write_text(json.dumps(m, indent=2, sort_keys=True), "utf-8")
    return m


def verify_manifest(directory: Path) -> list[str]:
    """Problèmes détectés (liste vide = sauvegarde intacte). Ne lit pas le contenu chiffré."""
    directory = Path(directory)
    mp = directory / MANIFEST
    if not mp.is_file():
        return [f"{MANIFEST} absent"]
    try:
        m = json.loads(mp.read_text("utf-8"))
    except ValueError:
        return [f"{MANIFEST} illisible"]
    if m.get("format") != FORMAT:
        return [f"format de manifeste inconnu : {m.get('format')}"]
    problems = []
    for name, info in m.get("files", {}).items():
        p = directory / name
        if not p.is_file():
            problems.append(f"fichier manquant : {name}")
        elif p.stat().st_size != info["size"] or sha256_file(p) != info["sha256"]:
            problems.append(f"empreinte différente : {name}")
    extra = {p.name for p in directory.iterdir() if p.is_file()} - set(m.get("files", {})) - {MANIFEST}
    problems += [f"fichier inattendu : {n}" for n in sorted(extra)]
    return problems


def list_backups(root: Path) -> list[Path]:
    """Dossiers de sauvegarde reconnus (nom horodaté + manifeste), du plus récent au plus ancien."""
    root = Path(root)
    found = [p for p in root.iterdir() if p.is_dir() and not p.is_symlink() and NAME_RE.match(p.name) and (p / MANIFEST).is_file()] if root.is_dir() else []
    return sorted(found, key=lambda p: p.name, reverse=True)


def prune(root: Path, keep: int) -> list[str]:
    """Conserve les `keep` plus récentes générations ; ne supprime que des dossiers reconnus par `list_backups`."""
    if keep < 1:
        raise BackupError("keep doit être >= 1 (au moins une génération est toujours conservée)")
    removed = []
    for p in list_backups(root)[keep:]:
        if p.resolve().parent != Path(root).resolve():
            continue  # garde-fou : jamais hors de la racine
        shutil.rmtree(p)
        removed.append(p.name)
    return removed


def resolve_backup(root: Path, ref: str) -> Path:
    """`ref` : nom de génération, `latest`, ou chemin d'un dossier de sauvegarde."""
    if ref == "latest":
        b = list_backups(root)
        if not b:
            raise BackupError(f"aucune sauvegarde dans {root}")
        return b[0]
    p = Path(ref) if "/" in ref else Path(root) / ref
    if not (p / MANIFEST).is_file():
        raise BackupError(f"sauvegarde introuvable : {ref}")
    return p


def record_release(releases_dir: Path, record: dict[str, Any], now: datetime | None = None) -> Path:
    """Journal des déploiements (métadonnées de version, §13.1) : un fichier par événement + `current.json`."""
    releases_dir = Path(releases_dir); releases_dir.mkdir(parents=True, exist_ok=True)
    ts = (now or datetime.now(timezone.utc))
    rec = {"at": ts.isoformat(), **record}
    p = releases_dir / f"{ts.strftime('%Y%m%dT%H%M%SZ')}-{record.get('event', 'event')}.json"
    p.write_text(json.dumps(rec, indent=2, sort_keys=True, ensure_ascii=False), "utf-8")
    if record.get("event") in ("deploy", "rollback", "recover") and record.get("status") == "OK":
        (releases_dir / "current.json").write_text(json.dumps(rec, indent=2, sort_keys=True, ensure_ascii=False), "utf-8")
    return p
