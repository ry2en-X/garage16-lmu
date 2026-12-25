"""V1.0.7: the admin's later decisions reach the client; the diagnostics file holds nothing private."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from client import diagnostics, review_news
from client.gui.status import ServerStatus
from tests.client.test_v106_wp8_window import run_window


def _answer(body, status=200):
    return MagicMock(status_code=status, json=lambda: body)


def _decision(lap_id=1, decision="clear"):
    return {"lap_id": lap_id, "decision": decision, "at": "x", "lap_number": 5, "track_name": "Autodromo Nazionale Monza", "lap_time": 95.956}


def test_the_question_carries_the_login_and_the_last_look(monkeypatch):
    seen = {}

    def get(url, **kw):
        seen.update(url=url, **kw)
        return _answer({"waiting": 2, "until": "U", "decisions": [_decision()]})
    monkeypatch.setattr(review_news.requests, "get", get)
    news = review_news.fetch("https://g.example/", "tok", "S")
    assert seen["url"] == "https://g.example/api/v1/laps/review-news" and seen["params"] == {"since": "S"}
    assert seen["headers"] == {"Authorization": "Bearer tok"} and seen["allow_redirects"] is False
    assert news.waiting == 2 and news.until == "U" and news.decisions[0].approved


@pytest.mark.parametrize("answer", [_answer({}, 404), _answer({"waiting": 1}), _answer([]), _answer({"waiting": 1, "until": "U", "decisions": [{}]})])
def test_an_older_server_or_nonsense_says_nothing(monkeypatch, answer):
    monkeypatch.setattr(review_news.requests, "get", lambda *a, **k: answer)
    assert review_news.fetch("https://g.example", "tok", None) is None


@pytest.mark.parametrize("problem", [requests.ConnectionError, OSError("no certificate bundle")])
def test_no_network_says_nothing(monkeypatch, problem):
    monkeypatch.setattr(review_news.requests, "get", MagicMock(side_effect=problem))
    assert review_news.fetch("https://g.example", "tok", None) is None


def test_few_decisions_are_named_many_are_counted():
    few = [review_news.Decision(1, True, 5, "Autodromo Nazionale Monza", 95.956), review_news.Decision(2, False, 6, "Nowhere", 60.0)]
    assert review_news.lines(few) == [(review_news.APPROVED, (5, "Monza", "1:35.956"), "good", 1),
                                      (review_news.REFUSED, (6, "Nowhere", "1:00.000"), "warn", 2)]
    many = [review_news.Decision(i, True, i, "Monza", 90.0) for i in range(160)]
    assert review_news.lines(many) == [(review_news.APPROVED_MANY, (160,), "good", None)]
    assert "2 laps under review" in ServerStatus("online", in_review=2).tooltip()
    assert "review" not in ServerStatus("online").tooltip()


def test_the_upload_loop_tells_it_once_and_remembers(monkeypatch, tmp_path):
    import client.main as main

    class Stop(BaseException):
        pass

    settings, news = {"review_news_until": 7}, review_news.ReviewNews(3, "U1", (review_news.Decision(9, True, 5, "Monza", 95.956),))
    asked = []
    monkeypatch.setattr(main.review_news, "fetch", lambda url, token, since: asked.append(since) or (news if len(asked) == 1 else None))
    monkeypatch.setattr(main, "read_setting", lambda key, default=None: settings.get(key, default))
    monkeypatch.setattr(main, "write_setting", settings.__setitem__)
    monkeypatch.setattr(main, "SERVER_CHECK_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(main, "run_server_check", lambda config, version: SimpleNamespace(
        reachable=True, log_lines=[], notices=[], migrated=False, update_required=False, latency_ms=5, config=config))
    naps = []

    def sleep(_s):
        naps.append(1)
        if len(naps) == 2:
            raise Stop
    monkeypatch.setattr(main.time, "sleep", sleep)
    updates = []
    free = [100 * 1024 * 1024]
    monkeypatch.setattr(main, "DISK_CHECK_SECONDS", 0)
    recorder = SimpleNamespace(pending_uploads=lambda: [], cleanup_uploaded=lambda d: [], note_decision=lambda *a: None, free_bytes=lambda: free.pop() if free else 10**12)
    import queue
    with pytest.raises(Stop):
        main.uploader_loop(SimpleNamespace(push=updates.append), recorder, SimpleNamespace(api_url="https://g.example", auth_token="t", client_secret="s"), queue.Queue())
    line, = [u for u in updates if u.log_line == review_news.APPROVED]
    assert line.log_key == line.upload_key == "review-9" and line.server_lap_id == 9, "a click opens the lap"
    assert asked == [None, "U1"], "a setting that is no text is not sent"
    assert [u.server.in_review for u in updates if u.server][-1] == 3
    disk = [u.notices for u in updates if u.notice_group == "disk"]
    assert disk[0][0].args == (100,) and disk[1] == (), "said while the drive is nearly full, gone afterwards"
    assert sum(u.log_line == main.DISK_LOW for u in updates) == 1


# ------------------------------------------------------------------ the diagnostics file

SECRET = "s3cr3t-Value-of-the-Client"
LOG = r"""2026-12-22 [garage16.main] Bearer abc.def token=abcdef "client_secret": "hunter2secret" signature: 00ff
C:\Users\Max Muster\garage16_data\monza\lap_1.json and C:\\Users\\Max\\x and /home/maxl/data and /Users/maxl/x
mail max.muster@example.org from 192.168.178.9 and fe80:0:0:0:1:2:3:4, dpapi:QUJDREVG==
hash 3d338b39926c85e333466315f83464390b43ff0e3ab08503881e49c030edd09f maxpc MAXL s3cr3t-Value-of-the-Client
Upload permanently rejected for lap_1700000000_4_0a1b2c3d.json: HTTP 422 at 19:42:10 after 2 attempts, client 1.0.7
"""


def test_nothing_private_is_left_and_the_useful_part_is():
    text = diagnostics.redact(LOG, ("maxpc", "maxl", SECRET))
    for private in ("abc.def", "abcdef", "hunter2", "00ff", "Muster", "Max\\", "maxl", "MAXL", "example.org", "192.168", "fe80", "QUJD", "3d338b", "maxpc", SECRET):
        assert private not in text, (private, text)
    assert "lap_1700000000_4_0a1b2c3d.json: HTTP 422 at 19:42:10 after 2 attempts, client 1.0.7" in text and "garage16_data" in text


def test_the_file_is_complete(tmp_path, monkeypatch):
    laps = tmp_path / "laps"
    laps.mkdir()
    (laps / "a.json").write_text(json.dumps({"uploaded": True}))
    (laps / "b.json").write_text(json.dumps({"uploaded": False}))
    (laps / "c.json").write_text(json.dumps({"rejected": True, "rejected_reason": f"HTTP 422 {SECRET}"}))
    (laps / "d.json").write_text("[]")
    log = tmp_path / "client.log"
    log.write_text(LOG, encoding="utf-8")
    (tmp_path / "client.log.1").write_text("older", encoding="utf-8")
    monkeypatch.setattr("client.config.log_file_path", lambda: log)
    monkeypatch.setattr("client.config.read_setting", lambda key, default=None: {"theme": "dark", "auth_token": "never"}.get(key, default))
    config = SimpleNamespace(api_url="https://garage16.example/x", auth_token="tok-tok-tok", client_secret=SECRET)
    path = diagnostics.make_export(laps, "1.0.7", config, 5 * 1024 * 1024, {"note": "n"})
    assert path.parent == laps / "_debug"
    with zipfile.ZipFile(path) as archive:
        assert archive.namelist() == ["info.json", "log.txt", "log_1.txt"]
        everything = "".join(archive.read(n).decode() for n in archive.namelist())
        info = json.loads(archive.read("info.json"))
    assert SECRET not in everything and "never" not in everything and "tok-tok" not in everything
    assert info["laps"]["waiting"] == info["laps"]["uploaded"] == info["laps"]["refused"] == info["laps"]["damaged"] == 1
    assert info["settings"]["theme"] == "dark" and info["free_mb"] == 5 and info["server"] == "garage16.example" and info["note"] == "n"


def test_a_missing_log_is_skipped_and_a_full_drive_leaves_no_rest(tmp_path, monkeypatch):
    path = diagnostics.write_export(tmp_path, {}, [Path("/nowhere/x.log")])
    assert zipfile.ZipFile(path).namelist() == ["info.json"]
    path.unlink()
    monkeypatch.setattr(diagnostics.zipfile.ZipFile, "writestr", MagicMock(side_effect=OSError("full")))
    with pytest.raises(OSError):
        diagnostics.write_export(tmp_path, {}, [])
    assert list(tmp_path.iterdir()) == []


def test_a_name_that_cannot_be_asked_for_is_no_problem(monkeypatch):
    monkeypatch.setattr(diagnostics.getpass, "getuser", MagicMock(side_effect=OSError))
    assert SECRET in diagnostics.private_words(SimpleNamespace(auth_token="t", client_secret=SECRET))


def test_the_button_in_the_settings_makes_it(tmp_path):
    run_window(tmp_path, """
        from client.gui import settings_dialog
        import client.opener as opener, pathlib
        opened, answers = [], [pathlib.Path("/x/garage16_diagnose_1.zip"), OSError("full")]
        opener.open_path = lambda p, **k: opened.append(str(p)) or True
        def make_file():
            answer = answers.pop(0)
            if isinstance(answer, Exception): raise answer
            return answer
        app = make(); app.make_diagnostics = make_file; settle(app)
        def every(widget):
            yield widget
            for child in widget.winfo_children(): yield from every(child)
        def text_of(w):
            try: return str(w["text"])
            except Exception: return ""
        seen = []
        def look():
            tops = [w for w in app.root.winfo_children() if w.winfo_class() == "Toplevel" and w is not app.compact.window]
            top = tops[-1]
            press = [w for w in every(top) if text_of(w) == "Create diagnostics file"][0]
            press.invoke()
            def second():
                seen.append([text_of(w) for w in every(top)])
                press.invoke()
                app.root.after(500, third)
            def third():
                seen.append([text_of(w) for w in every(top)])
                top.destroy()
            app.root.after(500, second)
        app.root.after(300, look)
        app.open_settings()
        settle(app, 1800)
        assert "Done: garage16_diagnose_1.zip" in seen[0], seen
        assert "The file could not be written. The log file says why." in seen[1], seen
        assert opened == ["/x"], opened
        print("WINDOW-OK")
    """)
