"""V1.0.5 WP-F: the dashboard's sessions (/dashboard/sessions), the session report and its manual share
to the team's Discord channel (outbox = AppSetting "sr:<driver>:<team>:<key lap>", posted by the bot)."""

from __future__ import annotations

import asyncio

import pytest

from server.core.database import SessionLocal
from server.core.models import AppSetting, DiscordChannel, Lap
from tests.helpers.v093 import headers, register

T0 = 1_700_000_000
COMBO = ("Le Mans", "397_25_499P")


def add_lap(driver_id, n, lap_time, *, at, track="Le Mans", car="397_25_499P", session_type=10, valid=True, sectors="auto"):
    if sectors == "auto":
        sectors = [lap_time * 0.3, lap_time * 0.3, lap_time * 0.4]
    with SessionLocal() as db:
        lap = Lap(driver_id=driver_id, track_name=track, car_name=f"{car} livery", car_model=car, car_class="Hypercar",
                  session_type=session_type, lap_number=n, lap_time=lap_time, sector_times=sectors,
                  is_valid=valid, client_claimed_valid=True, started_at=0.0, recorded_at=at,
                  telemetry_hash=f"h{driver_id}-{at}-{n}-{lap_time}", telemetry_path="x")
        db.add(lap)
        db.commit()
        return lap.id


def drive(driver_id, times, *, start, **kw):
    return [add_lap(driver_id, i + 1, t, at=start + 100 * i, **kw) for i, t in enumerate(times)]


def test_one_row_per_session_cut_like_the_stint_analyzer(client):
    me = register(client, "Sess Driver")
    d = me["driver_id"]
    a = drive(d, [92.0, 91.0, 91.5], start=T0)
    b = drive(d, [90.0, 90.4], start=T0 + 7200)                                  # pause > 15 min: new session
    c = drive(d, [100.0], start=T0 + 20000, track="Monza")
    body = client.get("/api/v1/dashboard/sessions", headers=headers(me)).json()
    assert body["total"] == 3
    assert [s["key_lap_id"] for s in body["sessions"]] == [c[-1], b[-1], a[-1]]
    first = body["sessions"][2]
    assert first["lap_count"] == 3 and first["best"] == 91.0 and first["best_lap_id"] == a[1] and first["median"] == 91.5
    assert first["kind"] == "race" and [lap["id"] for lap in first["laps"]] == a
    # the Stint Analyzer cuts the same session
    stint = client.get("/telemetry/analysis/stints/session", params={"lap_id": a[0]}, headers=headers(me)).json()
    assert [lap["id"] for lap in stint["laps"]] == a


def test_paging_and_other_drivers_laps_are_not_listed(client):
    me, other = register(client, "Pager"), register(client, "Other One")
    for i in range(4):
        drive(me["driver_id"], [90.0], start=T0 + 10_000 * i)
    drive(other["driver_id"], [80.0], start=T0)
    page = client.get("/api/v1/dashboard/sessions", params={"limit": 2, "offset": 2}, headers=headers(me)).json()
    assert page["total"] == 4 and len(page["sessions"]) == 2 and page["offset"] == 2
    assert "report" not in page
    first = client.get("/api/v1/dashboard/sessions", headers=headers(me)).json()
    assert first["report"]["key_lap_id"] == first["sessions"][0]["key_lap_id"] and first["share"] == {"teams": [], "shared": []}
    assert client.get("/api/v1/dashboard/sessions").status_code in (401, 403)


def test_invalid_laps_do_not_count_for_best_and_a_session_without_valid_lap_has_no_best(client):
    me = register(client, "Invalid Only")
    drive(me["driver_id"], [90.0, 89.0], start=T0, valid=False)
    s = client.get("/api/v1/dashboard/sessions", headers=headers(me)).json()["sessions"][0]
    assert s["best"] is None and s["median"] is None and s["valid_count"] == 0 and s["lap_count"] == 2


def test_report_new_personal_best_gap_and_sectors(client):
    me = register(client, "Reporter")
    d = me["driver_id"]
    drive(d, [92.0, 91.0], start=T0)                                          # earlier session, PB 91.0
    last = drive(d, [91.6, 91.2, 91.4], start=T0 + 7200)                      # slower than the PB
    rep = client.get("/api/v1/dashboard/session-report", headers=headers(me)).json()["report"]
    assert rep["key_lap_id"] == last[-1] and rep["lap_count"] == 3
    assert rep["best"] == 91.2 and rep["prior_best"] == 91.0 and rep["gap_to_pb"] == 0.2 and rep["new_pb"] is False
    assert rep["median"] == 91.4 and rep["improvement"] is None and rep["first_time"] is False
    # sector 1 = 30 % of the lap: 91.2 vs 91.0 -> +0.06; sector 3 = 40 %: +0.08 -> closest is sector 1
    assert rep["strongest_sector"]["sector"] == 1 and rep["strongest_sector"]["delta"] == pytest.approx(0.06, abs=1e-3)
    # faster than ever: new personal best
    drive(d, [90.5, 91.0], start=T0 + 20000)
    rep = client.get("/api/v1/dashboard/session-report", headers=headers(me)).json()["report"]
    assert rep["new_pb"] is True and rep["best"] == 90.5 and rep["improvement"] == 0.5 and rep["gap_to_pb"] == 0.0


