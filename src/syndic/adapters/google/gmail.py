"""GmailApiAdapter (PROD) : implémente `MailRepository` avec l'API Gmail v1 officielle.

Mode initial (CLAUDE.md §7.2) : lecture seule + création de brouillons.
- Envoi : désactivé par défaut (`allow_send=False`). Le scope `gmail.compose` permettrait techniquement d'envoyer ; c'est donc
  le code qui l'interdit, et en plus la CLI le refuse hors DEV. Même activé, `send_message` exige une approbation nominative.
- Libellés : désactivés (`allow_modify=False`) car ils exigent `gmail.modify`, un scope plus large que nécessaire (ADR 0006).
- Corrélation : chaque brouillon porte un `Message-ID` déterministe `<syndic-<hash>@syndic.local>` et un en-tête
  `X-Syndic-Correlation-Id`. `find_draft` / `find_sent` cherchent par `rfc822msgid:`.
  **HYPOTHÈSE À VALIDER AVEC UN COMPTE RÉEL** : que Gmail conserve ce Message-ID après `drafts.send`. Tant que ce n'est pas
  établi, `sent_lookup_is_authoritative` reste False : un envoi introuvable devient une anomalie humaine, jamais un renvoi.
- Les identifiants de pièces jointes exposés sont les `partId` (stables) ; l'`attachmentId` Gmail, instable, est relu à chaque lecture.
- Gmail reste la source de vérité : rien n'est copié, seuls des objets en mémoire sont renvoyés.
"""
from __future__ import annotations

import base64
import hashlib
import re
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime

from syndic.adapters.base import MailRepository
from syndic.adapters.google.http import GoogleApiError, HttpClient
from syndic.models.types import Approval, Attachment, Draft, MailMessage

API = "https://gmail.googleapis.com/gmail/v1/users/me"


def correlation_message_id(correlation_id: str) -> str:
    return f"<syndic-{hashlib.sha256(correlation_id.encode()).hexdigest()[:32]}@syndic.local>"


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _headers(payload: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in payload.get("headers", [])}


def _walk(part: dict):
    yield part
    for p in part.get("parts", []) or []:
        yield from _walk(p)


