"""V1.1: commands of docs/ADMIN_GUIDE.md that only look right.

`docker compose exec` does not see what docker/entrypoint.sh exports, so a command that needs the database worked on an
empty SQLite file instead (V1.0.9, chapter 8.2: `alembic current`, `alembic downgrade`, check_lap_integrity). And both
version folders share the image names, so going back without --build starts the new server again."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUIDE = (ROOT / "docs" / "ADMIN_GUIDE.md").read_text(encoding="utf-8")
DB_URL = 'GARAGE16_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}"'
NEEDS_DATABASE = re.compile(r"\balembic (?:current|upgrade|downgrade)|check_lap_integrity|bot_role|python -m scripts\.ops\.")


def _way_back() -> str:
    return GUIDE.split("### 8.2 ", 1)[1].split("### 8.3 ", 1)[0].split("**Rückweg**", 1)[1]


def test_a_command_that_needs_the_database_brings_its_address():
    lines = [line.strip() for line in GUIDE.splitlines() if re.search(r"docker compose (?:exec|run) ", line) and NEEDS_DATABASE.search(line)]
    assert len(lines) >= 3
    assert [line for line in lines if DB_URL not in line] == []


def test_without_the_address_the_container_would_use_an_empty_database(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.endswith("GARAGE_DB_URL") and k != "GARAGE16_DB_URL"}
    env.update(POSTGRES_HOST="db", PYTHONPATH=str(ROOT))
    out = subprocess.run([sys.executable, "-c", "from server.core.config import settings; print(settings.database_url)"],
                         cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip().startswith("sqlite"), (out.stdout, out.stderr)


def test_the_way_back_names_the_right_revision_and_builds_the_old_images():
    back = _way_back()
    assert (ROOT / "alembic" / "versions" / "0026_lmp2_is_lmp2_elms.py").is_file()
    assert back.index("alembic downgrade 0026") < back.index("--profile tunnel down") < back.index("--profile tunnel up -d --build")
    assert "down -v" not in back
    assert "image:" not in (ROOT / "docker-compose.yml").read_text(encoding="utf-8").split("\n  server:", 1)[1].split("\n  reverse_proxy:", 1)[0]


def test_the_newest_migration_is_the_one_the_update_expects():
    newest = max(p.name[:4] for p in (ROOT / "alembic" / "versions").glob("0*.py"))
    assert f"`{newest} (head)`" in GUIDE.split("### 8.2 ", 1)[1].split("### 8.3 ", 1)[0]


def test_redirect_addresses_are_the_ones_the_server_uses():
    from server.accounts import sign_in_services

    chapter = GUIDE.split("\n## 14. ", 1)[1]
    source = Path(sign_in_services.__file__).read_text(encoding="utf-8")
    assert "/api/v1/auth/" in source
    for service in ("google", "discord"):
        assert f"\n   https://garage16.de/api/v1/auth/{service}/callback\n" in chapter
