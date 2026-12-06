"""Choix des adaptateurs selon le mode. DEV : local/mock, sans jamais importer le paquet Google.
PROD_SAFE : Google (lecture, classement contrôlé, brouillons). Tout autre mode est refusé."""
from __future__ import annotations

import os
from pathlib import Path

from syndic.adapters.base import DocumentRepository, MailRepository


class AdapterError(RuntimeError):
    pass


def build(mode: str, data_dir: Path, drive_config: dict | None = None) -> tuple[DocumentRepository, MailRepository]:
    if mode == "DEV":
        from syndic.adapters.gmail_mock import GmailMockAdapter
        from syndic.adapters.local_drive import LocalDriveAdapter
        return LocalDriveAdapter(data_dir / "drive"), GmailMockAdapter(data_dir / "gmail")
    if mode != "PROD_SAFE":
        raise AdapterError(f"mode inconnu : {mode}")
    from syndic.adapters.google.auth import AuthError, OAuthTokenProvider
    from syndic.adapters.google.drive import GoogleDriveAdapter
    from syndic.adapters.google.gmail import GmailApiAdapter
    from syndic.adapters.google.http import HttpClient, UrllibTransport

    secrets = Path(os.environ.get("SYNDIC_SECRETS_DIR", "/run/secrets/syndic"))
    folders = (drive_config or {}).get("folders", {})
    bad = [k for k, v in folders.items() if not v or v == "A_RENSEIGNER"]
    if not folders or bad:
        raise AdapterError(f"DRIVE.json : identifiants de dossiers non renseignés ({bad or 'aucun dossier'})")
    transport = UrllibTransport()  # refuse hors SYNDIC_MODE=PROD_SAFE
    try:
        auth = OAuthTokenProvider(secrets / "google_client.json", secrets / "google_token.json", transport)
    except AuthError as e:
        raise AdapterError(str(e)) from e
    http = HttpClient(transport, auth)
    return GoogleDriveAdapter(http, folders), GmailApiAdapter(http)  # envoi et libellés désactivés
