"""V1.2: the Discord bot's image holds only what the bot imports (discord_bot/requirements.txt), also inside its functions."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = """
import sys
LEFT_OUT = {"pandas", "pyarrow", "fastapi", "starlette", "uvicorn", "pydantic", "alembic", "argon2", "multipart", "cryptography"}
class Missing:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in LEFT_OUT:
            raise ModuleNotFoundError(f"not in the bot's image: {name}")
sys.meta_path.insert(0, Missing())
import discord_bot.bot, discord_bot.lookup
from server.analysis.session_report import discord_text, report_for        # imported when a report is posted
from server.accounts.discord_link import redeem_account_link_code
from server.core.slugs import slugify
print("BOT-OK")
"""


def test_the_bot_runs_with_its_own_packages():
    pytest.importorskip("discord")
    result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert "BOT-OK" in result.stdout, result.stderr


def test_the_image_installs_only_that_file():
    install = next(line for line in (ROOT / "docker/Dockerfile.discord_bot").read_text().splitlines() if line.startswith("RUN pip install"))
    assert "-r discord_bot/requirements.txt" in install and "server/requirements.txt" not in install
    packages = (ROOT / "discord_bot/requirements.txt").read_text()
    assert all(name in packages for name in ("discord.py", "sqlalchemy", "psycopg[binary]", "numpy")) and "pandas" not in packages
