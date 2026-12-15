"""Sauvegarde quotidienne chiffrée de l'état vers Drive (ADR 0010). Complète `make backup` (hôte), ne le remplace pas.

Contenu : la base SQLite (API de sauvegarde, cohérente avec WAL) et la configuration effective (`config/`). **Jamais de secret**
(jetons OAuth, clés LLM) : un jeton d'accès à Drive ne doit pas être stocké dans ce même Drive, même chiffré.
Chiffrement : OpenSSL CMS (AES-256-GCM) vers le certificat PUBLIC ; la clé privée reste hors du serveur (comme scripts/backup/).
Idempotence : une sauvegarde par jour, clé d'outbox `cloud-backup:AAAAMMJJ` ; après crash, la réconciliation vérifie l'existence
du fichier avant toute nouvelle écriture (jamais d'écrasement : `write_file` le refuse).
Rotation : seules les sauvegardes générées par l'application (nom + métadonnée `kind`) au-delà de `keep` sont mises à la corbeille.
"""
from __future__ import annotations

import io
import os
import re
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from syndic.adapters.base import DocumentRepository
from syndic.models import status as S
from syndic.services import db
from syndic.services.state import StateStore

BACKUP_DIR = "05_HERMES/SAUVEGARDES"
KIND = "syndic-backup"
NAME_RE = re.compile(r"^syndic-(\d{8})\.tar\.gz\.cms$")
MAX_BYTES = 24 * 1024 * 1024          # envoi simple Drive limité à 25 Mo (GoogleDriveAdapter.MAX_UPLOAD)
DEFAULT_CERT = "/run/syndic/backup-cert.pem"
DEFAULT_KEEP = 14


class CloudBackupError(RuntimeError):
    pass


def _openssl(args: list[str], data: bytes | None = None) -> bytes:
    try:
        r = subprocess.run(["openssl", *args], input=data, capture_output=True, timeout=120, check=False)
    except FileNotFoundError as e:
        raise CloudBackupError("openssl introuvable") from e
    if r.returncode != 0:
        raise CloudBackupError(f"openssl a échoué ({args[0]} {args[1] if len(args) > 1 else ''}) : {r.stderr.decode(errors='replace')[:200]}")
    return r.stdout


def check_cert(cert: Path | None) -> str:
    """Certificat présent, lisible et non expiré ; renvoie son empreinte SHA-256."""
    if cert is None or not Path(cert).is_file():
        raise CloudBackupError(f"certificat de sauvegarde absent : {cert} (scripts/backup/keygen.sh, puis le monter dans le conteneur)")
    _openssl(["x509", "-in", str(cert), "-noout"])
    try:
        _openssl(["x509", "-in", str(cert), "-noout", "-checkend", "0"])
    except CloudBackupError as e:
        raise CloudBackupError(f"certificat de sauvegarde expiré : {cert}") from e
    out = _openssl(["x509", "-in", str(cert), "-noout", "-fingerprint", "-sha256"]).decode()
    return out.split("=", 1)[1].strip().replace(":", "")


def encrypt(plain: bytes, cert: Path, cipher: str | None = None) -> bytes:
    return _openssl(["cms", "-encrypt", "-binary", f"-{cipher or os.environ.get('SYNDIC_BACKUP_CIPHER', 'aes-256-gcm')}",
                     "-outform", "DER", "-recip", str(cert)], plain)


def build_archive(state: StateStore, config_dir: Path | None) -> tuple[bytes, int]:
    """tar.gz en mémoire : `state/syndic.db` (copie cohérente) et `config/`. Renvoie (octets, version du schéma)."""
    with tempfile.TemporaryDirectory(prefix=".cloud-backup-") as tmp:
        dest = Path(tmp) / "syndic.db"
        db.backup_database(state.conn, dest)
        version = db.current_version(state.conn)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            tar.add(dest, arcname="state/syndic.db")
            if config_dir and Path(config_dir).is_dir():
                tar.add(config_dir, arcname="config")
    return buf.getvalue(), version


def list_generations(docs: DocumentRepository) -> list[str]:
    """Chemins des sauvegardes générées par l'application, de la plus récente à la plus ancienne."""
    found = [m for m in docs.list_files(BACKUP_DIR) if NAME_RE.match(m.name) and (m.custom or {}).get("kind") == KIND]
    return [m.path for m in sorted(found, key=lambda m: m.name, reverse=True)]


