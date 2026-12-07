"""V1.0.4: a second Garage16 start exits instead of recording every lap a second time."""

from __future__ import annotations

import subprocess
import sys
import textwrap

from client import single_instance


def test_the_second_acquire_in_another_process_fails_until_the_first_ends(tmp_path):
    name = f"Garage16Test{tmp_path.name}"
    assert single_instance.acquire(name) is True
    try:
        code = textwrap.dedent(f"""
            from client import single_instance
            raise SystemExit(0 if single_instance.acquire({name!r}) else 3)
        """)
        second = subprocess.run([sys.executable, "-c", code], cwd=str(__import__("pathlib").Path(__file__).resolve().parents[2]))
        assert second.returncode == 3, "a second process must not get the lock"
    finally:
        single_instance.release()
    third = subprocess.run([sys.executable, "-c", code], cwd=str(__import__("pathlib").Path(__file__).resolve().parents[2]))
    assert third.returncode == 0, "after the first process let go, a new start works"


def test_a_broken_lock_never_keeps_the_client_from_starting(monkeypatch):
    monkeypatch.setattr(single_instance, "_acquire_file", lambda name: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(single_instance, "_acquire_windows", lambda name: (_ for _ in ()).throw(RuntimeError("boom")))
    assert single_instance.acquire("x") is True
