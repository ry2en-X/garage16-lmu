"""V1.0.5: python -m server.ops.check_whole_second_laps — lists laps on whole seconds with exactly adding
sectors (Le Mans 207.000), --apply adds the info finding once; the lap stays valid."""
from __future__ import annotations

from server.core.database import SessionLocal
from server.core.models import Lap
from server.ops import check_whole_second_laps as check
from tests.analysis.test_analysis_end_to_end import _register


def _lap(driver_id, lap_time, sectors, h):
    with SessionLocal() as db:
        lap = Lap(driver_id=driver_id, track_name="Circuit de la Sarthe", car_name="963 #6", car_model="963",
                  car_class="Hypercar", session_type=1, lap_number=3, lap_time=lap_time, sector_times=sectors,
                  is_valid=True, client_claimed_valid=True, started_at=0.0, recorded_at=1_700_000_000.0,
                  telemetry_hash=h, telemetry_path="none")
        db.add(lap)
        db.commit()
        return lap.id


def _codes(lap_id):
    with SessionLocal() as db:
        lap = db.get(Lap, lap_id)
        return lap.is_valid, [f.get("code") for f in (lap.validation or {}).get("findings") or []]


def test_the_check_lists_marks_once_and_keeps_the_lap_valid(client, capsys):
    me = _register(client, "LeMans")
    whole = _lap(me["driver_id"], 207.0, [60.123, 70.456, 76.421], "wh1")
    normal = _lap(me["driver_id"], 207.371, [60.123, 70.456, 76.792], "wh2")
    assert check.main([]) == 0
    out = capsys.readouterr().out
    assert f"lap {whole}:" in out and f"lap {normal}:" not in out
    assert _codes(whole) == (True, [])                       # listing changes nothing
    check.main(["--apply"])
    check.main(["--apply"])                                  # a second run adds nothing
    valid, codes = _codes(whole)
    assert valid is True and codes.count("lap_time_whole_seconds") == 1
    assert _codes(normal) == (True, [])
