"""sign_in_services.py — what Google, Discord and Steam are asked, and how their answers are checked (V1.1).

Only the protocols; accounts, database and cookies are in server/accounts/identities.py and
server/api/v1/auth_providers.py. Standard library only.

  Google, Discord   OAuth 2.0 authorization code with `state` and PKCE (S256); Google (OpenID Connect) also `nonce`
  Steam             OpenID 2.0. Every answer is confirmed by asking Steam itself (check_authentication)

A Google ID token is read without checking its signature: it comes straight from Google's token address over TLS,
in answer to a request with our client secret (OpenID Connect Core 3.1.3.7 no. 6). It must never be taken from
anywhere else, a browser above all.

The email of a service counts only when the service says it is confirmed: Google `email_verified` (ID token),
Discord `verified` (GET /users/@me, scope email). Steam gives none. Otherwise `Person.email` is None.

Codes and tokens of a service stay in local variables here: not stored, not logged, not part of an error.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import logging
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlencode

from server.core.config import settings
from server.core.security import is_valid_email, normalize_email

logger = logging.getLogger("garage16.sign_in")

PROVIDERS = ("google", "discord", "steam")
NAMES = {"google": "Google", "discord": "Discord", "steam": "Steam"}

# Fixed on purpose, not settings: the client secret goes to these addresses and nowhere else. Tests put a local
# imitation in their place.
GOOGLE_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
DISCORD_AUTHORIZE = "https://discord.com/oauth2/authorize"
DISCORD_TOKEN = "https://discord.com/api/oauth2/token"
DISCORD_ME = "https://discord.com/api/v10/users/@me"
STEAM_LOGIN = "https://steamcommunity.com/openid/login"

OPENID_NS = "http://specs.openid.net/auth/2.0"
_STEAM_ID = re.compile(r"https?://steamcommunity\.com/openid/id/(7656119[0-9]{10})")
_STEAM_SIGNED = {"op_endpoint", "claimed_id", "identity", "return_to", "response_nonce", "assoc_handle"}
_NONCE = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)[\x21-\x7e]{0,235}")
NONCE_AGE = timedelta(minutes=10)

TIMEOUT_S = 8.0          # one wait on the connection
TOTAL_S = 15.0           # one whole answer
MAX_BYTES = 256 * 1024
USER_AGENT = "DiscordBot (https://github.com/ry2en-X/garage16-lmu, 1.1)"     # the form Discord asks for


class ServiceError(Exception):
    """`code` is one of the fixed words the website has a text for; the message is for the log, without secrets."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Person:
    """Who the service says it is. `email` only when the service confirmed it."""

    provider: str
    subject: str
    email: Optional[str] = None
    name: Optional[str] = None


def enabled() -> List[str]:
    """The services set up in .env, in a fixed order."""
    if not settings.site_url():
        return []
    ready = {"google": settings.google_client_id and settings.google_client_secret,
             "discord": settings.discord_client_id and settings.discord_client_secret,
             "steam": settings.steam_login}
    return [p for p in PROVIDERS if ready[p]]


def callback_url(provider: str) -> str:
    """Always from GARAGE16_FRONTEND_URL, never from the request's Host header."""
    return f"{settings.site_url()}/api/v1/auth/{provider}/callback"


def derive(label: str, browser: str, state: str) -> str:
    """PKCE verifier and nonce follow from the browser's cookie and the state, so the database need not hold them.
    43 characters of base64url. The cookie never leaves this browser and this server."""
    return _b64(hashlib.sha256(f"{label}|{browser}|{state}".encode()).digest())


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


# ---------------------------------------------------------------- the way there

