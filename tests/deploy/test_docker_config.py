"""Static Docker/deployment configuration checks. These
never start Docker (no daemon in the dev sandbox — a real `docker
compose up` on the NAS remains BLOCKED, USER TEST REQUIRED); they make
sure the files it would consume are internally consistent so a whole
class of "works in dev, misconfigured on the NAS" mistakes fails here."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
ENV_EXAMPLE = (ROOT / ".env.example").read_text(encoding="utf-8")


def test_compose_is_valid_and_has_the_expected_services_and_volumes():
    assert {"db", "server", "discord_bot", "reverse_proxy"} <= set(COMPOSE["services"])
    assert {"db_data", "telemetry_data"} <= set(COMPOSE["volumes"])  # persistence


def test_every_lmu_garage_variable_compose_references_is_documented_in_env_example():
    referenced = set(re.findall(r"\$\{(GARAGE16_[A-Z_]+)", (ROOT / "docker-compose.yml").read_text(encoding="utf-8")))
    documented = set(re.findall(r"^#?\s*(GARAGE16_[A-Z_]+)=", ENV_EXAMPLE, re.MULTILINE))
    assert referenced - documented == set()


def test_client_update_and_migration_settings_reach_the_server_container():
    """Without these in compose, the operator couldn't set them on the
    NAS at all — the settings would exist in server/core/config.py but never
    arrive inside the container."""
    env = COMPOSE["services"]["server"]["environment"]
    for var in ("GARAGE16_MIGRATED_TO", "GARAGE16_CLIENT_DOWNLOAD_URL", "GARAGE16_CLIENT_APP_DOWNLOAD_URL", "GARAGE16_MIN_CLIENT_VERSION"):
        assert var in env, var


def test_every_setting_documented_in_env_example_reaches_a_container():
    """V1.0.6: GARAGE16_DISCORD_INVITE_URL stood in .env.example since V1.0.4, but compose passed it to nobody — the footer
    link was missing whatever .env said. A new setting must arrive, or be listed here with the reason."""
    on_purpose = {"GARAGE16_WORKERS"}       # stays 1: the rate limiter and the analysis cache are per process
    passed = set()
    for service in COMPOSE["services"].values():
        passed |= set(service.get("environment") or {})
    documented = set(re.findall(r"^#?\s*(GARAGE16_[A-Z0-9_]+)=", ENV_EXAMPLE, re.MULTILINE))
    assert documented - passed - on_purpose == set()


def test_the_defaults_in_compose_are_the_servers_own():
    """V1.0.7: a limit that nobody set must stay what the code says."""
    from server.core.config import Settings

    env = COMPOSE["services"]["server"]["environment"]
    settings = Settings()

    def default(name):
        return float(re.search(r":-([0-9.]+)\}\}$", env[f"GARAGE16_{name}"]).group(1))
    assert (default("RATELIMIT_REGISTER_MAX"), default("RATELIMIT_REGISTER_WINDOW")) == settings.rate_limits["register"]
    assert (default("RATELIMIT_UPLOAD_MAX"), default("RATELIMIT_UPLOAD_WINDOW")) == settings.rate_limits["upload"]
    assert default("DB_POOL_SIZE") == settings.db_pool_size and default("DB_MAX_OVERFLOW") == settings.db_max_overflow


def test_the_discord_invite_and_the_background_switches_reach_the_server():
    env = COMPOSE["services"]["server"]["environment"]
    assert env["GARAGE16_DISCORD_INVITE_URL"] == "${GARAGE16_DISCORD_INVITE_URL:-${LMU_GARAGE_DISCORD_INVITE_URL:-}}"
    for var in ("GARAGE16_BACKGROUND_TASKS", "GARAGE16_AUTO_RELEASE_INTERVAL_S", "GARAGE16_PREWARM_DELAY_S", "GARAGE16_REFRESH_FIGURES"):
        assert ":-" in env[var], f"{var} needs a default: an empty value must never switch something off by accident"


def test_data_services_restart_after_a_nas_reboot_and_use_named_volumes():
    for name in ("db", "server"):
        assert COMPOSE["services"][name]["restart"] == "unless-stopped"
    db_volumes = " ".join(COMPOSE["services"]["db"]["volumes"])
    assert "db_data" in db_volumes
    assert "telemetry_data" in " ".join(COMPOSE["services"]["server"]["volumes"])
