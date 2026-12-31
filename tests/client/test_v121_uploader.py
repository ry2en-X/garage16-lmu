"""V1.2.1: an answer that is not about the one lap (a locked account, a protection page, a full storage) keeps the queue."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import client.uploader.uploader as up
from client import api_paths
from client.telemetry.recorder import LapRecorder
from client.uploader.uploader import LAP_REFUSED, Uploader


@pytest.fixture(autouse=True)
def _no_remembered_server():
    api_paths.forget()
    yield
    api_paths.forget()


def _laps(folder: Path, count: int, **extra) -> list:
    paths = []
    for number in range(1, count + 1):
        (folder / f"lap{number}.parquet").write_bytes(b"telemetry %d" % number)
        path = folder / f"lap{number}.json"
        path.write_text(json.dumps({
            "track_name": "Le Mans", "car_name": "GT3", "session_type": 10, "lap_number": number, "lap_time": 90.0 + number,
            "sector_times": [30.0, 30.0, 30.0 + number], "is_valid": True, "started_at": 0.0, "recorded_at": number,
            "telemetry_file": f"lap{number}.parquet", "uploaded": False, **extra}), encoding="utf-8")
        paths.append(path)
    return paths


def _answer(status, body=None, text=""):
    answer = MagicMock(status_code=status, text=text or json.dumps(body), headers={})
    if body is None:
        answer.json.side_effect = ValueError("no JSON")
    else:
        answer.json.return_value = body
    return answer


def _run(folder, answer, rounds=1, uploader=None):
    uploader = uploader or Uploader(recorder=LapRecorder(data_dir=str(folder)), auth_token="tok", client_secret="secret")
    with patch.object(up.requests, "post", return_value=answer) as post, patch.object(up.time, "sleep"):
        for _ in range(rounds):
            uploader.run_once()
    return uploader, post


def _rejected(paths):
    return [p.name for p in paths if json.loads(p.read_text()).get("rejected")]


@pytest.mark.parametrize("status, body, blocked", [
    (403, {"detail": "This account has been locked."}, "locked"), (403, None, "refused"), (404, None, "refused"), (405, None, "refused"),
    (409, {"detail": "Conflict"}, "refused"), (421, None, "refused"), (451, None, "refused"), (400, None, "refused"),
    (503, {"detail": {"code": "DRIVER_QUOTA", "message": "full"}}, "quota"), (503, {"detail": {"code": "STORAGE_FULL", "message": "full"}}, "storage")])
def test_an_answer_about_everything_keeps_every_lap(tmp_path, status, body, blocked):
    laps = _laps(tmp_path, 3)
    uploader, post = _run(tmp_path, _answer(status, body, "<html>blocked</html>"), rounds=3)
    assert _rejected(laps) == [] and uploader.waiting == 3 and uploader.blocked == blocked
    # one lap asked, then a pause: no storm of the same question (404, 405 without words: its old address once, too)
    assert {call.args[0].rsplit("/", 1)[-1] for call in post.call_args_list} == {"upload"} and post.call_count == (2 if status in (404, 405) else 1)


@pytest.mark.parametrize("status, body", [(400, {"detail": "metadata is invalid"}), (413, None), (422, {"detail": [{"msg": "bad"}]})])
def test_an_answer_about_the_lap_gives_up_that_lap_only(tmp_path, status, body):
    laps = _laps(tmp_path, 2)
    uploader, post = _run(tmp_path, _answer(status, body, "too bad"))
    assert len(_rejected(laps)) == 2 and post.call_count == 2 and uploader.blocked is None      # each was asked for itself


def test_once_the_server_takes_laps_again_all_of_them_go(tmp_path):
    laps = _laps(tmp_path, 3)
    uploader, _ = _run(tmp_path, _answer(403, {"detail": "This account has been locked."}))
    uploader.try_now()
    uploader, _ = _run(tmp_path, _answer(200, {"lap_id": 7, "is_valid": True}), uploader=uploader)
    assert all(json.loads(p.read_text())["uploaded"] for p in laps) and uploader.blocked is None and uploader.waiting == 0


def test_a_refused_sign_in_waits_until_the_driver_connects_again(tmp_path):
    """the same lap was sent every 15 seconds with a token that is known to be wrong."""
    laps = _laps(tmp_path, 2)
    uploader, post = _run(tmp_path, _answer(401, {"detail": "Invalid token"}), rounds=5)
    assert post.call_count == 1 and uploader.auth_rejected and _rejected(laps) == []      # the notice in the window stays
    uploader.try_now()                                                                    # connected again
    _run(tmp_path, _answer(200, {"lap_id": 1}), uploader=uploader)
    assert all(json.loads(p.read_text())["uploaded"] for p in laps)


def test_laps_given_up_by_an_older_client_come_back(tmp_path):
    reasons = ["HTTP 403: This account has been locked.", "HTTP 404: <html>", "HTTP 422: bad", "HTTP 413: too large", "Local problem: no file"]
    paths = _laps(tmp_path, 5)
    for path, reason in zip(paths, reasons):
        path.write_text(json.dumps({**json.loads(path.read_text()), "rejected": True, "rejected_reason": reason}))
    recorder = LapRecorder(data_dir=str(tmp_path))
    assert list(recorder.pending_uploads()) == []
    assert recorder.release_rejected(only=lambda status: status not in LAP_REFUSED) == 2        # at the start, by itself
    assert sorted(p.name for p in recorder.pending_uploads()) == ["lap1.json", "lap2.json"]
    assert recorder.release_rejected(only=lambda status: status not in LAP_REFUSED) == 0
    (tmp_path / "lap4.parquet").unlink()
    assert recorder.release_rejected() == 1                                                     # the button: 422, too
    assert sorted(p.name for p in recorder.pending_uploads()) == ["lap1.json", "lap2.json", "lap3.json"]


def _through(client):
    """requests.post answered by the real server of the test."""
    def post(url, data=None, timeout=None, headers=None):
        answer = client.post(url[url.index("/api/"):] if "/api/" in url else "/api/v1/telemetry/upload", content=data.read(), headers=headers)
        return SimpleNamespace(status_code=answer.status_code, text=answer.text, json=answer.json, headers=answer.headers)
    return post


def _driven(folder, count):
    from tests.helpers.synthetic_lap import write_lap
    paths = _laps(folder, count)
    for number, path in enumerate(paths, 1):
        frame = write_lap(folder / f"lap{number}.parquet", lap_time=90.0 + number, seed=number)
        meta = json.loads(path.read_text())
        path.write_text(json.dumps({**meta, "sample_count": len(frame), "recorded_at": 1_700_000_000 + number * 100, "started_at": number * 100.0,
                                    "sector_times": [30.0 + number / 3] * 3, "car_class": "Hypercar", "car_model": "499P"}))
    return paths


@pytest.fixture
def connected(client, tmp_path):
    me = client.post("/api/v1/accounts/register", params={"display_name": "Me"}).json()
    uploader = Uploader(recorder=LapRecorder(data_dir=str(tmp_path)), auth_token=me["auth_token"], client_secret=me["client_secret"])

    def run():
        uploader.try_now()
        with patch.object(up.requests, "post", side_effect=_through(client)), patch.object(up.time, "sleep"):
            return uploader.run_once()
    return SimpleNamespace(me=me, uploader=uploader, run=run, folder=tmp_path, client=client)


def test_a_locked_account_loses_nothing_on_the_real_server(connected):
    from server.core.database import SessionLocal
    from server.core.models import Driver
    laps = _driven(connected.folder, 3)

    def lock(value):
        with SessionLocal() as db:
            db.get(Driver, connected.me["driver_id"]).is_locked = value
            db.commit()
    lock(True)
    assert connected.run() == 0 and connected.uploader.blocked == "locked" and _rejected(laps) == []
    lock(False)
    assert connected.run() == 3 and connected.uploader.blocked is None


def test_a_full_storage_goes_on_after_making_room_on_the_real_server(connected, monkeypatch):
    """From end to end: the client says why, the driver deletes laps on the website, the rest is uploaded."""
    from server.core.config import settings
    from server.core.database import SessionLocal
    from server.core.models import Lap
    laps = _driven(connected.folder, 4)
    head = {"Authorization": f"Bearer {connected.me['auth_token']}"}
    sizes = [(connected.folder / f"lap{n}.parquet").stat().st_size for n in range(1, 5)]
    monkeypatch.setattr(settings, "driver_quota_gb", (sum(sizes[:2]) + sizes[2] / 2) / 1024 ** 3)
    assert connected.run() == 2 and connected.uploader.blocked == "quota" and connected.uploader.waiting == 2 and _rejected(laps) == []
    usage = connected.client.get("/api/v1/accounts/me/storage", headers=head).json()
    with SessionLocal() as db:
        stored = db.query(Lap).order_by(Lap.id).all()
        assert usage["used_bytes"] == sum(Path(lap.telemetry_path).stat().st_size for lap in stored) == sum(sizes[:2])
        for lap in stored:                       # nothing of the two may be a best, so that both can go
            lap.is_valid, lap.review_status = False, None
        db.commit()
    choice = {"groups": ["invalid"]}
    found = connected.client.post("/api/v1/accounts/me/storage/preview", json=choice, headers=head).json()
    done = connected.client.post("/api/v1/accounts/me/storage/delete", json={**choice, **{key: found[key] for key in ("laps", "up_to_id", "selection")}}, headers=head)
    assert done.json() == {"laps": 2, "bytes": sum(sizes[:2])}
    assert connected.run() == 2 and connected.uploader.blocked is None and connected.uploader.waiting == 0


def test_every_reason_has_its_words_in_both_languages():
    from client.gui.status import BLOCKED_REASONS, NOTICE_KINDS, NOTICE_ORDER
    from client.i18n_de import DE
    assert set(BLOCKED_REASONS) == {up.BLOCKED_QUOTA, up.BLOCKED_STORAGE, up.BLOCKED_LOCKED, up.BLOCKED_OTHER}
    assert all(text in DE for pair in BLOCKED_REASONS.values() for text in pair) and "blocked" in NOTICE_ORDER and "blocked" in NOTICE_KINDS