class GmailApiAdapter(MailRepository):
    sent_lookup_is_authoritative = False  # voir l'hypothèse en tête de module

    def __init__(self, http: HttpClient, *, allow_send: bool = False, allow_modify: bool = False, max_results: int = 50):
        self.http, self.allow_send, self.allow_modify, self.max_results = http, allow_send, allow_modify, max_results
        self._labels: dict[str, str] | None = None

    # -- lecture -----------------------------------------------------
    def _label_id(self, name: str) -> str:
        if self._labels is None:
            self._labels = {l["name"]: l["id"] for l in self.http.json("GET", f"{API}/labels").get("labels", [])}
        if name in self._labels:
            return self._labels[name]
        if name.upper() in self._labels.values():
            return name.upper()
        raise KeyError(f"libellé introuvable : {name}")

    def _to_message(self, m: dict) -> tuple[MailMessage, dict[str, dict]]:
        p, h = m.get("payload", {}), _headers(m.get("payload", {}))
        text, html, atts, parts = "", "", [], {}
        for part in _walk(p):
            mime, body = part.get("mimeType", ""), part.get("body", {})
            if part.get("filename"):
                pid = part.get("partId", "")
                atts.append(Attachment(pid, part["filename"], mime, int(body.get("size", 0))))
                parts[pid] = part
            elif mime == "text/plain" and body.get("data") and not text:
                text = _b64d(body["data"]).decode("utf-8", "replace")
            elif mime == "text/html" and body.get("data") and not html:
                html = _b64d(body["data"]).decode("utf-8", "replace")
        if not text and html:
            text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()
        if m.get("internalDate"):
            date = datetime.fromtimestamp(int(m["internalDate"]) / 1000, tz=timezone.utc)
        else:
            date = parsedate_to_datetime(h["date"]) if h.get("date") else datetime.now(timezone.utc)
        to = tuple(a for _, a in getaddresses([h.get("to", "")]) if a)
        msg = MailMessage(m["id"], m.get("threadId", m["id"]), h.get("from", ""), to, h.get("subject", ""), date, text,
                          tuple(atts), tuple(m.get("labelIds", [])))
        return msg, parts

    def _get(self, message_id: str) -> dict:
        return self.http.json("GET", f"{API}/messages/{message_id}", params={"format": "full"})

    def list_messages(self, query=None, label=None):
        params: dict = {"maxResults": min(100, self.max_results), "q": query or None}
        if label:
            params["labelIds"] = self._label_id(label)
        ids, token = [], None
        while len(ids) < self.max_results:
            d = self.http.json("GET", f"{API}/messages", params={**params, "pageToken": token})
            ids += [x["id"] for x in d.get("messages", [])]
            token = d.get("nextPageToken")
            if not token:
                break
        return sorted((self._to_message(self._get(i))[0] for i in ids[: self.max_results]), key=lambda m: m.date)

    def get_message(self, message_id):
        return self._to_message(self._get(message_id))[0]

    def get_attachment(self, message_id, attachment_id):
        _, parts = self._to_message(self._get(message_id))  # attachmentId relu : il n'est pas stable d'un appel à l'autre
        if attachment_id not in parts:
            raise KeyError(f"pièce jointe introuvable : {attachment_id}")
        body = parts[attachment_id]["body"]
        if body.get("data"):
            return _b64d(body["data"])
        return _b64d(self.http.json("GET", f"{API}/messages/{message_id}/attachments/{body['attachmentId']}")["data"])

    def get_thread(self, thread_id):
        t = self.http.json("GET", f"{API}/threads/{thread_id}", params={"format": "full"})
        return sorted((self._to_message(m)[0] for m in t.get("messages", [])), key=lambda m: m.date)

    # -- libellés (désactivés en mode initial) -------------------------
    def _modify(self, message_id, add=(), remove=()):
        if not self.allow_modify:
            raise PermissionError("libellés désactivés : exigent le scope gmail.modify, non accordé (ADR 0006)")
        self.http.json("POST", f"{API}/messages/{message_id}/modify", json_body={
            "addLabelIds": [self._label_id(x) for x in add], "removeLabelIds": [self._label_id(x) for x in remove]})

    def add_label(self, message_id, label): self._modify(message_id, add=(label,))
    def remove_label(self, message_id, label): self._modify(message_id, remove=(label,))

    # -- brouillons et envoi -------------------------------------------
    def find_draft(self, correlation_id):
        mid = correlation_message_id(correlation_id)
        drafts = self.http.json("GET", f"{API}/drafts", params={"q": f"rfc822msgid:{mid}"}).get("drafts", [])
        if not drafts:
            return None
        d = self.http.json("GET", f"{API}/drafts/{drafts[0]['id']}", params={"format": "full"})
        msg, _ = self._to_message(d["message"])
        return Draft(d["id"], correlation_id, msg.recipients, msg.subject, msg.body, msg.thread_id)

    def find_sent(self, correlation_id):
        mid = correlation_message_id(correlation_id)
        found = self.http.json("GET", f"{API}/messages", params={"q": f"in:sent rfc822msgid:{mid}", "maxResults": 1})
        return found["messages"][0]["id"] if found.get("messages") else None

    def create_draft(self, to, subject, body, correlation_id, thread_id=None):
        existing = self.find_draft(correlation_id)  # idempotence : même corrélation, même brouillon
        if existing is not None:
            return existing
        m = EmailMessage()
        m["To"], m["Subject"] = ", ".join(to), subject
        m["Message-ID"], m["X-Syndic-Correlation-Id"] = correlation_message_id(correlation_id), correlation_id
        m.set_content(body)
        msg = {"raw": base64.urlsafe_b64encode(bytes(m)).decode()}
        if thread_id:
            msg["threadId"] = thread_id
        d = self.http.json("POST", f"{API}/drafts", json_body={"message": msg})
        return Draft(d["id"], correlation_id, tuple(to), subject, body, thread_id)

    def send_message(self, draft_id, approval):
        if not self.allow_send:
            raise PermissionError("envoi désactivé en PROD_SAFE : le brouillon est envoyé par un humain depuis Gmail")
        if not isinstance(approval, Approval) or not approval.approved_by.strip() or approval.scope != f"send:{draft_id}":
            raise PermissionError("envoi refusé : validation humaine explicite requise pour ce brouillon")
        return self.http.json("POST", f"{API}/drafts/send", json_body={"id": draft_id})["id"]
