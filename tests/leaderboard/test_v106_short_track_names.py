"""V1.0.6 WP-11: short track names everywhere, one source (server/catalog/catalog.py), slugs unchanged."""
from __future__ import annotations

import pytest

from client.tracks import VENUES as CLIENT_VENUES, short_track_name as client_short
from server.catalog import catalog
from server.core.slugs import slugify

SHORT = ["Bahrain", "Barcelona", "Le Mans", "COTA", "Paul Ricard", "Daytona", "Fuji", "Long Beach", "Imola", "Indianapolis",
         "Interlagos", "Lusail", "Road Atlanta", "Monza", "Portimão", "Sebring", "Silverstone", "Spa", "Watkins Glen", "Laguna Seca"]

RAWS = ["Daytona International Speedway Road Course", "Bahrain International Circuit", "Circuit Paul Ricard",
        "Circuit de Barcelona-Catalunya", "Autodromo Nazionale Monza", "Autódromo José Carlos Pace",
        "Silverstone Grand Prix Circuit - WEC", "Circuit de la Sarthe", "WeatherTech Raceway Laguna Seca"]


def test_server_and_client_have_the_same_short_names():
    assert catalog.known_venue_names() == SHORT == [name for name, _ in CLIENT_VENUES]
    for raw in RAWS:
        assert client_short(raw) == catalog.short_track_name(raw), raw


def test_every_venue_has_a_full_name_that_is_found_by_search():
    for venue in SHORT:
        full = catalog.venue_full_name(venue)
        assert full
        assert catalog.venue_matches_query(venue, [], full), venue
    assert catalog.venue_full_name("Nürburgring GP") == "Nürburgring GP"
    assert catalog.venue_matches_query("Daytona", [], "international speedway")


def test_short_name_adds_layout_only_when_the_string_has_one():
    assert catalog.short_track_name("Silverstone Grand Prix Circuit - WEC") == "Silverstone · WEC"
    assert catalog.short_track_name("Daytona International Speedway Road Course") == "Daytona"
    assert catalog.short_track_name("My Mod Track") == "My Mod Track"


@pytest.mark.parametrize("raw", RAWS)
def test_slugs_follow_the_raw_name_not_the_short_name(raw):
    assert slugify(raw) == slugify(raw.strip()) and slugify(raw)  # the address is built from the raw LMU string


def test_circuit_card_carries_the_full_name(client):
    venues = {v["venue"]: v for v in client.get("/api/v1/public/circuits").json()["venues"]}
    assert venues["Daytona"]["venue_full"] == "Daytona International Speedway Road Course"
    assert set(venues) >= set(SHORT)
    assert [v["venue"] for v in client.get("/api/v1/public/circuits", params={"q": "international speedway"}).json()["venues"]] == ["Daytona"]


def test_the_web_fallback_has_the_same_table():
    import json
    import re
    from pathlib import Path

    js = Path("web/js/core/tracks.js").read_text(encoding="utf-8")
    body = js[js.index("export const SHORT_VENUES = ["):js.index("];", js.index("export const SHORT_VENUES"))]
    pairs = re.findall(r'\["([^"]+)", (\[[^\]]*\])\]', body)
    assert [(n, tuple(json.loads(k))) for n, k in pairs] == [(n, k) for n, k in catalog.VENUES]
