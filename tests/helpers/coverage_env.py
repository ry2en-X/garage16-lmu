"""The environment for a test child process that should be measured by coverage (V1.0.6 WP-11d).

Coverage 7.10+ ships a .pth file (a1_coverage.pth, in site-packages) that starts measuring in EVERY Python process whose
environment has COVERAGE_PROCESS_START (the configuration file). Setting that for the whole test run would measure the server,
Alembic and backup children too (slower, and they must not be touched). So the release run only names the configuration in
GARAGE16_COVERAGE_RC, and `gui_env()` turns it into COVERAGE_PROCESS_START for the window tests' xvfb children — the
children whose code the floors count (client/gui/*.py counted as 0 % because nobody measured them). With `parallel = True` in
.coveragerc each child writes a data file of its own; scripts/release/release_check.py joins them (`coverage combine`).
Outside the release run (nobody measures) the environment stays exactly as it is."""

from __future__ import annotations

import os
from typing import Optional


def gui_env(env: Optional[dict] = None) -> dict:
    env = dict(os.environ if env is None else env)
    config = env.get("GARAGE16_COVERAGE_RC")
    if config:
        env["COVERAGE_PROCESS_START"] = config
    return env
