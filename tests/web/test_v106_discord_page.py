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


def test_the_invitation_link_has_one_home_and_only_three_permissions():
    holders = [p for p in (ROOT / "web" / "js").rglob("*.js") if "oauth2/authorize" in p.read_text(encoding="utf-8")]
    assert [p.name for p in holders] == ["discord_bot.js"]
    assert "permissions=19456&" in holders[0].read_text(encoding="utf-8")
    # no older link with wider permissions anywhere outside docs/ (the operator guide is the coordinator's)
    for path in list((ROOT / "discord_bot").glob("*.md")) + list((ROOT / "web").rglob("*.html")):
        assert not re.search(r"permissions=(?!19456)\d+", path.read_text(encoding="utf-8")), path
