"""Migration 0031 (V1.1): what is stored under LMU's own name for the Garage 56 car becomes "NASCAR"; laps go back by
their raw class."""
from __future__ import annotations

import importlib.util

import sqlalchemy as sa

from server.catalog import catalog
from tests.db import test_migration_0026 as m26
from tests.db.test_migration_0026 import _alembic, url  # noqa: F401 — url: a fresh database of each kind

FILE = m26.ROOT / "alembic" / "versions" / "0031_nascar_class.py"


def test_the_alias_copy_matches_the_catalog():
    spec = importlib.util.spec_from_file_location("m0031", FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ALIASES == set(dict(catalog.CLASSES)["NASCAR"])


def test_up_and_down(url, monkeypatch):  # noqa: F811
    monkeypatch.setattr(m26, "LAPS", {1: ("Garage 56", "Garage 56"), 2: ("NASCAR", "NASCAR"), 3: ("GT3", "LMGT3"), 4: (None, None)})
    monkeypatch.setattr(m26, "RULES", {1: "Garage 56", 2: "GT3", 3: None})
    _alembic(url, "upgrade", "0030")
    engine = sa.create_engine(url)
    try:
        m26._fill(engine)
        before = m26._state(engine)
        engine.dispose()
        _alembic(url, "upgrade", "0031")
        laps, rules, _ = m26._state(engine)
        assert {i: v[0] for i, v in laps.items()} == {1: "NASCAR", 2: "NASCAR", 3: "GT3", 4: None}
        assert {i: v[1:] for i, v in laps.items()} == {i: v[1:] for i, v in before[0].items()}, "raw class and MAC untouched"
        assert rules == {1: "NASCAR", 2: "GT3", 3: None}
        engine.dispose()
        _alembic(url, "downgrade", "0030")
        assert m26._state(engine)[0] == before[0]
    finally:
        engine.dispose()
