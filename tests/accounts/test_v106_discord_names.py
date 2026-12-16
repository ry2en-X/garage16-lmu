"""V1.0.6 WP-5: suggestions and typed names of the bot's /pb /wr /teambest /leaderboard (no real Discord),
and "Garage16 Best" instead of "World record" in every bot text."""

from __future__ import annotations

import asyncio
import itertools
import time

import pytest

discord = pytest.importorskip("discord")

from server.core.database import SessionLocal  # noqa: E402
from server.core.models import Driver, DiscordChannel, Lap, RecordEvent, Team, TeamMembership  # noqa: E402

_n = itertools.count(1)
SARTHE = "Circuit de la Sarthe"
SILVER_GP = "Silverstone Grand Prix Circuit - WEC/ELMS"
SILVER_NAT = "Silverstone National Circuit"
P963 = "Porsche 963"
P911 = "Porsche 911 RSR"


def _lap(db, driver, track, model, lap_time, *, car_name=None, valid=True, review=None):
    n = next(_n)
    db.add(Lap(driver_id=driver.id, track_name=track, car_name=car_name or f"Team #{n} {model}", car_model=model,
               session_type=10, lap_number=n, lap_time=lap_time, sector_times=[1, 2, 3], is_valid=valid,
               review_status=review, started_at=float(n), recorded_at=n, telemetry_hash=f"h{n}", telemetry_path=f"p{n}"))


@pytest.fixture()
def world(client):
    with SessionLocal() as db:
        anna, ben = Driver(display_name="Anna", token_hash="t1", client_secret="s1"), Driver(display_name="Ben", token_hash="t2", client_secret="s2")
        db.add_all([anna, ben])
        db.commit()
        _lap(db, anna, SARTHE, P963, 200.5)
        _lap(db, ben, SARTHE, P963, 199.25)
        _lap(db, ben, SARTHE, P911, 215.0)
        _lap(db, anna, SILVER_GP, P963, 120.0)
        _lap(db, anna, SILVER_NAT, P963, 80.0)
        _lap(db, anna, SARTHE, "Ferrari 499P", 150.0, valid=False)          # invalid: never offered
        _lap(db, ben, SARTHE, "Cadillac V-Series.R", 150.0, review="held")   # held: not official
        anna.discord_user_id = "42"
        team = Team(name="Crew", invite_code="CREW1234")
        db.add(team)
        db.commit()
        db.add(TeamMembership(team_id=team.id, driver_id=anna.id, role="owner"))
        db.add(TeamMembership(team_id=team.id, driver_id=ben.id, role="member"))
        db.commit()
    import discord_bot.bot as bot

    bot._name_cache.catalog, bot._name_cache.loaded_at = None, 0.0
    yield bot
    bot._name_cache.catalog, bot._name_cache.loaded_at = None, 0.0


class _Resp:
    def __init__(self):
        self.sent = []

    async def send_message(self, content, ephemeral=False):
        self.sent.append((content, ephemeral))


class _I:
    def __init__(self, user_id=42, **namespace):
        self.user = type("U", (), {"id": user_id})()
        self.response = _Resp()
        self.namespace = type("NS", (), namespace)()


def _run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------------------ autocomplete

def test_track_suggestions_use_short_names_and_send_the_raw_track(world):
    choices = _run(world._suggest_tracks(_I(), ""))
    values = {c.value for c in choices}
    assert values == {SARTHE, SILVER_GP, SILVER_NAT}
    shown = {c.value: c.name for c in choices}
    assert shown[SARTHE] != "" and len(choices) <= 25
    assert all(len(c.name) <= 100 and len(c.value) <= 100 for c in choices)
    # a part of a name, any case, finds the track
    assert [c.value for c in _run(world._suggest_tracks(_I(), "SARTHE"))] == [SARTHE]
    assert {c.value for c in _run(world._suggest_tracks(_I(), "silver"))} == {SILVER_GP, SILVER_NAT}
    assert _run(world._suggest_tracks(_I(), "zzzz")) == []


