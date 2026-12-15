"""GoogleDriveAdapter (PROD) : implémente `DocumentRepository` avec l'API Drive v3 officielle.

Conventions (différences avec LocalDriveAdapter) :
- Les identifiants des dossiers de premier niveau (01_ADMINISTRATION, ...) viennent de la configuration (`DRIVE.json`), jamais
  des seuls noms. Les sous-dossiers (années, chantiers) sont résolus par nom sous un parent connu, et créés si absents.
- Un chemin logique `03_COMPTABILITE/2026/f.pdf` est résolu ; la référence `id:<idDrive>` désigne un fichier par identifiant.
- Un nom ambigu (deux fichiers de même nom dans un dossier) lève `AmbiguousPathError` : on ne choisit jamais au hasard.
- Les métadonnées personnalisées sont stockées en JSON dans `description` ; le SHA-256 dans `appProperties.sha256`
  (recherche exacte, fichiers créés par l'application seulement). Un fichier déposé à la main n'a que `sha256Checksum`
  (renvoyé par Drive) : il est comparé en parcourant les dossiers, jamais par requête directe.
- Écriture : le scope `drive.file` ne permet de modifier que les fichiers créés par l'application ; déplacer ou copier un fichier
  déposé à la main échouera (erreur 403/404 de Drive, remontée telle quelle).
"""
from __future__ import annotations

import fnmatch
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from syndic.adapters.base import DocumentRepository
from syndic.adapters.google.http import GoogleApiError, HttpClient
from syndic.models.types import FileMetadata

API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER = "application/vnd.google-apps.folder"
FIELDS = "id,name,mimeType,size,sha256Checksum,modifiedTime,description,parents,appProperties"
MAX_UPLOAD = 25 * 1024 * 1024


class AmbiguousPathError(ValueError):
    pass


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'")


def _parse_time(s: str | None) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else datetime.fromtimestamp(0, tz=timezone.utc)