def run(state: StateStore, docs: DocumentRepository, *, cert: Path | None, config_dir: Path | None = None,
        keep: int = DEFAULT_KEEP, now: datetime | None = None) -> dict[str, Any]:
    """Une sauvegarde par jour (UTC). Renvoie un rapport ; lève CloudBackupError (après avoir créé une anomalie) en cas d'échec."""
    if keep < 1:
        raise ValueError("keep doit être >= 1")
    now = now or datetime.now(timezone.utc)
    day = now.strftime("%Y%m%d")
    key, path = f"cloud-backup:{day}", f"{BACKUP_DIR}/syndic-{day}.tar.gz.cms"
    anomaly = f"cloud-backup-failed:{day}"
    ob = state.get_outbox(key)
    if ob is not None and ob["status"] == S.COMPLETED:
        return {"status": "ALREADY_DONE", "path": path}
    if ob is not None and ob["status"] == S.WAITING_EXTERNAL:
        return {"status": "WAITING_HUMAN", "path": path, "detail": "résultat incertain : voir l'anomalie ouverte"}
    try:
        fingerprint = check_cert(cert)
        if ob is not None and ob["status"] in (S.IN_PROGRESS, S.RETRYABLE_ERROR, S.FAILED):
            if docs.exists(path):                       # écrit avant un crash : réconcilier, ne pas réécrire
                state.outbox_set_status(key, S.IN_PROGRESS, None, now=now)
                state.outbox_confirm(key, path, now=now)
                return _finish(state, docs, key, path, anomaly, keep, now, reconciled=True)
            state.outbox_set_status(key, S.NEW, None, now=now)
        plain, version = build_archive(state, config_dir)
        blob = encrypt(plain, Path(cert))
        if len(blob) > MAX_BYTES:
            raise CloudBackupError(f"archive trop volumineuse pour l'envoi simple Drive ({len(blob)} octets)")
        state.outbox_enqueue(key, "drive_write", {"path": path, "kind": KIND}, correlation_id=f"cloud-backup-{day}", now=now)
        state.outbox_begin(key, now=now)
        try:
            docs.write_file(path, blob, {"kind": KIND, "created_at": now.isoformat(), "schema_version": version,
                                         "cert_sha256": fingerprint, "plain_bytes": len(plain)})
        except FileExistsError:
            pass                                         # déjà présent (course avec une reprise) : considéré comme fait
        state.outbox_confirm(key, path, now=now)
    except Exception as e:  # noqa: BLE001 — toute erreur devient une anomalie visible, jamais silencieuse
        err = f"{type(e).__name__}: {str(e)[:300]}"
        if state.get_outbox(key) is not None and state.get_outbox(key)["status"] in (S.NEW, S.IN_PROGRESS):
            state.outbox_set_status(key, S.RETRYABLE_ERROR, err, now=now)
        state.create_task(anomaly, "Sauvegarde quotidienne vers Drive en échec", kind="ANOMALY", detail=err, priority=5,
                          source_type="outbox", source_ref=key, now=now)
        raise CloudBackupError(err) from e
    return _finish(state, docs, key, path, anomaly, keep, now)


def _finish(state, docs, key, path, anomaly, keep, now, reconciled: bool = False) -> dict[str, Any]:
    if state.get_task(anomaly) is not None:
        try:
            state.complete_followup(anomaly, "system", now=now)
        except KeyError:
            pass
    removed: list[str] = []
    errors: list[str] = []
    gens = list_generations(docs)
    if path in gens:                                    # ne jamais élaguer sans avoir constaté la sauvegarde du jour
        for old in gens[keep:]:
            try:
                docs.delete_generated_file(old, kind=KIND, under=BACKUP_DIR)
                removed.append(old)
                with state.tx():
                    state.audit("cloud_backup.rotated", subject=old, now=now)
            except Exception as e:  # noqa: BLE001 — la rotation ne doit pas invalider la sauvegarde réussie
                errors.append(f"{old}: {type(e).__name__}: {str(e)[:150]}")
    return {"status": "DONE", "path": path, "reconciled": reconciled, "generations": len(gens) - len(removed),
            "removed": removed, "rotation_errors": errors}
