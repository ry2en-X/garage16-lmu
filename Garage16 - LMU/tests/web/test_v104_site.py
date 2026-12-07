"""V1.0.4 website: the start page's figures, what a page says before JavaScript runs (crawlers), the
sitemap, the link preview image, the dev server's 404, and the release tag check."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from tests.analysis.test_analysis_end_to_end import _register, _upload

ROOT = Path(__file__).resolve().parents[2]


def test_stats_name_the_figures_and_the_newest_track_records(client):
    empty = client.get("/api/v1/public/stats").json()
    assert (empty["laps"], empty["drivers"], empty["tracks"], empty["track_records"]) == (0, 0, 0, [])
    assert empty["server_version"] and "releases" in empty["links"] and "discord" in empty["links"]
    a, b = _register(client, "Ana"), _register(client, "Bo")
    _upload(client, a, lap_time=92.0, seed=1)
    fastest = _upload(client, b, lap_time=91.0, seed=2)["lap_id"]
    _upload(client, b, lap_time=95.0, seed=3, track="Monza", lap_number=2)
    stats = client.get("/api/v1/public/stats").json()
    assert (stats["laps"], stats["drivers"], stats["tracks"]) == (3, 2, 2)
    le_mans = next(r for r in stats["track_records"] if r["track_name"] == "Le Mans")
    assert le_mans["lap_id"] == fastest and le_mans["driver_name"] == "Bo" and le_mans["car_class"] == "Hypercar"


def test_pages_carry_a_summary_for_crawlers(client):
    a = _register(client, "Ana")
    _upload(client, a, lap_time=92.0, seed=1)
    start = client.get("/api/v1/public/page", headers={"X-Garage16-Page-Path": "/"}).text
    main = re.search(r'<main class="panel" id="app" role="main">(.*?)</main>', start, re.S).group(1)
    assert "<h1>" in main and "1 official laps by 1 drivers" in main and "Ana" in main
    board = client.get("/api/v1/public/page", headers={"X-Garage16-Page-Path": "/leaderboard/le-mans/hypercar"}).text
    assert "<table>" in board and "Ana" in board and "1:32.000" in board
    listing = client.get("/api/v1/public/page", headers={"X-Garage16-Page-Path": "/leaderboard"}).text
    assert 'href="/leaderboard/le-mans/hypercar"' in listing
    # the Pages function asks for it with body=true; without, the answer is as before
    meta = client.get("/api/v1/public/page-meta", params={"path": "/leaderboard", "body": "true"}).json()
    assert "<ul>" in meta["body"]
    assert "body" not in client.get("/api/v1/public/page-meta", params={"path": "/leaderboard"}).json()


def test_a_name_with_markup_is_escaped_in_the_summary(client):
    evil = _register(client, "<img src=x onerror=alert(1)>")
    _upload(client, evil, lap_time=92.0, seed=1)
    html = client.get("/api/v1/public/page", headers={"X-Garage16-Page-Path": "/"}).text
    assert "<img src=x" not in html and "&lt;img src=x" in html


def test_sitemap_lists_leaderboards_and_drivers(client):
    a = _register(client, "Ana Lima")
    _upload(client, a, lap_time=92.0, seed=1)
    resp = client.get("/api/v1/public/sitemap.xml")
    assert resp.status_code == 200 and resp.headers["content-type"].startswith("application/xml")
    for path in ("/leaderboard</loc>", "/leaderboard/le-mans/hypercar</loc>", "/driver/ana-lima</loc>", "/download</loc>"):
        assert path in resp.text
    assert "/admin" not in resp.text and "/account" not in resp.text
    assert "Sitemap: https://garage16.de/sitemap.xml" in (ROOT / "web" / "robots.txt").read_text(encoding="utf-8")
    caddy = (ROOT / "docker" / "Caddyfile").read_text(encoding="utf-8")
    assert "handle /sitemap.xml" in caddy and "rewrite * /api/v1/public/sitemap.xml" in caddy
    middleware = (ROOT / "web" / "functions" / "_middleware.js").read_text(encoding="utf-8")
    assert '"/sitemap.xml"' in middleware and "page-meta?body=true" in middleware and 'on("main#app"' in middleware


def test_the_link_preview_image_is_large():
    import struct

    head = (ROOT / "web" / "og-image.png").read_bytes()[:24]       # PNG signature + IHDR
    assert head[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", head[16:24]) == (1200, 630)
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert '<meta property="og:image" content="/og-image.png" />' in index
    assert '<meta name="twitter:card" content="summary_large_image" />' in index
    for name in ("laptime", "stints", "leaderboard"):
        for ext in ("png", "webp"):
            assert (ROOT / "web" / "img" / "screens" / f"{name}.{ext}").is_file()


def test_the_llm_key_never_reaches_the_logs():
    caddy = (ROOT / "docker" / "Caddyfile").read_text(encoding="utf-8")
    assert 'request>uri regexp "/llm/mcp/k/[^/?]+" "/llm/mcp/k/REDACTED"' in caddy
    assert '"/llm/mcp/k/REDACTED"' in (ROOT / "server" / "main.py").read_text(encoding="utf-8")


def _tag_check(tag):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "release" / "check_tag_version.py"), tag],
                          capture_output=True, text=True)


def test_a_release_tag_must_name_the_clients_version():
    from client.uploader.uploader import CLIENT_VERSION
    from server.core.versioning import LATEST_CLIENT_VERSION

    assert LATEST_CLIENT_VERSION == CLIENT_VERSION, "the server announces the client this release builds"
    assert _tag_check(f"client-v{CLIENT_VERSION}").returncode == 0
    wrong = _tag_check("client-v1.0.3.1")
    assert wrong.returncode == 1 and "CLIENT_VERSION" in wrong.stdout
    workflow = (ROOT / ".github" / "workflows" / "build-client.yml").read_text(encoding="utf-8")
    assert "check_tag_version.py" in workflow and "needs: version" in workflow