def authorize_url(provider: str, browser: str, state: str, *, again: bool = False) -> str:
    """The address of the service the browser is sent to. `again`: the service should ask the person, not wave him
    through (Google: choose the account, Discord: confirm; Steam always asks)."""
    if provider == "steam":
        return STEAM_LOGIN + "?" + urlencode({
            "openid.ns": OPENID_NS, "openid.mode": "checkid_setup",
            "openid.return_to": steam_return_to(state), "openid.realm": settings.site_url(),
            "openid.identity": OPENID_NS + "/identifier_select", "openid.claimed_id": OPENID_NS + "/identifier_select"})
    challenge = _b64(hashlib.sha256(derive("pkce", browser, state).encode("ascii")).digest())
    common = {"response_type": "code", "redirect_uri": callback_url(provider), "state": state,
              "code_challenge": challenge, "code_challenge_method": "S256"}
    if provider == "google":
        return GOOGLE_AUTHORIZE + "?" + urlencode({
            **common, "client_id": settings.google_client_id, "scope": "openid email profile",
            "nonce": derive("nonce", browser, state), "prompt": "select_account"})
    return DISCORD_AUTHORIZE + "?" + urlencode({
        **common, "client_id": settings.discord_client_id, "scope": "identify email",
        "prompt": "consent" if again else "none"})


def steam_return_to(state: str) -> str:
    return callback_url("steam") + "?" + urlencode({"state": state})


# ---------------------------------------------------------------- the way back

def _single(params: Sequence[Tuple[str, str]]) -> Dict[str, str]:
    """A parameter given twice is refused: two readers could see two different values."""
    out: Dict[str, str] = {}
    for key, value in params:
        if key in out:
            raise ServiceError("refused", "a parameter was sent twice")
        out[key] = value
    return out


def person_from_answer(provider: str, params: Sequence[Tuple[str, str]], browser: str, state: str) -> Tuple[Person, Optional[str]]:
    """The person behind the answer in the callback's address, and Steam's response_nonce (the caller accepts each only
    once). `state` was checked and used up by the caller. Raises ServiceError."""
    answer = _single(params)
    if provider == "steam":
        return _steam_person(answer, state)
    if answer.get("error"):
        cancelled = answer["error"] == "access_denied"
        raise ServiceError("cancelled" if cancelled else "refused", "the service answered with an error")
    code = answer.get("code") or ""
    if not 0 < len(code) <= 2048:
        raise ServiceError("refused", "no code in the answer")
    verifier = derive("pkce", browser, state)
    if provider == "google":
        return _google_person(code, verifier, derive("nonce", browser, state)), None
    return _discord_person(code, verifier), None


