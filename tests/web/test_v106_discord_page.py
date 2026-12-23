"""V1.0.6 WP-5: the /discord page has a title, a description and a place in the sitemap like the other pages."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_discord_guide_has_meta_and_is_in_the_sitemap(client):
    meta = client.get("/api/v1/public/page-meta", params={"path": "/discord"}).json()
    assert meta["title"] == "Discord guide – Garage16" and "Discord" in meta["description"] and meta["status"] == 200
    sitemap = client.get("/api/v1/public/sitemap.xml").text
    assert "/discord</loc>" in sitemap


def test_the_invitation_link_has_one_home_and_no_wider_permissions_are_asked_for():
    """V1.0.9: the invitation is the bot's page on top.gg (it does not name permissions)."""
    link = "https://top.gg/px/projects/913123616393928704/invite"
    holders = [p for p in (ROOT / "web" / "js").rglob("*.js") if link in p.read_text(encoding="utf-8")]
    assert [p.name for p in holders] == ["discord_bot.js"]
    assert not any("oauth2/authorize" in p.read_text(encoding="utf-8") for p in (ROOT / "web" / "js").rglob("*.js"))
    guide = (ROOT / "docs" / "ADMIN_GUIDE.md").read_text(encoding="utf-8")
    assert link in guide and "client_id=DEINE_CLIENT_ID&permissions=19456" in guide
    # no older link with wider permissions anywhere
    for path in list((ROOT / "discord_bot").glob("*.md")) + list((ROOT / "web").rglob("*.html")):
        assert not re.search(r"permissions=(?!19456)\d+", path.read_text(encoding="utf-8")), path
