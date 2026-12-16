"""V1.0.6: the short track names in the client window (client/tracks.py)."""

from __future__ import annotations

import pytest

from client.tracks import VENUES, short_track_name


def test_the_client_recognises_the_same_venues_as_the_server():
    from server.catalog.catalog import VENUES as SERVER

    assert [set(keywords) for _, keywords in VENUES] == [set(keywords) for _, keywords in SERVER]
    for name, _ in VENUES:
        assert short_track_name(name) == name, "a short name is recognised itself"
    for (short, _), (full, _) in zip(VENUES, SERVER):
        assert short_track_name(full) == short, full


@pytest.mark.parametrize("raw,short", [
    ("Circuit de la Sarthe", "Le Mans"), ("Circuit de la Sarthe Mulsanne", "Le Mans · Mulsanne"), ("Le Mans", "Le Mans"),
    ("Algarve International Circuit", "Portimão"), ("Autodromo Nazionale Monza", "Monza"), ("Circuit of the Americas", "COTA"),
    ("Autódromo José Carlos Pace", "Interlagos"), ("Circuit de Spa-Francorchamps", "Spa"), ("Bahrain Paddock Circuit", "Bahrain · Paddock"),
    ("Silverstone Grand Prix Circuit - WEC/ELMS", "Silverstone · WEC/ELMS"), ("Silverstone National Circuit", "Silverstone · National"),
    ("Daytona International Speedway Road Course", "Daytona"), ("Michelin Raceway Road Atlanta", "Road Atlanta"),
    ("Grand Prix of Long Beach", "Long Beach"), ("Circuit de Barcelona", "Barcelona"), ("Watkins Glen International", "Watkins Glen"),
    ("Circuito Espanya", "Circuito Espanya"), ("  My Mod Track ", "My Mod Track"), ("", ""),
])
def test_short_names(raw, short):
    assert short_track_name(raw) == short


def test_layouts_read_like_on_the_website():
    from server.catalog.catalog import layout_label

    for raw in ("Circuit de la Sarthe Mulsanne", "Silverstone National Circuit", "Bahrain Paddock Circuit", "Bahrain International Circuit",
                "Fuji Speedway", "Sebring International Raceway", "Silverstone Grand Prix Circuit - WEC/ELMS"):
        assert short_track_name(raw).partition(" · ")[2] == layout_label(raw), raw
