"""V1.1.2: the findings of the security review of 26.12.2026. Each test fails without its correction."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tests.helpers.v093 import clean_lap, headers, lap_row, register, upload_df

ROOT = Path(__file__).resolve().parents[2]


# --- page HTML ---------------------------------------------------------------------------------------------------

def test_a_page_address_stays_text_in_the_page(client):
    resp = client.get("/api/v1/public/page", params={"path": r"/x\042\076\074b\076\1\g<0>"})
    assert resp.status_code == 404
    assert "<b>" not in resp.text and r"\042\076\074b\076\1" in resp.text
    assert re.search(r'<meta property="og:image" content="https?://[^"/]+/[^"]+\.png"', resp.text)


def test_the_page_has_the_policy_of_the_caddyfile_also_when_opened_directly(client):
    caddy = re.search(r'Content-Security-Policy "([^"]+)"', (ROOT / "docker" / "Caddyfile").read_text(encoding="utf-8"))
    assert client.get("/api/v1/public/page").headers["content-security-policy"] == caddy.group(1)


# --- lap distance ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("shift, scale", [(0.0, 1e5), (1e7, 1.0), (-1e7, 1.0)], ids=["long", "shifted", "negative"])
def test_a_distance_outside_any_track_is_never_analysed(client, shift, scale):
    driver = register(client, "Distance")
    df = clean_lap()
    df["lap_dist"] = df["lap_dist"] * scale + shift
    lap = upload_df(client, driver, df, driven=False)
    assert lap["is_valid"] is False
    row = lap_row(lap["lap_id"])
    assert "outside any track" in row.invalid_reason[0] and not (row.lap_stats or {}).get("profile")
    resp = client.get("/api/v1/analysis/track-surface", params={"lap_a": lap["lap_id"]}, headers=headers(driver))
    assert resp.status_code == 422, resp.text


def test_the_axis_drops_a_distance_that_only_the_speed_claims():
    from server.analysis.distance_axis import MAX_DISTANCE_M, distance_axis

    t = np.arange(0, 20, 0.05)
    lap_dist = np.minimum(t * 50.0, 995.0)          # the last updates are missing: carried on by speed
    speed = np.where(lap_dist < 995.0, 50.0, 1e12)
    _keep, dist, _stats = distance_axis(lap_dist, t, speed)
    assert len(dist) > 300 and dist[-1] <= MAX_DISTANCE_M


# --- what a file may decode to --------------------------------------------------------------------------------------

def _file(path, **replaced):
    df = clean_lap()
    table = pa.Table.from_pandas(df, preserve_index=False)
    for name, column in replaced.items():
        table = table.set_column(table.schema.get_field_index(name), name, column(len(df)))
    pq.write_table(table, path)
    return path


def _no_decoding(monkeypatch):
    monkeypatch.setattr(pq.ParquetFile, "read", lambda *a, **k: pytest.fail("decoded before it was checked"))


def test_text_in_a_number_column_is_refused_before_it_is_decoded(tmp_path, monkeypatch):
    from server.analysis.telemetry_analysis import AnalysisError, read_raw

    path = _file(tmp_path / "text.parquet", speed=lambda n: pa.array(["A" * 1000] * n))
    _no_decoding(monkeypatch)
    with pytest.raises(AnalysisError, match="column speed holds no numbers"):
        read_raw(path, ["t", "speed"])


def test_long_wheel_lists_are_refused_before_they_are_decoded(tmp_path, monkeypatch):
    from server.analysis import telemetry_analysis as ta

    path = _file(tmp_path / "lists.parquet", tire_pressures=lambda n: pa.array([[1.0] * 50] * n))
    monkeypatch.setattr(ta, "MAX_DECODED_VALUES", 50_000)
    _no_decoding(monkeypatch)
    with pytest.raises(ta.AnalysisError, match="decoding limits"):
        ta.read_raw(path, ["t", "tire_pressure_fl"])


# --- request bodies -------------------------------------------------------------------------------------------------

def test_a_large_body_is_refused_before_it_is_read(client):
    from server.api.body_limit import MAX_BODY_BYTES

    big = b'{"x": "' + b"a" * MAX_BODY_BYTES + b'"}'
    json_type = {"content-type": "application/json"}
    for path in ("/api/v1/accounts/signup", "/api/v1/llm/mcp", "/accounts/signup"):
        assert client.post(path, content=big, headers=json_type).status_code == 413
        assert client.post(path, content=iter([big[:1000], big[1000:]]), headers=json_type).status_code == 413     # no length given
    small = client.post("/api/v1/accounts/signup", content=iter([b'{"x": ', b'"y"}']), headers=json_type)
    assert small.status_code == 422 and {e["type"] for e in small.json()["detail"]} == {"missing"}


def test_a_validation_error_does_not_send_the_input_back(client):
    resp = client.post("/api/v1/accounts/signup", json={"password": "my-secret-password"})
    assert resp.status_code == 422 and "my-secret-password" not in resp.text


def test_only_the_lap_upload_is_not_limited_by_it():
    from server.api.body_limit import UPLOAD
    from server.main import app

    assert [p for p in app.openapi()["paths"] if p.endswith(UPLOAD)] == ["/api/v1/laps/upload"]


# --- sign-ins ---------------------------------------------------------------------------------------------------------

PASSWORD = "Correct-Horse-77x"


def _with_password(client, name, email):
    driver = register(client, name)
    resp = client.post("/api/v1/accounts/set-password", json={"email": email, "new_password": PASSWORD}, headers=headers(driver))
    assert resp.status_code == 200, resp.text
    return driver


def _cookie_client(client, token):
    from fastapi.testclient import TestClient

    from server.accounts.sessions import SESSION_COOKIE_NAME
    from server.main import app

    return TestClient(app, cookies={SESSION_COOKIE_NAME: token})


@pytest.mark.parametrize("end", ["revoke", "rotate-token"])
def test_a_session_ends_with_the_pc_that_opened_it(client, end):
    driver = register(client, "Pc")
    session = _cookie_client(client, client.post("/api/v1/accounts/app-session", headers=headers(driver)).json()["session_token"])
    assert session.get("/api/v1/accounts/me").status_code == 200
    assert client.post(f"/api/v1/accounts/{end}", headers=headers(driver)).status_code in (200, 204)
    assert session.get("/api/v1/accounts/me").status_code == 401


def test_a_session_ends_when_its_pc_is_disconnected_in_the_list(client):
    from server.accounts.names import name_key  # noqa: F401
    from server.api.v1.accounts import _issue_device_token
    from server.core.database import SessionLocal
    from server.core.models import Driver

    driver = register(client, "List")
    with SessionLocal() as db:
        token = _issue_device_token(db, db.get(Driver, driver["driver_id"]), "Rig")
    pc = {"Authorization": f"Bearer {token}"}
    session = _cookie_client(client, client.post("/api/v1/accounts/app-session", headers=pc).json()["session_token"])
    assert session.get("/api/v1/accounts/me").status_code == 200
    device = client.get("/api/v1/accounts/devices", headers=headers(driver)).json()[0]
    assert client.delete(f"/api/v1/accounts/devices/{device['id']}", headers=headers(driver)).status_code == 200
    assert session.get("/api/v1/accounts/me").status_code == 401
    assert client.get("/api/v1/accounts/sessions", headers=headers(driver)).json() == []


@pytest.mark.parametrize("method, path, ok", [("POST", "rotate-token", 200), ("POST", "rotate-secret", 200), ("DELETE", "me", 204)])
def test_lasting_steps_need_the_password(client, method, path, ok):
    driver = _with_password(client, "Proof", "proof@example.com")
    url = f"/api/v1/accounts/{path}"
    without = client.request(method, url, headers=headers(driver))
    assert without.status_code == 403 and without.json()["code"] == "reauth_required"
    wrong = client.request(method, url, json={"current_password": "wrong-password-1"}, headers=headers(driver))
    assert wrong.status_code == 401
    assert client.request(method, url, json={"current_password": PASSWORD}, headers=headers(driver)).status_code == ok


def test_a_new_address_counts_against_the_mail_limits(client, monkeypatch):
    from server.api.v1 import accounts

    sent = []
    monkeypatch.setattr(accounts, "_send_verification_email", lambda db, driver, email: sent.append(email))
    driver = _with_password(client, "Mails", "a0@example.com")
    answers = [client.post("/api/v1/accounts/set-password", headers=headers(driver), json={
        "email": f"a{i % 2}@example.com", "current_password": PASSWORD, "new_password": PASSWORD}).status_code for i in range(1, 9)]
    assert 429 in answers and len(sent) <= 5


def test_the_mail_server_has_to_prove_its_name(monkeypatch):
    import ssl

    from server.accounts import email_provider

    seen = {}

    class Smtp:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, *, context=None): seen["context"] = context
        def login(self, *a): pass
        def send_message(self, *a): pass

    monkeypatch.setattr(email_provider.smtplib, "SMTP", Smtp)
    monkeypatch.setattr(email_provider.settings, "smtp_host", "mail.example.com")
    email_provider.SmtpEmailProvider().send("a@example.com", "x", "y")
    assert seen["context"].check_hostname and seen["context"].verify_mode == ssl.CERT_REQUIRED


def test_one_ipv6_line_is_one_caller():
    from server.core.client_ip import limit_address

    assert limit_address("2001:db8:1:2::1") == limit_address("2001:db8:1:2:ffff::9") != limit_address("2001:db8:1:3::1")
    assert limit_address("203.0.113.7") == "203.0.113.7" and limit_address("testclient") == "testclient"


def test_an_error_does_not_write_the_llm_key_to_the_log():
    from types import SimpleNamespace

    from server.main import _path_for_log

    assert "g16_secret" not in _path_for_log(SimpleNamespace(url=SimpleNamespace(path="/api/v1/llm/mcp/k/g16_secret")))


# --- teams --------------------------------------------------------------------------------------------------------------

def _team(client):
    owner, member = register(client, "Owner"), register(client, "Member")
    team = client.post("/api/v1/teams", json={"name": "Crew"}, headers=headers(owner)).json()
    return owner, member, team


def _join(client, member, code):
    return client.post("/api/v1/teams/join", json={"invite_code": code}, headers=headers(member)).status_code


def test_a_removed_member_does_not_come_back_with_the_old_code(client):
    owner, member, team = _team(client)
    assert _join(client, member, team["invite_code"]) == 200
    assert client.delete(f"/api/v1/teams/{team['id']}/members/{member['driver_id']}", headers=headers(owner)).status_code == 200
    assert _join(client, member, team["invite_code"]) == 404


def test_owner_and_admins_can_replace_the_invite_code(client):
    owner, member, team = _team(client)
    assert _join(client, member, team["invite_code"]) == 200
    assert client.post(f"/api/v1/teams/{team['id']}/invite-code", headers=headers(member)).status_code == 403
    new = client.post(f"/api/v1/teams/{team['id']}/invite-code", headers=headers(owner)).json()["invite_code"]
    assert new != team["invite_code"] and _join(client, member, team["invite_code"]) == 404


@pytest.mark.parametrize("path", ["/api/v1/teams/{id}", "/api/v1/accounts/me"])
def test_a_team_with_an_invitation_can_be_deleted(client, path):
    """Failed on PostgreSQL only, which insists on the foreign key; the rows are looked at, so SQLite fails, too."""
    from server.core.database import SessionLocal
    from server.core.models import Team, TeamInvitation

    owner, member, team = _team(client)
    invite = client.post(f"/api/v1/teams/{team['id']}/invitations", json={"invited_driver_id": member["driver_id"]}, headers=headers(owner))
    assert invite.status_code == 200
    with SessionLocal() as db:      # invited by somebody else, so that deleting the owner alone does not remove it
        db.query(TeamInvitation).update({TeamInvitation.created_by_driver_id: member["driver_id"]})
        db.commit()
    assert client.delete(path.format(id=team["id"]), headers=headers(owner)).status_code in (200, 204)
    with SessionLocal() as db:
        assert db.query(Team).count() == 0 and db.query(TeamInvitation).count() == 0


# --- load and disk ------------------------------------------------------------------------------------------------------

def test_the_laps_of_one_driver_have_a_limit_and_wait_on_his_pc(client, monkeypatch):
    from server.core.config import settings

    driver, other = register(client, "Full"), register(client, "Other")
    size = lap_row(upload_df(client, driver, clean_lap())["lap_id"]).telemetry_bytes
    monkeypatch.setattr(settings, "driver_quota_gb", 1.5 * size / 1024 ** 3)
    refused = upload_df(client, driver, clean_lap(), lap_number=2, recorded_at=1_700_000_500, expect=503)
    assert refused["detail"]["code"] == "DRIVER_QUOTA"
    assert not list(Path(lap_row(1).telemetry_path).parent.glob(".upload-*"))
    upload_df(client, other, clean_lap(), recorded_at=1_700_001_000)
    monkeypatch.setattr(settings, "upload_min_free_gb", 1e9)
    assert upload_df(client, other, clean_lap(), lap_number=3, recorded_at=1_700_002_000, expect=503)["detail"]["code"] == "STORAGE_FULL"


def test_a_trickling_upload_loses_its_place(monkeypatch):
    import anyio
    from fastapi import HTTPException

    from server.api import upload_gate

    clock = [1000.0]
    monkeypatch.setattr(upload_gate.time, "monotonic", lambda: clock[0])

    def read(bytes_per_second):
        async def receive():
            clock[0] += 5.0
            return {"type": "http.request", "body": b"x" * int(5 * bytes_per_second), "more_body": True}

        async def run():
            body = upload_gate._Body(receive, 10 ** 9)
            for _ in range(20):
                await body.receive()
        anyio.run(run)

    read(200_000)
    with pytest.raises(HTTPException) as slow:
        read(100)
    assert slow.value.status_code == 408


def test_refused_pcs_do_not_take_the_places_of_real_uploads():
    from server.api.upload_gate import places, refused_places

    assert refused_places is not places
    assert [refused_places.take(i) for i in range(1, 4)] == [None, None, "server"] and places.running == 0
    refused_places.give_back(1)
    refused_places.give_back(2)


def test_set_up_data_has_a_limit_over_all_laps(client, monkeypatch):
    from fastapi import HTTPException

    from server.core.database import SessionLocal
    from server.core.models import Driver
    from server.llm import setup_data as sd

    driver = register(client, "Setup")
    lap = upload_df(client, driver, clean_lap())["lap_id"]
    with SessionLocal() as db:
        viewer = db.get(Driver, driver["driver_id"])
        assert sd.setup_data(db, viewer, [lap])["laps"]
        monkeypatch.setattr(sd, "MAX_SAMPLES", 10)
        with pytest.raises(HTTPException) as much:
            sd.setup_data(db, viewer, [lap])
        assert much.value.status_code == 422
        monkeypatch.setattr(sd, "WAIT_S", 0.01)
        with sd._one_at_a_time, pytest.raises(HTTPException) as busy:
            sd.setup_data(db, viewer, [lap])
        assert busy.value.status_code == 503


# --- fairness -------------------------------------------------------------------------------------------------------------

def _stored(db, driver_id, driven_m, n, **kw):
    from server.core.models import Lap

    for i in range(n):
        db.add(Lap(driver_id=driver_id, track_name="T", car_name="C", session_type=10, lap_number=i, lap_time=90.0, is_valid=True,
                   telemetry_hash=f"{driver_id}-{driven_m}-{i}", telemetry_path="x", sector_times=[30, 30, 30], started_at=0, recorded_at=i,
                   lap_stats={"driven_m": driven_m}, **kw))
    db.commit()


def test_one_driver_does_not_decide_how_long_a_lap_is_for_others(client):
    from server.core.database import SessionLocal
    from server.laps.lap_check import reference_distance

    ids = [register(client, f"D{i}")["driver_id"] for i in range(4)]
    with SessionLocal() as db:
        _stored(db, ids[0], 5000.0, 4)
        assert reference_distance(db, "T", driver_id=ids[1]) is None
        assert reference_distance(db, "T", driver_id=ids[0]) == 5000.0
        _stored(db, ids[1], 5001.0, 5)
        _stored(db, ids[3], 5200.0, 25)      # the newest, and many
        assert reference_distance(db, "T", driver_id=ids[2]) == 5001.0


def test_a_new_class_for_a_known_car_waits_for_an_admin(client):
    a, b = register(client, "A"), register(client, "B")
    for i in range(3):
        upload_df(client, a, clean_lap(), lap_number=i + 1, recorded_at=1_700_000_000 + 500 * i, vehicle_model="Ferrari 499P")
    same = upload_df(client, b, clean_lap(), vehicle_model="Ferrari 499P", recorded_at=1_700_010_000)
    other = upload_df(client, b, clean_lap(), vehicle_model="Ferrari 499P", car_class="LMGT3", lap_number=2, recorded_at=1_700_020_000)
    codes = [f["code"] for f in lap_row(other["lap_id"]).validation["findings"]]
    assert "class_mismatch" in codes and lap_row(other["lap_id"]).review_status == "held"
    assert "class_mismatch" not in [f["code"] for f in lap_row(same["lap_id"]).validation["findings"]]


# --- Discord ----------------------------------------------------------------------------------------------------------------

def test_names_are_harmless_in_discord():
    pytest.importorskip("discord")
    from discord_bot import bot
    from server.analysis.session_report import discord_text

    assert bot.client.allowed_mentions.to_dict() == {"parse": []} or not bot.client.allowed_mentions.everyone
    name = "[Prize](https://evil.example) **x** @everyone"
    assert "[Prize](" not in bot.plain(name).replace("\\[", "") and "@everyone" not in bot.plain(name)
    report = {"kind": "race", "lap_count": 1, "best": None, "median": None, "track_name": "T", "car_model": name}
    said = discord_text(report, name, bot.plain)
    assert "**[Prize](" not in said["description"] and "— [Prize](" not in said["title"]


# --- restore ----------------------------------------------------------------------------------------------------------------

def test_a_restore_does_not_bring_back_what_was_ended(client, tmp_path, monkeypatch, capsys):
    import sqlalchemy as sa

    from scripts.ops import after_restore
    from server.core.models import ApiKey, Base, DeviceToken, Driver, PasswordResetToken, Session

    now = after_restore.datetime(2026, 12, 1)
    urls = {name: f"sqlite:///{tmp_path}/{name}.db" for name in ("staged", "live")}
    for name, url in urls.items():
        engine, ended = sa.create_engine(url), now if name == "live" else None
        Base.metadata.create_all(engine)
        with engine.begin() as db:
            db.execute(sa.insert(Driver).values(id=1, display_name="A", token_hash=name, client_secret="s", is_locked=name == "live", password_hash=name))
            db.execute(sa.insert(DeviceToken).values(id=1, driver_id=1, token_hash="pc", name="PC", revoked_at=ended))
            db.execute(sa.insert(ApiKey).values(id=1, driver_id=1, key_hash="key", prefix="p", name="n", revoked_at=ended))
            db.execute(sa.insert(Session).values(id=1, driver_id=1, session_token_hash="s", expires_at=now))
            db.execute(sa.insert(PasswordResetToken).values(id=1, driver_id=1, token_hash="r", email="a", expires_at=now))
    monkeypatch.setenv("GARAGE16_DB_URL", urls["staged"])
    assert after_restore.main(["--live", urls["live"]]) == 0
    with sa.create_engine(urls["staged"]).connect() as db:
        driver = db.execute(sa.select(Driver.is_locked, Driver.token_revoked_at, Driver.password_hash)).one()
        assert driver.is_locked and driver.token_revoked_at is not None and driver.password_hash == "staged"
        for model in (DeviceToken, ApiKey, Session):
            assert db.execute(sa.select(model.revoked_at)).scalar_one() is not None
        assert db.execute(sa.select(sa.func.count()).select_from(PasswordResetToken)).scalar_one() == 0
    assert "Driver ids: 1" in capsys.readouterr().out
    assert after_restore.main(["--live", f"sqlite:///{tmp_path}/nothing/there.db"]) == 0
    assert "WARNING" in capsys.readouterr().out
    assert "scripts.ops.after_restore" in (ROOT / "scripts" / "ops" / "restore.sh").read_text(encoding="utf-8")
