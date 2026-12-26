"""V1.2: the small lap file (format 2) and the position without LMU's to and fro."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from client.telemetry import compact_file
from client.telemetry.channels import EXTENDED_COLUMNS
from client.telemetry.position import USUAL_AGE_S, LapDistance
from server.analysis import lap_file
from server.analysis.lap_insights import COLUMNS as FIGURES
from server.analysis.telemetry_analysis import channel_values, load_lap, logical_columns, read_raw
from server.analysis.telemetry_channels import CATALOG
from tests.helpers.v093 import clean_lap

SLOW = ("temp_l_fl", "carcass_temp_fl", "engine_oil_temp", "fuel", "virtual_energy")


def recorded(rows=6000):
    """A lap as the client records it, with a temperature that jumps and a refill."""
    df = clean_lap(seed=7, n=rows) if "n" in clean_lap.__code__.co_varnames else clean_lap(seed=7)
    t = df["t"].to_numpy(dtype=float)
    rng = np.random.default_rng(1)
    for part in "lcr":
        for wheel in compact_file.WHEELS:
            df[f"temp_{part}_{wheel}"] = (350 + 15 * np.sin(t / 4) + rng.normal(0, 0.05, len(t))).astype(np.float32)
    df.loc[len(df) // 2, "temp_l_fl"] = 420.0
    df["tire_temps_outer"] = [tuple(row) for row in np.stack([df[[f"temp_{p}_{w}" for p in "lcr"]].mean(axis=1) for w in compact_file.WHEELS], 1)]
    df["front_3rd_deflection"] = (df["susp_deflection_fl"] + df["susp_deflection_fr"]) / 2       # as in 13 of 13 real laps
    df["rear_3rd_deflection"] = (df["susp_deflection_rl"] + df["susp_deflection_rr"]) / 2
    df["fuel"] = 60 - t * 0.03 + np.where(t > t[-1] * 0.7, 20.0, 0.0)
    return df


def test_the_server_reads_the_small_file_like_the_large_one(tmp_path):
    df = recorded()
    df.to_parquet(tmp_path / "large.parquet", compression="zstd")
    names = compact_file.write(df, tmp_path / "small.parquet")
    assert (tmp_path / "small.parquet").stat().st_size < 0.6 * (tmp_path / "large.parquet").stat().st_size
    assert not any(compact_file.NOT_WRITTEN.match(name) for name in names) and "tire_temps_outer" not in names
    large, small = (read_raw(tmp_path / f"{name}.parquet", sorted(logical_columns(tmp_path / f"{name}.parquet"))) for name in ("large", "small"))
    for name, values in small.items():
        limit = compact_file.tolerance_of(name) or (0.5 if name.startswith("tire_temp_mean") else 0.0)
        assert np.allclose(values, large[name], atol=limit * 1.001 + 1e-4 * np.nanmax(np.abs(large[name]) + 1), rtol=0, equal_nan=True), name
    at = len(df) // 2
    assert small["temp_l_fl"][at] == pytest.approx(420.0, abs=0.5), "an outlier is in the file"


def test_nothing_the_server_uses_is_left_out():
    used = {need for channel in CATALOG.values() for need in channel.needs} | set(FIGURES)
    left_out = {name for name in used if compact_file.NOT_WRITTEN.match(name)}
    assert left_out <= set(lap_file.WORKED_OUT), left_out
    assert {name for name in EXTENDED_COLUMNS if compact_file.NOT_WRITTEN.match(name)} - left_out, "some are"
    for name, needs in lap_file.WORKED_OUT.items():
        assert not any(compact_file.NOT_WRITTEN.match(need) for need in needs), name


def test_every_channel_of_the_analysis_is_there(tmp_path):
    df = recorded()
    df.to_parquet(tmp_path / "a.parquet")
    compact_file.write(df, tmp_path / "b.parquet")
    a, b = load_lap(tmp_path / "a.parquet", list(CATALOG)), load_lap(tmp_path / "b.parquet", list(CATALOG))
    assert np.allclose(a.dist, b.dist, atol=1e-3) and a.orientation == b.orientation
    for key in CATALOG:
        assert (channel_values(a, key) is None) == (channel_values(b, key) is None), key


def test_a_gap_is_no_line_and_a_missing_value_stays_missing(tmp_path):
    df = recorded()
    df.loc[10:20, "engine_oil_temp"] = np.nan                            # LMU gave nothing: that is not "on the line"
    compact_file.write(df, tmp_path / "x.parquet")
    values = read_raw(tmp_path / "x.parquet", ["engine_oil_temp", "fuel"])
    assert np.isnan(values["engine_oil_temp"][10:21]).all() and np.isfinite(values["fuel"]).all() and set(values) == {"engine_oil_temp", "fuel"}


def test_nulls_in_an_old_file_are_not_filled(tmp_path):
    df = recorded()
    df["fuel"] = df["fuel"].where(np.arange(len(df)) % 2 == 0)
    df.to_parquet(tmp_path / "x.parquet")
    assert np.isnan(read_raw(tmp_path / "x.parquet", ["fuel"])["fuel"]).sum() == len(df) // 2


def test_an_upload_of_a_small_file_counts_like_a_large_one(client, tmp_path):
    from tests.helpers.v093 import register, upload_df

    me = register(client, "Small")
    path = tmp_path / "x.parquet"
    original = clean_lap(seed=9)
    first = upload_df(client, me, original, lap_time=91.0)
    import pandas as pd

    real = pd.DataFrame.to_parquet

    def small(self, target=None, *a, **k):
        compact_file.write(self, path)
        data = path.read_bytes()
        if target is None:
            return data
        return target.write(data) if hasattr(target, "write") else type(path)(target).write_bytes(data)
    pd.DataFrame.to_parquet = small
    try:
        second = upload_df(client, me, clean_lap(seed=10), lap_time=90.0, lap_number=2)
    finally:
        pd.DataFrame.to_parquet = real
    assert lap_file.format_of(__import__("pyarrow.parquet", fromlist=["x"]).ParquetFile(path)) == 2
    assert (first["is_valid"], first["in_review"]) == (second["is_valid"], second["in_review"]) == (True, False)


def test_the_client_writes_it_only_for_a_server_that_reads_it(monkeypatch):
    from client import server_check

    def asked(body):
        monkeypatch.setattr(server_check, "check_for_migration", lambda *a, **k: body)
        config = SimpleNamespace(api_url="https://example.org", auth_token="x", client_secret="y")
        return server_check.run_server_check(config, "1.2.0").telemetry_format
    assert asked({"version": "1.1.2", "min_client_version": "0.5.3"}) == 1
    assert asked({"version": "1.2.0", "min_client_version": "0.5.3", "telemetry_format": lap_file.NEWEST}) == compact_file.FORMAT


def test_the_health_answer_names_the_format(client):
    assert client.get("/api/v1/health").json()["telemetry_format"] == 2


def test_the_to_and_fro_of_the_position_is_gone():
    position, speed, raw, true = LapDistance(), 70.0, [], []
    for index in range(20):
        age = 0.0025 if index % 2 else 0.0125
        now = 100 + index * 0.2 + age
        lmu = 1000 + speed * (now - age - 100)
        raw.append(position(lmu, speed, now, now - age))
        true.append(1000 + speed * (now - 100 - USUAL_AGE_S))
        assert position(lmu, speed + 9, now + 0.02, now - age) == raw[-1], "not refreshed: the same value"
    assert np.allclose(raw, true, atol=1e-6)
    assert position(50.0, speed, 10.0, 3.0) == 50.0 and position(51.0, speed, 10.0, None) == 51.0, "no sensible age: LMU's value"
    assert position(0.05, speed, 10.0, 10.0) == 0.0 and position(-3.0, speed, 10.0, 10.0) == -3.0, "never across the line"