def test_only_laps_the_bot_would_show_are_offered(world):
    cars = {c.value for c in _run(world._suggest_cars(_I(), ""))}
    assert cars == {P963, P911}
    assert "Ferrari 499P" not in cars and "Cadillac V-Series.R" not in cars


def test_car_suggestions_follow_the_chosen_track(world):
    on_silverstone = {c.value for c in _run(world._suggest_cars(_I(track=SILVER_GP), ""))}
    assert on_silverstone == {P963}
    on_sarthe = {c.value for c in _run(world._suggest_cars(_I(track="sarthe"), "porsche"))}
    assert on_sarthe == {P963, P911}
    # a track that fits several (or none) shows every car
    assert {c.value for c in _run(world._suggest_cars(_I(track="silver"), ""))} == {P963, P911}


def test_suggestions_are_capped_at_25(world):
    with SessionLocal() as db:
        d = db.query(Driver).first()
        for i in range(40):
            _lap(db, d, f"Track {i:02d}", f"Car {i:02d}", 100.0 + i)
        db.commit()
    world._name_cache.catalog = None
    assert len(_run(world._suggest_tracks(_I(), ""))) == 25
    assert len(_run(world._suggest_cars(_I(), "car"))) == 25


def test_a_failing_autocomplete_gives_an_empty_list(world, monkeypatch):
    async def boom():
        raise RuntimeError("database gone")

    monkeypatch.setattr(world, "_names", boom)
    assert _run(world._suggest_tracks(_I(), "x")) == []
    assert _run(world._suggest_cars(_I(), "x")) == []


