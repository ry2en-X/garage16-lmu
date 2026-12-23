"""V1.0.9: the record window, its setting, the question for other drivers' records and the counted torn reads."""

from __future__ import annotations

import ctypes
import json
import queue
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from client import config, diagnostics, record_news, review_news
from client.gui import windows
from client.gui.status import LapResult, Record, ServerVerdict, best_hint
from client.telemetry import reader as reader_module
from client.telemetry.reader import LMUSharedMemoryReader
from tests.client.test_client_load import _reader
from tests.client.test_v106_status import _shared_memory
from tests.client.test_v106_wp8_window import run_window

ANSWER = {"until": "U1", "total": 5, "records": [
    {"lap_id": 9, "driver_name": "Max", "track_name": "Autodromo Nazionale Monza", "car_model": "Ferrari 499P", "lap_time": 95.956, "previous_best": 96.5, "at": "x"},
    {"lap_id": 8, "driver_name": "Kim", "track_name": "Nowhere", "car_model": None, "lap_time": 60.0, "previous_best": None, "at": "x"}]}


# ------------------------------------------------------------------ the settings

@pytest.fixture
def saved(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "client_config.json")

    def write(text):
        config.CONFIG_PATH.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
    return write


def test_the_settings_have_safe_standards_and_ignore_nonsense(saved):
    assert config.minimize_to_tray() is False and config.record_level() == "own"
    for odd in ("{", "[]", {}, {"minimize_to_tray": 1, "record_window": "loud"}, {"minimize_to_tray": "true", "record_window": ["all"]},
                {"minimize_to_tray": None, "record_window": None}):
        saved(odd)
        assert config.minimize_to_tray() is False and config.record_level() == "own", odd
    for level in config.RECORD_LEVELS:
        config.write_setting(config.RECORD_SETTING, level)
        config.write_setting(config.TRAY_SETTING, True)
        assert config.record_level() == level and config.minimize_to_tray() is True
    config.save_config(config.ClientConfig("https://g.example", "t", "s"))
    assert config.minimize_to_tray() is True and config.record_level() == "all", "connecting again keeps them"
    assert {"minimize_to_tray", "record_window"} <= set(diagnostics.SETTINGS)


def test_the_settings_window_shows_and_saves_both(tmp_path):
    (tmp_path / "client_config.json").write_text('{"record_window": "all"}', encoding="utf-8")
    run_window(tmp_path, """
        from client.config import read_setting
        Dialog.run = lambda self: setattr(Dialog, "last", self)
        def find(root, kind): return [w for w in walk(root) if isinstance(w, kind)]
        app = make(); settle(app)
        app.open_settings(); window = Dialog.last.window; settle(app, 100)
        records = find(window, ttk.Combobox)[2]
        assert records.get() == "Also new Garage16 Bests by others" and [str(v) for v in records["values"]] == ["Off", "Only my own bests", "Also new Garage16 Bests by others"]
        records.current(0); records.event_generate("<<ComboboxSelected>>"); assert read_setting("record_window") == "off"
        box = [w for w in find(window, ttk.Checkbutton) if "notification area" in str(w["text"])][0]
        assert not box.instate(["selected"])
        box.invoke(); assert read_setting("minimize_to_tray") is True
        box.invoke(); assert read_setting("minimize_to_tray") is False
        assert not any("not available" in str(w["text"]) for w in find(window, ttk.Label))
        window.destroy()
        class Missing: present = False
        app.tray = Missing(); app.open_settings()
        assert any("Garage16 stays in the taskbar" in str(w["text"]) for w in find(Dialog.last.window, ttk.Label))
        print("WINDOW-OK")
    """)


# ------------------------------------------------------------------ what counts as a record

def test_the_hint_carries_the_record_as_numbers():
    lap = LapResult(95.0, True, lap_number=3, best_time=95.5, delta=-0.5, track="Monza", car="Ferrari 499P")
    cases = {(True, True, True): Record("garage16", 95.0, "Monza", "Ferrari 499P"), (True, True, False): Record("personal", 95.0, "Monza", "Ferrari 499P", gain=0.5),
             (None, None, None): Record("this_pc", 95.0, "Monza", "Ferrari 499P", gain=0.5)}
    for verdict, record in cases.items():
        assert best_hint(lap, ServerVerdict(*verdict))[0].record == record
    news = [review_news.Decision(9, True, 5, "Monza", 95.0, True, True), review_news.Decision(8, True, 6, "Spa", 90.0, False, True)]
    assert review_news.best_hint(news)[0].record == Record("garage16", 95.0, "Monza", lap_id=9)
    assert review_news.best_hint(news[1:])[0].record.kind == "personal"


