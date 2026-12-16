"""V1.0.6 WP-1: a readable venue name for every track LMU sends, variants never alike."""
from __future__ import annotations

import pytest

from server.catalog.catalog import track_display_name, venue_for, venue_matches_query
from server.catalog.display import _keep_names_apart

RAW = {
    "Algarve International Circuit": "Portimão",
    "Autodromo Enzo e Dino Ferrari": "Imola",
    "Autodromo Nazionale Monza": "Monza",
    "Autódromo José Carlos Pace": "Interlagos",
    "Bahrain International Circuit": "Bahrain",
    "Bahrain Paddock Circuit": "Bahrain",
    "Circuit de Barcelona": "Barcelona",
    "Circuit de Spa-Francorchamps": "Spa",
    "Circuit de la Sarthe": "Le Mans",
    "Circuit de la Sarthe Mulsanne": "Le Mans",
    "Circuit of the Americas": "COTA",
    "Daytona International Speedway Road Course": "Daytona",
    "Fuji Speedway": "Fuji",
    "Grand Prix of Long Beach": "Long Beach",
    "Indianapolis Road Course": "Indianapolis",
    "Lusail International Circuit": "Lusail",
    "Michelin Raceway Road Atlanta": "Road Atlanta",
    "Paul Ricard - ELMS": "Paul Ricard",
    "Sebring International Raceway": "Sebring",
    "Silverstone Grand Prix Circuit - ELMS": "Silverstone",
    "Silverstone Grand Prix Circuit - WEC": "Silverstone",
    "Silverstone National Circuit": "Silverstone",
    "Watkins Glen International": "Watkins Glen",
    "WeatherTech Raceway Laguna Seca": "Laguna Seca",
}


@pytest.mark.parametrize("raw,venue", RAW.items())
def test_every_known_raw_track_has_a_catalog_venue(raw, venue):
    assert venue_for(raw) == venue


def test_variants_get_their_layout_and_never_the_same_name():
    assert track_display_name("Silverstone Grand Prix Circuit - WEC", 3) == "Silverstone · WEC"
    assert track_display_name("Bahrain Paddock Circuit", 2) == "Bahrain · Paddock"
    names = {track_display_name(r, 3) for r in RAW if venue_for(r) == "Silverstone"}
    assert len(names) == 3


def test_equal_names_fall_back_to_the_raw_string_and_unknown_tracks_stay_readable():
    out = _keep_names_apart({"A track x": "Venue", "A track y": "Venue", "Z": "Z track"})
    assert out == {"A track x": "A track x", "A track y": "A track y", "Z": "Z track"}
    assert venue_for("Nürburgring GP") == "Nürburgring GP"


def test_search_finds_long_and_short_names():
    assert venue_matches_query("Daytona", [], "daytona")
    assert venue_matches_query("Daytona", [], "speedway road")
    assert venue_matches_query("Paul Ricard", [], "ricard")
