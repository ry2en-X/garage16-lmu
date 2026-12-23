"""V1.0.9 A3 + A5: the new settings are optional, reach the container and are described, with the same defaults everywhere."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from server.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]
DEFAULTS = {"UPLOAD_MAX_CONCURRENT": 6, "UPLOAD_MAX_PER_DRIVER": 2, "UPLOAD_TIMEOUT_S": 600,
            "RATELIMIT_ADMINTOKEN_MAX": 20, "RATELIMIT_ADMINTOKEN_WINDOW": 900}


def _in_settings(cfg, name):
    if name.startswith("RATELIMIT"):
        return cfg.rate_limits["admin_token"][name.endswith("WINDOW")]
    return getattr(cfg, name.lower())


@pytest.mark.parametrize("name,default", DEFAULTS.items())
def test_a_new_setting_is_everywhere_with_the_same_default(name, default, monkeypatch):
    monkeypatch.delenv(f"GARAGE16_{name}", raising=False)
    assert _in_settings(Settings(), name) == default
    monkeypatch.setenv(f"GARAGE16_{name}", "7")
    assert _in_settings(Settings(), name) == 7
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert f"GARAGE16_{name}: ${{GARAGE16_{name}:-${{LMU_GARAGE_{name}:-{default}}}}}" in compose
    assert re.search(rf"^# GARAGE16_{name}={default}$", (ROOT / ".env.example").read_text(encoding="utf-8"), re.M)
    chapter = (ROOT / "docs" / "ADMIN_GUIDE.md").read_text(encoding="utf-8").split("## 3. `.env`", 1)[1].split("## 4.", 1)[0]
    assert f"GARAGE16_{name}" in chapter or (name.endswith("_WINDOW") and "GARAGE16_RATELIMIT_ADMINTOKEN_MAX` / `_WINDOW`" in chapter)