# ------------------------------------------------------------------ other drivers' records

def _get(monkeypatch, answer):
    get = MagicMock(side_effect=answer) if isinstance(answer, Exception) else MagicMock(return_value=answer)
    monkeypatch.setattr(record_news.requests, "get", get)
    return get


def test_the_question_and_its_answer(monkeypatch):
    get = _get(monkeypatch, SimpleNamespace(status_code=200, json=lambda: ANSWER))
    news = record_news.fetch("https://g.example/", "tok", "S")
    assert get.call_args.args == ("https://g.example/api/v1/laps/record-news",) and get.call_args.kwargs["params"] == {"since": "S"}
    assert get.call_args.kwargs["headers"] == {"Authorization": "Bearer tok"} and get.call_args.kwargs["allow_redirects"] is False
    assert (news.until, news.total) == ("U1", 5)
    first, second = news.records
    assert (first.lap_id, first.driver, first.track, first.car) == (9, "Max", "Autodromo Nazionale Monza", "Ferrari 499P") and first.gain == pytest.approx(0.544)
    assert second.gain is None and second.car == ""
    assert record_news.lines(news) == [
        (record_news.NEW_BEST, ("Max", "Monza", "Ferrari 499P", "1:35.956"), 9), (record_news.NEW_BEST, ("Kim", "Nowhere", "", "1:00.000"), 8),
        (record_news.MORE_BESTS, (3,), None)]
    assert record_news.lines(record_news.RecordNews("U")) == []


@pytest.mark.parametrize("answer", [
    SimpleNamespace(status_code=404), SimpleNamespace(status_code=429), SimpleNamespace(status_code=200, json=MagicMock(side_effect=ValueError)),
    SimpleNamespace(status_code=200, json=lambda: []), SimpleNamespace(status_code=200, json=lambda: {"until": "U", "total": 1, "records": [{}]}),
    SimpleNamespace(status_code=200, json=lambda: {"until": "U", "total": "x", "records": []}), requests.ConnectionError("gone")])
def test_an_older_server_and_odd_answers_say_nothing(monkeypatch, answer):
    _get(monkeypatch, answer)
    assert record_news.fetch("https://g.example", "tok", None) is None


def _upload_loop(monkeypatch, settings, answers, level, rounds):
    import client.main as main

    class Stop(BaseException):
        pass
    asked, updates, naps = [], [], []
    monkeypatch.setattr(main.review_news, "fetch", lambda *_a: None)
    monkeypatch.setattr(main.record_news, "fetch", lambda url, token, since: asked.append(since) or answers.pop(0))
    monkeypatch.setattr(main, "record_level", lambda: level[0])
    monkeypatch.setattr(main, "read_setting", lambda key, default=None: settings.get(key, default))
    monkeypatch.setattr(main, "write_setting", settings.__setitem__)
    monkeypatch.setattr(main, "SERVER_CHECK_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(main, "run_server_check", lambda config, version: SimpleNamespace(
        reachable=True, log_lines=[], notices=[], migrated=False, update_required=False, latency_ms=5, config=config))

    def sleep(_s):
        naps.append(1)
        if len(naps) == rounds:
            raise Stop
    monkeypatch.setattr(main.time, "sleep", sleep)
    recorder = SimpleNamespace(pending_uploads=lambda: [], cleanup_uploaded=lambda d: [], free_bytes=lambda: None)
    with pytest.raises(Stop):
        main.uploader_loop(SimpleNamespace(push=updates.append), recorder, SimpleNamespace(api_url="https://g.example", auth_token="t", client_secret="s"), queue.Queue())
    return asked, updates


def test_the_server_is_asked_only_when_the_driver_wants_to_know(monkeypatch):
    for level in ("off", "own"):
        settings = {"record_news_until": "long ago"}
        asked, updates = _upload_loop(monkeypatch, settings, [], [level], 2)
        assert asked == [] and settings["record_news_until"] is None and not any(u.records for u in updates), "switched on later it starts then"


def test_records_are_told_once_and_the_time_is_remembered(monkeypatch, caplog):
    caplog.set_level("INFO")
    settings = {}
    record = Record("garage16", 95.956, "Autodromo Nazionale Monza", "Ferrari 499P", 9, "Max", 0.5)
    news = [record_news.RecordNews("U0"), record_news.RecordNews("U1", 1, (record,)), None]
    asked, updates = _upload_loop(monkeypatch, settings, news, ["all"], 3)
    assert asked == [None, "U0", "U1"] and settings["record_news_until"] == "U1", "no answer: the same question again next time"
    (line,) = [u for u in updates if u.log_line == record_news.NEW_BEST]
    assert line.log_key == line.upload_key == "record-9" and line.server_lap_id == 9, "a click on the line opens the lap"
    assert [(u.records, u.records_total) for u in updates if u.records] == [((record,), 1)]
    assert "other drivers: 1" in caplog.text and "Max" not in caplog.text, "the log goes into the diagnostics file: no names of others"


