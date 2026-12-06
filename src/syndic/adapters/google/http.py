"""Client HTTP minimal pour les API Google (stdlib uniquement : aucune dépendance native, donc indépendant de l'architecture).

Garde-fous : HTTPS uniquement, hôtes en liste blanche, refus total hors `SYNDIC_MODE=PROD_SAFE` (DEV ne doit jamais atteindre Google),
reprises avec backoff exponentiel + gigue sur 429/5xx/quota, `Retry-After` respecté, un seul rejeu après 401 (jeton expiré).
Aucun jeton ni contenu de message n'est journalisé ni placé dans les messages d'erreur.
"""
from __future__ import annotations

import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

ALLOWED_HOSTS = frozenset({"oauth2.googleapis.com", "www.googleapis.com", "gmail.googleapis.com"})
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
QUOTA_REASONS = ("rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "backendError")


class GoogleApiError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"Google API {status}: {message}")
        self.status = status


@dataclass
class Response:
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8")) if self.body else {}


class Transport(Protocol):
    def send(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> Response: ...


class UrllibTransport:
    """Transport réel. Refuse de s'instancier hors PROD_SAFE : défense en profondeur contre un appel Google depuis DEV."""

    def __init__(self) -> None:
        if os.environ.get("SYNDIC_MODE") != "PROD_SAFE":
            raise PermissionError("accès réseau Google interdit hors SYNDIC_MODE=PROD_SAFE")

    def send(self, method, url, headers, body, timeout):
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 — hôte validé par HttpClient
                return Response(r.status, {k.lower(): v for k, v in r.headers.items()}, r.read())
        except urllib.error.HTTPError as e:
            return Response(e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read() or b"")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return Response(599, {}, str(type(e).__name__).encode())  # erreur réseau : traitée comme temporaire


class HttpClient:
    def __init__(self, transport: Transport, auth=None, *, sleep=time.sleep, jitter=random.random,
                 max_retries: int = 5, base_delay: float = 0.5, timeout: float = 30.0):
        self.transport, self.auth, self.sleep, self.jitter = transport, auth, sleep, jitter
        self.max_retries, self.base_delay, self.timeout = max_retries, base_delay, timeout

    @staticmethod
    def _check_url(url: str) -> None:
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
            raise PermissionError(f"URL refusée (HTTPS et hôtes Google autorisés seulement) : {u.hostname}")

    @staticmethod
    def _reason(r: Response) -> str:
        try:
            err = r.json().get("error", {})
            if isinstance(err, dict):
                reasons = [e.get("reason", "") for e in err.get("errors", [])] or [err.get("status", "")]
                return f"{err.get('message', '')[:120]} [{','.join(x for x in reasons if x)}]"
            return str(err)[:120]
        except (ValueError, AttributeError):
            return "réponse non JSON"

    def request(self, method: str, url: str, params: dict[str, Any] | None = None, json_body: Any = None,
                raw_body: bytes | None = None, headers: dict[str, str] | None = None) -> Response:
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(
                {k: v for k, v in params.items() if v is not None}, doseq=True)
        self._check_url(url)
        body = json.dumps(json_body).encode() if json_body is not None else raw_body
        refreshed = False
        for attempt in range(self.max_retries + 1):
            h = {"Accept": "application/json", **(headers or {})}
            if json_body is not None:
                h["Content-Type"] = "application/json; charset=utf-8"
            if self.auth is not None:
                h["Authorization"] = f"Bearer {self.auth.token()}"
            r = self.transport.send(method, url, h, body, self.timeout)
            if r.status == 401 and self.auth is not None and not refreshed:
                self.auth.invalidate(); refreshed = True
                continue
            quota = r.status == 403 and any(q in self._reason(r) for q in QUOTA_REASONS)
            if (r.status in RETRY_STATUS or r.status == 599 or quota) and attempt < self.max_retries:
                ra = r.headers.get("retry-after", "")
                delay = float(ra) if ra.replace(".", "", 1).isdigit() else min(60.0, self.base_delay * 2 ** attempt)
                self.sleep(delay + self.jitter() * 0.25)
                continue
            if r.status >= 400:
                raise GoogleApiError(r.status, self._reason(r))
            return r
        raise GoogleApiError(599, "tentatives épuisées")  # inaccessible en pratique

    def json(self, *a, **kw) -> Any:
        return self.request(*a, **kw).json()
