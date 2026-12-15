"""Faux services Google en mémoire (Drive v3, Gmail v1, jeton OAuth) derrière l'interface `Transport`. Aucun réseau."""
from __future__ import annotations

import base64
import email
import email.policy
import hashlib
import itertools
import json
import re
import urllib.parse

from syndic.adapters.google.http import Response

FOLDER = "application/vnd.google-apps.folder"


def _r(status=200, obj=None, body=b"", headers=None):
    return Response(status, headers or {}, json.dumps(obj).encode() if obj is not None else body)


def _err(status, reason="notFound", msg="erreur simulée"):
    return _r(status, {"error": {"code": status, "message": msg, "errors": [{"reason": reason}]}})


class FakeGoogle:
    def __init__(self, page_cap=2, keep_message_id=True):
        self.calls: list[tuple[str, str, dict]] = []          # (méthode, url sans requête, en-têtes)
        self.script: list[Response] = []                       # réponses forcées, consommées en premier
        self.page_cap, self.keep_message_id = page_cap, keep_message_id
        self.files: dict[str, dict] = {}                       # Drive
        self.content: dict[str, bytes] = {}
        self._ids = itertools.count(1)
        self.messages: dict[str, dict] = {}                    # Gmail
        self.attach: dict[str, bytes] = {}
        self.drafts: dict[str, dict] = {}
        self.labels = [{"id": "INBOX", "name": "INBOX"}, {"id": "Label_1", "name": "A_TRAITER"}]
        self.token_calls, self.fail_next_token = 0, False
        self.valid_token = "tok-0"

    # -- fabrication de données -------------------------------------
    def folder(self, name, parent=None) -> str:
        fid = f"fld{next(self._ids)}"
        self.files[fid] = {"id": fid, "name": name, "mimeType": FOLDER, "parents": [parent] if parent else []}
        return fid

    def drive_file(self, name, parent, data=b"x", description=None, app_sha=False) -> str:
        fid = f"fil{next(self._ids)}"
        f = {"id": fid, "name": name, "mimeType": "application/pdf", "parents": [parent], "size": str(len(data)),
             "sha256Checksum": hashlib.sha256(data).hexdigest(), "modifiedTime": "2026-03-12T09:30:00.000Z"}
        if description: f["description"] = description
        if app_sha: f["appProperties"] = {"sha256": f["sha256Checksum"]}
        self.files[fid] = f; self.content[fid] = data
        return fid

    def add_message(self, mid, frm, to, subject, body, attachments=(), thread=None, labels=("INBOX",), ts=1773307800000):
        parts = [{"partId": "0", "mimeType": "text/plain", "filename": "",
                  "body": {"size": len(body), "data": base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")}}]
        for i, (fn, data) in enumerate(attachments, 1):
            aid = f"att-{mid}-{i}-{next(self._ids)}"
            self.attach[aid] = data
            parts.append({"partId": str(i), "mimeType": "application/pdf", "filename": fn,
                          "body": {"attachmentId": aid, "size": len(data)}})
        self.messages[mid] = {"id": mid, "threadId": thread or mid, "labelIds": list(labels), "internalDate": str(ts),
                              "payload": {"mimeType": "multipart/mixed", "headers": [
                                  {"name": "From", "value": frm}, {"name": "To", "value": to},
                                  {"name": "Subject", "value": subject}, {"name": "Message-ID", "value": f"<{mid}@x>"}],
                                          "parts": parts}}

    # -- transport --------------------------------------------------
    def send(self, method, url, headers, body, timeout) -> Response:
        u = urllib.parse.urlsplit(url); q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        self.calls.append((method, f"{u.scheme}://{u.netloc}{u.path}", dict(headers)))
        if self.script:
            return self.script.pop(0)
        if u.netloc == "oauth2.googleapis.com":
            self.token_calls += 1
            if self.fail_next_token:
                self.fail_next_token = False; return _err(400, "invalid_grant")
            self.valid_token = f"tok-{self.token_calls}"
            return _r(200, {"access_token": self.valid_token, "expires_in": 3600})
        if headers.get("Authorization") != f"Bearer {self.valid_token}":
            return _err(401, "authError", "jeton invalide")
        p = u.path
        if p.startswith("/upload/drive/v3/files"): return self._upload(headers, body)
        if p.startswith("/drive/v3/files"): return self._drive(method, p[len("/drive/v3/files"):], q, body)
        if p.startswith("/gmail/v1/users/me"): return self._gmail(method, p[len("/gmail/v1/users/me"):], q, body)
        return _err(404)

    # -- Drive ------------------------------------------------------
    def _page(self, items, q):
        start = int(q.get("pageToken") or 0); cap = min(int(q.get("pageSize", 100)), self.page_cap)
        out = {"files": items[start:start + cap]}
        if start + cap < len(items): out["nextPageToken"] = str(start + cap)
        return _r(200, out)

    def _query(self, expr):
        m = re.match(r"^'([^']+)' in parents", expr)
        res = [f for f in self.files.values() if not f.get("trashed")]
        if m: res = [f for f in res if m.group(1) in f["parents"]]
        if (n := re.search(r"name = '((?:[^'\\]|\\.)*)'", expr)): res = [f for f in res if f["name"] == re.sub(r"\\(.)", r"\1", n.group(1))]
        if (n := re.search(r"name contains '((?:[^'\\]|\\.)*)'", expr)): res = [f for f in res if re.sub(r"\\(.)", r"\1", n.group(1)).lower() in f["name"].lower()]
        if f"mimeType = '{FOLDER}'" in expr: res = [f for f in res if f["mimeType"] == FOLDER]
        if f"mimeType != '{FOLDER}'" in expr: res = [f for f in res if f["mimeType"] != FOLDER]
        if (n := re.search(r"appProperties has \{ key='sha256' and value='([^']+)' \}", expr)):
            res = [f for f in res if f.get("appProperties", {}).get("sha256") == n.group(1)]
        return sorted(res, key=lambda f: f["id"])

    def _drive(self, method, path, q, body):
        if path == "" and method == "GET": return self._page(self._query(q["q"]), q)
        if path == "" and method == "POST":
            d = json.loads(body); fid = self.folder(d["name"], d["parents"][0]); return _r(200, self.files[fid])
        m = re.match(r"^/([^/]+)(/copy)?$", path); fid = m.group(1) if m else None
        f = self.files.get(fid)
        if f is None: return _err(404)
        if m.group(2):
            d = json.loads(body); nid = self.drive_file(d["name"], d["parents"][0], self.content[fid]); return _r(200, self.files[nid])
        if method == "GET" and q.get("alt") == "media": return Response(200, {}, self.content[fid])
        if method == "GET": return _r(200, f)
        if method == "PATCH" and "trashed" in json.loads(body or b"{}"):
            f["trashed"] = json.loads(body)["trashed"]; self.trashed_ids = getattr(self, "trashed_ids", []) + [fid]
            return _r(200, {"id": fid, "trashed": f["trashed"]})
        if method == "PATCH":
            f["name"] = json.loads(body).get("name", f["name"])
            f["parents"] = [x for x in f["parents"] if x not in q.get("removeParents", "").split(",")] + [q["addParents"]]
            return _r(200, f)
        return _err(405)

    def _upload(self, headers, body):
        b = re.search(r"boundary=(\S+)", headers["Content-Type"]).group(1).encode()
        parts = body.split(b"--" + b)[1:-1]
        meta = json.loads(parts[0].split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0])
        data = parts[1].split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
        fid = self.drive_file(meta["name"], meta["parents"][0], data, meta.get("description"))
        if "appProperties" in meta: self.files[fid]["appProperties"] = meta["appProperties"]
        return _r(200, self.files[fid])

    # -- Gmail ------------------------------------------------------
    def _gmail(self, method, path, q, body):
        if path == "/labels": return _r(200, {"labels": self.labels})
        if path == "/messages" and method == "GET":
            ids = list(self.messages)
            if "labelIds" in q: ids = [i for i in ids if q["labelIds"] in self.messages[i]["labelIds"]]
            words = re.sub(r"in:\S+|rfc822msgid:\S+", "", q.get("q", "")).split()
            for w in words:  # recherche libre : objet, expéditeur ou corps
                ids = [i for i in ids if w.lower() in (self._text(self.messages[i])).lower()]
            if (m := re.search(r"rfc822msgid:(\S+)", q.get("q", ""))):
                ids = [i for i in ids if self._mid(self.messages[i]) == m.group(1)]
                if "in:sent" in q["q"]: ids = [i for i in ids if "SENT" in self.messages[i]["labelIds"]]
            start = int(q.get("pageToken") or 0); cap = min(int(q.get("maxResults", 100)), self.page_cap)
            out = {"messages": [{"id": i} for i in ids[start:start + cap]]}
            if start + cap < len(ids): out["nextPageToken"] = str(start + cap)
            return _r(200, out)
        if (m := re.match(r"^/messages/([^/]+)$", path)): return _r(200, self.messages[m.group(1)]) if m.group(1) in self.messages else _err(404)
        if (m := re.match(r"^/messages/([^/]+)/attachments/([^/]+)$", path)):
            return _r(200, {"data": base64.urlsafe_b64encode(self.attach[m.group(2)]).decode()}) if m.group(2) in self.attach else _err(404)
        if (m := re.match(r"^/threads/(.+)$", path)):
            return _r(200, {"messages": [x for x in self.messages.values() if x["threadId"] == m.group(1)]})
        if path == "/drafts" and method == "POST": return self._new_draft(json.loads(body)["message"])
        if path == "/drafts" and method == "GET":
            mid = re.search(r"rfc822msgid:(\S+)", q.get("q", "")).group(1)
            return _r(200, {"drafts": [{"id": d, "message": {"id": v["id"]}} for d, v in self.drafts.items() if self._mid(v) == mid]})
        if path == "/drafts/send":
            did = json.loads(body)["id"]; msg = self.drafts.pop(did)
            msg["labelIds"] = ["SENT"]
            if not self.keep_message_id:
                msg["payload"]["headers"] = [h for h in msg["payload"]["headers"] if h["name"].lower() != "message-id"]
            self.messages[msg["id"]] = msg
            return _r(200, {"id": msg["id"], "threadId": msg["threadId"]})
        if (m := re.match(r"^/drafts/([^/]+)$", path)): return _r(200, {"id": m.group(1), "message": self.drafts[m.group(1)]})
        return _err(404)

    @staticmethod
    def _text(msg):
        hdr = " ".join(h["value"] for h in msg["payload"]["headers"] if h["name"].lower() in ("subject", "from"))
        body = " ".join(base64.urlsafe_b64decode(p["body"]["data"] + "==").decode() for p in msg["payload"]["parts"] if p["body"].get("data"))
        return hdr + " " + body

    @staticmethod
    def _mid(msg):
        return next((h["value"] for h in msg["payload"]["headers"] if h["name"].lower() == "message-id"), None)

    def _new_draft(self, message):
        raw = base64.urlsafe_b64decode(message["raw"] + "=" * (-len(message["raw"]) % 4))
        m = email.message_from_bytes(raw, policy=email.policy.default)
        mid = f"gm{next(self._ids)}"; did = f"dr{next(self._ids)}"
        text = m.get_body(preferencelist=("plain",)).get_content()
        self.drafts[did] = {"id": mid, "threadId": message.get("threadId", mid), "labelIds": ["DRAFT"], "internalDate": "1773307800000",
                            "payload": {"mimeType": "text/plain", "headers": [{"name": k, "value": str(v)} for k, v in m.items()],
                                        "parts": [{"partId": "0", "mimeType": "text/plain", "filename": "",
                                                   "body": {"size": len(text), "data": base64.urlsafe_b64encode(text.encode()).decode()}}]}}
        return _r(200, {"id": did, "message": {"id": mid}})
