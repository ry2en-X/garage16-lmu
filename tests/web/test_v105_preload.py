"""V1.0.5 WP-C (A1): the generated page -> modules list for <link rel="modulepreload">."""
from __future__ import annotations

from scripts.release import preload_map


def test_the_committed_preload_map_is_current():
    assert preload_map.TARGET.read_text(encoding="utf-8") == preload_map.render(), \
        "run: python -m scripts.release.preload_map"


def test_the_analysis_page_lists_its_whole_import_chain():
    mods = preload_map.compute()["analysis"]
    assert mods[0] == "pages/analysis.js"
    for needed in ("analysis/charts.js", "analysis/layout.js", "analysis/widgets.js", "pages/analysis_picker.js"):
        assert needed in mods, needed
    assert len(mods) == len(set(mods))
    # lazily imported modules are not preloaded (the tile editor, the line map)
    assert "analysis/tile_picker.js" not in mods and "analysis/linemap.js" not in mods


def test_every_listed_module_exists_and_main_closure_is_left_out():
    for name, mods in preload_map.compute().items():
        for rel in mods:
            assert (preload_map.JS / rel).is_file(), (name, rel)
        assert "main.js" not in mods and "core/router.js" not in mods
