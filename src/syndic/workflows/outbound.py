"""Actions sortantes via l'outbox : intention -> appel -> résultat (CLAUDE.md §8.4).

Un brouillon n'est pas engageant. Un envoi exige une approbation humaine enregistrée en base,
puis seulement un appel externe. En cas de doute après crash, voir `services/recovery.py`.
"""
from __future__ import annotations

from datetime import datetime

from syndic.adapters.base import MailRepository
from syndic.models import status as S
from syndic.models.types import Approval, Draft
from syndic.services.state import StateStore


def create_draft_tracked(state: StateStore, mail: MailRepository, corr: str, to: list[str], subject: str,
                         body: str, thread_id: str | None = None, now: datetime | None = None) -> Draft:
    """Brouillon via l'outbox (intention -> création -> confirmation). Idempotent par `corr`."""
    key = f"draft:{corr}"
    ob = state.outbox_enqueue(key, "gmail_draft", {"to": to, "subject": subject}, corr, now=now)
    if ob["status"] == S.COMPLETED:
        # Brouillon déjà créé ; s'il a depuis été envoyé il n'existe plus (comme sur Gmail) : on renvoie sa référence.
        return mail.find_draft(corr) or Draft(ob["external_id"], corr, tuple(to), subject, body, thread_id)
    if ob["status"] == S.NEW:
        state.outbox_begin(key, now=now)
    draft = mail.create_draft(to, subject, body, corr, thread_id)  # idempotent côté adaptateur
    state.outbox_confirm(key, draft.draft_id, now=now)
    return draft


def create_reply_draft(state: StateStore, mail: MailRepository, message_id: str, body: str,
                       now: datetime | None = None) -> Draft:
    msg = mail.get_message(message_id)
    subject = msg.subject if msg.subject.lower().startswith("re:") else f"Re: {msg.subject}"
    return create_draft_tracked(state, mail, f"reply-{msg.message_id}", [msg.sender], subject, body,
                                msg.thread_id, now)


def send_draft(state: StateStore, mail: MailRepository, correlation_id: str, approved_by: str,
               now: datetime | None = None) -> str:
    """Envoie un brouillon existant après approbation humaine nominative."""
    key = f"send:{correlation_id}"
    prior = state.get_outbox(key)  # d'abord l'état local : sur Gmail réel, le brouillon n'existe plus une fois envoyé
    if prior is not None and prior["status"] == S.COMPLETED:
        return prior["external_id"]
    if prior is not None and prior["status"] == S.WAITING_EXTERNAL:
        raise RuntimeError(f"{key} : résultat incertain, vérification humaine requise")
    draft = mail.find_draft(correlation_id)
    if draft is None:
        raise KeyError(f"brouillon introuvable : {correlation_id}")
    ob = state.outbox_enqueue(key, "gmail_send", {"draft_id": draft.draft_id, "draft_correlation_id": correlation_id},
                              f"send-{correlation_id}", requires_approval=True, now=now)
    state.record_approval(key, approved_by, f"send:{draft.draft_id}", now=now)
    state.outbox_begin(key, now=now)  # IN_PROGRESS enregistré AVANT l'appel
    sent_id = mail.send_message(draft.draft_id, Approval(approved_by, now or datetime.now().astimezone(),
                                                         f"send:{draft.draft_id}"))
    state.outbox_confirm(key, sent_id, now=now)
    return sent_id
