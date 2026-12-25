"""V1.1 block E: the reference times of Ohne Speed — reading, checking, storing, the endpoint. No network."""
from __future__ import annotations

import io
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from server.core.database import SessionLocal
from server.core.models import ReferenceTime
from server.references import ohne_speed as os_ref
from tests.helpers.ohne_speed_sheet import CLASSES, TRACKS, find, is_data, line, table, text

NOW = datetime(2026, 12, 24, 12, 0)


@pytest.fixture()
def db(client):
    with SessionLocal() as session:
        yield session


def _stored(db):
    found = {(r.car_class, r.track_key): (r.hotlap, tuple(r.pace), r.patch, r.fetched_at) for r in db.execute(select(ReferenceTime)).scalars()}
    db.rollback()
    return found


def _load(db, rows=None, now=NOW):
    return os_ref.refresh(db, lambda: text(rows or table()), now)


@pytest.mark.parametrize("track, car_class, best, percent", [
    ("Autodromo Nazionale Monza", "Hypercar", 95.956, 101.8),
    ("Autodromo Enzo e Dino Ferrari", "LMP2 ELMS", 91.571, 101.7),
    ("Bahrain International Circuit", "Hypercar", 107.343, 102.6),
])
def test_the_three_examples_of_the_brief(client, db, track, car_class, best, percent):
    assert _load(db)["ok"] is True
    answer = client.get("/api/v1/public/reference-times", params={"track_name": track, "car_class": car_class})
    assert answer.status_code == 200
    [ref] = answer.json()["references"]
    assert os_ref.hotlap_percent(best, ref["hotlap"]) == percent


def test_the_answer_names_source_patch_date_and_levels(client, db):
    rows = table()
    find(rows, "GTE", "Monza")[:] = line("Monza", "GTE", 107.0, calculated=True)
    find(rows, "LMP3", "Monza")[2:4] = "N/A", "calculated:1:42.00"
    _load(db, rows)
    body = client.get("/api/v1/public/reference-times", params={"track_name": "Autodromo Nazionale Monza"}).json()
    assert body["source"]["name"] == "Ohne Speed" and body["source"]["url"].startswith("https://docs.google.com/")
    by_class = {r["car_class"]: r for r in body["references"]}
    assert list(by_class) == ["Hypercar", "LMP2 WEC", "LMP2 ELMS", "LMP3", "GTE", "GT3", "NASCAR"]
    hyper = by_class["Hypercar"]
    assert (hyper["patch"], hyper["as_of"], hyper["calculated"], hyper["track_label"]) == ("1.4+", "2026-12-22", False, "Monza")
    assert [(s["percent"], s["level"]) for s in hyper["race_pace"]] == [
        (100, "Alien"), (101, "Competitive"), (102, "Good"), (103, "Good"), (104, "Midpack"), (105, "Midpack"), (106, "Tail-ender"), (107, "Offline")]
    assert by_class["GTE"]["race_pace"][0]["lap_time"] == 107.53
    assert (by_class["GTE"]["hotlap"], by_class["GTE"]["calculated"], by_class["GTE"]["patch"]) == (None, True, None)
    assert (by_class["LMP3"]["hotlap"], by_class["LMP3"]["calculated"]) == (102.0, True)
    raw = client.get("/api/v1/public/reference-times", params={"track_name": "Autodromo Nazionale Monza", "car_class": "LMGT3"}).json()
    assert [r["car_class"] for r in raw["references"]] == ["GT3"], "LMU's own class name works too"


def test_several_tracks_in_one_request_say_the_same_as_one_by_one(client, db):
    _load(db)
    names = ["Autodromo Nazionale Monza", "Fuji Speedway - Classic", "Nordschleife", "Autodromo Nazionale Monza"]
    url = "/api/v1/public/reference-times"
    many = client.get(url + "/tracks", params={"track_name": names}).json()
    assert [t["track_name"] for t in many["tracks"]] == names[:3]
    for track in many["tracks"]:
        one = client.get(url, params={"track_name": track["track_name"]}).json()
        assert (many["source"], track["references"]) == (one["source"], one["references"])
    assert many["tracks"][0]["references"] and many["tracks"][2]["references"] == []
    assert client.get(url + "/tracks").status_code == 422
    assert client.get(url + "/tracks", params={"track_name": ["x"] * 51}).status_code == 422
    assert client.get(url + "/tracks", params={"track_name": ["x" * 201]}).status_code == 422


