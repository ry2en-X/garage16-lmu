"""V1.0.5 WP-H: the server's version and footer links are written into index.html (the footer no
longer asks /api/v1/public/stats on every page), on the NAS (fill_index) and on Cloudflare Pages
(build + Pages function); the screenshots live under /v/<version>/."""

from __future__ import annotations

import json
import re
from html import unescape
from pathlib import Path

from scripts.release import build_web

ROOT = Path(__file__).resolve().parents[2]


def _meta(html: str, name: str) -> str:
    return unescape(re.search(rf'<meta name="{name}" content="([^"]*)"', html).group(1))


def test_the_nas_writes_version_and_links_into_the_page(client):
    from server.main import VERSION

    html = client.get("/api/v1/public/page", headers={"X-Garage16-Page-Path": "/leaderboard"}).text
    assert _meta(html, "garage16-version") == VERSION
    links = json.loads(_meta(html, "garage16-links"))
    assert set(links) == {"releases", "discord"}
    assert links == client.get("/api/v1/public/stats").json()["links"]


def test_page_meta_for_the_pages_function_carries_the_site_info(client):
    from server.main import VERSION

    meta = client.get("/api/v1/public/page-meta", params={"path": "/", "body": "true"}).json()
    assert meta["site"]["version"] == VERSION and set(meta["site"]["links"]) == {"releases", "discord"}
    assert "site" not in client.get("/api/v1/public/page-meta", params={"path": "/"}).json()
    middleware = (ROOT / "web" / "functions" / "_middleware.js").read_text(encoding="utf-8")
    assert 'meta[name="garage16-version"]' in middleware and 'meta[name="garage16-links"]' in middleware


def test_the_build_writes_the_server_version_into_the_page(tmp_path):
    from server.main import VERSION

    build_web.build(tmp_path / "pages")
    index = (tmp_path / "pages" / "index.html").read_text(encoding="utf-8")
    assert _meta(index, "garage16-version") == VERSION == build_web.server_version()


def test_the_committed_index_carries_the_current_version():
    from server.main import VERSION

    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert _meta(index, "garage16-version") == VERSION, "bump the meta tag with the release"
    assert _meta(index, "garage16-links") == "", "links come from the server when the page is served"


def test_the_footer_reads_the_page_before_asking_the_server():
    footer = (ROOT / "web" / "js" / "core" / "footer.js").read_text(encoding="utf-8")
    assert "embeddedInfo" in footer and "garage16-version" in footer
