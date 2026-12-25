"""V1.1 A2: a link copied from a guide (DEIN-LINK, your-invite, example.com) is never shown; the admin pages say so."""

from __future__ import annotations

from pathlib import Path

import pytest

from server.core.config import Settings, settings, warn_about_questionable_client_facing_urls

ARCHIVE = Path(__file__).resolve().parents[2] / "docs" / "archive"


@pytest.mark.parametrize("value", ["https://discord.gg/DEIN-LINK", "https://discord.gg/Your-Invite",
                                   "https://Example.com/x", "https://get.example.com/x"])
@pytest.mark.parametrize("name, attr", [
    ("CLIENT_DOWNLOAD_URL", "client_download_url"), ("CLIENT_APP_DOWNLOAD_URL", "client_app_download_url"),
    ("CLIENT_RELEASE_PAGE_URL", "client_release_page_url"), ("DISCORD_INVITE_URL", "discord_invite_url"),
    ("MIGRATED_TO", "migrated_to_url")])
def test_a_placeholder_link_counts_as_not_set_and_is_reported(monkeypatch, value, name, attr):
    monkeypatch.delenv(f"GARAGE16_{name}", raising=False)
    unset = getattr(Settings(), attr)
    monkeypatch.setenv(f"GARAGE16_{name}", value)
    cfg = Settings()
    assert getattr(cfg, attr) == unset
    assert cfg.placeholder_settings == [f"GARAGE16_{name}"]
    assert any(f"GARAGE16_{name}" in m for m in warn_about_questionable_client_facing_urls(cfg))


def test_real_links_stay_and_the_website_address_is_only_reported(monkeypatch):
    monkeypatch.setenv("GARAGE16_DISCORD_INVITE_URL", "https://discord.gg/abc123")
    monkeypatch.setenv("GARAGE16_CLIENT_DOWNLOAD_URL", "https://my-example.com/setup.exe")
    monkeypatch.setenv("GARAGE16_FRONTEND_URL", "https://garage.example.com")
    cfg = Settings()
    assert cfg.discord_invite_url == "https://discord.gg/abc123"
    assert cfg.client_download_url == "https://my-example.com/setup.exe"
    assert cfg.frontend_url == "https://garage.example.com"
    assert cfg.placeholder_settings == ["GARAGE16_FRONTEND_URL"]


def test_admin_access_names_the_settings(client, monkeypatch):
    token = "t" * 40
    monkeypatch.setattr(settings, "admin_token", token)
    monkeypatch.setattr(settings, "placeholder_settings", ["GARAGE16_DISCORD_INVITE_URL"])
    answer = client.get("/api/v1/admin/access", headers={"X-Admin-Token": token})
    assert answer.json()["placeholder_settings"] == ["GARAGE16_DISCORD_INVITE_URL"]


@pytest.mark.parametrize("version", [4, 5, 6])
def test_no_archived_command_writes_a_placeholder(version):
    text = (ARCHIVE / f"UPDATES_V1_0_{version}.md").read_text(encoding="utf-8")
    assert "DEIN-LINK" not in text