class GoogleDriveAdapter(DocumentRepository):
    def __init__(self, http: HttpClient, folders: dict[str, str]):
        """`folders` : {nom de dossier de premier niveau -> identifiant Drive}."""
        if not folders:
            raise ValueError("aucun dossier Drive configuré")
        self.http, self.folders = http, dict(folders)
        self._by_id = {v: k for k, v in self.folders.items()}
        self._ids: dict[str, str] = dict(self.folders)       # chemin logique -> id (cache de processus)
        self._parents: dict[str, tuple[str, str | None]] = {}  # id -> (nom, parent) pour reconstituer un chemin

    # -- résolution --------------------------------------------------
    def _list(self, q: str) -> list[dict]:
        out, token = [], None
        while True:
            d = self.http.json("GET", API, params={"q": q, "fields": f"nextPageToken,files({FIELDS})", "pageSize": 100,
                                                  "pageToken": token, "spaces": "drive"})
            out += d.get("files", [])
            token = d.get("nextPageToken")
            if not token:
                return out

    def _child(self, parent_id: str, name: str, *, folder: bool | None = None) -> dict | None:
        q = f"'{parent_id}' in parents and name = '{_q(name)}' and trashed = false"
        if folder is True:
            q += f" and mimeType = '{FOLDER}'"
        elif folder is False:
            q += f" and mimeType != '{FOLDER}'"
        hits = self._list(q)
        if len(hits) > 1:
            raise AmbiguousPathError(f"plusieurs éléments nommés {name!r} dans le dossier {parent_id}")
        return hits[0] if hits else None

    def _folder_id(self, path: str, create: bool = False) -> str | None:
        parts = [p for p in path.strip("/").split("/") if p]
        if not parts:
            raise ValueError("chemin vide")
        if parts[0] not in self.folders:
            raise ValueError(f"dossier de premier niveau inconnu : {parts[0]!r} (configurés : {sorted(self.folders)})")
        cur, acc = self.folders[parts[0]], parts[0]
        for name in parts[1:]:
            acc += "/" + name
            if acc in self._ids:
                cur = self._ids[acc]; continue
            hit = self._child(cur, name, folder=True)
            if hit is None:
                if not create:
                    return None
                hit = self.http.json("POST", API, params={"fields": FIELDS},
                                     json_body={"name": name, "mimeType": FOLDER, "parents": [cur]})
            self._ids[acc] = hit["id"]; self._parents[hit["id"]] = (name, cur)
            cur = hit["id"]
        return cur

    def _split(self, path: str) -> tuple[str, str]:
        folder, _, name = path.strip("/").rpartition("/")
        if not folder or not name:
            raise ValueError(f"chemin de fichier invalide : {path!r}")
        return folder, name

    def _file(self, ref: str) -> dict | None:
        """Fichier (hors dossier) désigné par `id:<id>` ou par chemin ; None s'il n'existe pas."""
        if ref.startswith("id:"):
            try:
                return self.http.json("GET", f"{API}/{ref[3:]}", params={"fields": FIELDS})
            except GoogleApiError as e:
                if e.status == 404:
                    return None
                raise
        folder, name = self._split(ref)
        fid = self._folder_id(folder)
        return self._child(fid, name, folder=False) if fid else None

    def _path_of(self, f: dict) -> str | None:
        """Chemin logique d'un fichier, ou None s'il est hors des dossiers configurés."""
        names, cur = [f["name"]], (f.get("parents") or [None])[0]
        for _ in range(12):
            if cur is None:
                return None
            if cur in self._by_id:
                return "/".join([self._by_id[cur], *reversed(names)])
            if cur not in self._parents:
                try:
                    p = self.http.json("GET", f"{API}/{cur}", params={"fields": "id,name,parents"})
                except GoogleApiError:
                    return None
                self._parents[cur] = (p["name"], (p.get("parents") or [None])[0])
            name, parent = self._parents[cur]
            names.append(name); cur = parent
        return None

    def _meta(self, f: dict, path: str | None = None) -> FileMetadata:
        custom: dict[str, Any] = {}
        if f.get("description"):
            try:
                custom = json.loads(f["description"])
            except ValueError:
                custom = {"description": f["description"]}
        sha = f.get("sha256Checksum") or (f.get("appProperties") or {}).get("sha256", "")
        return FileMetadata(file_id=f["id"], path=path or self._path_of(f) or f["name"], name=f["name"],
                            size=int(f.get("size", 0)), sha256=sha, modified=_parse_time(f.get("modifiedTime")),
                            custom=custom)

    @staticmethod
    def _match(m: FileMetadata, flt: dict[str, Any]) -> bool:
        if (g := flt.get("name_glob")) and not fnmatch.fnmatch(m.name, g):
            return False
        if (e := flt.get("extension")) and not m.name.lower().endswith(e.lower()):
            return False
        if (h := flt.get("sha256")) and m.sha256 != h:
            return False
        return True

    def _walk(self, folder_id: str, prefix: str, recursive: bool) -> list[FileMetadata]:
        out = []
        for f in self._list(f"'{folder_id}' in parents and trashed = false"):
            if f["mimeType"] == FOLDER:
                self._ids[f"{prefix}/{f['name']}"] = f["id"]; self._parents[f["id"]] = (f["name"], folder_id)
                if recursive:
                    out += self._walk(f["id"], f"{prefix}/{f['name']}", True)
            else:
                out.append(self._meta(f, f"{prefix}/{f['name']}"))
        return out

    # -- DocumentRepository -----------------------------------------
    def list_files(self, path: str, filters: dict[str, Any] | None = None) -> list[FileMetadata]:
        flt = filters or {}
        tops = list(self.folders) if path in ("", ".") else [path.strip("/")]
        out: list[FileMetadata] = []
        for p in tops:
            fid = self._folder_id(p)
            if fid:
                out += self._walk(fid, p, bool(flt.get("recursive")) or path in ("", "."))
        return sorted((m for m in out if self._match(m, flt)), key=lambda m: m.path)

    def read_file(self, file_id_or_path: str) -> bytes:
        f = self._file(file_id_or_path)
        if f is None:
            raise FileNotFoundError(file_id_or_path)
        return self.http.request("GET", f"{API}/{f['id']}", params={"alt": "media"}, headers={"Accept": "*/*"}).body

    def write_file(self, path: str, content: bytes, metadata: dict[str, Any] | None = None) -> FileMetadata:
        folder, name = self._split(path)
        if len(content) > MAX_UPLOAD:
            raise ValueError(f"fichier trop volumineux pour l'envoi simple ({len(content)} octets)")
        parent = self._folder_id(folder, create=True)
        if self._child(parent, name, folder=False) is not None:
            raise FileExistsError(f"écrasement refusé (un original ne se modifie pas) : {path}")
        import hashlib
        sha = hashlib.sha256(content).hexdigest()
        desc = json.dumps(metadata or {}, ensure_ascii=False)
        if len(desc) > 3900:
            desc = json.dumps({k: v for k, v in (metadata or {}).items() if k != "classification_reason"}, ensure_ascii=False)
        meta = {"name": name, "parents": [parent], "appProperties": {"sha256": sha}}
        if metadata:
            meta["description"] = desc
        b = uuid.uuid4().hex
        body = (f"--{b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n--{b}\r\n"
                "Content-Type: application/octet-stream\r\n\r\n").encode() + content + f"\r\n--{b}--".encode()
        r = self.http.json("POST", UPLOAD, params={"uploadType": "multipart", "fields": FIELDS}, raw_body=body,
                           headers={"Content-Type": f"multipart/related; boundary={b}"})
        return self._meta(r, path)

    def copy_file(self, source: str, destination: str) -> FileMetadata:
        src = self._file(source)
        if src is None:
            raise FileNotFoundError(source)
        folder, name = self._split(destination)
        parent = self._folder_id(folder, create=True)
        if self._child(parent, name, folder=False) is not None:
            raise FileExistsError(f"destination existante : {destination}")
        r = self.http.json("POST", f"{API}/{src['id']}/copy", params={"fields": FIELDS},
                           json_body={"name": name, "parents": [parent]})
        return self._meta(r, destination)

    def move_file(self, source: str, destination: str) -> FileMetadata:
        src = self._file(source)
        if src is None:
            raise FileNotFoundError(source)
        folder, name = self._split(destination)
        parent = self._folder_id(folder, create=True)
        if self._child(parent, name, folder=False) is not None:
            raise FileExistsError(f"destination existante : {destination}")
        r = self.http.json("PATCH", f"{API}/{src['id']}", json_body={"name": name},
                           params={"addParents": parent, "removeParents": ",".join(src.get("parents", [])), "fields": FIELDS})
        return self._meta(r, destination)

    def delete_generated_file(self, path: str, *, kind: str, under: str) -> None:
        """Met à la corbeille (récupérable ~30 jours, pas de suppression définitive) un fichier généré par l'application.

        Garde-fous : enfant direct de `under`, métadonnées `kind` posées par l'application, et `appProperties.sha256`
        (présent seulement sur les fichiers créés par l'application via `write_file`). Avec `drive.file`, Drive refuse de toute
        façon l'écriture sur un fichier que l'application n'a pas créé.
        """
        under = under.strip("/")
        if ".." in path.split("/") or path.strip("/").rpartition("/")[0] != under:
            raise PermissionError(f"suppression refusée : {path!r} n'est pas un enfant direct de {under!r}")
        f = self._file(path)
        if f is None:
            raise FileNotFoundError(path)
        custom = self._meta(f, path).custom
        if custom.get("kind") != kind or "sha256" not in (f.get("appProperties") or {}):
            raise PermissionError(f"suppression refusée : {path!r} n'est pas un fichier généré par l'application ({kind})")
        self.http.json("PATCH", f"{API}/{f['id']}", params={"fields": "id,trashed"}, json_body={"trashed": True})

    def search(self, query: str, filters: dict[str, Any] | None = None) -> list[FileMetadata]:
        flt = filters or {}
        if flt.get("sha256"):  # recherche exacte pour les fichiers créés par l'application (appProperties)
            hits = self._list(f"appProperties has {{ key='sha256' and value='{_q(flt['sha256'])}' }} and trashed = false")
            metas = [self._meta(f) for f in hits if (self._path_of(f) is not None)]
        elif query:
            hits = self._list(f"name contains '{_q(query)}' and mimeType != '{FOLDER}' and trashed = false")
            metas = [self._meta(f) for f in hits if self._path_of(f) is not None]
        else:
            metas = self.list_files(".", {"recursive": True})
        return sorted((m for m in metas if self._match(m, flt) and (not query or query.lower() in m.name.lower())),
                      key=lambda m: m.path)

    def get_metadata(self, file_id_or_path: str) -> FileMetadata:
        f = self._file(file_id_or_path)
        if f is None:
            raise FileNotFoundError(file_id_or_path)
        return self._meta(f, None if file_id_or_path.startswith("id:") else file_id_or_path)

    def exists(self, file_id_or_path: str) -> bool:
        try:
            return self._file(file_id_or_path) is not None
        except ValueError:
            return False