# ------------------------------------------------------------------ the window itself

POPUP = """
        from client.gui.status import Record
        from client.gui import record_popup
        opened = []
        def texts(popup): return [str(w["text"]) for w in walk(popup.window) if isinstance(w, ttk.Label) and str(w["text"])]
        def press(popup, text):
            [w for w in walk(popup.window) if isinstance(w, ttk.Label) and str(w["text"]).startswith(text)][0].event_generate("<ButtonRelease-1>")
        def other(n, lap_id, name="Max"): return Record("garage16", 95.0 + n, "Monza", "Ferrari 499P", lap_id, name, 0.25)
        app = GarageApp(on_open_analysis=lambda *a, **k: opened.append(a)); settle(app)
        popup = app.record_popup
"""


def test_an_own_record_opens_the_window_and_a_click_the_lap(tmp_path):
    run_window(tmp_path, POPUP + """
        best = LapResult(208.412, True, key="b.json", lap_number=4, best_time=208.9, delta=-0.488, track="Circuit de la Sarthe", car="Ferrari 499P")
        saved(app, "b.json", best)
        app._apply(StatusUpdate(log_only=True, upload_key="b.json", upload_state="uploaded", server_lap_id=77, server_valid=True, personal_best=True, garage16_best=False))
        settle(app, 100)
        assert texts(popup) == ["New personal best", "×", "3:28.412", "0.488 s faster than before", "Le Mans · Ferrari 499P"], texts(popup)
        assert shown(app)[0][0] == "best", "the hint in the main window stays"
        window = popup.window
        assert window.overrideredirect() and window.attributes("-topmost") and window.focus_displayof() is not window
        right, bottom = window.winfo_rootx() + window.winfo_width(), window.winfo_rooty() + window.winfo_height()
        assert (right, bottom) == (1600 - popup._px(16), 1400 - popup._px(16)), (right, bottom)
        press(popup, "Le Mans"); assert opened == [(77,)] and not popup.visible
        from client import review_news
        app._clear_best()
        app._apply(StatusUpdate(log_only=True, best=review_news.best_hint([review_news.Decision(5, True, 9, "Spa", 130.0, True, True)]))); settle(app, 50)
        assert texts(popup)[0] == "New Garage16 Best" and "Spa" in texts(popup); press(popup, "×"); assert opened == [(77,)] and not popup.visible
        app._clear_best()
        app._apply(StatusUpdate(log_only=True, best=(Notice("best", "without numbers", kind="best"), (0, 1.0)))); assert not popup.visible
        popup.show_own(Record("personal", 90.0)); press(popup, "New"); assert opened == [(77,)] and not popup.visible, "no lap to open: it only closes"
        print("WINDOW-OK")
    """)


def test_the_setting_decides_which_records_are_told(tmp_path):
    run_window(tmp_path, POPUP + """
        import json, pathlib, os
        settings = pathlib.Path(os.environ["GARAGE16_CONFIG_DIR"]) / "client_config.json"
        note = lambda: Notice("best", "x", kind="best", record=Record("personal", 90.0))
        for level, own, others in (("off", False, False), ("own", True, False), ("all", True, True)):
            settings.write_text(json.dumps({"record_window": level}))
            app._state.best = None
            app._apply(StatusUpdate(log_only=True, best=(note(), (0, 1.0)))); assert popup.visible is own, level
            assert app._state.best is not None, "the hint in the window does not depend on it"
            popup.destroy()
            app._apply(StatusUpdate(log_only=True, records=(other(0, 1),), records_total=1)); assert popup.visible is others, level
            popup.destroy()
        print("WINDOW-OK")
    """)


