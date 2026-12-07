"""V1.0.3.1: the links in emails start with GARAGE16_FRONTEND_URL. On the NAS it still held the
quick-tunnel address of the test phase after the move
to garage16.de, so every verification link ended in "DNS address not found". The server now says
so: a warning at start and in /health/ready."""

from __future__ import annotations

import pytest

# a quick-tunnel address (built in two parts: the repository keeps no real tunnel host names)
TUNNEL = "https://" + "old-test" + ".trycloudflare.com"

from server.core.config import settings


@pytest.mark.parametrize("url,https,problem", [
    ("https://garage16.de", True, None),
    ("https://garage16.de/", True, None),
    (TUNNEL, True, "temporary_tunnel"),
    ("http://localhost:5173", False, None),           # development
    ("http://localhost:5173", True, "localhost"),
    ("http://garage16.de", True, "not_https"),
    ("", True, "missing"),
])
def test_the_address_is_judged(monkeypatch, url, https, problem):
    monkeypatch.setattr(settings, "frontend_url", url)
    monkeypatch.setattr(settings, "require_https", https)
    assert settings.frontend_url_problem() == problem


def test_ready_warns_about_a_tunnel_address_but_stays_ready(client, monkeypatch):
    monkeypatch.setattr(settings, "frontend_url", TUNNEL)
    body = client.get("/health/ready").json()
    assert body["status"] == "ready"
    assert {"code": "FRONTEND_URL", "reason": "temporary_tunnel",
            "value": TUNNEL} in body["warnings"]
    monkeypatch.setattr(settings, "frontend_url", "https://garage16.de")
    assert not [w for w in client.get("/health/ready").json()["warnings"] if w["code"] == "FRONTEND_URL"]


def test_the_verification_link_uses_the_address_without_a_double_slash(client, monkeypatch):
    from server.accounts import email_provider

    sent = []

    class Capture:
        def send(self, to, subject, body):
            sent.append(body)

    monkeypatch.setattr(settings, "frontend_url", "https://garage16.de/")
    monkeypatch.setattr("server.api.v1.accounts.get_email_provider", lambda: Capture())
    assert email_provider is not None
    r = client.post("/api/v1/accounts/signup", json={
        "display_name": "Link Driver", "email": "link@example.com", "password": "a-long-enough-password-1",
        "accept_terms": True, "confirm_min_age": True})
    assert r.status_code in (200, 201, 202), r.text
    assert sent and "https://garage16.de/#/verify-email?token=" in sent[-1]
