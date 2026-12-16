"""V1.0.6 WP-4: the menu links the training history, the start page features are a 2x2 grid."""

from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web"


def test_menu_links_the_training_history_and_the_route_has_no_track_form():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'href="/training" data-route="training"' in html
    routes = (WEB / "js/core/routes.js").read_text(encoding="utf-8")
    assert '"/training", "/training/:track"' in routes


def test_start_page_features_are_two_by_two_and_one_column_on_a_phone():
    css = (WEB / "css/styles.css").read_text(encoding="utf-8")
    assert re.search(r"\.features \{ display: grid; grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)", css)
    assert re.search(r"@media \(max-width: 640px\) \{ \.features \{ grid-template-columns: 1fr; \} \}", css)
