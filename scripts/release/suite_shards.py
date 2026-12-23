"""
scripts/release/suite_shards.py — the test suite in several processes at the same time (V1.0.9).

    python -m scripts.release.suite_shards --jobs 4                       the whole suite in 4 processes
    python -m scripts.release.suite_shards --jobs 4 --postgres URL        ... each on a PostgreSQL database of its own

The suite is split by FILE: tests of one file stay together and in order, and every process has its own database
and storage folder (tests/conftest.py). The slow files are spread first, so the processes end at about the same time.
scripts/release/release_check.py --jobs uses the same functions.

Nothing may get lost by splitting: the number of tests that ran must be the number pytest collects in one go,
otherwise the run fails.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Seconds the slowest files take (roughly, measured 12/2026); every other file counts as OTHER_S. Only for an
# even distribution: a wrong number makes the run slower, never wrong.
SECONDS = {
    "tests/ops/test_backup_restore_drill.py": 233, "tests/quality/test_mutation_keys.py": 88,
    "tests/security/test_v109_upload_gate.py": 73, "tests/client/test_v106_wp11g_window.py": 71,
    "tests/client/test_v106_window.py": 66, "tests/web/test_js_suites.py": 62, "tests/db/test_migrate_filled_db.py": 40,
    "tests/client/test_v106_wp8_window.py": 34, "tests/analysis/test_compare_api.py": 32,
    "tests/ops/test_v109_backup_result.py": 30, "tests/client/test_v109_tray.py": 23, "tests/client/test_v109_records.py": 21,
    "tests/accounts/test_v109_password_change.py": 17, "tests/ops/test_v109_bot_role.py": 17, "tests/laps/test_v109_compare.py": 16,
}
OTHER_S = 2.0


def suite_files(root: Path) -> list:
    return sorted(p.relative_to(root).as_posix() for folder in ("tests", "tests_windows")
                  for p in (root / folder).rglob("test_*.py") if "node_modules" not in p.parts and ".cache" not in p.parts)


def split(files: list, jobs: int) -> list:
    """`jobs` lists that hold every file exactly once, about equally long in seconds."""
    shards = [[0.0, []] for _ in range(max(1, min(jobs, len(files))))]
    for name in sorted(files, key=lambda f: (-SECONDS.get(f, OTHER_S), f)):
        lightest = min(shards, key=lambda s: s[0])
        lightest[0] += SECONDS.get(name, OTHER_S)
        lightest[1].append(name)
    return [sorted(names) for _, names in shards]


def collected(root: Path, env: dict) -> int:
    """How many tests pytest finds when it looks at the whole project at once (-1: it could not say)."""
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
                       cwd=root, env=env, capture_output=True, text=True)
    found = re.search(r"^(\d+) tests? collected", r.stdout, re.M)
    return int(found.group(1)) if found and r.returncode == 0 else -1


def run(root: Path, jobs: int, out: Path, junit: Path, *, env: dict, prefix: tuple = (), extra: tuple = (), env_of=None) -> int:
    """Runs the shards, prints each one's output when it ends and writes one JUnit file. -> 0, or the highest
    exit code. `prefix`: what runs pytest (default: this Python); `env_of(i)`: more environment for shard i."""
    out.mkdir(parents=True, exist_ok=True)
    expected = collected(root, env)
    running = {}
    for i, names in enumerate(split(suite_files(root), jobs), start=1):
        log, xml = out / f"shard-{i}.log", out / f"shard-{i}.xml"
        xml.unlink(missing_ok=True)
        command = [*(prefix or (sys.executable,)), "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", f"--junitxml={xml}", *extra, *names]
        with log.open("wb") as handle:
            running[i] = (subprocess.Popen(command, cwd=root, env={**env, **(env_of(i) if env_of else {})}, stdout=handle, stderr=subprocess.STDOUT),
                          len(names), log, xml)
    started, codes, parts = time.time(), [], []
    print(f"{len(running)} test processes, {expected} tests", flush=True)
    while running:
        for i, (process, files, log, xml) in list(running.items()):
            if process.poll() is None:
                continue
            del running[i]
            codes.append(process.returncode)
            parts.append(xml)
            print(f"\n===== part {i}: {files} files, exit {process.returncode}, {time.time() - started:.0f} s =====", flush=True)
            print(log.read_text(encoding="utf-8", errors="replace"), flush=True)
        time.sleep(0.5)

    suites = ET.Element("testsuites")
    for xml in parts:
        if xml.exists():
            suites.extend(ET.parse(xml).getroot().iter("testsuite"))  # nosec B314 — written by pytest in this run
    ran = sum(1 for _ in suites.iter("testcase"))
    if not all(xml.exists() for xml in parts):          # a process that never got as far as its report
        return max([1, *codes])
    ET.ElementTree(suites).write(junit, encoding="utf-8", xml_declaration=True)
    if any(codes):
        return max([1, *codes])
    if ran != expected:
        print(f"FAILED: {ran} tests ran, but the project has {expected}. The split lost or doubled some.", file=sys.stderr)
        return 1
    print(f"\n{ran} tests in {len(parts)} processes, {time.time() - started:.0f} s: all green", flush=True)
    return 0


def _databases(url: str, jobs: int):
    """An empty database per process, next to the one in `url`. -> their URLs"""
    import psycopg

    base, name = url.rsplit("/", 1)
    urls = []
    with psycopg.connect(url, autocommit=True) as connection:
        for i in range(1, jobs + 1):
            own = f"{name}_part{i}"
            if not re.fullmatch(r"[a-z0-9_]+", own):
                raise SystemExit(f"unusable database name: {own}")
            connection.execute(f"DROP DATABASE IF EXISTS {own} WITH (FORCE)")
            connection.execute(f"CREATE DATABASE {own}")
            urls.append(f"{base}/{own}")
    return urls


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    parser.add_argument("--postgres", metavar="URL", help="run against PostgreSQL; the user must be allowed to create databases")
    args = parser.parse_args(argv)
    env_of = None
    if args.postgres:
        urls = _databases(args.postgres, args.jobs)
        env_of = lambda i: {"GARAGE16_DB_URL": urls[i - 1]}      # noqa: E731
    with tempfile.TemporaryDirectory(prefix="garage16-shards-") as tmp:
        return run(ROOT, args.jobs, Path(tmp), Path(tmp) / "all.xml", env=dict(os.environ), env_of=env_of)


if __name__ == "__main__":
    sys.exit(main())
