"""V1.0.9 A5: wrong admin tokens are limited per address, compared in constant time, logged without the token, and a
short token is reported but never refused (server/api/v1/admin.py require_admin).

The attack that worked until V1.0.8: 400 wrong tokens in a row, every one of them answered 403 and forgotten."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest

from server.core.config import MIN_ADMIN_TOKEN_LENGTH, settings
from server.core.security import secret_matches

ROOT = Path(__file__).resolve().parents[2]
URL = "/api/v1/admin/reports"
STRONG = "k7Q-long-enough-admin-token-0123456789-abcdef"
SHORT = "test-admin-token"


def _ask(client, token, url=URL, **extra):
    return client.get(url, headers={"X-Admin-Token": token, **extra})


@pytest.mark.parametrize("guess", [lambda i: f"guess-{i}", lambda i: "always the same"], ids=["different", "the same"])
def test_400_wrong_tokens_are_stopped(client, guess):
    answers = [_ask(client, guess(i)) for i in range(400)]
    allowed = settings.rate_limits["admin_token"][0]
    assert [a.status_code for a in answers] == [403] * allowed + [429] * (400 - allowed)
    assert 1 <= int(answers[-1].headers["Retry-After"]) <= settings.rate_limits["admin_token"][1]


def test_the_old_address_and_every_admin_endpoint_share_the_limit(client):
    for i in range(settings.rate_limits["admin_token"][0]):
        assert _ask(client, "x", ("/admin/reports", "/api/v1/admin/llm", "/api/v1/admin/drivers")[i % 3]).status_code == 403
    assert _ask(client, "x", "/admin/drivers").status_code == 429
    assert _ask(client, "x", "/api/v1/admin/llm").status_code == 429


def test_right_tokens_never_count(client):
    assert {_ask(client, SHORT).status_code for _ in range(60)} == {200}
    assert _ask(client, "wrong").status_code == 403


def test_requests_without_a_token_are_no_guesses(client):
    assert {client.get(URL).status_code for _ in range(60)} == {403}
    assert _ask(client, SHORT).status_code == 200


def test_the_owner_with_a_proper_token_gets_in_although_somebody_behind_his_address_is_guessing(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_token", STRONG)
    for i in range(50):
        _ask(client, f"guess-{i}")
    assert _ask(client, "guess").status_code == 429
    assert _ask(client, STRONG).status_code == 200


def test_a_guessable_token_waits_like_every_guess_but_only_for_the_window(client, monkeypatch):
    from server.core import rate_limit

    clock = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: clock[0])
    for i in range(50):
        _ask(client, f"guess-{i}")
    blocked = _ask(client, SHORT)
    assert blocked.status_code == 429, "otherwise the limit would not slow down the one right guess"
    clock[0] += int(blocked.headers["Retry-After"])
    assert _ask(client, SHORT).status_code == 200


def test_another_address_has_its_own_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "edge_key", "edge")
    a, b = ({"X-Garage16-Edge-Key": "edge", "X-Garage16-Client-IP": ip} for ip in ("198.51.100.1", "198.51.100.2"))
    for i in range(50):
        _ask(client, f"guess-{i}", **a)
    assert _ask(client, SHORT, **a).status_code == 429
    assert _ask(client, SHORT, **b).status_code == 200


def test_the_log_names_the_address_never_the_token(client, caplog):
    with caplog.at_level(logging.WARNING):
        for _ in range(30):
            _ask(client, "s3cr3t-with-a-typo")
    lines = [r.getMessage() for r in caplog.records if r.name == "garage16.admin"]
    assert len(lines) == settings.rate_limits["admin_token"][0], "after that there is nothing new to say"
    assert all("testclient" in line for line in lines) and "has to wait" in lines[-1]
    assert "s3cr3t" not in caplog.text


@pytest.mark.parametrize("header", ["pässwörd".encode("latin-1"), "пароль".encode(), b"\xff\xfe"])
def test_strange_characters_are_a_wrong_token_not_an_error(client, header):
    assert client.get(URL, headers={"X-Admin-Token": header}).status_code == 403


def test_secret_matches():
    assert secret_matches("a", "a") and secret_matches("ä", "ä") and secret_matches("\udcff", "\udcff")
    assert not any(secret_matches(*pair) for pair in (("a", "b"), ("", ""), (None, None), ("a", None), (None, "a"), ("a", "aa")))


def test_no_shared_secret_is_compared_with_equals():
    """admin token, registration secret, edge key: only through secret_matches / compare_digest."""
    names = r"(?:admin_token|registration_secret|edge_key)"
    pattern = re.compile(rf"(?:[!=]=\s*(?:\w+\.)*{names}\b)|(?:\b{names}\s*[!=]=)")
    hits = [f"{p.relative_to(ROOT)}: {line.strip()}" for folder in ("server", "discord_bot", "scripts/ops")
            for p in (ROOT / folder).rglob("*.py") for line in p.read_text(encoding="utf-8").splitlines() if pattern.search(line)]
    assert hits == []


def test_a_wrong_registration_secret_is_refused_whatever_its_characters(client, monkeypatch):
    monkeypatch.setattr(settings, "registration_secret", "geheim")
    for value, code in ((b"\xff\xfe", 403), (b"falsch", 403), (b"geheim", 200)):
        assert client.post("/api/v1/accounts/register", params={"display_name": "Reg"},
                           headers={"X-Registration-Secret": value}).status_code == code


# ---------------------------------------------------------------- the short token

@pytest.mark.parametrize("token,problem", [("x" * (MIN_ADMIN_TOKEN_LENGTH - 1), "short"), ("x" * MIN_ADMIN_TOKEN_LENGTH, None), (None, None)])
def test_a_short_token_is_said_at_the_start_and_in_the_admin_area_and_still_works(monkeypatch, caplog, token, problem):
    from fastapi.testclient import TestClient

    from server.main import app

    monkeypatch.setattr(settings, "admin_token", token)
    with caplog.at_level(logging.WARNING), TestClient(app) as client:
        answer = _ask(client, token or "x", "/api/v1/admin/access")
    warned = [r.getMessage() for r in caplog.records if "GARAGE16_ADMIN_TOKEN IS TOO SHORT" in r.getMessage()]
    assert len(warned) == (1 if problem else 0) and not any(token and token in line for line in warned)
    if token is None:
        assert answer.status_code == 503
    else:
        assert answer.json() == {"role": "head", "token_problem": problem, "min_length": MIN_ADMIN_TOKEN_LENGTH, "placeholder_settings": []}


def test_nobody_outside_learns_that_the_token_is_short(client):
    assert client.get("/api/v1/admin/access").status_code == 403
    assert "token" not in client.get("/health/ready").text.lower()
