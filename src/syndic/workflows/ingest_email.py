"""Workflow : ingestion d'un email et classement de ses pièces jointes.

Lit via `MailRepository`, écrit via `DocumentRepository` : identique en DEV et en PROD.
Ne supprime ni ne modifie jamais le message ou la pièce jointe d'origine.
La persistance d'état (idempotence par événement, tâches, audit) arrive en phase 3 ;
ici l'idempotence repose sur le hash SHA-256 (un doublon n'est jamais recopié).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from syndic.adapters.base import DocumentRepository, MailRepository
from syndic.security.paths import safe_filename
from syndic.services.classification import classify

STORED, DUPLICATE, TO_VALIDATE = "STORED", "DUPLICATE", "TO_VALIDATE"


@dataclass(frozen=True)
class AttachmentResult:
    filename: str
    sha256: str
    category: str
    status: str
    destination: str | None      # chemin Drive créé, ou chemin du doublon existant
    reason: str


def ingest_message(mail: MailRepository, docs: DocumentRepository, message_id: str,
                   dossier: str | None = None) -> list[AttachmentResult]:
    msg = mail.get_message(message_id)
    results: list[AttachmentResult] = []
    for att in msg.attachments:
        data = mail.get_attachment(message_id, att.attachment_id)
        sha = hashlib.sha256(data).hexdigest()
        name = safe_filename(att.filename)
        cls = classify(name, msg.subject, msg.date.year, dossier)

        dup = docs.search("", {"sha256": sha})
        if dup:
            results.append(AttachmentResult(name, sha, cls.category, DUPLICATE, dup[0].path,
                                            "même contenu déjà présent (SHA-256)"))
            continue

        dest = f"{cls.folder}/{name}"
        if docs.exists(dest):  # même nom, contenu différent : ne jamais écraser
            stem, dot, ext = name.rpartition(".")
            dest = f"{cls.folder}/{stem}_{sha[:8]}.{ext}" if dot else f"{cls.folder}/{name}_{sha[:8]}"
        docs.write_file(dest, data, {
            "sha256": sha, "source": "gmail", "gmail_message_id": msg.message_id,
            "gmail_thread_id": msg.thread_id, "category": cls.category,
            "classification_reason": cls.reason, "definitive": cls.definitive})
        results.append(AttachmentResult(name, sha, cls.category,
                                        STORED if cls.definitive else TO_VALIDATE, dest, cls.reason))
    return results


def ingest_message_tracked(state, mail: MailRepository, docs: DocumentRepository, message_id: str,
                           dossier: str | None = None, now=None) -> list[AttachmentResult]:
    """Version persistée : idempotente par événement Gmail, avec tâches de suivi et audit.

    Reprise sûre : un événement COMPLETED n'est jamais retraité ; un événement interrompu est relancé et
    les pièces déjà classées sont reconnues par leur SHA-256 (aucune copie en double).
    """
    from syndic.models import status as S  # import local : évite une dépendance circulaire au chargement

    msg = mail.get_message(message_id)
    event, _ = state.record_email_event(msg.message_id, msg.thread_id, msg.date, now=now)
    if event["status"] == S.COMPLETED:
        return []
    state.set_email_event_status(msg.message_id, S.IN_PROGRESS, now=now)
    try:
        results = ingest_message(mail, docs, message_id, dossier)
        for r in results:  # tous statuts : une reprise après crash voit les pièces déjà classées comme DUPLICATE
            if r.destination:
                state.register_document(r.destination, r.destination, r.sha256, r.category, msg.message_id, now=now)
            if r.category == "a_valider":
                state.create_task(f"validate-doc:{r.sha256}", f"Classer la pièce « {r.filename} »", kind="FOLLOWUP",
                                  detail=r.reason, priority=1, source_type="email_event", source_ref=msg.message_id,
                                  now=now)
            elif r.category in ("facture", "releve_bancaire"):
                state.create_task(f"review-doc:{r.sha256}", f"Vérifier {r.category} « {r.filename} »", kind="FOLLOWUP",
                                  source_type="email_event", source_ref=msg.message_id, now=now)
    except Exception as e:  # noqa: BLE001 — l'erreur est persistée puis relancée
        state.set_email_event_status(msg.message_id, S.RETRYABLE_ERROR, error=str(e)[:500], now=now)
        raise
    state.set_email_event_status(msg.message_id, S.COMPLETED,
                                 summary=f"{len(results)} pièce(s) : " + ", ".join(sorted({r.status for r in results})),
                                 now=now)
    return results