def test_report_first_time_on_a_combination_and_missing_sector_times(client):
    me = register(client, "Fresh")
    drive(me["driver_id"], [95.0, 94.0], start=T0, sectors=None)             # sector times null (V1.0.5)
    rep = client.get("/api/v1/dashboard/session-report", headers=headers(me)).json()["report"]
    assert rep["first_time"] is True and rep["prior_best"] is None and rep["gap_to_pb"] is None
    assert rep["sectors"] == [] and rep["strongest_sector"] is None
    assert client.get("/api/v1/dashboard/session-report", headers=headers(register(client, "Nobody"))).json()["report"] is None


def _team_with_channel(client, owner, channel="555"):
    team = client.post("/teams", json={"name": "Share Team"}, headers=headers(owner))
    assert team.status_code in (200, 201), team.text
    team_id = team.json()["id"]
    if channel:
        with SessionLocal() as db:
            db.add(DiscordChannel(team_id=team_id, guild_id="g", channel_id=channel, registered_by="1"))
            db.commit()
    return team_id


def test_share_needs_a_team_with_a_discord_channel_and_works_once(client):
    me = register(client, "Sharer")
    ids = drive(me["driver_id"], [91.0, 90.0], start=T0)
    rep = client.get("/api/v1/dashboard/session-report", headers=headers(me)).json()
    assert rep["share"]["teams"] == []
    assert client.post("/api/v1/dashboard/session-report/share", json={"key_lap_id": ids[-1]}, headers=headers(me)).status_code == 409
    team_id = _team_with_channel(client, me)
    rep = client.get("/api/v1/dashboard/session-report", headers=headers(me)).json()
    assert [t["id"] for t in rep["share"]["teams"]] == [team_id] and rep["share"]["shared"] == []
    ok = client.post("/api/v1/dashboard/session-report/share", json={"key_lap_id": ids[-1]}, headers=headers(me))
    assert ok.status_code == 200 and ok.json()["queued"] == [team_id]
    again = client.post("/api/v1/dashboard/session-report/share", json={"key_lap_id": ids[-1]}, headers=headers(me))
    assert again.status_code == 409                                              # same report not twice
    rep = client.get("/api/v1/dashboard/session-report", headers=headers(me)).json()
    assert rep["share"]["shared"] == [team_id]
    with SessionLocal() as db:
        assert db.get(AppSetting, f"sr:{me['driver_id']}:{team_id}:{ids[-1]}").value.startswith("pending")


def test_share_is_refused_for_foreign_sessions_and_rate_limited(client):
    me, other = register(client, "Mine"), register(client, "Theirs")
    mine = drive(me["driver_id"], [90.0], start=T0)
    theirs = drive(other["driver_id"], [90.0], start=T0)
    _team_with_channel(client, me)
    assert client.post("/api/v1/dashboard/session-report/share", json={"key_lap_id": theirs[-1]}, headers=headers(me)).status_code == 404
    keys = []
    for i in range(6):
        k = drive(me["driver_id"], [90.0], start=T0 + 20_000 * (i + 1))[-1]
        keys.append(client.post("/api/v1/dashboard/session-report/share", json={"key_lap_id": k}, headers=headers(me)).status_code)
    assert keys == [200] * 5 + [429]
    assert mine


# ------------------------------------------------------------------ the bot

discord = pytest.importorskip("discord")


class FakeChannel:
    def __init__(self):
        self.sent = []

    async def send(self, embed=None):
        self.sent.append(embed.title + " | " + embed.description)


class FakeClient:
    def __init__(self, channels):
        self.channels = channels

    def get_channel(self, channel_id):
        return self.channels.get(str(channel_id))


def test_the_bot_posts_a_shared_report_once_and_never_an_unshared_one(client, monkeypatch):
    import discord_bot.bot as bot

    bot._sr_done.clear()
    me = register(client, "Poster")
    ids = drive(me["driver_id"], [91.0, 90.0, 90.6], start=T0)
    team_id = _team_with_channel(client, me)
    channel = FakeChannel()
    monkeypatch.setattr(bot, "client", FakeClient({"555": channel}))
    asyncio.run(bot._post_session_reports())
    assert channel.sent == []                                                    # nothing without a request
    assert client.post("/api/v1/dashboard/session-report/share", json={"key_lap_id": ids[-1]}, headers=headers(me)).status_code == 200
    for _ in range(3):
        asyncio.run(bot._post_session_reports())
    assert len(channel.sent) == 1
    assert "Poster" in channel.sent[0] and "1:30.000" in channel.sent[0] and "3 laps" in channel.sent[0]
    with SessionLocal() as db:
        assert db.get(AppSetting, f"sr:{me['driver_id']}:{team_id}:{ids[-1]}").value.startswith("sent")


def test_a_lap_held_for_review_is_no_new_personal_best_in_the_report():
    """Review finding K5: the session's fastest lap waits for the track-limits review (held) — the report
    (and so the Discord post) must not call it a new personal best."""
    from server.analysis.session_report import build_report, sessions_of

    def lap(i, t, rec, official=True):
        return {"id": i, "lap_number": i, "lap_time": t, "is_valid": True, "recorded_at": rec, "session_type": 1,
                "track_name": "Imola", "car_model": "Oreca 07", "sector_times": None, "stats": None, "official": official}

    old = [lap(1, 92.0, 1000.0), lap(2, 91.8, 1100.0)]
    new = [lap(3, 91.5, 90000.0, official=False), lap(4, 91.9, 90100.0)]
    laps = old + new
    session = [s for s in sessions_of(laps) if s["laps"][0]["id"] == 3][0]
    report = build_report(session, laps)
    assert report["new_pb"] is False
    # once it counts, it is one
    laps[2]["official"] = True
    assert build_report(session, laps)["new_pb"] is True
