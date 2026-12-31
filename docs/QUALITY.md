# Quality — what is checked, how, and what is not yet proven (V1.1)

## The release gate

`python -m scripts.release.release_check [--zip OUT.zip]` (CI: `.github/workflows/ci.yml`) decides whether a
state may be released. In this order:

| Step | Fails the release when | Not run (exit 6) when |
|---|---|---|
| Environment | — | a package, Node/jsdom, tkinter, xvfb, caddy, PostgreSQL superuser URL, the Alpine root file system or the namespace tools are missing |
| Versions | — | installed versions differ from `constraints.txt` |
| Staging (`--zip`) | the staged tree changes during the run | — |
| Linter (`ruff.toml`: syntax errors, pyflakes) | any finding | — |
| Static security analysis (bandit, medium + high) | any finding not justified in place (`# nosec <id> — reason`) | — |
| Known vulnerabilities (pip-audit over every pinned package) | any known vulnerability | the database cannot be reached |
| Whole test suite, strict (a skip is a failure) | any failure; any skip except documented opt-in checks | the session does not start |
| Coverage (lines and branches, per module, `tests/coverage_floors.json`) | a module below its floor | — |

The report directory holds `TEST_REPORT.md` (verdict, counts, every coverage figure),
`test-results.xml`, `coverage.json` and `environment.json`; the archive carries `release/TEST_REPORT.md`
and `release/environment.json` (the two others are large and only reproduce what the report states). With `--zip` the gate runs in a staged copy of exactly the released files and
the archive is built from that copy; its sha256 is written next to it (`.zip.sha256`), the hash of the
tested tree is in the report.

### Before a release

1. Raise the versions (`server/main.py` `VERSION`, `web/index.html`, for a new client `CLIENT_VERSION` in `client/uploader/uploader.py`) and write the chapter in `CHANGELOG.md`.
2. **Add the version for drivers:** a new block at the top of `web/js/core/whats_new_data.js` with `version`, `date`, `title`, `summary` and `points`,
   each in German and English. Points with `window: true` (one to five, one short sentence each) appear in the window "New in Garage16 …" that every
   driver sees once after the update; all points appear on `/whats-new`. Only what drivers notice, nothing about operations.
3. Keep about five versions in that file and move the oldest block to the top of `whats_new_older.js` (without `summary` and `window`).
   `whats_new_older.js` is loaded by the page only, never for the window.
4. `python -m scripts.release.preload_map`, then the release gate. `tests/web/test_v111_whats_new.py` fails when the server's version or a
   version of the changelog has no entry.

## Metric definitions

Comparison axis: **distance along the lap** (metres from the line), V0.9.5 telemetry-rate axis
(`server/analysis/distance_axis.py`). Every value is measured on the raw samples; the grid only finds
corners and draws charts. Reference: `tests/helpers/reference_lap.py` (2 kHz simulation, recorded
like LMU: 50 Hz frames, 60 Hz polls, `lap_dist` at 5 Hz) — `tests/analysis/test_reference_laps.py`.

