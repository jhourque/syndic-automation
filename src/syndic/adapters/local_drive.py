"""LocalDriveAdapter (DEV) : simule le référentiel Drive sur un dossier local.

Différences avec Google Drive (documentées, CLAUDE.md §7.1) :
- identifiant = chemin relatif (Drive : identifiants opaques, noms non uniques) ;
- pas de permissions, de versions, ni de liens de partage ;
- métadonnées personnalisées dans un fichier annexe `<nom>.meta.json` (Drive : `properties`).
Aucun accès réseau.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from syndic.adapters.base import DocumentRepository
from syndic.models.types import FileMetadata
from syndic.security.paths import resolve_inside

_SIDECAR = ".meta.json"


class LocalDriveAdapter(DocumentRepository):
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    # -- utilitaires -------------------------------------------------
    def _p(self, ref: str) -> Path:
        return resolve_inside(self.root, ref)

    def _rel(self, p: Path) -> str:
        return p.relative_to(self.root).as_posix()

    @staticmethod
    def _sidecar(p: Path) -> Path:
        return p.with_name(p.name + _SIDECAR)

    def _meta(self, p: Path) -> FileMetadata:
        data = p.read_bytes()
        sc = self._sidecar(p)
        custom = json.loads(sc.read_text("utf-8")) if sc.exists() else {}
        st = p.stat()
        return FileMetadata(
            file_id=self._rel(p), path=self._rel(p), name=p.name, size=st.st_size,
            sha256=hashlib.sha256(data).hexdigest(),
            modified=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc), custom=custom)

    def _files(self, base: Path, recursive: bool):
        it = base.rglob("*") if recursive else base.glob("*")
        for p in sorted(it):
            if p.is_file() and not p.name.endswith(_SIDECAR) and p.name != ".gitkeep":
                yield p

    @staticmethod
    def _match(m: FileMetadata, filters: dict[str, Any]) -> bool:
        if (g := filters.get("name_glob")) and not fnmatch.fnmatch(m.name, g):
            return False
        if (e := filters.get("extension")) and not m.name.lower().endswith(e.lower()):
            return False
        if (h := filters.get("sha256")) and m.sha256 != h:
            return False
        return True

    # -- interface ---------------------------------------------------
    def list_files(self, path: str, filters: dict[str, Any] | None = None) -> list[FileMetadata]:
        filters = filters or {}
        base = self.root if path in ("", ".") else self._p(path)
        if not base.is_dir():
            return []
        return [m for p in self._files(base, bool(filters.get("recursive")))
                if self._match(m := self._meta(p), filters)]

    def read_file(self, file_id_or_path: str) -> bytes:
        return self._p(file_id_or_path).read_bytes()

    def write_file(self, path: str, content: bytes,
                   metadata: dict[str, Any] | None = None) -> FileMetadata:
        target = self._p(path)
        if target.exists():
            raise FileExistsError(f"écrasement refusé (un original ne se modifie pas) : {path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        if metadata:
            self._sidecar(target).write_text(json.dumps(metadata, ensure_ascii=False, indent=2), "utf-8")
        return self._meta(target)

    def copy_file(self, source: str, destination: str) -> FileMetadata:
        src, dst = self._p(source), self._p(destination)
        if dst.exists():
            raise FileExistsError(f"destination existante : {destination}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        if self._sidecar(src).exists():
            shutil.copy2(self._sidecar(src), self._sidecar(dst))
        return self._meta(dst)

    def move_file(self, source: str, destination: str) -> FileMetadata:
        src, dst = self._p(source), self._p(destination)
        if dst.exists():
            raise FileExistsError(f"destination existante : {destination}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(src, dst)
        if self._sidecar(src).exists():
            shutil.move(self._sidecar(src), self._sidecar(dst))
        return self._meta(dst)

    def delete_generated_file(self, path: str, *, kind: str, under: str) -> None:
        p, u = self._p(path), self._p(under)
        if p.parent != u:
            raise PermissionError(f"suppression refusée : {path!r} n'est pas un enfant direct de {under!r}")
        sc = self._sidecar(p)
        meta = json.loads(sc.read_text("utf-8")) if sc.exists() else {}
        if meta.get("kind") != kind:
            raise PermissionError(f"suppression refusée : {path!r} n'est pas un fichier généré par l'application ({kind})")
        if not p.is_file():
            raise FileNotFoundError(path)
        p.unlink(); sc.unlink(missing_ok=True)

    def search(self, query: str, filters: dict[str, Any] | None = None) -> list[FileMetadata]:
        filters = {**(filters or {}), "recursive": True}
        q = query.lower()
        return [m for p in self._files(self.root, True)
                if (not q or q in p.name.lower()) and self._match(m := self._meta(p), filters)]

    def get_metadata(self, file_id_or_path: str) -> FileMetadata:
        return self._meta(self._p(file_id_or_path))

    def exists(self, file_id_or_path: str) -> bool:
        try:
            return self._p(file_id_or_path).is_file()
        except ValueError:
            return False
