"""Types communs aux adaptateurs DEV et PROD (stdlib uniquement)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class FileMetadata:
    file_id: str          # DEV : chemin relatif à la racine ; PROD : identifiant Drive
    path: str             # chemin logique relatif à la racine du référentiel
    name: str
    size: int
    sha256: str
    modified: datetime
    custom: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Attachment:
    attachment_id: str
    filename: str
    content_type: str
    size: int


@dataclass(frozen=True)
class MailMessage:
    message_id: str
    thread_id: str
    sender: str
    recipients: tuple[str, ...]
    subject: str
    date: datetime
    body: str
    attachments: tuple[Attachment, ...] = ()
    labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class Draft:
    draft_id: str
    correlation_id: str
    to: tuple[str, ...]
    subject: str
    body: str
    thread_id: str | None = None


@dataclass(frozen=True)
class Approval:
    """Validation humaine explicite, requise pour tout envoi."""
    approved_by: str
    approved_at: datetime
    scope: str  # ex. "send:<draft_id>"