| Metric | Unit | Definition | Interpolation | Missing values | Tolerance (proven against the reference) |
|---|---|---|---|---|---|
| Delta | s | time of lap 1 − time of lap 2 at the same distance | linear in time over distance | gaps bridged ≤ 0.5 s for the axis | ≤ 2 ms over the whole lap |
| Corner time / delta | s | time over the corner's stretch (braking zone to next braking zone); corners add up to the lap delta | as delta | as delta | ≤ 2 ms |
| Braking point | m | first sample ≥ 10 % brake before the apex, crossing interpolated | linear between the two samples | point = None | ≤ one sample spacing (`res`, reported per point) |
| Throttle on / 50 % / full | m | first crossing of 5 / 50 / 95 % throttle after the lowest point / apex | linear | None | ≤ `res` |
| Apex | m | lowest raw speed sample in the corner | — | NaN samples ignored | ≤ `res` |
| Minimum speed | km/h | that sample's speed | — | — | 0 … deceleration × frame time above the truth |
| Exit speed | km/h | speed at the full-throttle point | linear | — | ≤ acceleration × frame time |
| Resolution `res` | m | distance between the two recorded samples around the point | — | widens over gaps | covers the true error (tested, including a 0.2 s gap) |
| Hints | — | a difference is a hint only above its threshold AND the sum of both points' `res` | — | no value → no hint | `tests/js/v097.test.mjs` |
| Degradation | s/lap | Theil–Sen slope of clean lap times over tyre age, Sen's 95 % range | — | ≥ 4 clean laps | — |
| Tyre / fuel effect | s/lap, s/l | least squares with both inputs, t-based 95 % ranges; refused when tyre age and fuel move together (|r| ≥ 0.9) or one stint only | — | — | `tests/js/v097.test.mjs` |
| Consistency | s | robust spread (1.4826 × MAD) of clean laps around the Theil–Sen trend | — | ≥ 4 clean laps | — |

Invalid input is never interpreted silently: a restart inside a file is refused, a corner without
speed data is not reported, the data-quality check (`server/analysis/telemetry_health.py`) states gaps,
backward steps, speed vs distance and the resolution per lap.

Results change only together with `ANALYSIS_CACHE_VERSION` / `INSIGHTS_VERSION`
(`tests/reference/v097_golden.json`).

## Track limits: VALID, INVALID, REVIEW (V0.9.9)

Every upload is judged by one pipeline (`server/laps/lap_check.py`), each step a module of its own:
input (`schemas.LapMetadata`, `server/laps/validation.py`) → time axis and position (`validation.py`,
`server/laps/lap_decision.py`) → comparison with stored laps (V1.0.9, `server/laps/lap_compare.py`) → track limits (`server/laps/track_limits.py`) → decision
(`server/laps/lap_decision.py`) → record (laps.validation + audit log).

| Status | Meaning | Effect |
|---|---|---|
| **VALID** | every check could run and found nothing: the plausibility check passed, the track-limits signals of the client version are present, the recording is dense enough, motion is physical | counts at once (leaderboards, records, Discord) |
| **INVALID** | a documented rule proves it: LMU's own verdict (`mLapInvalidated`, `mCountLapFlag`), a decided Garage16 rule (pit lane, no lap time), the client's own rejection, or an implausible file (time backwards, cut off, distance jumping back, values outside physics) | never counts; an admin can still review it |
| **REVIEW** | contradictory, incomplete or not conclusive: a measurement (four wheels off, beyond the edge, steps, shorter than usual) or a data-quality finding of the decision layer | stored and analysable, **held**: not official until an admin clears it — then its record events are evaluated |

The public API keeps its fields: `is_valid` (False only for INVALID), `validation.status`
(valid / review / invalid) and `review_status` (new values `held`, `quarantined`; `pending` keeps
its V0.9.3 meaning — flagged before V0.9.9, counting provisionally — so no stored record changes on
the day of the update).