def _google_person(code: str, verifier: str, nonce: str) -> Person:
    tokens = _json(_ask(GOOGLE_TOKEN, form={
        "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
        "redirect_uri": callback_url("google"), "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret}))
    claims = _claims(tokens.get("id_token"))
    now = time.time()
    subject, expires = claims.get("sub"), claims.get("exp")
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise ServiceError("refused", "ID token of another issuer")
    if claims.get("aud") != settings.google_client_id or claims.get("azp", settings.google_client_id) != settings.google_client_id:
        raise ServiceError("refused", "ID token for another application")
    if not isinstance(expires, (int, float)) or isinstance(expires, bool) or not now < expires:
        raise ServiceError("refused", "ID token expired")
    if claims.get("nonce") != nonce:
        raise ServiceError("refused", "ID token of another sign-in")
    if not isinstance(subject, str) or not re.fullmatch(r"[\x21-\x7e]{1,255}", subject):
        raise ServiceError("refused", "ID token without a user")
    return Person("google", subject, _email(claims.get("email"), claims.get("email_verified")), _name(claims.get("name")))


def _claims(token) -> dict:
    parts = token.split(".") if isinstance(token, str) else []
    if len(parts) != 3:
        raise ServiceError("refused", "no ID token in the answer")
    try:
        return _json(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except ValueError as exc:
        raise ServiceError("refused", "unreadable ID token") from exc


def _discord_person(code: str, verifier: str) -> Person:
    tokens = _json(_ask(DISCORD_TOKEN, form={
        "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
        "redirect_uri": callback_url("discord"), "client_id": settings.discord_client_id,
        "client_secret": settings.discord_client_secret}))
    access = tokens.get("access_token")
    if not isinstance(access, str) or not re.fullmatch(r"[\x21-\x7e]{1,4096}", access) or str(tokens.get("token_type")).lower() != "bearer":
        raise ServiceError("refused", "no access token in the answer")
    user = _json(_ask(DISCORD_ME, bearer=access))
    subject = user.get("id")
    if not isinstance(subject, str) or not re.fullmatch(r"[0-9]{5,25}", subject):
        raise ServiceError("refused", "no user in the answer")
    return Person("discord", subject, _email(user.get("email"), user.get("verified")), _name(user.get("global_name") or user.get("username")))


def _steam_person(answer: Dict[str, str], state: str) -> Tuple[Person, str]:
    openid = {k[7:]: v for k, v in answer.items() if k.startswith("openid.")}
    if openid.get("mode") == "cancel":
        raise ServiceError("cancelled", "cancelled at Steam")
    if openid.get("mode") != "id_res" or openid.get("ns") != OPENID_NS:
        raise ServiceError("refused", "not an answer of OpenID 2.0")
    if not _STEAM_SIGNED <= set((openid.get("signed") or "").split(",")):
        raise ServiceError("refused", "Steam did not sign every field that counts")
    if openid.get("op_endpoint") != STEAM_LOGIN:
        raise ServiceError("refused", "answer of another service")
    if openid.get("return_to") != steam_return_to(state):
        raise ServiceError("refused", "answer meant for another address")
    who = _STEAM_ID.fullmatch(openid.get("claimed_id") or "")
    if who is None or openid.get("identity") != openid.get("claimed_id"):
        raise ServiceError("refused", "no SteamID in the answer")
    nonce = openid.get("response_nonce") or ""
    made = _NONCE.fullmatch(nonce)
    try:
        age = datetime.now(timezone.utc) - datetime.strptime(made.group(1), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if made else None
    except ValueError:
        age = None
    if age is None or abs(age) > NONCE_AGE:
        raise ServiceError("refused", "answer too old")
    # everything above only compares what the browser brought; this is the proof that it is Steam's
    reply = _ask(STEAM_LOGIN, form={**{f"openid.{k}": v for k, v in openid.items()}, "openid.mode": "check_authentication"})
    lines = reply.decode("utf-8", "replace").splitlines()
    if [line for line in lines if line.startswith("is_valid:")] != ["is_valid:true"]:
        raise ServiceError("refused", "Steam does not confirm the answer")
    return Person("steam", who.group(1)), nonce


def _email(value, verified) -> Optional[str]:
    """Only a real `true` counts; a missing field or a text does not."""
    if verified is not True or not isinstance(value, str):
        return None
    email = normalize_email(value)
    return email if len(email) <= 254 and email.isprintable() and is_valid_email(email) else None


def _name(value) -> Optional[str]:
    """A suggestion for the form; it is not used before the driver has seen it."""
    from server.accounts.names import InvalidName, clean_display_name

    try:
        return clean_display_name(value[:60]) if isinstance(value, str) else None
    except InvalidName:
        return None


# ---------------------------------------------------------------- HTTP

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None         # code and client secret go to the fixed address only


def _ask(url: str, *, form: Optional[Dict[str, Optional[str]]] = None, bearer: Optional[str] = None) -> bytes:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain;q=0.5"}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    data = urlencode(form).encode("ascii") if form is not None else None
    host = url.split("/", 3)[2]
    deadline = time.monotonic() + TOTAL_S
    try:
        with urllib.request.build_opener(_NoRedirect).open(urllib.request.Request(url, data=data, headers=headers), timeout=TIMEOUT_S) as answer:
            body = bytearray()
            while chunk := answer.read1(65536):
                body += chunk
                if len(body) > MAX_BYTES:
                    raise ServiceError("unavailable", f"{host}: answer too large")
                if time.monotonic() > deadline:
                    raise ServiceError("unavailable", f"{host}: too slow")
        return bytes(body)
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
        # 4xx: our request was refused (used or foreign code, wrong secret in .env); the status says enough
        raise ServiceError("refused" if 400 <= status < 500 and status != 429 else "unavailable", f"{host}: HTTP {status}") from None
    except (OSError, http.client.HTTPException) as exc:
        raise ServiceError("unavailable", f"{host}: {type(exc).__name__}") from None


def _json(data: bytes) -> dict:
    try:
        value = json.loads(data)
    except (ValueError, RecursionError):
        value = None
    if not isinstance(value, dict):
        raise ServiceError("refused", "the answer is not what the service documents")
    return value
