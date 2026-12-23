"""V1.0.9 B1/A6: what the backup scripts leave behind for the server's alarm (server/ops/alerts.py), and the backup
and restore of a database that has the bot's own role (server/ops/bot_role.py) — with the real scripts, a real
PostgreSQL and real Alpine containers (the drill's stack, tests/ops/test_backup_restore_drill.py)."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import time

import sqlalchemy as sa

from server.ops import alerts, bot_role
from tests.ops.test_backup_restore_drill import ROOT, SUDO, _published, _stamp, alpine_root, pytestmark, stack  # noqa: F401


def _note(stack, name):  # noqa: F811
    return alerts._read_stamp(stack.volume / name)


def _alarm(stack, after=0.0):  # noqa: F811
    now = time.time() + after
    return alerts.check_backup(stack.volume, now - 60, now)


def test_backup_sh_notes_success_and_failure_and_never_spoils_a_good_backup(stack):  # noqa: F811
    stack.upload()
    failed = stack.script("scripts/ops/backup.sh", str(stack.backups), extra_env={"FAKE_FAIL": "pg_dump"})
    assert failed.returncode != 0 and _published(stack) == []
    at, text = _note(stack, alerts.BACKUP_FAILED)
    assert abs(at - time.time()) < 60 and "database dump failed" in text
    assert "Backup fehlgeschlagen" in _alarm(stack) and "database dump failed" in _alarm(stack)

    (stack.state / "fail.count").unlink()
    good = stack.script("scripts/ops/backup.sh", str(stack.backups))
    assert good.returncode == 0, good.stdout + good.stderr
    assert abs(_note(stack, alerts.BACKUP_OK)[0] - time.time()) < 60 and _note(stack, alerts.BACKUP_FAILED) is None
    assert _alarm(stack) == "" and "zu alt" in _alarm(stack, after=37 * 3600)
    # the notes are no telemetry: not in the backup's list
    assert "garage16-backup" not in (_published(stack)[0] / "telemetry-files.txt").read_text()

    # the note itself fails: the backup is complete all the same, and says so
    time.sleep(1.1)
    run = stack.script("scripts/ops/backup.sh", str(stack.backups), extra_env={"FAKE_FAIL": "garage16-backup-.1"})
    assert run.returncode == 0 and "could not be noted" in run.stdout and "INJECTED" in (stack.state / "calls.log").read_text()
    assert len(_published(stack)) == 2 and _note(stack, alerts.BACKUP_FAILED) is None


def test_a_backup_folder_that_cannot_be_written_is_noted(stack, tmp_path):  # noqa: F811
    blocked = tmp_path / "disk"
    blocked.write_text("not a folder")
    run = stack.script("scripts/ops/backup.sh", str(blocked / "backups"))
    assert run.returncode != 0 and "cannot be written" in run.stderr
    assert "cannot be written" in _note(stack, alerts.BACKUP_FAILED)[1]


def test_the_backup_container_notes_both_too(stack):  # noqa: F811
    stack.upload()
    garage16 = stack.backups.parent / "garage16-mount"
    garage16.mkdir()
    shutil.copy(ROOT / "server" / "main.py", garage16 / "main.py")
    shutil.copy(ROOT / "docker" / "telemetry-store.sh", garage16 / "telemetry-store.sh")
    ns = "\n".join(["set -e", f"mount --bind {shlex.quote(str(stack.volume))} /data/telemetry", "mkdir -p /garage16 /backups",
                    f"mount --bind {shlex.quote(str(stack.backups))} /backups", f"mount --bind {shlex.quote(str(garage16))} /garage16",
                    f"exec sh {shlex.quote(str(ROOT / 'docker' / 'backup-loop.sh'))}"])

    def loop(db):
        return subprocess.run(SUDO + ["unshare", "-m", "--propagation", "private", "sh", "-c", ns], capture_output=True, text=True, timeout=120,
                              env={**stack.env, "BACKUP_ONCE": "1", "PGHOST": stack.pg["host"], "PGPORT": stack.pg["port"],
                                   "PGUSER": stack.pg["user"], "PGDATABASE": db})

    out = loop("no_such_database")
    assert _published(stack) == [] and "ERROR" in out.stdout, out.stdout + out.stderr
    assert _note(stack, alerts.BACKUP_FAILED) is not None and "fehlgeschlagen" in _alarm(stack)
    out = loop(stack.db)
    assert len(_published(stack)) == 1, out.stdout + out.stderr
    assert _note(stack, alerts.BACKUP_OK) is not None and _note(stack, alerts.BACKUP_FAILED) is None and _alarm(stack) == ""


def test_backup_and_restore_with_the_bots_own_role(stack):  # noqa: F811
    """The dump has no rights in it, the restore works also where the role is unknown (a new NAS), and the next start of the
    server (docker/entrypoint.sh: --apply) gives the restored database its rights."""
    password = "drill-0123456789abcdef"

    def apply(arg="--apply"):
        url = f"postgresql+psycopg://{stack.pg['user']}:{stack.pg['password']}@{stack.pg['host']}:{stack.pg['port']}/{stack.db}"
        r = subprocess.run([sys.executable, "-m", "server.ops.bot_role", arg], cwd=ROOT, capture_output=True, text=True,
                           env={**os.environ, "GARAGE16_DB_URL": url, "GARAGE16_BOT_DB_PASSWORD": password})
        assert r.returncode == 0, r.stdout + r.stderr

    def as_bot(sql):
        engine = sa.create_engine(f"postgresql+psycopg://{bot_role.ROLE}:{password}@{stack.pg['host']}:{stack.pg['port']}/{stack.db}")
        try:
            with engine.connect() as c:
                return c.execute(sa.text(sql)).scalar()
        finally:
            engine.dispose()

    stack.upload()
    apply()
    assert as_bot("select count(*) from laps") == 1
    assert stack.script("scripts/ops/backup.sh", str(stack.backups)).returncode == 0
    [folder] = _published(stack)
    apply("--remove")                                    # as on a machine that never had the role
    stack.upload()
    run = stack.script("scripts/ops/restore.sh", "--yes", str(folder))
    assert run.returncode == 0, run.stdout + run.stderr
    assert len(stack.live_laps()) == 1
    apply()
    assert as_bot("select count(*) from laps") == 1
    # the way back to the state before the restore works with the role as well
    back = stack.script("scripts/ops/restore.sh", "--rollback", _stamp(run.stdout))
    assert back.returncode == 0, back.stdout + back.stderr
    apply()
    assert as_bot("select count(*) from laps") == 2
    stack.psql_admin(f'DROP DATABASE IF EXISTS "{stack.db}_restore_{_stamp(run.stdout)}"')
    apply("--remove")
    assert stack.psql_admin(f"select count(*) from pg_roles where rolname = '{bot_role.ROLE}'") == "0"