**Signals** (what decides): LMU's verdict flags, LMU's step counter, the surface under each wheel,
the car's lateral position against LMU's approximate track edge, the driven distance against the
layout's usual distance, the client's report. **Missing data is never read as "clean"**: a file
without any track-limits signal is REVIEW (`not_verifiable`), a signal the client version always
records that is missing, empty or (for LMU's verdict) unreadable is REVIEW (`signals_missing`), one
signal family alone is REVIEW (`insufficient_evidence`), a check that crashes is REVIEW
(`check_failed`). A single wrong sample never invalidates on its own — it is REVIEW.

**Evidence** in every verdict (`decision.evidence`): the number of independent signal families
that were checked (strong 4–5, moderate 2–3, weak 1). It is a count, **not a probability** — nothing
here is calibrated.

| Decision-layer rule | Limit | Where the number comes from |
|---|---|---|
| coverage_gap | no new frame for > 1.0 s | the "bad" limit of the data-quality check (V0.9.7) |
| low_frame_rate | < 10 frames/s | same |
| speed_distance_mismatch | speed integral vs lap distance off by > 5 % over the lap | same (validation.py rejects > 15 %) |
| position_jump | ≥ 50 m AND > 2× what the speed allows between two distance updates | physics: 50 m in one 0.2 s update = 900 km/h |
| implausible_acceleration | > 8 G over 0.1 s | physics, wide margin (also the data-quality check's limit) |
| frozen_samples | ≥ 0.5 s of new frames with identical speed, revs, inputs and distance at > 5 m/s | a real car's speed changes every physics frame |
| edge_exceeded (V0.9.3) | car centre ≥ 2.0 m beyond LMU's edge for ≥ 0.3 s | half a car width + LMU's path being approximate |
| lap_time_mismatch (V1.0.9) | telemetry vs reported lap time off by > 0.5 s (`GARAGE16_LAP_TIME_TOLERANCE_S`; 0.7 s for a time on whole seconds) | three real laps: at most 0.13 s; model laps: at most 0.1 s. `server/ops/check_lap_integrity.py` measures a server's own laps |
| four_wheels_off (V0.9.3) | all four on grass/dirt/gravel, ≥ 3 samples and ≥ 0.05 s | LMU's surface types |

**None of these limits has been checked against labelled REAL laps yet** — the empirical basis is
the synthetic set below plus the V0.9.7 reference laps. `scripts/ops/trackcheck_eval.py --labels` runs
the same measurement on real laps (docs/NAS_MESSUNGEN.md).

### Reference set and measured error rates

Truth by geometry (`tests/helpers/trackcheck.py`): a violation = all four wheels beyond the white
line for ≥ 0.25 s (FIA definition: no part of the car on the track; kerbs beyond the line are not
track). LMU is modelled in three ways (strict: invalidates; lenient: steps only; silent: nothing).
Positive = violation; "flagged" = REVIEW or INVALID; measured on laps that were not manipulated.

| Set | n | TP | FP | TN | FN | Precision | Recall | FPR | FNR |
|---|---|---|---|---|---|---|---|---|---|
| curated | 39 | 10 | 0 | 27 | 2 | 100 % | 83.3 % | 0 % | 16.7 % |
| generated grid | 480 | 180 | 0 | 240 | 60 | 100 % | 75.0 % | 0 % | 25.0 % |

Automatic invalidation (INVALID only): precision 100 %, recall 33.3 % (curated) / 25.0 % (grid) —
by design only LMU's own verdict invalidates. Manipulated or insufficient recordings: 15 of 16
not passed as VALID; the one passing is a forgery consistent in every signal.

What the rates mean: they depend on the mix of situations in the set. Every false negative is of
one kind — **all four wheels beyond the line but still on the kerb (or a few centimetres beyond
it), with LMU reporting nothing**: no wheel on grass, the car's centre less than 2 m beyond LMU's
approximate edge. Without LMU's verdict such a lap cannot be told from legal kerb use. Pinned in
`tests/reference/trackcheck_metrics.json`; `python -m scripts.ops.trackcheck_eval` reproduces both tables.

### Forged lap times and copies (V1.0.9)

Until V1.0.8 a lap was rejected only when its telemetry and its reported time were more than 3 % apart: 90.0 s
of telemetry reported as 87.5 s became the Garage16 Best (reproduced through the upload endpoint,
`tests/laps/test_v109_lap_time.py`). The rules below close that gap as far as the server can. All of them lead
to **REVIEW**, none to INVALID, and the automatic release never lets such a lap through.

| Rule | What is compared | Silent when |
|---|---|---|
| `lap_time_mismatch` | the time from the line to the last sample of the lap (the metres before the first sample are added, the samples after the line do not count, at most 0.6 s of them are believed) against the reported time | the file does not show the duration |
| `lap_time_repeated` (V1.1) | the client says that LMU showed the same time from the lap itself to the end of the late window: the one of an earlier lap | LMU showed another value in between, or the late window was cut short |
| `track_length_mismatch` | where the lap ends against the known laps: ≥ 50 m apart. Less than 50 m is turned into seconds and counts in `lap_time_mismatch` | fewer than 3 known laps, or they disagree |
| `track_path_mismatch` | world position every 100 m: > 40 m away on ≥ 10 % of the lap | as above, or no position |
| `sector_times_mismatch` | the time at which the car passes the end of sector 1 and 2: off by > 1.0 s (twice the lap-time limit). The file has no sector channel; the boundaries are learned from the known laps | as above, or LMU gave no sector times |
| `car_signals_mismatch` | engine speed (> 5 % above / > 25 % below every known lap), a gear nobody as fast uses, tank size (> 3 %), hybrid system | fewer than 6 laps or 2 drivers of this car model |
| `telemetry_near_copy` | line (6 cm), speed (0.3 km/h, one common factor taken out) and steering every 100 m, each averaged over 40 m: ≥ 40 % of the lap identical to one stored lap | the lap has no position or one constant speed |

Known laps are laps that count (never a held one), at most 5 per driver, and 75 % of them must agree. After an
LMU update a changed track or car is accepted as soon as another driver's new lap counts or an admin has cleared
one; the lap of the driver himself is no proof. The world position is now also expected in the file (clients
1.0.6+), so that removing it does not switch the comparison off.

How far apart are honest laps and copies? Measured on the driving **model** in `tests/helpers/driven_laps.py`
(3 layouts, 2 cars, 3 drivers; no real laps are available to the tests), share of identical marks:

| Pair | pairs | typical | extreme |
|---|---|---|---|
| two laps of a consistent driver (line ± 35 cm, corner speed ± 0.8 %) | 504 | 1 % | 11 % (highest) |
| three times as consistent (± 10 cm, ± 0.25 %) | 504 | 19 % | 36 % (highest) |
| six times as consistent (± 5 cm, ± 0.12 %: not a person) | 504 | 49 % | 69 % (highest, would be reported) |
| copy with noise on every sample, scaled 1.5 % faster, start cut, every second sample dropped, a corner or the last quarter changed | 72 | 80–100 % | 72 % (lowest) |

**Real laps have not been measured.** `python -m server.ops.check_lap_integrity --compare` shows both
distributions for the laps of a server (read only); it should be run before the limits are taken as final.

### Limits of the detection

* **A completely consistent invented lap cannot be detected.** The driver controls the computer the client runs on
  and can make every signal agree: time, distance, speed, line, inputs, sectors, car. The upload signature
  proves who sent a lap, not that the game produced it. The rules above make a forgery laborious, not impossible.
* A lap may still be reported up to the limit (0.5 s by default) faster than its telemetry, and up to about 1.1 s
  when the client also names samples before the line as "after the line" on a track without known laps.
* Timestamps squeezed by less than 5 % (with the lap time claimed to match) are not detected by the file
  alone; with known laps the driven metres (`short_distance`, 1.5 %) or `telemetry_near_copy` notice most of it.
* A copy is missed when its lap distance is shifted by metres, when noise is far larger than recording precision,
  or when the original is neither among the 200 newest nor the 50 fastest laps of the track.
* A track or car without enough known laps is not compared at all.
* Two drivers sharing one car in a race whose PCs both record it send the same lap: the second one is held.
* Cutting a corner while LMU stays silent is seen only through wheels off / the edge, or as a
  shorter lap once the layout has ≥ 3 earlier laps (`short_distance`).
* LMU's track edge is approximate; tracks where LMU reports no usable edge lose that signal.
* Overlapping laps of one driver are not cross-checked (session clocks restart).

## Integrity of the stored originals (V0.9.9)

What is guaranteed, and only that: a lap file changed, swapped, truncated or removed **after** the
server stored it is detected — by its size and sha256 (on every analysis access, cached per
unchanged file for at most 10 min — unchanged meaning same size, mtime, ctime and inode; V0.9.9.1
added the ctime, which a program cannot set back — and in full by `scripts/ops/integrity_check.py`), and an edit of the
stored hash, size or lap time in the database by the server's MAC (key: `GARAGE16_INTEGRITY_KEY`).
Such a lap goes to quarantine (not official, not visible to others) and an audit event records it.
**Not** guaranteed: that the file was authentic before the upload (the client computes its hash),
and protection against somebody holding the integrity key AND write access to the database.

## Coverage

Floors per critical module in `tests/coverage_floors.json` (rounded down from the level reached;
they may rise, never fall). Goal for critical logic: 90 % lines, 85 % branches.

V0.9.9 — the new security-critical modules, measured over the whole suite in the release gate
(lines / branches): `server/laps/integrity.py` 99.0 / 98.0, `server/laps/lap_decision.py` 97.8 / 93.8,
`server/ops/audit.py` 97.2 / 93.8, `server/laps/official.py` and `server/core/request_context.py` 100 / 100,
`server/laps/lap_check.py` 96.9 / 92.9 (it had fallen to 89.0 % lines, below its floor of 90, when the
crash paths were new — the floor caught it; tests that make each step crash on purpose fixed it).
Floors set from these, rounded down. Coverage only says a line ran; the mutation check below says
whether a test would notice it being wrong.

V1.0.6 — the window tests of the desktop client run in child processes (xvfb) that nobody measured, so
`client/gui/*.py` counted as 0 % and the whole-tree figure fell below its floor. Now `.coveragerc` has
`parallel = True` (every process writes its own data file); the release gate names the configuration in
`GARAGE16_COVERAGE_RC`, `tests/helpers/coverage_env.py` `gui_env()` turns it into `COVERAGE_PROCESS_START` for
exactly those children (not for the server, Alembic or backup children), and
`scripts/release/release_check.py` runs `coverage combine` before the report. It deletes the old
`.coverage*` data files of the report directory first, never `.coveragerc`. The floors are unchanged and no
file is excluded (`tests/deploy/test_v106_coverage_children.py`). Outside the release gate nothing is measured
and the test environment stays as it was.

Below the goal since V0.9.8:

| Module | Why lower | Covered elsewhere |
|---|---|---|
| `server/ops/write_lock.py`, `server/ops/consistency.py` (parts) | the cross-process paths run in subprocesses (backup containers, scripts) | `tests/ops/test_backup_restore_drill.py` runs them for real |
| `server/core/security.py` (branches) | error branches of header parsing | — (to do) |
| `server/core/crypto.py` (branches) | the import-time fallback runs once per process | `tests/security/test_crypto.py` (functions) |
| `client/main.py`, `discord_bot/bot.py` | GUI / Discord event loops | window tests under xvfb, `test_discord_*` |

## Mutation check

`python -m scripts.dev.mutation_check` breaks the critical decisions one small change at a time
(comparison, arithmetic, boolean operator, constant) and runs the tests that guard them; every
change must make a test fail. Targets: the client address (`client_ip`), records, the write lock,
rate-limit windows, the distance axis, pedal crossings / point resolution / braking run. Mutants that
cannot change behaviour are listed with the reason (`EQUIVALENT`). V0.9.8: 159 mutants, **all killed**
(18 more listed as equivalent, each with its reason).

V0.9.9 adds the targets `lap_decision` (signal expectations, evidence, frame rate, gaps, jumps,
speed vs distance, acceleration, frozen frames, the decision record), `decision_status` (VALID /
INVALID / REVIEW → API fields, late findings), `integrity` (MAC, verify, path checks, quarantine,
release), `official` (which laps count), `upload_limits` (decoding limits) and `audit_chain`.
Full run over every target on the final code (V0.9.9.1, 2026-10-21, log in
`docs/archive/mutation_v0991/`): **371 mutants generated, 28 listed as equivalent (one key each, each with
its reason), 343 run — all 343 killed.** The same run on the code of the first V0.9.9 archive: 340
of 340 killed — but there 27 keys skipped 31 mutants, because two identical changes on one line had
the same description (e.g. both `- 1` in `clip(x - 1, 0, n - 1)`); three of those skipped mutants
were not equivalent (run separately: all three killed). Since V0.9.9.1 every description is unique
("… #2") and `tests/quality/test_mutation_keys.py` fails on a stale key or a key that would skip more
than one mutant.
The first V0.9.9 run had 39 survivors in `lap_decision` — the tests checked outcomes, not exact
values and limits; `tests/laps/test_decision_units.py` pins them with hand-computed numbers.
Run it after changing one of these functions (~40 minutes on 2 vCPU; not part of the gate).

## V1.0.1 — what the new account rules are tested with

| Rule | Tests |
|---|---|
| desktop sign-in only with a confirmed email; switch-off | `tests/accounts/test_open_server_accounts.py`, `tests/client/test_credentials.py` (real server over HTTP) |
| terms accepted again (website dialog, client checkbox, changed `TERMS_VERSION`) | `tests/accounts/test_open_server_accounts.py`, `tests/client/test_credentials.py` (real Tk window under xvfb), `tests/js/v101.test.mjs` |
| one token per PC: two PCs, list, disconnect, limit, revoke only that PC, locked account, export, deletion | `tests/accounts/test_open_server_accounts.py`, `tests/accounts/test_driver_deletion.py` (every FK table incl. `device_tokens`) |
| no enumeration: same sign-up answer, dummy hash for unknown addresses | `tests/accounts/test_open_server_accounts.py` |
| failed sign-ins per address (a correct password never counts), emails per address, expired windows dropped | `tests/accounts/test_open_server_accounts.py` |
| unique names (NFKC, case, invisible characters, reserved) and legacy duplicates | `tests/accounts/test_open_server_accounts.py`, `tests/teams/test_team_invitations.py` |
| unconfirmed sign-ups deleted (and the ones that must stay) | `tests/accounts/test_open_server_accounts.py` |
| fair-play hold, admin release with records, off switch, kept by revalidation | `tests/laps/test_fair_play.py` |
| DPAPI storage (simulated: Linux has no DPAPI), migration of 1.0.0 files, foreign files, failing DPAPI | `tests/client/test_credentials.py` |
| migration 0019 up/down on SQLite and PostgreSQL, on filled databases | `tests/db/test_migrations.py`, `tests/db/test_migrate_filled_db.py`, `scripts/dev/test_against_postgres.sh` |
| security headers, no inline scripts/handlers, docs links, versions | `tests/docs/test_release_v101.py`, `tests/deploy/test_reverse_proxy.py` (real Caddy) |

## V1.1 — what the new parts are tested with

Tests are named `test_v110_*.py` and `v110_*.test.mjs`. Sign-in services, the Ohne Speed sheet and LMU are stand-ins: no real
Google, Discord or Steam sign-in, no real fetch by the server and no real drive was tested. The overlays were compared with the server's
lap analysis on synthetic laps (`scripts/dev/overlay_benchmark.py` measures frame rate and load under Linux only).

## V1.2.1.1 — deleting laps, and the fastest strategy

| Rule | Tests |
|---|---|
| a lap somebody keeps as a reference is never deleted on the storage page; nothing but what was shown is; two requests at the same moment; files that changed | `tests/laps/test_v1211_storage.py` (SQLite, and with PostgreSQL in a process of its own) |
| no strategy is faster than the one named, or the distance named is true | `tests/client/test_v1211_strategy.py` against `tests/client/strategy_reference.py`; more and larger: `python -m tests.client.strategy_evidence` (`docs/STRATEGY.md`) |

## Not yet proven (the 9.9/10 checklist, honestly)

| Item | State |
|---|---|
| Overlays (V1.1, Beta) | **open** on a real PC with LMU: visibility, click-through, hotkeys, scaling, lost telemetry frames, accuracy on real laps (`docs/CLIENT_BUILD.md`) |
| Sign-in with Google, Discord, Steam (V1.1) | **open** against the real services; tested against stand-ins |
| Laps without an LMU time (V1.1) | **open** — that this is why laps were missing is an assumption; tested with artificial drives through the real parser |
| Reference times of Ohne Speed (V1.1) | parser checked against one CSV export (22.12.2026); **open**: the server's own fetch |
| How LMP2 and LMP3 refuel (V1.2.1.1) | **open** — no measured stop; the calculator says "?" and calls no plan the fastest until the driver made a stop or typed the rate in |
| Clean-room install + full CI run | done locally in a fresh Python 3.12 environment, also as an ordinary user from the unpacked archive; the GitHub pipeline runs on the next push |
| Mutation tests for critical calculations | done for the listed targets (`scripts/dev/mutation_check.py`), V0.9.9 including the track-limit decision, integrity, quarantine, upload limits, record release; `server/laps/track_limits.py`'s rule functions and `server/laps/validation.py` are not yet targets |
| False positives / negatives of the track-limit check on labelled data | done on **synthetic** labelled laps (truth from geometry); **open on real laps** — `docs/NAS_MESSUNGEN.md` Teil D, `scripts/ops/trackcheck_eval.py --labels` |
| Real LMU laps as versioned regression corpus | **open** — needs recorded laps from the NAS (reference values must not come from the same algorithm) |
| Load test with fixed data volume on the target hardware | **open** — `scripts/dev/load_test.py` exists; to be run on the NAS with a defined data set; p95/p99 to be recorded per release |
| Monitoring with alerting | V1.0.9: faults go to a Discord webhook (`server/ops/alerts.py`), tested against a stand-in; **open** against the real Discord and on the NAS. Total failure of the NAS: only an outside monitor (Admin guide, chapter 13) |
| Migration and rollback in staging | partial — every migration on filled databases (SQLite) and on PostgreSQL; no staging instance |
| External penetration test | **open** |
| Shared rate limiter for several workers | not needed with one worker (ADR-1); required before scaling out |
| Accessibility audit (screen reader, contrast measurement) | partial — keyboard focus styles, labels, tables scroll; no audit |
| DPAPI on a real Windows PC (V1.0.1) | **open** — the Windows calls are exercised only by the GitHub Windows build and by the first real start; the storage logic around them is tested with a stand-in |
| Limits of the comparisons with known laps (V1.0.9) | **open on real laps** — measured on model laps only; `python -m server.ops.check_lap_integrity --compare` on the NAS shows the real distribution |
| Tray icon and record window (V1.0.9) | **open** on a real PC with LMU: focus, exclusive fullscreen, Explorer restart, scaling (`docs/CLIENT_BUILD.md`); the Windows calls run in the workflow `client-windows` |
| Early answers of the upload gate through Cloudflare (V1.0.9) | **open** — tested over real sockets and through a real Caddy on Linux; an answer that gets lost only means "try again" for the client |
| Fair-play rule on real data (V1.0.1) | **open** — how often real new drivers are held, and whether 10 laps is the right threshold |
| CSP in every real browser / the WebView2 analysis window (V1.0.1) | partial — no inline scripts or handlers, every page opened in Chromium by `browser_check`; WebView2 open |
| Code-signed installers | **open** — free signing asks for an open-source licence, the request is prepared (`docs/SIGNPATH_ANFRAGE.md`); releases carry `SHA256SUMS.txt` meanwhile |
