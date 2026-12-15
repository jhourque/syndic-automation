"""Interfaces communes. Les skills n'appellent que ces interfaces (CLAUDE.md §3.2)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from syndic.models.types import Approval, Draft, FileMetadata, MailMessage


class DocumentRepository(ABC):
    """Référentiel documentaire (Drive en PROD, dossier local en DEV).

    Un original n'est jamais modifié : `write_file` refuse d'écraser un fichier existant.
    `filters` accepte : `recursive` (bool), `name_glob` (str), `extension` (str), `sha256` (str).
    """

    @abstractmethod
    def list_files(self, path: str, filters: dict[str, Any] | None = None) -> list[FileMetadata]: ...

    @abstractmethod
    def read_file(self, file_id_or_path: str) -> bytes: ...

    @abstractmethod
    def write_file(self, path: str, content: bytes,
                   metadata: dict[str, Any] | None = None) -> FileMetadata: ...

    @abstractmethod
    def copy_file(self, source: str, destination: str) -> FileMetadata: ...

    @abstractmethod
    def move_file(self, source: str, destination: str) -> FileMetadata: ...

    @abstractmethod
    def search(self, query: str, filters: dict[str, Any] | None = None) -> list[FileMetadata]: ...

    @abstractmethod
    def get_metadata(self, file_id_or_path: str) -> FileMetadata: ...

    @abstractmethod
    def exists(self, file_id_or_path: str) -> bool: ...

    def delete_generated_file(self, path: str, *, kind: str, under: str) -> None:
        """Suppression STRICTEMENT limitée aux fichiers générés par l'application (ADR 0010), jamais aux originaux.

        Refusée (PermissionError) sauf si : le fichier est un enfant direct du dossier `under`, et ses métadonnées
        portent `kind` (posé à l'écriture par l'application). Un fichier déposé à la main n'a pas ces métadonnées.
        """
        raise NotImplementedError


class MailRepository(ABC):
    """Messagerie (Gmail en PROD, fixtures en DEV). Aucun envoi sans `Approval`."""

    @abstractmethod
    def list_messages(self, query: str | None = None, label: str | None = None) -> list[MailMessage]: ...

    @abstractmethod
    def get_message(self, message_id: str) -> MailMessage: ...

    @abstractmethod
    def get_attachment(self, message_id: str, attachment_id: str) -> bytes: ...

    @abstractmethod
    def get_thread(self, thread_id: str) -> list[MailMessage]: ...

    @abstractmethod
    def add_label(self, message_id: str, label: str) -> None: ...

    @abstractmethod
    def remove_label(self, message_id: str, label: str) -> None: ...

    @abstractmethod
    def create_draft(self, to: list[str], subject: str, body: str,
                     correlation_id: str, thread_id: str | None = None) -> Draft:
        """Idempotent : le même `correlation_id` renvoie le même brouillon."""

    @abstractmethod
    def send_message(self, draft_id: str, approval: Approval) -> str:
        """Fonction protégée : exige une validation humaine explicite. Renvoie l'identifiant envoyé."""

    # -- réconciliation après crash (CLAUDE.md §9) -------------------------
    sent_lookup_is_authoritative: bool = False
    """True si `find_sent` absent PROUVE que rien n'a été envoyé (mock). Gmail réel : False
    (cohérence éventuelle) -> un résultat introuvable devient une anomalie humaine, jamais un renvoi."""

    @abstractmethod
    def find_draft(self, correlation_id: str) -> Draft | None:
        """Retrouve un brouillon par identifiant de corrélation."""

    @abstractmethod
    def find_sent(self, correlation_id: str) -> str | None:
        """Retrouve l'identifiant d'un message envoyé par corrélation, ou None."""

