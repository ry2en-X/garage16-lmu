"""V1.1 C2: the settings of the sign-in services reach the container, are off until somebody sets them, and the reverse
proxy passes the redirects and cookies on without writing the one-time codes into its log."""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest
import requests

from tests.deploy.test_reverse_proxy import needs_caddy, proxied  # noqa: F401 — fixture by name
from tests.helpers.sign_in_services import FakeServices, install

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "DISCORD_CLIENT_ID", "DISCORD_CLIENT_SECRET", "STEAM_LOGIN")


@pytest.mark.parametrize("name", NAMES)
def test_the_setting_is_optional_and_reaches_the_container(name):
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert f"GARAGE16_{name}: ${{GARAGE16_{name}:-${{LMU_GARAGE_{name}:-}}}}" in compose, "empty without .env"
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert re.search(rf"^# GARAGE16_{name}={'0' if name == 'STEAM_LOGIN' else ''}$", example, re.M), "nothing that works by accident"


def test_read_from_the_environment(monkeypatch):
    from server.core.config import Settings

    for name in NAMES:
        monkeypatch.setenv(f"GARAGE16_{name}", "")
    empty = Settings()
    assert (empty.google_client_id, empty.discord_client_secret, empty.steam_login) == (None, None, False)
    for name in NAMES:
        monkeypatch.setenv(f"GARAGE16_{name}", " 1 ")
    filled = Settings()
    assert (filled.google_client_id, filled.google_client_secret, filled.discord_client_id, filled.discord_client_secret, filled.steam_login) == ("1", "1", "1", "1", True)
    assert "client_secret" not in repr(filled)


@needs_caddy
def test_a_sign_in_through_the_real_proxy(proxied, monkeypatch, tmp_path):  # noqa: F811
    base, _ = proxied
    fake = FakeServices()
    install(monkeypatch, fake)
    try:
        there = requests.get(f"{base}/api/v1/auth/google/start?return_to=/account", allow_redirects=False, headers={"Accept": "text/html"}, timeout=5)
        assert there.status_code == 303 and there.headers["location"].startswith(fake.url + "/google/authorize?")
        assert "Secure" in there.headers["set-cookie"] and "HttpOnly" in there.headers["set-cookie"]
        back = fake.agree(there.headers["location"], {"sub": "1", "email": "max@example.com", "email_verified": True})
        path = "/api/" + back.split("/api/", 1)[1]
        cookie = there.headers["set-cookie"].split(";")[0]
        here = requests.get(base + path, allow_redirects=False, headers={"Cookie": cookie}, timeout=5)
        assert here.status_code == 303 and here.headers["location"] == "https://garage16.test/account?auth=pending&provider=google"
        cookies = here.raw.headers.getlist("set-cookie")
        assert len(cookies) == 2 and {c.split("=")[0] for c in cookies} == {"garage16_sign_in", "garage16_sign_in_pending"}
    finally:
        fake.close()
    requests.get(f"{base}/health?marker=1", timeout=5)
    deadline = time.time() + 5
    while "marker=1" not in (log := (tmp_path / "access.log").read_text(encoding="utf-8")) and time.time() < deadline:
        time.sleep(0.1)
    assert "marker=1" in log and "/auth/google" not in log and "code-" not in log


@needs_caddy
def test_no_code_in_caddys_general_log_when_the_server_is_down(tmp_path):
    """Review N7: log_skip is about the access log only; an unreachable server made Caddy log the whole address."""
    import os
    import subprocess

    from tests.deploy.test_reverse_proxy import CADDY_BIN, CADDYFILE, free_port

    port = free_port()
    text = CADDYFILE.replace("server:8000", f"127.0.0.1:{free_port()}").replace("/data/access.log", str(tmp_path / "access.log"))
    text = text.replace("\n{\n    servers {", "\n{\n    admin off\n    servers {", 1)
    (tmp_path / "Caddyfile").write_text(text, encoding="utf-8")
    with open(tmp_path / "general.log", "wb") as general:
        proc = subprocess.Popen([CADDY_BIN, "run", "--config", str(tmp_path / "Caddyfile"), "--adapter", "caddyfile"], stdout=general, stderr=general,
                                env={**os.environ, "CADDY_SITE_ADDRESS": f":{port}", "XDG_DATA_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)})
        try:
            deadline = time.time() + 20
            while True:
                try:
                    answer = requests.get(f"http://127.0.0.1:{port}/api/v1/auth/google/callback?code=4%2FSECRET/SECRET&state=SECRET", timeout=5)
                    break
                except requests.ConnectionError:
                    assert time.time() < deadline and proc.poll() is None, (tmp_path / "general.log").read_text()
                    time.sleep(0.1)
            assert answer.status_code == 502
            requests.get(f"http://127.0.0.1:{port}/api/v1/llm/mcp/k/g16_SECRET?x=1", timeout=5)
            requests.get(f"http://127.0.0.1:{port}/api/v1/laps?page=2", timeout=5)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    log = (tmp_path / "general.log").read_text(encoding="utf-8")
    assert "SECRET" not in log, log[-1500:]
    assert "/auth/google/callback?REDACTED" in log and "/llm/mcp/k/REDACTED?x=1" in log and "/api/v1/laps?page=2" in log, log[-3000:]