def test_several_records_of_others_are_one_window_that_waits_for_the_drivers_own(tmp_path):
    run_window(tmp_path, POPUP + """
        popup.show_others((), 0); assert not popup.visible
        popup.show_own(Record("personal", 90.0, "Spa", "Porsche 963", 1))
        popup.show_others((other(0, 11), other(1, 12)), 2); popup.show_others((other(2, 13), other(3, 14, "Kim")), 7)
        assert texts(popup)[0] == "New personal best"
        popup._time_is_up(); settle(app, 50)
        got = texts(popup)
        assert got[0] == "9 new Garage16 Bests" and got[-1] == "+6 more" and got.count("Max") == 2 and "Kim" in got, got
        press(popup, "1:37"); assert opened == [(13,)] and not popup.visible, "in a list each line opens its own lap"
        popup.show_others((other(0, 11), other(1, 12)), 2); press(popup, "2 new"); assert opened[-1] == (11,)
        popup.show_others((other(0, 11),)); assert texts(popup)[:2] == ["New Garage16 Best", "×"] and "Max" in texts(popup)
        popup.show_own(Record("personal", 90.0, lap_id=1)); assert texts(popup)[0] == "New personal best", "the own record does not wait"
        popup.close(); assert not popup.visible
        print("WINDOW-OK")
    """)


def test_it_closes_by_itself_but_not_under_the_mouse(tmp_path):
    run_window(tmp_path, POPUP + """
        record_popup.SHOWN_MS = record_popup.MOUSE_OVER_MS = 100
        popup.show_own(Record("personal", 90.0, lap_id=1)); assert popup.visible
        settle(app, 300); assert not popup.visible
        popup.show_own(Record("personal", 90.0, lap_id=1)); window = popup.window; settle(app, 40)
        window.event_generate("<Motion>", x=20, y=20, warp=True); settle(app, 400)
        assert popup.visible, "the driver is reading"
        window.event_generate("<Motion>", x=-300, y=-300, warp=True); settle(app, 400)
        assert not popup.visible
        popup.show_own(Record("personal", 90.0)); popup.window.destroy(); settle(app, 300); assert not popup.visible
        print("WINDOW-OK")
    """)


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0])
def test_it_has_the_scaling_of_the_main_screen_and_stays_in_the_work_area(tmp_path, scale):
    run_window(tmp_path, POPUP + f"""
        from client.gui import placement, windows
        windows.scale_of_main_screen = lambda: {scale}
        placement.screens_of = lambda root: [(100, 50, 1100, 700), (1100, 0, 1600, 1400)]
        before = app.theme.scale, app.theme.font("G16Body").cget("size")
        popup.show_others(tuple(other(n, n, "A very long name that does not fit into one line at all, never ever") for n in range(5)), 5); settle(app, 50)
        window = popup.window
        assert window.winfo_width() == round(332 * {scale})
        assert window.winfo_rootx() + window.winfo_width() == 1100 - round(16 * {scale}) and window.winfo_rooty() + window.winfo_height() == 700 - round(16 * {scale})
        for label in walk(window):
            if isinstance(label, ttk.Label):
                assert label.winfo_reqwidth() <= label.winfo_width() and label.winfo_rootx() + label.winfo_width() < window.winfo_rootx() + window.winfo_width(), label["text"]
        assert (app.theme.scale, app.theme.font("G16Body").cget("size")) == before, "the main window keeps its own scaling"
        for mode in ("light", "dark"):
            app.theme.use(mode); settle(app, 50); assert popup.visible
        print("WINDOW-OK")
    """)


def test_an_error_while_drawing_disturbs_nobody(tmp_path):
    run_window(tmp_path, POPUP + """
        import logging; logging.disable(logging.CRITICAL)
        from client.gui import windows
        def broken(_w): raise OSError("no window today")
        windows.show_without_focus = broken
        popup.show_own(Record("personal", 90.0)); assert not popup.visible
        popup.show_own(Record("a kind nobody knows", 90.0)); assert not popup.visible
        app.close(); print("WINDOW-OK")
    """)


# ------------------------------------------------------------------ the Windows calls behind it

class _User32:
    def __init__(self, steals=False):
        self.style, self.active, self.steals, self.positions = 0x40000, 111, steals, []
        self.GetForegroundWindow = MagicMock(side_effect=lambda: self.active)
        self.SetForegroundWindow = MagicMock(side_effect=lambda h: setattr(self, "active", h))
        self.GetWindowLongPtrW = MagicMock(side_effect=lambda h, i: self.style)
        self.SetWindowLongPtrW = MagicMock(side_effect=lambda h, i, v: setattr(self, "style", v))
        self.SetWindowPos = MagicMock(side_effect=lambda *a: self.positions.append(a))


def _popup_window(user, handle=222):
    def deiconify():
        if user.steals:
            user.active = handle
    return SimpleNamespace(deiconify=MagicMock(side_effect=deiconify), update_idletasks=lambda: None, lift=MagicMock(), wm_frame=lambda: hex(handle))


