"""V1.0.9: the suite in several processes (scripts/release/suite_shards.py) — nothing lost, nothing run twice, and a
failure in any part is a failure of the whole."""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from scripts.release import suite_shards

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("jobs", [1, 2, 4, 7])
def test_every_file_is_in_exactly_one_part_and_the_parts_are_about_equal(jobs):
    files = suite_shards.suite_files(ROOT)
    parts = suite_shards.split(files, jobs)
    assert sorted(f for part in parts for f in part) == files and len(parts) == jobs
    seconds = [sum(suite_shards.SECONDS.get(f, suite_shards.OTHER_S) for f in part) for part in parts]
    longest = max(suite_shards.SECONDS.values())
    assert max(seconds) <= max(longest, 1.1 * sum(seconds) / jobs)


def test_the_slow_files_named_still_exist():
    assert set(suite_shards.SECONDS) <= set(suite_shards.suite_files(ROOT))


def _project(tmp_path, **files):
    (tmp_path / "tests").mkdir()
    for name, text in files.items():
        (tmp_path / "tests" / f"{name}.py").write_text(text, encoding="utf-8")
    return tmp_path


def _run(root, tmp_path, jobs=2):
    junit = tmp_path / "all.xml"
    return suite_shards.run(root, jobs, tmp_path / "out", junit, env=dict(os.environ)), junit


def test_the_parts_are_joined_into_one_report(tmp_path):
    root = _project(tmp_path, test_a="def test_1(): pass\ndef test_2(): pass\n", test_b="def test_3(): pass\n")
    code, junit = _run(root, tmp_path)
    assert code == 0
    assert sorted(c.get("name") for c in ET.parse(junit).iter("testcase")) == ["test_1", "test_2", "test_3"]


def test_one_failure_in_one_part_fails_the_run_and_is_in_the_report(tmp_path):
    root = _project(tmp_path, test_a="def test_1(): pass\n", test_b="def test_3(): assert False\n")
    code, junit = _run(root, tmp_path)
    assert code == 1 and len(list(ET.parse(junit).iter("failure"))) == 1


def test_a_lost_test_fails_the_run(tmp_path, monkeypatch):
    root = _project(tmp_path, test_a="def test_1(): pass\n", test_b="def test_3(): pass\n")
    monkeypatch.setattr(suite_shards, "suite_files", lambda _root: ["tests/test_a.py"])
    assert _run(root, tmp_path)[0] == 1


def test_a_part_that_dies_fails_the_run(tmp_path):
    root = _project(tmp_path, test_a="def test_1(): pass\n", test_b="import os\ndef test_3(): os._exit(0)\n")
    assert _run(root, tmp_path)[0] == 1


def test_the_pipeline_runs_the_gate_and_postgresql_next_to_each_other():
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]
    assert {"lint-security", "tests", "postgres", "browser", "docker"} == set(ci)
    assert not any("needs" in job for job in ci.values())
    text = str(ci)
    assert "--verify-archive" in text and "test_against_postgres.sh" in text and text.count("--jobs 4") == 2
