"""GmailMockAdapter (DEV) : boîte simulée à partir de fixtures `.eml` ou JSON.

Messages entrants : `<root>/inbox/` et `<root>/fixtures/`. Brouillons : `<root>/drafts/`.
Messages sortants : `<root>/sent/`. Aucun appel réseau, aucun module réseau importé.
"""
from __future__ import annotations

import base64
import email
import email.policy
import email.utils
import json
from datetime import datetime, timezone
from pathlib import Path

from syndic.adapters.base import MailRepository
from syndic.models.types import Approval, Attachment, Draft, MailMessage
from syndic.security.paths import safe_filename


class GmailMockAdapter(MailRepository):
    sent_lookup_is_authoritative = True  # le dossier `sent/` est la seule vérité en DEV

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        for d in ("inbox", "fixtures", "drafts", "sent"):
            (self.root / d).mkdir(parents=True, exist_ok=True)
        self._labels_file = self.root / "labels.json"
        self._cache: dict[str, tuple[MailMessage, dict[str, bytes]]] | None = None

    # -- lecture des fixtures ---------------------------------------
    def _load(self) -> dict[str, tuple[MailMessage, dict[str, bytes]]]:
        if self._cache is None:
            self._cache = {}
            labels = self._labels()
            for d in ("inbox", "fixtures"):
                for f in sorted((self.root / d).iterdir()):
                    if f.suffix.lower() == ".eml":
                        msg, atts = self._parse_eml(f)
                    elif f.suffix.lower() == ".json":
                        msg, atts = self._parse_json(f)
                    else:
                        continue
                    extra = tuple(labels.get(msg.message_id, ()))
                    msg = MailMessage(**{**msg.__dict__, "labels": tuple(dict.fromkeys(msg.labels + extra))})
                    self._cache[msg.message_id] = (msg, atts)
        return self._cache

    @staticmethod
    def _parse_eml(path: Path):
        m = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
        mid = (m["Message-ID"] or path.stem).strip("<> ")
        thread = (m["X-Syndic-Thread"] or mid).strip("<> ")
        date = email.utils.parsedate_to_datetime(m["Date"]) if m["Date"] else datetime.now(timezone.utc)
        body_part = m.get_body(preferencelist=("plain",))
        atts, blobs = [], {}
        for i, part in enumerate(m.iter_attachments()):
            aid = f"{mid}:{i}"
            data = part.get_payload(decode=True) or b""
            blobs[aid] = data
            atts.append(Attachment(aid, part.get_filename() or f"piece_{i}",
                                   part.get_content_type(), len(data)))
        msg = MailMessage(mid, thread, str(m["From"] or ""),
                          tuple(a for _, a in email.utils.getaddresses(m.get_all("To", []))),
                          str(m["Subject"] or ""), date,
                          body_part.get_content() if body_part else "", tuple(atts))
        return msg, blobs

    @staticmethod
    def _parse_json(path: Path):
        j = json.loads(path.read_text("utf-8"))
        atts, blobs = [], {}
        for i, a in enumerate(j.get("attachments", [])):
            aid = f"{j['id']}:{i}"
            data = base64.b64decode(a["content_b64"])
            blobs[aid] = data
            atts.append(Attachment(aid, a["filename"], a.get("content_type", "application/octet-stream"), len(data)))
        msg = MailMessage(j["id"], j.get("thread_id", j["id"]), j["from"], tuple(j.get("to", [])),
                          j.get("subject", ""), datetime.fromisoformat(j["date"]), j.get("body", ""),
                          tuple(atts), tuple(j.get("labels", [])))
        return msg, blobs

    def _labels(self) -> dict[str, list[str]]:
        return json.loads(self._labels_file.read_text("utf-8")) if self._labels_file.exists() else {}

    # -- MailRepository ---------------------------------------------
    def list_messages(self, query=None, label=None):
        out = [m for m, _ in self._load().values()]
        if label:
            out = [m for m in out if label in m.labels]
        if query:
            q = query.lower()
            out = [m for m in out if q in m.subject.lower() or q in m.body.lower() or q in m.sender.lower()]
        return sorted(out, key=lambda m: m.date)

    def get_message(self, message_id):
        return self._load()[message_id][0]

    def get_attachment(self, message_id, attachment_id):
        return self._load()[message_id][1][attachment_id]

    def get_thread(self, thread_id):
        return [m for m in self.list_messages() if m.thread_id == thread_id]

    def _set_labels(self, message_id, fn):
        self._load()[message_id]  # KeyError si inconnu
        labels = self._labels()
        cur = list(labels.get(message_id, []))
        labels[message_id] = fn(cur)
        self._labels_file.write_text(json.dumps(labels, indent=2, sort_keys=True), "utf-8")
        self._cache = None

    def add_label(self, message_id, label):
        self._set_labels(message_id, lambda c: c if label in c else c + [label])

    def remove_label(self, message_id, label):
        self._set_labels(message_id, lambda c: [x for x in c if x != label])

    def _draft_path(self, correlation_id: str) -> Path:
        return self.root / "drafts" / f"{safe_filename(correlation_id)}.json"

    def create_draft(self, to, subject, body, correlation_id, thread_id=None):
        p = self._draft_path(correlation_id)
        if p.exists():  # idempotence : même corrélation, même brouillon
            j = json.loads(p.read_text("utf-8"))
            return Draft(**{**j, "to": tuple(j["to"])})
        d = Draft(f"draft-{safe_filename(correlation_id)}", correlation_id, tuple(to), subject, body, thread_id)
        p.write_text(json.dumps({**d.__dict__, "to": list(d.to)}, ensure_ascii=False, indent=2), "utf-8")
        return d

    @staticmethod
    def _sent_id(draft_id: str) -> str:
        return "sent-" + draft_id.removeprefix("draft-")

    def send_message(self, draft_id, approval):
        if not isinstance(approval, Approval) or not approval.approved_by.strip():
            raise PermissionError("envoi refusé : validation humaine explicite requise")
        if approval.scope != f"send:{draft_id}":
            raise PermissionError("envoi refusé : la validation ne couvre pas ce brouillon")
        sent_id = self._sent_id(draft_id)
        out = self.root / "sent" / f"{sent_id}.json"
        if out.exists():  # idempotence : pas de double envoi simulé (le brouillon a déjà été consommé)
            return sent_id
        src = next((p for p in (self.root / "drafts").glob("*.json")
                    if json.loads(p.read_text("utf-8"))["draft_id"] == draft_id), None)
        if src is None:
            raise KeyError(draft_id)
        data = json.loads(src.read_text("utf-8"))
        data["approved_by"] = approval.approved_by
        data["approved_at"] = approval.approved_at.isoformat()
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        src.unlink()  # comme Gmail : un brouillon envoyé n'existe plus (écrit dans sent/ d'abord, puis supprimé)
        return sent_id

    def find_draft(self, correlation_id):
        p = self._draft_path(correlation_id)
        if not p.exists():
            return None
        j = json.loads(p.read_text("utf-8"))
        return Draft(**{**j, "to": tuple(j["to"])})

    def find_sent(self, correlation_id):
        for p in (self.root / "sent").glob("*.json"):
            if json.loads(p.read_text("utf-8")).get("correlation_id") == correlation_id:
                return p.stem
        return None