def test_the_window_is_kept_from_becoming_active(monkeypatch):
    user = _User32()
    monkeypatch.setattr(windows, "is_windows", lambda: True)
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: user, raising=False)
    window = _popup_window(user)
    assert windows.show_without_focus(window) is True
    assert user.style == 0x08000080 and user.positions == [(222, -1, 0, 0, 0, 0, 0x73)] and not window.lift.called
    assert user.active == 111 and not user.SetForegroundWindow.called
    user = _User32(steals=True)
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: user, raising=False)
    windows.show_without_focus(_popup_window(user))
    assert user.active == 111, "should Windows make it active after all, the game gets the keyboard back"


def test_without_these_calls_the_window_is_still_shown(monkeypatch):
    window = _popup_window(_User32())
    monkeypatch.setattr(windows, "is_windows", lambda: False)
    assert windows.show_without_focus(window) is False and window.deiconify.called and window.lift.called
    monkeypatch.setattr(windows, "is_windows", lambda: True)
    monkeypatch.setattr(ctypes, "WinDLL", MagicMock(side_effect=OSError), raising=False)
    window = _popup_window(_User32())
    assert windows.show_without_focus(window) is False and window.deiconify.called
    user = _User32()
    user.SetWindowPos.side_effect = OSError
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: user, raising=False)
    assert windows.show_without_focus(_popup_window(user)) is False


def test_the_scaling_of_the_main_screen(monkeypatch):
    assert windows.scale_of_main_screen() is None or sys.platform == "win32"
    answer = {"dpi": 144, "result": 0}

    def dpi_for_monitor(_monitor, kind, across, down):
        assert kind == 0
        across._obj.value = down._obj.value = answer["dpi"]
        return answer["result"]
    dlls = SimpleNamespace(user32=SimpleNamespace(MonitorFromPoint=MagicMock(return_value=5)), shcore=SimpleNamespace(GetDpiForMonitor=MagicMock(side_effect=dpi_for_monitor)))
    monkeypatch.setattr(windows, "is_windows", lambda: True)
    monkeypatch.setattr(ctypes, "windll", dlls, raising=False)
    assert windows.scale_of_main_screen() == 1.5
    answer["dpi"] = 7
    assert windows.scale_of_main_screen() is None
    answer.update(dpi=96, result=1)
    assert windows.scale_of_main_screen() is None
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(), raising=False)
    assert windows.scale_of_main_screen() is None


# ------------------------------------------------------------------ B3: torn reads

def test_torn_reads_are_counted_and_nothing_else_changes(monkeypatch):
    assert LMUSharedMemoryReader().read_stats() == {"reads": 0, "torn": 0, "torn_percent": None}
    reader, real, writes = _reader(_shared_memory()), ctypes.string_at, [0]
    assert reader.read() is not None

    def string_at(address, size):
        data = real(address, size)
        writes[0] += 1
        return data[:-1] + bytes([writes[0] % 256])               # the game writes between any two looks
    monkeypatch.setattr(reader_module.ctypes, "string_at", string_at)
    assert reader.read() is None and reader.read() is None
    monkeypatch.setattr(reader_module.ctypes, "string_at", real)
    assert reader.read() is not None
    assert reader.read_stats() == {"reads": 4, "torn": 2, "torn_percent": 50.0}
    answers = iter([b"a", b"b"])
    reader._view = SimpleNamespace(read_bytes=lambda: next(answers))
    assert reader.read() is None and reader.torn_reads == 3, "the way without an address counts as well"


def test_the_counters_are_in_the_diagnostics_file_and_the_log(tmp_path, monkeypatch, caplog):
    import zipfile

    import client.main as main

    reader = _reader(_shared_memory())
    reader.read()
    reader.torn_reads = 1
    path = diagnostics.make_export(tmp_path, "1.0.9", extra={"shared_memory": reader.read_stats()})
    with zipfile.ZipFile(path) as archive:
        assert json.loads(archive.read("info.json"))["shared_memory"] == {"reads": 1, "torn": 1, "torn_percent": 100.0}

    class Stop(BaseException):
        pass

    def gone():
        raise reader_module.SharedMemoryNotFound("closed")
    reader.open, naps = gone, []

    def sleep(_s):
        naps.append(1)
        if len(naps) == 2:
            raise Stop
    monkeypatch.setattr(main.time, "sleep", sleep)
    monkeypatch.setattr(main.atexit, "register", lambda *a: None)
    with caplog.at_level("INFO"), pytest.raises(Stop):
        main.telemetry_loop(SimpleNamespace(push=lambda u: None), SimpleNamespace(data_dir=tmp_path), reader=reader)
    assert [r.getMessage() for r in caplog.records if "torn" in r.getMessage()] == ["Shared memory so far: 1 reads, 1 torn (100.0 %)"], "once, not every 5 seconds"