def test_a_slow_database_answers_in_time_with_an_empty_list(world, monkeypatch):
    monkeypatch.setattr(world, "AUTOCOMPLETE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(world, "_load_names", lambda: time.sleep(0.5))
    async def timed():
        started = time.monotonic()
        answer = await world._suggest_tracks(_I(), "x")
        return answer, time.monotonic() - started

    answer, seconds = _run(timed())
    assert answer == [] and seconds < 0.4


def test_the_names_are_cached_between_key_presses(world, monkeypatch):
    calls = []
    real = world._load_names
    monkeypatch.setattr(world, "_load_names", lambda: calls.append(1) or real())
    for text in ("s", "si", "sil"):
        _run(world._suggest_tracks(_I(), text))
    assert len(calls) == 1


# ------------------------------------------------------------------------- typed names / commands

def test_typed_short_names_work_in_every_query_command(world):
    pb = _I()
    _run(world.pb.callback(pb, "sarthe", "PORSCHE 963"))
    assert "199" not in pb.response.sent[0][0] and "3:20.500" in pb.response.sent[0][0]   # Anna's own best

    wr = _I()
    _run(world.wr.callback(wr, "SARTHE", "porsche 963"))
    text = wr.response.sent[0][0]
    assert "Garage16 Best" in text and "World record" not in text and "3:19.250" in text and "Ben" in text

    team = _I()
    _run(world.teambest.callback(team, "sarthe", "963"))
    assert "Crew" in team.response.sent[0][0] and "3:19.250" in team.response.sent[0][0]

    board = _I()
    _run(world.leaderboard.callback(board, "sarthe", "963"))
    assert board.response.sent[0][0].splitlines()[1:] == ["1. Ben — 3:19.250", "2. Anna — 3:20.500"]


def test_the_value_of_a_suggestion_works_as_typed(world):
    pick = _run(world._suggest_tracks(_I(), "silverstone grand"))[0]
    wr = _I()
    _run(world.wr.callback(wr, pick.value, P963))
    assert "2:00.000" in wr.response.sent[0][0]


def test_a_name_that_fits_several_asks_instead_of_guessing(world):
    ambiguous_track = _I()
    _run(world.wr.callback(ambiguous_track, "silver", P963))
    text, ephemeral = ambiguous_track.response.sent[0]
    assert ephemeral is True and "fits several tracks" in text and "Silverstone" in text and "2:00" not in text

    ambiguous_car = _I()
    _run(world.leaderboard.callback(ambiguous_car, "sarthe", "porsche"))
    text, ephemeral = ambiguous_car.response.sent[0]
    assert ephemeral is True and "fits several cars" in text and P911 in text and P963 in text


def test_unknown_names_keep_the_old_answer(world):
    nothing = _I()
    _run(world.wr.callback(nothing, "Nürburgring", "Mazda 787B"))
    assert nothing.response.sent[0] == ("No valid laps for Nürburgring / Mazda 787B yet.", True)


def test_no_valid_laps_is_for_the_asker_only_in_every_command(world):
    """V1.0.6 WP-11 (A9): the /discord page says hints and errors are seen by the asker only."""
    for command in ("pb", "wr", "leaderboard"):
        nothing = _I()
        _run(getattr(world, command).callback(nothing, "Nürburgring", "Mazda 787B"))
        text, ephemeral = nothing.response.sent[0]
        assert "No valid laps" in text and ephemeral is True, command


def test_held_and_invalid_laps_do_not_count(world):
    nothing = _I()
    _run(world.wr.callback(nothing, SARTHE, "Cadillac V-Series.R"))
    assert "No valid laps" in nothing.response.sent[0][0]


def test_a_typed_percent_sign_is_not_a_wildcard(world):
    nothing = _I()
    _run(world.wr.callback(nothing, "%", "%"))
    assert "No valid laps" in nothing.response.sent[0][0]


def test_without_a_readable_catalog_the_typed_text_is_used(world, monkeypatch):
    async def boom():
        raise RuntimeError("no catalog")

    monkeypatch.setattr(world, "_names", boom)
    wr = _I()
    _run(world.wr.callback(wr, SARTHE.lower(), P963.upper()))
    assert "3:19.250" in wr.response.sent[0][0]


def test_the_four_commands_have_autocomplete_on_track_and_car(world):
    commands = {c.name: c for c in world.tree.get_commands()}
    for name in ("pb", "wr", "teambest", "leaderboard"):
        params = {p.name: p for p in commands[name].parameters}
        assert params["track"].autocomplete and params["car"].autocomplete, name


# ------------------------------------------------------------------------------ "Garage16 Best"

def test_texts_say_garage16_best_not_world_record(world):
    import inspect

    source = inspect.getsource(world)
    assert "World Record" not in source and "World record" not in source and "world record" not in source.lower().replace("(not an official world record)", "")
    commands = {c.name: c for c in world.tree.get_commands()}
    assert "Garage16 Best" in commands["wr"].description and "Garage16 Best" in commands["link_global"].description
    assert "world" not in commands["link_global"].description.lower()


def test_the_announcement_title_says_garage16_best(world, monkeypatch):
    monkeypatch.setenv("GARAGE16_DISCORD_DIGEST_S", "0")
    world._delivered.clear()
    class Ch:
        sent = []

        async def send(self, embed=None):
            self.sent.append(embed.title)

    ch = Ch()

    class Cl:
        def get_channel(self, _id):
            return ch

    world.client, original = Cl(), world.client
    try:
        with SessionLocal() as db:
            ben = db.query(Driver).filter_by(display_name="Ben").one()
            lap = db.query(Lap).filter_by(driver_id=ben.id, car_model=P963).first()
            db.add(DiscordChannel(team_id=None, guild_id="1", channel_id="5", registered_by="1"))
            db.add(RecordEvent(driver_id=ben.id, lap_id=lap.id, record_type="WR", track_name=SARTHE, car_name=P963,
                               lap_time=199.25, previous_best=200.5))
            db.commit()
        _run(world._post_pending_events())
    finally:
        world.client = original
    assert Ch.sent and Ch.sent[0].startswith("🌍 Garage16 Best:")