@pytest.mark.parametrize("raw, key", [
    ("Bahrain International Circuit", "bahrain-wec"), ("Bahrain Paddock Circuit", "bahrain-paddock"), ("Fuji Speedway", "fuji"),
    ("Fuji Speedway - Classic", "fuji-classic"), ("Autodromo Nazionale Monza", "monza"), ("Monza Curva Grande Circuit", "monza-curva-grande"),
    ("Silverstone Grand Prix Circuit - WEC", "silverstone-gp"), ("Silverstone Grand Prix Circuit - WEC/ELMS", "silverstone-gp"),
    ("Silverstone Grand Prix Circuit", "silverstone-gp"), ("Silverstone International Circuit", "silverstone-international"),
    ("Circuit de la Sarthe", "le-mans"), ("Circuit de la Sarthe Mulsanne", "le-mans-mulsanne"), ("Paul Ricard - 1A-V2", "paul-ricard-1a-v2"),
    ("Watkins Glen International", "watkins-glen"), ("Indianapolis Motor Speedway Road Course", "indianapolis"),
    ("Silverstone National Circuit", "silverstone-national"), ("Paul Ricard - ELMS", "paul-ricard-elms"),
    ("Circuit de Spa-Francorchamps", "spa"), ("Autódromo José Carlos Pace", "interlagos"), ("Algarve International Circuit", "portimao"),
    # unclear: no reference
    ("Circuit Paul Ricard", None), ("Paul Ricard 1B", None), ("Silverstone", None), ("Bahrain Something Circuit", None),
    ("Monza Junior", None), ("Fuji Speedway - No Chicane", None), ("Nordschleife", None), ("", None),
])
def test_tracks_are_assigned_by_the_fixed_table_only(raw, key):
    assert os_ref.track_key(raw) == key


def test_an_unclear_track_has_no_reference(client, db):
    rows = table()
    for row in filter(is_data, rows):
        row[1] = {"Fuji (classic)": "Fuji", "Qatar": "Nordschleife"}.get(row[1], row[1])
    sheet = os_ref.parse(text(rows))
    assert sheet.unassigned == ["Fuji", "Nordschleife"] and sheet.untitled_blocks == 0
    _load(db, rows)
    for raw in ("Fuji Speedway - Classic", "Circuit Paul Ricard", "Silverstone", "Nordschleife"):
        answer = client.get("/api/v1/public/reference-times", params={"track_name": raw})
        assert answer.status_code == 200 and answer.json()["references"] == []


def test_every_layout_of_the_sheet_finds_its_own_row(client, db):
    _load(db)
    for raw, label in (("Fuji Speedway", "Fuji (chicane)"), ("Fuji Speedway - Classic", "Fuji (classic)"), ("Paul Ricard - ELMS", "Paul Ricard"),
                       ("Circuit de la Sarthe Mulsanne", "Circuit de la Sarthe (straight)"), ("Monza Curva Grande Circuit", "Monza (curvagrande)"),
                       ("Silverstone Grand Prix Circuit - ELMS", "Silverstone (GP)")):
        body = client.get("/api/v1/public/reference-times", params={"track_name": raw}).json()
        assert [r["track_label"] for r in body["references"]] == [label] * CLASSES, raw


def _without_headings(rows):
    return [[c.replace("%", " percent") for c in r] if r[1] == "Track" else r for r in rows]


def _swapped(rows, both):
    """LMH and LMGT3 change places in the titles (`both`: in the rows too)."""
    names = {"L M H": "L M G T 3", "L M G T 3": "L M H", **({"LMH": "LMGT3", "LMGT3": "LMH"} if both else {})}
    return [[names.get(c, c) for c in r] for r in rows]


def _slow_hotlaps(rows):
    return [[*r[:3], "3:59.00", *r[4:]] if is_data(r) else r for r in rows]


def _descending(rows):
    return [[*r[:4], *r[4:12][::-1], *r[12:]] if is_data(r) else r for r in rows]


