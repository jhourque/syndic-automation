import json, os, stat, tempfile, unittest
from pathlib import Path
from unittest import mock

from syndic.adapters.google import auth as A
from syndic.adapters.google import consent
from syndic.adapters.google.http import GoogleApiError, HttpClient, Response, UrllibTransport
from tests.fakes.google import FakeGoogle, _err, _r

DRV = "https://www.googleapis.com/drive/v3/files"
SCOPES = "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.compose"


class Static:
    def token(self): return "t"
    def invalidate(self): self.inv = getattr(self, "inv", 0) + 1


class HttpTests(unittest.TestCase):
    def client(self, fake, **kw):
        self.sleeps = []
        return HttpClient(fake, Static(), sleep=self.sleeps.append, jitter=lambda: 0.0, **kw)

    def test_retry_with_exponential_backoff_then_success(self):
        f = FakeGoogle(); f.script = [_err(503), _err(500), _err(429), _r(200, {"ok": 1})]
        f.valid_token = "t"
        self.assertEqual(self.client(f).json("GET", DRV), {"ok": 1})
        self.assertEqual(self.sleeps, [0.5, 1.0, 2.0])

    def test_retry_after_header_and_quota_403(self):
        f = FakeGoogle(); f.valid_token = "t"
        f.script = [Response(429, {"retry-after": "7"}, b"{}"), _err(403, "userRateLimitExceeded"), _r(200, {"ok": 1})]
        self.client(f).json("GET", DRV); self.assertEqual(self.sleeps, [7.0, 1.0])

    def test_permanent_errors_not_retried_and_exhaustion_raises(self):
        f = FakeGoogle(); f.valid_token = "t"; f.script = [_err(404)]
        with self.assertRaises(GoogleApiError) as c: self.client(f).json("GET", DRV)
        self.assertEqual((c.exception.status, self.sleeps), (404, []))
        f.script = [_err(500)] * 4
        with self.assertRaises(GoogleApiError): self.client(f, max_retries=3).json("GET", DRV)
        self.assertEqual(len(self.sleeps), 3)

    def test_network_error_is_retried(self):
        f = FakeGoogle(); f.valid_token = "t"; f.script = [Response(599, {}, b"URLError"), _r(200, {"ok": 1})]
        self.assertEqual(self.client(f).json("GET", DRV), {"ok": 1})

    def test_401_refreshes_once_only(self):
        f = FakeGoogle(); c = self.client(f); f.valid_token = "autre"
        with self.assertRaises(GoogleApiError) as e: c.json("GET", DRV)
        self.assertEqual((e.exception.status, c.auth.inv), (401, 1))

    def test_only_https_google_hosts(self):
        c = self.client(FakeGoogle())
        for url in ("http://www.googleapis.com/drive/v3/files", "https://evil.example/x", "https://www.googleapis.com.evil.example/x",
                    "file:///etc/passwd"):
            with self.assertRaises(PermissionError): c.request("GET", url)

    def test_error_message_never_contains_token_or_body(self):
        f = FakeGoogle(); f.valid_token = "t"; f.script = [_r(400, {"error": {"message": "x" * 500, "errors": []}})]
        with self.assertRaises(GoogleApiError) as e: self.client(f).json("GET", DRV)
        self.assertNotIn("Bearer", str(e.exception)); self.assertLess(len(str(e.exception)), 200)

    def test_real_transport_refused_outside_prod_safe(self):
        for mode in (None, "DEV"):
            env = {k: v for k, v in os.environ.items() if k != "SYNDIC_MODE"} | ({"SYNDIC_MODE": mode} if mode else {})
            with mock.patch.dict(os.environ, env, clear=True), self.assertRaises(PermissionError): UrllibTransport()
        with mock.patch.dict(os.environ, {"SYNDIC_MODE": "PROD_SAFE"}): UrllibTransport()   # construit, n'envoie rien


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); d = Path(self.tmp.name)
        self.cf, self.tf = d / "c.json", d / "t.json"
        self.cf.write_text(json.dumps({"installed": {"client_id": "id", "client_secret": "sec"}}))
        self.tf.write_text(json.dumps({"refresh_token": "rt", "scope": SCOPES}))
    def tearDown(self): self.tmp.cleanup()

    def test_token_cached_then_refreshed_after_expiry_and_invalidate(self):
        f, now = FakeGoogle(), [1000.0]; p = A.OAuthTokenProvider(self.cf, self.tf, f, clock=lambda: now[0])
        a = p.token(); self.assertEqual((p.token(), f.token_calls), (a, 1))
        now[0] += 3600; self.assertNotEqual(p.token(), a); p.invalidate(); p.token(); self.assertEqual(f.token_calls, 3)

    def test_refused_token_raises_auth_error_without_leaking(self):
        f = FakeGoogle(); f.fail_next_token = True; p = A.OAuthTokenProvider(self.cf, self.tf, f)
        with self.assertRaises(A.AuthError) as e: p.token()
        self.assertNotIn("rt", str(e.exception).replace("renouvellement", "").replace("refus", ""))

    def test_broader_scopes_are_refused(self):
        for extra in ("https://mail.google.com/", "https://www.googleapis.com/auth/gmail.modify",
                      "https://www.googleapis.com/auth/gmail.send", "https://www.googleapis.com/auth/drive"):
            self.tf.write_text(json.dumps({"refresh_token": "rt", "scope": SCOPES + " " + extra}))
            with self.assertRaises(A.AuthError, msg=extra): A.OAuthTokenProvider(self.cf, self.tf, FakeGoogle())

    def test_missing_files_and_incomplete_token(self):
        with self.assertRaises(A.AuthError): A.OAuthTokenProvider(self.cf, self.tf.with_name("absent"), FakeGoogle())
        self.tf.write_text(json.dumps({"scope": SCOPES}))
        with self.assertRaises(A.AuthError): A.OAuthTokenProvider(self.cf, self.tf, FakeGoogle())

    def test_consent_url_pkce_and_minimal_scopes(self):
        v, c = consent.pkce_pair()
        url = consent.build_auth_url("id", "http://127.0.0.1:1/", consent.GMAIL + consent.DRIVE, "st", c)
        for needle in ("code_challenge_method=S256", "access_type=offline", "gmail.compose", "drive.file", "127.0.0.1"):
            self.assertIn(needle, url)
        self.assertNotIn("gmail.modify", url); self.assertNotIn("gmail.send", url)
        with self.assertRaises(A.AuthError): consent.build_auth_url("id", "r", ["https://mail.google.com/"], "s", c)

    def test_consent_exchange_writes_private_file_and_rejects_extra_scopes(self):
        class T:
            def __init__(s, body): s.body = body
            def send(s, *a): return _r(200, s.body)
        out = Path(self.tmp.name) / "out.json"
        consent.exchange_code(T({"refresh_token": "r", "scope": SCOPES}), {"client_id": "i", "client_secret": "s"}, "c", "v", "r", out)
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
        with self.assertRaises(FileExistsError): consent.exchange_code(T({"refresh_token": "r", "scope": SCOPES}), {"client_id": "i", "client_secret": "s"}, "c", "v", "r", out)
        for body in ({"scope": SCOPES}, {"refresh_token": "r", "scope": SCOPES + " https://mail.google.com/"}):
            with self.assertRaises(A.AuthError): consent.exchange_code(T(body), {"client_id": "i", "client_secret": "s"}, "c", "v", "r", Path(self.tmp.name) / "o2.json")


if __name__ == "__main__":
    unittest.main()
