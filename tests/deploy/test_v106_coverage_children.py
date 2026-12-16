"""V1.0.6 WP-11d: the window tests' child processes are measured by coverage (client/gui/*.py counted as 0 % before), the
other child processes (server, Alembic, backup) are not touched, and no measurement file is left behind."""

import subprocess
import sys
from pathlib import Path

from scripts.release.release_check import erase_coverage_data
from tests.helpers.coverage_env import gui_env

ROOT = Path(__file__).resolve().parents[2]


def _run_child(tmp_path, env):
    env = {**env, "COVERAGE_FILE": str(tmp_path / ".coverage")}
    done = subprocess.run([sys.executable, "-c", "import client.lmu.process as p; print('CHILD-OK', p.lmu_is_running(lister=lambda: []))"],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert "CHILD-OK False" in done.stdout, done.stdout + done.stderr
    return sorted(p.name for p in tmp_path.iterdir() if p.name.startswith(".coverage"))


def test_a_window_child_writes_a_measurement_file_of_its_own(tmp_path):
    import os

    files = _run_child(tmp_path, gui_env({**os.environ, "GARAGE16_COVERAGE_RC": str(ROOT / ".coveragerc")}))
    assert len(files) == 1 and files[0].startswith(".coverage."), files


def test_any_other_child_is_not_measured_at_all(tmp_path):
    import os

    env = {k: v for k, v in os.environ.items() if k not in ("COVERAGE_PROCESS_START", "COVERAGE_PROCESS_CONFIG")}
    assert _run_child(tmp_path, {**env, "GARAGE16_COVERAGE_RC": str(ROOT / ".coveragerc")}) == [], \
        "the release run names the configuration for the window children only: any other child writes nothing"


def test_gui_env_changes_nothing_while_nobody_measures():
    assert gui_env({"PATH": "/bin"}) == {"PATH": "/bin"}
    assert gui_env({"PATH": "/bin", "GARAGE16_COVERAGE_RC": "rc"})["COVERAGE_PROCESS_START"] == "rc"


def test_the_old_measurement_files_are_removed_but_never_the_configuration(tmp_path):
    for name in (".coverage", ".coverage.host.pid1.abc", ".coverage.host.pid2.def", ".coveragerc", "coverage.json", ".coverage_notes"):
        (tmp_path / name).write_text("x")
    erase_coverage_data(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [".coverage_notes", ".coveragerc", "coverage.json"]


def test_the_configuration_makes_every_process_write_its_own_file():
    text = (ROOT / ".coveragerc").read_text(encoding="utf-8")
    assert "parallel = True" in text and "branch = True" in text and "source = server, client, discord_bot" in text
    assert "omit" not in text, "no file is left out of the measurement"