@pytest.mark.parametrize("change, reason", [
    (_without_headings, "headings"), (lambda rows: _swapped(rows, True), "slower than GT3"), (lambda rows: _swapped(rows, False), "implausible"), (_slow_hotlaps, "implausible"), (_descending, "implausible"),
    (lambda rows: rows[:43], "class blocks"), (lambda rows: [r for r in rows if r[4] != "L M P 3"], "LMP3"),
    (lambda rows: [["L M H" if c == "G T E" else c for c in r] for r in rows], "two blocks"),
    (lambda rows: [["<html>nothing</html>"]], "headings"),
])
def test_a_changed_or_implausible_sheet_keeps_the_last_good_state(client, db, change, reason, caplog):
    _load(db)
    before = _stored(db)
    assert len(before) == CLASSES * len(TRACKS)
    state = _load(db, change(table()), NOW + timedelta(days=1))
    assert state["ok"] is False and reason in state["error"], state
    assert _stored(db) == before
    assert "The last good state stays" in caplog.text
    shown = client.get("/api/v1/admin/operations", headers={"X-Admin-Token": "test-admin-token"}).json()["references"]
    assert shown["ok"] is False and shown["good_at"] == "2026-12-24T12:00:00" and shown["checked_at"] == "2026-12-25T12:00:00"


def test_a_failed_fetch_keeps_the_last_good_state(db, monkeypatch):
    _load(db)
    before = _stored(db)

    def refused(*_a, **_k):
        raise OSError("no route")
    monkeypatch.setattr(os_ref.urllib.request.OpenerDirector, "open", refused)
    state = os_ref.refresh(db, now=NOW + timedelta(days=1))
    assert state["ok"] is False and state["error"] == "not reachable (OSError)" and _stored(db) == before


def test_the_database_is_free_while_the_download_runs(db):
    from server.core.models import AppSetting

    def slow():
        with SessionLocal() as other:       # an upload meanwhile
            other.add(AppSetting(key="meanwhile", value="1"))
            other.commit()
        return text(table())
    assert os_ref.refresh(db, slow, NOW)["ok"] is True


def test_one_bad_row_keeps_its_old_values_and_a_removed_track_goes(db):
    _load(db)
    rows = table("2026.12.30")
    find(rows, "LMH", "Monza")[3] = "2:34.22"
    find(rows, "LMH", "Spa")[:] = line("Spa", "LMH", 121.5, "1.5+")
    rows.remove(find(rows, "GTE", "Qatar"))
    before = _stored(db)
    assert _load(db, rows, NOW + timedelta(days=1))["skipped"] == 1
    after = _stored(db)
    assert after["Hypercar", "monza"] == before["Hypercar", "monza"], "old values with their old date"
    assert after["Hypercar", "spa"][0] == 121.5 and after["Hypercar", "spa"][2] == "1.5+"
    assert before.keys() - after.keys() == {("GTE", "qatar")}


def test_columns_are_found_by_their_headings():
    moved = [[*r[:2], "Remark" if r[1] == "Track" else "new", *r[2:]] for r in table()]
    assert os_ref.parse(text(moved)).rows == os_ref.parse(text(table())).rows


@pytest.mark.parametrize("gap", [True, False])
def test_a_block_without_a_title_never_slips_into_the_class_above(gap):
    rows = table()
    at = next(i for i, r in enumerate(rows) if r[4] == "L M P 2   E L M S")
    if gap:
        rows[at][4] = ""
    else:
        del rows[at - 1:at + 4]         # no gap, no headings: straight below LMP3
    sheet, whole = os_ref.parse(text(rows)), os_ref.parse(text(table()))
    assert sheet.untitled_blocks == 1 and sheet.rows == [r for r in whole.rows if r.car_class != "LMP2 ELMS"]


def test_levels_of_a_stint_median():
    pace = [100.0 + n for n in range(8)]
    level = os_ref.race_pace_level
    assert level(99.0, pace) == {"level": "Alien", "percent": 99.0, "next_level": None, "seconds_to_next": None}
    assert level(101.9, pace) == {"level": "Good", "percent": 101.9, "next_level": "Competitive", "seconds_to_next": 0.9}
    assert level(103.0, pace)["level"] == "Good" and level(103.1, pace)["level"] == "Midpack"
    assert level(105.5, pace) == {"level": "Tail-ender", "percent": 105.5, "next_level": "Midpack", "seconds_to_next": 0.5}
    assert level(112.0, pace) == {"level": "Offline", "percent": 112.0, "next_level": "Tail-ender", "seconds_to_next": 6.0}
    assert level(None, pace) is None and level(100.0, None) is None and level(100.0, pace[:3]) is None
    assert os_ref.hotlap_percent(100.0, None) is None and os_ref.hotlap_percent(None, 90.0) is None


