"""OAuth 2.0 (jeton de rafraîchissement) avec scopes minimaux, appliqués par le code lui-même.

Scopes autorisés — toute autre étendue dans le fichier de jeton fait REFUSER le jeton (fermé par défaut) :
- drive.readonly : lire les documents existants ;  drive.file : créer/modifier uniquement les fichiers créés par l'application ;
- gmail.readonly : lire ;  gmail.compose : créer des brouillons (Google n'offre aucun scope « brouillons seulement » :
  compose permet techniquement l'envoi ; l'interdiction d'envoyer est donc appliquée par le code, voir gmail.py).
`gmail.modify` (libellés), `gmail.send`, `drive` (complet) sont volontairement exclus (ADR 0006).
"""
from __future__ import annotations

import json
import time
import urllib.parse
from pathlib import Path

ALLOWED_SCOPES = frozenset({
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
})
TOKEN_URI = "https://oauth2.googleapis.com/token"


class AuthError(RuntimeError):
    pass


class OAuthTokenProvider:
    """Fournit des jetons d'accès à partir de `google_client.json` et `google_token.json` (volume des secrets)."""

    def __init__(self, client_file: Path, token_file: Path, transport, *, clock=time.time):
        self.transport, self.clock = transport, clock
        try:
            c = json.loads(Path(client_file).read_text("utf-8"))
            self._client = c.get("installed") or c.get("web") or c
            t = json.loads(Path(token_file).read_text("utf-8"))
        except FileNotFoundError as e:
            raise AuthError(f"fichier d'authentification Google absent : {e.filename}") from e
        self._refresh_token = t.get("refresh_token") or ""
        granted = set((t.get("scope") or " ".join(t.get("scopes", []))).split())
        extra = granted - ALLOWED_SCOPES
        if not self._refresh_token or not granted:
            raise AuthError("jeton Google incomplet (refresh_token et scopes requis)")
        if extra:
            raise AuthError(f"scopes non autorisés dans le jeton : {sorted(extra)}")
        if self._client.get("token_uri", TOKEN_URI) != TOKEN_URI:
            raise AuthError("token_uri inattendu")
        self.scopes = granted
        self._access: str | None = None
        self._expires = 0.0

    def token(self) -> str:
        if self._access is None or self.clock() >= self._expires - 60:
            self._refresh()
        return self._access  # type: ignore[return-value]

    def invalidate(self) -> None:
        self._access = None

    def _refresh(self) -> None:
        body = urllib.parse.urlencode({
            "client_id": self._client["client_id"], "client_secret": self._client["client_secret"],
            "refresh_token": self._refresh_token, "grant_type": "refresh_token"}).encode()
        r = self.transport.send("POST", TOKEN_URI, {"Content-Type": "application/x-www-form-urlencoded",
                                                    "Accept": "application/json"}, body, 30.0)
        if r.status != 200:
            raise AuthError(f"renouvellement du jeton refusé (HTTP {r.status}) : relancer le consentement OAuth")
        d = r.json()
        self._access = d["access_token"]
        self._expires = self.clock() + int(d.get("expires_in", 3600))
