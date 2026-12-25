"""Local imitations of Google, Discord and Steam for the sign-in tests: a real HTTP server on 127.0.0.1, so the code
under test sends real requests. Nothing leaves the machine. Each checks what the real service checks: Google and Discord
the code (once), the redirect address, the client secret and PKCE; Steam its own signature over the answer."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, urlsplit

SITE = "https://garage16.test"
SECRETS = {"google": "google-client-secret", "discord": "discord-client-secret"}
CLIENTS = {"google": "google-client", "discord": "discord-client"}


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class FakeServices:
    def __init__(self):
        self.codes = {}             # code -> {provider, challenge, redirect_uri, person, nonce}
        self.tokens = {}            # Discord access token -> person
        self.steam_answers = {}     # assoc_handle -> the fields Steam signed
        self.requests = []          # (path, form) as received
        self.status = None          # answer everything with this status
        self.change_claims = {}     # replaces fields of Google's ID token
        self.raw = None             # answer everything with these bytes
        self.issued = []            # every token, to look for it in logs and database
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _send(self, status, body, headers=()):
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _handle(self):
                form = dict(parse_qsl(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode(), keep_blank_values=True))
                fake.requests.append((self.path, form))
                if fake.status is not None:
                    return self._send(fake.status, b"{}", [("Location", fake.url + "/elsewhere")] if 300 <= fake.status < 400 else [])
                if fake.raw is not None:
                    return self._send(200, fake.raw)
                status, body = fake.answer(self.path, form, self.headers)
                return self._send(status, body)

            do_GET = do_POST = _handle

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    # what a server answers ----------------------------------------------------------------
    def answer(self, path, form, headers):
        if path in ("/google/token", "/discord/token"):
            return self._token(path.split("/")[1], form)
        if path == "/discord/me":
            person = self.tokens.get((headers.get("Authorization") or "").removeprefix("Bearer "))
            return (200, json.dumps({"username": "somebody", **person}).encode()) if person else (401, b"{}")
        if path == "/steam/login":
            signed = self.steam_answers.get(form.get("openid.assoc_handle"))
            valid = form.get("openid.mode") == "check_authentication" and signed is not None and all(
                form.get("openid." + k) == v for k, v in signed.items())
            return 200, f"ns:http://specs.openid.net/auth/2.0\nis_valid:{'true' if valid else 'false'}\n".encode()
        return 404, b"{}"

    def _token(self, provider, form):
        grant = self.codes.pop(form.get("code"), None)
        verifier = form.get("code_verifier") or ""
        if (grant is None or grant["provider"] != provider or form.get("client_secret") != SECRETS[provider]
                or form.get("client_id") != CLIENTS[provider] or form.get("grant_type") != "authorization_code"
                or form.get("redirect_uri") != grant["redirect_uri"]
                or b64(hashlib.sha256(verifier.encode()).digest()) != grant["challenge"]):
            return 400, b'{"error": "invalid_grant"}'
        access = "access-" + secrets.token_urlsafe(16)
        self.issued.append(access)
        if provider == "discord":
            self.tokens[access] = grant["person"]
            return 200, json.dumps({"access_token": access, "token_type": "Bearer", "refresh_token": "refresh-" + access}).encode()
        claims = {"iss": "https://accounts.google.com", "aud": CLIENTS["google"], "azp": CLIENTS["google"], "iat": int(time.time()),
                  "exp": int(time.time()) + 3600, "nonce": grant["nonce"], **grant["person"], **self.change_claims}
        claims = {k: v for k, v in claims.items() if v is not None}
        id_token = ".".join((b64(b'{"alg":"RS256"}'), b64(json.dumps(claims).encode()), b64(b"signature")))
        self.issued.append(id_token)
        return 200, json.dumps({"access_token": access, "token_type": "Bearer", "id_token": id_token}).encode()

    # what the person does at the service --------------------------------------------------
    def agree(self, authorize_url, person) -> str:
        """The person signs in at the service: the address the browser is sent back to."""
        parts = urlsplit(authorize_url)
        asked = {k: v[0] for k, v in parse_qs(parts.query).items()}
        provider = parts.path.split("/")[1]
        if provider == "steam":
            return self.steam_answer(asked["openid.return_to"], person)
        code = "code-" + secrets.token_urlsafe(16)
        self.issued.append(code)
        self.codes[code] = {"provider": provider, "challenge": asked["code_challenge"], "redirect_uri": asked["redirect_uri"],
                            "nonce": asked.get("nonce"), "person": person}
        return f"{asked['redirect_uri']}?code={code}&state={asked['state']}"

    def steam_answer(self, own_return_to, steam_id, *, by_steam=True, **changes) -> str:
        """`changes` before Steam signs; `by_steam=False`: the fields are made up, Steam does not know them."""
        from urllib.parse import urlencode

        claimed = f"https://steamcommunity.com/openid/id/{steam_id}"
        fields = {"ns": "http://specs.openid.net/auth/2.0", "mode": "id_res", "op_endpoint": self.url + "/steam/login",
                  "claimed_id": claimed, "identity": claimed, "return_to": own_return_to,
                  "response_nonce": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + secrets.token_urlsafe(8),
                  "assoc_handle": secrets.token_urlsafe(8),
                  "signed": "signed,op_endpoint,claimed_id,identity,return_to,response_nonce,assoc_handle", "sig": "c2ln", **changes}
        if by_steam:
            self.steam_answers[fields["assoc_handle"]] = {k: v for k, v in fields.items() if k != "mode"}
        return own_return_to + "&" + urlencode({f"openid.{k}": v for k, v in fields.items()})


def install(monkeypatch, fake, providers=("google", "discord", "steam")):
    """Points the server at the imitations and sets the services up as .env would."""
    from server.accounts import sign_in_services
    from server.core.config import settings

    for name, path in {"GOOGLE_AUTHORIZE": "/google/authorize", "GOOGLE_TOKEN": "/google/token", "DISCORD_AUTHORIZE": "/discord/authorize",
                       "DISCORD_TOKEN": "/discord/token", "DISCORD_ME": "/discord/me", "STEAM_LOGIN": "/steam/login"}.items():
        monkeypatch.setattr(sign_in_services, name, fake.url + path)
    monkeypatch.setattr(settings, "frontend_url", SITE)
    for provider in ("google", "discord"):
        on = provider in providers
        monkeypatch.setattr(settings, f"{provider}_client_id", CLIENTS[provider] if on else None)
        monkeypatch.setattr(settings, f"{provider}_client_secret", SECRETS[provider] if on else None)
    monkeypatch.setattr(settings, "steam_login", "steam" in providers)