class _Answer(io.BytesIO):
    headers = {"Content-Type": "text/csv"}


def test_fetch_is_bounded_and_stays_with_google(monkeypatch):
    for url in ("http://docs.google.com/x", "https://example.org/x", "https://docs.google.com.example.org/x", "https://evilgoogleusercontent.com/", "file:///etc/passwd"):
        with pytest.raises(os_ref.SheetError):
            os_ref.fetch(url)
        with pytest.raises(os_ref.SheetError):
            os_ref._GoogleOnly().redirect_request(None, None, 302, "", {}, url)
    request = os_ref.urllib.request.Request(os_ref.CSV_URL)
    target = "https://doc-08-6g-sheets.googleusercontent.com/pub/x"
    assert os_ref._GoogleOnly().redirect_request(request, None, 302, "", {}, target).full_url == target

    answers = [_Answer("Größe".encode()), _Answer(b"x" * (os_ref.MAX_BYTES + 1)), _Answer(b"<html>")]
    answers[2].headers = {"Content-Type": "text/html"}
    monkeypatch.setattr(os_ref.urllib.request.OpenerDirector, "open", lambda self, req, timeout: answers.pop(0))
    assert os_ref.fetch() == "Größe"
    for reason in ("too large", "not a CSV"):
        with pytest.raises(os_ref.SheetError, match=reason):
            os_ref.fetch()


def test_it_fetches_once_a_day_and_sooner_after_a_failure(db, monkeypatch):
    fetched = []
    monkeypatch.setattr(os_ref, "fetch", lambda: fetched.append(1) or text(table()))
    clock = [NOW]
    monkeypatch.setattr(os_ref, "_now", lambda: clock[0])
    assert os_ref.cycle()["ok"] is True and os_ref.cycle() is None
    clock[0] = NOW + timedelta(hours=23)
    assert os_ref.cycle() is None
    clock[0] = NOW + timedelta(hours=24)
    monkeypatch.setattr(os_ref, "fetch", lambda: "broken")
    assert os_ref.cycle()["ok"] is False and os_ref.cycle() is None
    clock[0] += timedelta(hours=6)
    assert os_ref.cycle()["ok"] is False and len(fetched) == 1


def test_the_switch(monkeypatch):
    assert os_ref.enabled() is False, "the test suite never fetches"
    monkeypatch.delenv("GARAGE16_REFERENCE_TIMES")
    assert os_ref.enabled() is True


@pytest.mark.parametrize("value, runs", [("1", True), ("0", False)])
def test_the_server_starts_the_task_unless_it_is_off(client, monkeypatch, value, runs):
    from fastapi.testclient import TestClient

    from server.main import app
    from server.ops import background

    given = {}
    monkeypatch.setenv("GARAGE16_BACKGROUND_TASKS", "1")
    monkeypatch.setenv("GARAGE16_REFERENCE_TIMES", value)
    monkeypatch.setattr(background.BackgroundTasks, "start", lambda self, **jobs: given.update(jobs))
    with TestClient(app):
        pass
    assert given["references"] is (os_ref.cycle if runs else None)
    root = os_ref.__file__.rsplit("/server/", 1)[0]
    for name in (".env.example", "docker-compose.yml"):
        with open(f"{root}/{name}", encoding="utf-8") as handle:
            assert "GARAGE16_REFERENCE_TIMES" in handle.read()


def test_the_loop_runs_the_round(monkeypatch):
    import asyncio

    from server.ops import background

    monkeypatch.setattr(background, "REFERENCES_FIRST_S", 0.01)
    calls = []

    async def go():
        tasks = background.BackgroundTasks()
        tasks.start(release=lambda stop: None, prewarm=lambda stop: None, references=lambda stop: calls.append(1))
        for _ in range(200):
            if calls:
                break
            await asyncio.sleep(0.01)
        await tasks.shutdown()
    asyncio.run(go())
    assert calls == [1]
