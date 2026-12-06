"""Outil d'autorisation OAuth, à lancer par l'administrateur sur un poste avec navigateur (pas dans le conteneur).

    python -m syndic.adapters.google.consent --client google_client.json --out google_token.json [--gmail] [--drive]

Flux « application installée » avec PKCE et redirection sur 127.0.0.1 (le flux « appareil » de Google n'accepte pas les scopes Gmail).
N'écrit que le fichier de jeton (permissions 600), jamais de secret en sortie standard. Les scopes demandés sont limités à
`ALLOWED_SCOPES` ; une réponse contenant d'autres scopes est refusée.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.server
import json
import os
import secrets
import sys
import urllib.parse
from pathlib import Path

from syndic.adapters.google.auth import ALLOWED_SCOPES, TOKEN_URI, AuthError

AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
DRIVE = ["https://www.googleapis.com/auth/drive.readonly", "https://www.googleapis.com/auth/drive.file"]
GMAIL = ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.compose"]


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def build_auth_url(client_id: str, redirect_uri: str, scopes: list[str], state: str, challenge: str) -> str:
    extra = set(scopes) - ALLOWED_SCOPES
    if extra:
        raise AuthError(f"scopes non autorisés : {sorted(extra)}")
    return AUTH_URI + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": " ".join(scopes),
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        "access_type": "offline", "prompt": "consent"})


def exchange_code(transport, client: dict, code: str, verifier: str, redirect_uri: str, out: Path) -> None:
    body = urllib.parse.urlencode({"client_id": client["client_id"], "client_secret": client["client_secret"], "code": code,
                                   "code_verifier": verifier, "redirect_uri": redirect_uri, "grant_type": "authorization_code"}).encode()
    r = transport.send("POST", TOKEN_URI, {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, body, 30.0)
    if r.status != 200:
        raise AuthError(f"échange du code refusé (HTTP {r.status})")
    d = r.json(); granted = set(d.get("scope", "").split())
    if not d.get("refresh_token"):
        raise AuthError("pas de refresh_token : révoquer l'accès existant puis recommencer")
    if granted - ALLOWED_SCOPES:
        raise AuthError(f"Google a accordé des scopes non autorisés : {sorted(granted - ALLOWED_SCOPES)}")
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # jamais d'écrasement silencieux
    with os.fdopen(fd, "w") as f:
        json.dump({"refresh_token": d["refresh_token"], "scope": " ".join(sorted(granted))}, f)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--client", required=True, type=Path); ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--gmail", action="store_true"); ap.add_argument("--drive", action="store_true")
    a = ap.parse_args(argv)
    scopes = (GMAIL if a.gmail else []) + (DRIVE if a.drive else []) or GMAIL + DRIVE
    os.environ["SYNDIC_MODE"] = "PROD_SAFE"
    from syndic.adapters.google.http import UrllibTransport
    c = json.loads(a.client.read_text()); client = c.get("installed") or c.get("web") or c
    verifier, challenge = pkce_pair(); state = secrets.token_urlsafe(16)
    # le port est choisi avant d'afficher l'URL : serveur lié d'abord
    srv = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler); port = srv.server_port; srv.server_close()
    redirect = f"http://127.0.0.1:{port}/"
    print("Ouvrez cette adresse dans un navigateur et autorisez l'accès :\n" + build_auth_url(client["client_id"], redirect, scopes, state, challenge))
    result: dict = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
            result["code"] = q.get("code") if q.get("state") == state else None
            self.send_response(200); self.end_headers(); self.wfile.write(b"Autorisation recue. Fermez cet onglet.")
        def log_message(self, *a): pass

    s = http.server.HTTPServer(("127.0.0.1", port), H); s.timeout = 300; s.handle_request(); s.server_close()
    if not result.get("code"):
        print("Autorisation non reçue.", file=sys.stderr); return 1
    exchange_code(UrllibTransport(), client, result["code"], verifier, redirect, a.out)
    print(f"Jeton écrit dans {a.out} (permissions 600). Le copier dans le répertoire des secrets du serveur.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
