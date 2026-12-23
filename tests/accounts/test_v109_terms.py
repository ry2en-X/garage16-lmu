"""V1.0.9 E1: the legal texts changed, everybody accepts them once more — and until then a connected client goes on
uploading (only signing in anew and the website ask)."""

from __future__ import annotations

import json

from tests.laps.test_upload_flow import _register, _write_recorded_lap


def test_uploads_of_a_connected_client_go_on_until_the_new_terms_are_accepted(client, tmp_path):
    from client.telemetry.recorder import LapRecorder
    from client.uploader.uploader import Uploader
    from server.api.v1.legal import TERMS_VERSION
    from server.core.database import SessionLocal
    from server.core.models import Driver

    account = _register(client)
    with SessionLocal() as db:
        driver = db.query(Driver).one()
        driver.terms_version = "2026-10-26"
        db.commit()
    assert TERMS_VERSION != "2026-10-26"
    bearer = {"Authorization": f"Bearer {account['auth_token']}"}
    assert client.get("/accounts/me", headers=bearer).json()["terms_required"] is True

    payload = Uploader(recorder=LapRecorder(data_dir=str(tmp_path)), auth_token=account["auth_token"],
                       client_secret=account["client_secret"])._build_payload(_write_recorded_lap(tmp_path))
    answer = client.post("/api/v1/laps/upload", headers=bearer,
                         data={"envelope": json.dumps(payload["envelope"]), "signature": payload["signature"]},
                         files={"telemetry": ("lap.parquet", payload["telemetry_path"].read_bytes())})
    assert answer.status_code == 200, answer.text
    assert answer.json()["is_valid"] is True
