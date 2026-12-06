"""Workflow : préparation d'un brouillon de réponse (jamais d'envoi automatique)."""
from __future__ import annotations

from syndic.adapters.base import MailRepository
from syndic.models.types import Draft


def prepare_reply_draft(mail: MailRepository, message_id: str, body: str) -> Draft:
    msg = mail.get_message(message_id)
    subject = msg.subject if msg.subject.lower().startswith("re:") else f"Re: {msg.subject}"
    return mail.create_draft([msg.sender], subject, body,
                             correlation_id=f"reply-{msg.message_id}", thread_id=msg.thread_id)
