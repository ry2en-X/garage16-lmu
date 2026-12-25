"""What a page says before JavaScript runs (V1.0.4) — for search engines and link previews — plus the
site's figures and the sitemap.

    GET /api/v1/public/stats         laps, drivers, tracks and the newest track records (start page)
    GET /api/v1/public/sitemap.xml   every page address worth indexing (served as /sitemap.xml)

`page_body(db, path)` is a small, plain HTML summary of a page — a heading, a sentence and, where the
page is about data, the data itself (the top of a leaderboard, the list of circuits). pages.py puts it
into <main id="app"> of index.html (NAS) and web/functions/_middleware.js does the same on Cloudflare
Pages. The browser's router replaces it with the real page as soon as the scripts run, so a visitor
never sees it; a crawler that runs no JavaScript sees content instead of an empty frame.
"""

from __future__ import annotations

import html
from datetime import datetime, timezone
from typing import List, Optional
from xml.sax.saxutils import escape as xml_escape

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from server.catalog.catalog import canonical_class, known_class_names, venue_for
from server.core.config import settings
from server.core.database import get_db
from server.core.models import Driver, Lap
from server.core.slugs import slugify
from server.laps.leaderboard_ranking import ranked_leaderboard
from server.laps.official import official_filter

router = APIRouter(prefix="/public", tags=["pages"])

MAX_SITEMAP_URLS = 5000
RECORDS_SHOWN = 8


def _e(text) -> str:
    return html.escape(str(text if text is not None else ""), quote=True)


def _time(seconds: Optional[float]) -> str:
    if seconds is None:
        return "—"
    minutes, rest = divmod(float(seconds), 60.0)
    return f"{int(minutes)}:{rest:06.3f}"


def _label(track: str) -> str:
    return venue_for(track) or track


# ------------------------------------------------------------------ figures

def site_stats(db: Session) -> dict:
    official = official_filter()
    laps = db.query(func.count(Lap.id)).filter(official).scalar() or 0
    drivers = db.query(func.count(func.distinct(Lap.driver_id))).filter(official).scalar() or 0
    tracks = db.query(func.count(func.distinct(Lap.track_name))).filter(official).scalar() or 0
    # the fastest official lap per track and class, the most recently set first
    ranked = (
        select(Lap.id, Lap.track_name, Lap.car_class, Lap.car_model, Lap.lap_time, Lap.driver_id, Lap.uploaded_at,
               func.row_number().over(partition_by=(Lap.track_name, Lap.car_class),
                                      order_by=(Lap.lap_time.asc(), Lap.id.asc())).label("rank"))
        .where(official)
        .subquery()
    )
    rows = db.execute(
        select(ranked.c.id, ranked.c.track_name, ranked.c.car_class, ranked.c.car_model, ranked.c.lap_time,
               ranked.c.driver_id, Driver.display_name, ranked.c.uploaded_at)
        .join(Driver, Driver.id == ranked.c.driver_id)
        .where(ranked.c.rank == 1)
        .order_by(ranked.c.uploaded_at.desc())
        .limit(RECORDS_SHOWN)
    ).all()
    records = [{
        "lap_id": r[0], "track_name": r[1], "car_class": canonical_class(r[2]) if r[2] else r[2], "car_model": r[3],
        "lap_time": r[4], "driver_id": r[5], "driver_name": r[6],
        "uploaded_at": r[7].isoformat() if r[7] else None,
    } for r in rows]
    from server.main import VERSION

    return {"laps": int(laps), "drivers": int(drivers), "tracks": int(tracks), "track_records": records,
            # V1.0.4: the website's footer
            "server_version": VERSION,
            "links": {"releases": settings.client_release_page_url, "discord": settings.discord_invite_url}}


@router.get("/stats")
def public_stats(db: Session = Depends(get_db)) -> dict:
    """Official laps, drivers with an official lap, tracks, and the newest track records (per track and
    class) — for the start page, so it says something even before the first session of the day — and
    the footer's server version and links (GitHub releases, Discord invitation)."""
    return site_stats(db)


# ------------------------------------------------------------------ page bodies

def _leaderboard_table(entries) -> str:
    rows = "".join(
        f"<tr><td>{i}</td><td>{_e(e.driver_name)}</td><td>{_time(e.lap_time)}</td></tr>"
        for i, e in enumerate(entries, start=1)
    )
    return f"<table><thead><tr><th>#</th><th>Driver</th><th>Lap time</th></tr></thead><tbody>{rows}</tbody></table>"


