"""V1.0.6 WP-11d (Prüfung B11): client_config.json is changed from several threads (window size, debug switch, server
move, new login) — a new login is never overwritten by an older copy, and a write never fails because of another one."""

import json
import threading

from client import config as C


def _use(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(C, "CONFIG_PATH", tmp_path / "client_config.json")
    C.save_config(C.ClientConfig("https://old.example", "tok0", "sec0"))


def test_a_new_login_survives_settings_written_at_the_same_time(tmp_path, monkeypatch):
    _use(tmp_path, monkeypatch)
    stop, failures = threading.Event(), []

    def window_writer():
        i = 0
        while not stop.is_set():
            i += 1
            C.write_setting("window", {"x": i})

    thread = threading.Thread(target=window_writer)
    thread.start()
    try:
        for i in range(1, 400):
            try:
                C.save_config(C.ClientConfig(f"https://new{i}.example", f"tok{i}", "sec"))
            except Exception as exc:  # noqa: BLE001
                failures.append(repr(exc))
                continue
            stored = json.loads(C.CONFIG_PATH.read_text(encoding="utf-8"))
            if stored["auth_token"] != f"tok{i}":
                failures.append(f"round {i}: {stored['auth_token']}")
    finally:
        stop.set()
        thread.join()
    assert failures == []
    assert json.loads(C.CONFIG_PATH.read_text(encoding="utf-8"))["window"]["x"] > 0, "the other writer's setting is kept too"


def test_two_writers_of_settings_do_not_lose_each_others_keys(tmp_path, monkeypatch):
    _use(tmp_path, monkeypatch)

    def write(prefix):
        for i in range(150):
            C.write_setting(f"{prefix}{i}", i)

    threads = [threading.Thread(target=write, args=(name,)) for name in ("a", "b", "c")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    stored = json.loads(C.CONFIG_PATH.read_text(encoding="utf-8"))
    assert all(f"{p}{i}" in stored for p in "abc" for i in range(150))
    assert stored["auth_token"] == "tok0"


def test_the_lock_can_be_taken_again_by_the_same_thread(tmp_path, monkeypatch):
    """_from_file() re-saves a plain-text file from inside the lock — it must not wait for itself."""
    _use(tmp_path, monkeypatch)
    with C._CONFIG_LOCK:
        C.write_setting("theme", "light")
        C.save_config(C.ClientConfig("https://x.example", "t", "s"))
        C.clear_config()
    assert not C.CONFIG_PATH.exists()
