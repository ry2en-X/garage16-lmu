"""V1.0.6 WP-11d (Prüfung B20): changing the autostart shortcut runs PowerShell (up to 15 s) — not on the window's thread."""

import threading
from types import SimpleNamespace

import pytest

from client import autostart


def _timer():
    """A stand-in for tkinter's widget.after: collects (ms, function); `tick` runs what is due, on this thread."""
    pending = []

    def schedule(ms, function):
        pending.append(function)

    def tick():
        due, pending[:] = list(pending), []
        for function in due:
            function()

    return schedule, tick, pending


def test_the_change_runs_on_another_thread_and_the_answer_comes_back_on_the_callers(tmp_path):
    caller = threading.get_ident()
    seen = {}
    release = threading.Event()

    def slow_run(command, **options):
        seen["thread"] = threading.get_ident()
        release.wait(5)                                        # PowerShell takes its time
        (tmp_path / "Garage16.lnk").write_bytes(b"x")
        return SimpleNamespace(returncode=0)

    schedule, tick, pending = _timer()
    answers = []
    thread = autostart.set_mode_in_background("window", lambda ok: answers.append((ok, threading.get_ident())), schedule,
                                              path=tmp_path / "Garage16.lnk", program=tmp_path / "Garage16.exe", run=slow_run)
    assert not answers, "returned at once, while PowerShell is still running"
    tick()
    assert not answers and pending, "polled again, not blocked"
    release.set()
    thread.join(5)
    tick()
    assert answers == [(True, caller)] and seen["thread"] != caller and not pending


def test_a_failed_change_is_reported_as_failed(tmp_path):
    def broken(command, **options):
        raise OSError("no PowerShell")

    schedule, tick, pending = _timer()
    answers = []
    thread = autostart.set_mode_in_background("window", answers.append, schedule, path=tmp_path / "x.lnk", program=tmp_path / "g.exe", run=broken)
    thread.join(5)
    tick()
    assert answers == [False]


def test_an_unexpected_error_in_the_thread_is_still_an_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(autostart, "set_mode", lambda *a, **k: 1 / 0)
    schedule, tick, _ = _timer()
    answers = []
    autostart.set_mode_in_background("off", answers.append, schedule).join(5)
    tick()
    assert answers == [False]


def test_an_unknown_mode_is_refused_before_any_thread_starts():
    with pytest.raises(ValueError):
        autostart.set_mode_in_background("sometimes", lambda ok: None, lambda ms, fn: None)