def page_body(db: Session, path: str, meta: dict) -> str:
    """A small HTML summary of the page (escaped). Empty for pages that are about one signed-in driver."""
    parts = [p for p in path.split("?", 1)[0].split("/") if p]
    title = meta.get("title", "").replace(" – Garage16", "")
    heading = f"<h1>{_e(title)}</h1><p>{_e(meta.get('description', ''))}</p>"
    if meta.get("status") != 200:
        return heading
    head = parts[0] if parts else ""
    if not parts:
        stats = site_stats(db)
        records = "".join(
            f"<li>{_e(_label(r['track_name']))} · {_e(r['car_class'])}: {_e(r['driver_name'])} {_time(r['lap_time'])}</li>"
            for r in stats["track_records"]
        )
        return (f"<h1>Garage16 — Le Mans Ultimate telemetry &amp; leaderboards</h1><p>{_e(meta.get('description', ''))}</p>"
                f"<p>{stats['laps']} official laps by {stats['drivers']} drivers on {stats['tracks']} tracks.</p>"
                + (f"<h2>Track records</h2><ul>{records}</ul>" if records else "")
                + '<p><a href="/leaderboard">Leaderboards</a> · <a href="/circuits">Circuits</a> · '
                  '<a href="/download">Download the client</a> · <a href="/setup">Setup guide</a></p>')
    if head == "leaderboard" and len(parts) == 3:
        from server.api.v1.pages import _class_or_model, _track_for

        track = _track_for(db, slugify(parts[1]))
        key = _class_or_model(db, track, slugify(parts[2])) if track else None
        if track and key:
            is_class = key in known_class_names() or db.query(Lap.id).filter(
                Lap.track_name == track, Lap.car_class == canonical_class(key)).first() is not None
            column, value = (Lap.car_class, canonical_class(key)) if is_class else (Lap.car_model, key)
            entries = ranked_leaderboard(db, [Lap.track_name == track, column == value], 10)
            return heading + (_leaderboard_table(entries) if entries else "")
    if head in ("leaderboard", "circuits") and len(parts) == 1:
        rows = db.execute(
            select(Lap.track_name, Lap.car_class, func.count(Lap.id))
            .where(official_filter()).group_by(Lap.track_name, Lap.car_class).order_by(Lap.track_name)
        ).all()
        items = "".join(
            f'<li><a href="/leaderboard/{_e(slugify(track))}/{_e(slugify(canonical_class(cls) or cls))}">'
            f"{_e(_label(track))} · {_e(canonical_class(cls) or cls)}</a> ({count} laps)</li>"
            for track, cls, count in rows if cls
        )
        return heading + (f"<ul>{items}</ul>" if items else "")
    return heading


# ------------------------------------------------------------------ sitemap

STATIC_IN_SITEMAP = ("leaderboard", "circuits", "download", "setup", "whats-new", "discord", "impressum", "datenschutz", "terms")


def sitemap_urls(db: Session) -> List[str]:
    urls = ["/"] + [f"/{p}" for p in STATIC_IN_SITEMAP]
    pairs = db.execute(
        select(Lap.track_name, Lap.car_class).where(official_filter()).group_by(Lap.track_name, Lap.car_class)
    ).all()
    for track, cls in pairs:
        if track and cls:
            urls.append(f"/leaderboard/{slugify(track)}/{slugify(canonical_class(cls) or cls)}")
    drivers = db.execute(
        select(Driver.slug, Driver.id).where(Driver.id.in_(select(Lap.driver_id).where(official_filter())))
        .order_by(Driver.id)
    ).all()
    urls += [f"/driver/{slug or driver_id}" for slug, driver_id in drivers]
    return list(dict.fromkeys(urls))[:MAX_SITEMAP_URLS]


@router.get("/sitemap.xml", include_in_schema=False)
def sitemap(db: Session = Depends(get_db)) -> Response:
    base = settings.site_url() or "https://garage16.de"
    today = datetime.now(timezone.utc).date().isoformat()
    body = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path in sitemap_urls(db):
        body.append(f"<url><loc>{xml_escape(base + path)}</loc><lastmod>{today}</lastmod></url>")
    body.append("</urlset>")
    return Response("\n".join(body) + "\n", media_type="application/xml",
                    headers={"Cache-Control": "public, max-age=3600"})
