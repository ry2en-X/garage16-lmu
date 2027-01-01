"""A demo database for screenshots and local testing (V1.0.4):

    python -m scripts.dev.demo_data --db demo.db --storage demo_storage

Four invented drivers, three tracks, a team and one longer session per driver — uploaded through the
real client uploader into the real app (in-process), so every figure is computed by the server as for
a real lap. The laps are SYNTHETIC (tests/helpers/synthetic_lap.py: an oval with two straights and two
hairpins) — fine for showing the pages, not for judging the analysis. Start the server on the same
database afterwards (GARAGE16_DB_URL, GARAGE16_STORAGE_DIR) to look at it; the drivers' passwords are
printed at the end.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

DRIVERS = ["Alex Weber", "Jonas Keller", "Lena Hoffmann", "Max Brandt"]
TRACKS = [("Circuit de la Sarthe", 1.00), ("Fuji Speedway", 0.82), ("Spa-Francorchamps", 0.93)]
CARS = [("Ferrari 499P", "Hypercar"), ("Porsche 963", "Hypercar"), ("BMW M4 GT3", "GT3")]


def sector_times(df, lap_time: float) -> list:
    """The sectors end at the same two places in every lap, as on a real track (the lap check compares them)."""
    import numpy as np

    t, d = df["t"].to_numpy(float) - float(df["t"].iloc[0]), df["lap_dist"].to_numpy(float)
    first, second = (round(float(t[np.argmax(d >= share * d.max())]), 3) for share in (0.31, 0.68))
    return [first, round(second - first, 3), round(lap_time - second, 3)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default="demo.db")
    parser.add_argument("--storage", default="demo_storage")
    args = parser.parse_args()
    db_path, storage = Path(args.db).resolve(), Path(args.storage).resolve()
    storage.mkdir(parents=True, exist_ok=True)
    os.environ["GARAGE16_DB_URL"] = f"sqlite:///{db_path}"
    os.environ["GARAGE16_STORAGE_DIR"] = str(storage)
    os.environ.setdefault("GARAGE16_ENV", "development")
    os.environ.setdefault("GARAGE16_ADMIN_TOKEN", "demo-admin")
    os.environ.setdefault("GARAGE16_NEW_DRIVER_REVIEW_LAPS", "0")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

    from fastapi.testclient import TestClient

    from client.telemetry.recorder import LapRecorder
    from client.uploader.uploader import Uploader
    from server.main import app
    from tests.helpers.synthetic_lap import as_driven, make_lap

    with TestClient(app) as client:
        accounts = {}
        for name in DRIVERS:
            resp = client.post("/api/v1/accounts/register", params={"display_name": name})
            resp.raise_for_status()
            accounts[name] = resp.json()
            client.post("/api/v1/accounts/accept-terms", json={"accept_terms": True, "confirm_min_age": True},
                        headers={"Authorization": f"Bearer {accounts[name]['auth_token']}"}).raise_for_status()

        def upload(account, *, track, scale, car, car_class, lap_time, lap_number, recorded_at, seed, started_at, slot=None):
            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                # A line of its own per lap: copies of one trajectory would wait in the review (V1.0.9)
                df = as_driven(make_lap(lap_time=lap_time, seed=seed, speed_scale=scale), lap_time, seed)
                df.to_parquet(tmp_dir / "lap.parquet", index=False)
                meta = {
                    "track_name": track, "car_name": f"{car} #{7 + (seed % 40 if slot is None else slot)}", "car_class": car_class, "car_model": car,
                    "session_type": 10, "lap_number": lap_number, "lap_time": lap_time,
                    "sector_times": sector_times(df, lap_time), "is_valid": True,
                    "started_at": started_at, "recorded_at": recorded_at, "ambient_temp": 21.0, "track_temp": 29.0,
                    "sample_count": len(df), "telemetry_file": "lap.parquet", "uploaded": False,
                }
                if slot is not None:       # a multiplayer race: LMU says which car it is (team races)
                    meta["lap_context"] = {"race_server": "d" * 16, "slot": slot}
                meta_path = tmp_dir / "lap.json"
                meta_path.write_text(json.dumps(meta), encoding="utf-8")
                uploader = Uploader(recorder=LapRecorder(data_dir=str(tmp_dir)), auth_token=account["auth_token"],
                                    client_secret=account["client_secret"])
                payload = uploader._build_payload(meta_path)
                resp = client.post("/api/v1/laps/upload",
                                   data={"envelope": json.dumps(payload["envelope"]), "signature": payload["signature"]},
                                   files={"telemetry": ("lap.parquet", payload["telemetry_path"].read_bytes())},
                                   headers={"Authorization": f"Bearer {account['auth_token']}"})
                resp.raise_for_status()

        base_time = 1765000000
        seed = 1
        for d_index, name in enumerate(DRIVERS):
            account = accounts[name]
            for t_index, (track, scale) in enumerate(TRACKS):
                car, car_class = CARS[(d_index + t_index) % len(CARS)]
                base = (95.0 if car_class == "GT3" else 88.0) / scale * 0.9 + d_index * 0.35
                laps = 14 if t_index == 0 else 5
                started = 0.0
                for lap in range(1, laps + 1):
                    wear = 0.04 * lap + (0.6 if lap == 1 else 0.0) + ((seed * 37) % 11) * 0.03
                    lap_time = round(base + wear, 3)
                    upload(account, track=track, scale=scale, car=car, car_class=car_class, lap_time=lap_time,
                           lap_number=lap, recorded_at=base_time + d_index * 86400 + t_index * 7200 + lap * int(lap_time),
                           seed=seed, started_at=started, slot=d_index if t_index == 0 else None)
                    started += lap_time
                    if t_index == 0 and d_index == 0:
                        handed_over = (started, base_time + lap * int(lap_time) - started)
                    seed += 1
        team = client.post("/api/v1/teams", json={"name": "Garage16 Demo Racing"},
                           headers={"Authorization": f"Bearer {accounts[DRIVERS[0]]['auth_token']}"}).json()
        for name in DRIVERS[1:3]:
            client.post("/api/v1/teams/join", json={"invite_code": team["invite_code"]},
                        headers={"Authorization": f"Bearer {accounts[name]['auth_token']}"})
        # V1.2.1.1: a race with a driver change. The second driver goes on in the first one's car
        first, second = (accounts[name] for name in DRIVERS[:2])
        (track, scale), (car, car_class) = TRACKS[0], CARS[0]
        started, zero = handed_over[0] + 130.0, handed_over[1]
        for lap in range(16, 23):
            lap_time = round(88.0 / scale * 0.9 + 0.5 + (lap % 3) * 0.1, 3)
            upload(second, track=track, scale=scale, car=car, car_class=car_class, lap_time=lap_time, lap_number=lap,
                   recorded_at=int(zero + started + lap_time), seed=seed, started_at=started, slot=0)
            started += lap_time
            seed += 1
        bearer = [{"Authorization": f"Bearer {account['auth_token']}"} for account in (first, second)]
        newest = [client.get("/api/v1/analysis/sessions", params={"track_name": track}, headers=h).json()["sessions"] for h in bearer]
        laps = [[lap["id"] for session in sessions for lap in session["laps"]] for sessions in newest]
        race = client.post("/api/v1/team-races", json={"name": "Demo 6 h", "lap_id": min(laps[0]), "team_id": team["id"]}, headers=bearer[0])
        race.raise_for_status()
        client.post(f"/api/v1/team-races/{race.json()['id']}/parts", json={"lap_id": max(laps[1])}, headers=bearer[1]).raise_for_status()
        if os.environ.get("GARAGE16_ADMIN_TOKEN"):      # the sample analysis for visitors
            client.put("/api/v1/admin/sample", json={"laps": sorted(laps[0])[:2]}, headers={"X-Admin-Token": os.environ["GARAGE16_ADMIN_TOKEN"]}).raise_for_status()
    print(f"Demo database: {db_path}  (storage {storage})")
    for name, account in accounts.items():
        print(f"  {name}: driver {account['driver_id']}, token {account['auth_token']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
