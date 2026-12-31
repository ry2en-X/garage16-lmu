# Garage16 — architecture (V1.2)

How the parts fit together, where data lives, and the decisions behind the design. Written so
that someone who has never seen the project can run, change and repair it.

## Components

```
 Windows PC (each driver)                       Server host (Synology NAS or VPS, Docker)
 ┌──────────────────────────┐                   ┌─────────────────────────────────────────────────────┐
 │ Le Mans Ultimate          │                  │  caddy (reverse proxy; web/ only without Pages)      │
 │   shared memory           │                  │     │  X-Forwarded-For rewritten / appended          │
 │        │ 60 Hz            │   HTTPS          │     ▼                                                │
 │ Desktop client (1.2.1.1)  │ ───────────────▶ │  server (FastAPI, uvicorn, 1 worker)                 │
 │  reader → recorder →      │  upload: signed  │     │ SQL                  │ files                   │
 │  lap file (parquet) →     │  envelope + file │     ▼                      ▼                         │
 │  uploader (retries)       │                  │  db (PostgreSQL 16)    telemetry_data volume         │
 │  optional analysis window │ ◀── web pages ── │     ▲                      (one parquet file per lap) │
 └──────────────────────────┘                   │     │                      ▲                         │
                                                │  discord_bot (reads records, announces)              │
 Browser ─▶ Cloudflare Pages (web/, function) ▶ │  backup (optional profile: consistent backups)       │
                                                │  cloudflared (optional: tunnel instead of open port) │
                                                └─────────────────────────────────────────────────────┘
```

| Part | Responsibility | Never does |
|---|---|---|
| Desktop client (`client/`) | read LMU's shared memory, cut laps, write one parquet file per lap with its metadata, sign and upload, retry transient failures, keep laps until accepted | judge validity on its own authority (the server decides, the client's verdict is one input) |
| Server (`server/`) | authenticate, verify the upload signature, validate the lap (plausibility, track limits), store file + row atomically, compute records, serve the analysis | trust client-supplied paths, names or headers without checking |
| Web frontend (`web/`) | the pages; every analysis is computed by the server, the browser only draws and filters | hold data the server does not have |
| Pages function (`web/functions/_middleware.js`) | on Cloudflare Pages: pass `/api/*` and the old API paths to the NAS with the visitor's address, fill each page's title for link previews | cache anything private |
| Strategy (`client/strategy/`, V1.2) | the stint and energy calculator: counts in the telemetry loop, files and requests in a thread of its own; window and overlay read it. What it computes, with which inputs and limits: [`STRATEGY.md`](STRATEGY.md) |
| Overlays (`client/overlays/`, V1.1, Beta) | a process of their own that draws windows over the game from a shared memory area the recorder writes; loads reference laps at the start of a session and keeps them on the PC | read LMU; hold up or take down the recording |
| Discord bot (`discord_bot/`) | announce new records, answer slash commands, link accounts and channels | read passwords, tokens or emails (V1.0.9: with its own database role it cannot, `server/ops/bot_role.py`) |
| Caddy (`docker/Caddyfile`) | TLS, compression, forward the API (and the old API paths), set the forwarding header; static files and page titles only when the NAS serves the website | — |
| Backup (`docker/backup-loop.sh`, `scripts/ops/backup.sh`) | database dump + file archive from ONE moment, checked, with manifest; leaves its success or failure where the server's alarm reads it (V1.0.9) | publish an unchecked or partial backup |

## Code layout

```
server/
  main.py            the app: middlewares, /health, mounts api/v1 under /api/v1
  api/upload_gate.py the upload's token, places and limits, checked before the body is read (V1.0.9)
  api/legacy.py      the paths of V1.0.1, translated before routing (old clients)
  api/caching.py     Cache-Control + ETag of public and analysis reads
  api/v1/            one module per area: telemetry (laps/upload), analysis, circuits, stints, auth_providers,
                     my_laps, overlays, references,
                     leaderboard, drivers, accounts, web_sessions, account_data, teams, admin, dashboard,
                     notes_goals, llm, legal, pages (slugs, page titles)
  core/              config, env (GARAGE16_* / LMU_GARAGE_*), database, models, slugs, security,
                     crypto, rate_limit, client_ip, request_context, storage, versioning
  laps/              validation, lap_check, lap_decision, lap_compare and lap_trace (against stored laps, V1.0.9),
                     track_limits, track_surface, official, records, record_news, review, integrity,
                     leaderboard_ranking, fair_play, schemas (upload contract)
  analysis/          telemetry_analysis (loading, grid, delta), corners, racing_line, distribution,
                     comparison, lap_access, telemetry_channels, distance_axis, lap_insights,
                     analysis_cache, analysis_reference, stints, telemetry_health
  references/        ohne_speed: reference lap times from outside, fetched once a day (V1.1)
  accounts/          identities, sign_in_services, client_sign_in (V1.1), auth, sessions, password_security (V1.0.9), names, driver_lifecycle, email_provider,
                     client_versions, discord_link, team_lifecycle, schemas, team_schemas
  llm/               the read-only interface for AI assistants (MCP and REST)
  catalog/           catalog (venues, layouts, classes), car_identity, schemas
  ops/               write_lock, audit, upload_log, telemetry_lifecycle, consistency,
                     background (V1.0.6: automatic release, outline warm-up), figures_refresh,
                     alerts (V1.0.9: faults to a Discord webhook), bot_role (V1.0.9)
web/
  index.html         loads /v/<version>/js/main.js (versioned files, cached a year)
  js/main.js         starts the router
  js/core/           api, router (history API), routes (THE table of pages), link (THE link
                     builder), copy_link, i18n, format, state, tracks, activity, terms_gate, …
  js/pages/          one module per page, loaded when opened
client/
  telemetry/, uploader/, gui/   recording, upload queue, windows
  overlays/          V1.1: the overlay process (see its __init__.py)
  js/analysis/, js/stints/, js/legal/   the analysers' parts, the legal texts
  functions/         the Cloudflare Pages function
scripts/ops|dev|release/   operator tools · developer tools · release gate and website build
tests/<topic>/      accounts, analysis, api, client, core, db, deploy, docs, laps, leaderboard,
                     ops, quality, security, teams, web — plus tests/js (jsdom) and helpers
```

A page address (`/leaderboard/fuji-speedway/hypercar`) is matched by `web/js/core/routes.js`, which
turns slugs back into names (the catalog) and hands the page its parameters (`routeQuery()`); every
link is built by `web/js/core/link.js`. The server knows the same pages for link previews
(`server/api/v1/pages.py`, tests keep both lists equal).

## Data

| Where | What | Kept |
|---|---|---|
| PostgreSQL | drivers, connected PCs (`device_tokens`, V1.0.1), laps (metadata, verdict, figures), records, teams, sessions, invitations, upload log, audit log | until deleted; upload log 30 days; audit log 365 days; unconfirmed sign-ups 7 days |
| PostgreSQL (V1.1) | linked sign-ins (`driver_identities`), sign-ins under way (`sign_in_flows`, `client_sign_ins`), reference laps, reference times | until removed; sign-ins under way for minutes |
| `telemetry_data` volume | one parquet file per lap, content-addressed (`<sha256>.parquet`) | as long as its lap |
| Client PC | (V1.1, overlays on) up to 60 reference laps, own goal and track-limit places; laps not yet accepted, the client's config (token and secret DPAPI-encrypted on Windows, V1.0.1) and log | until uploaded / by the driver |
| Backups | `garage16_<stamp>/` = dump + file list + manifest; the files once in `telemetry-store/` (V1.0.2) | 14 days (configurable); a stored file as long as a backup lists it |

Details per field and the deletion rules: `docs/DATA_PROTECTION.md`.

## The upload lifecycle

0. **Before the body is read** (V1.0.9, `server/api/upload_gate.py`, an ASGI layer around the upload route): token (401 / 403) →
   a free place, in total and per driver (503 / 429 with `Retry-After`) → rate limit → size (413). Without a known token next
   to nothing of the body is taken, chunked bodies are counted while they arrive.
1. Client: the lap file and a JSON envelope (metadata, client version, sha256 of the file); the
   envelope is signed with the driver's client secret (HMAC).
2. Server, in this order — each step refuses before anything is kept:
   envelope is a JSON object → client not too old (426 `UPDATE_REQUIRED`) → signature (401) →
   metadata schema (400) → file streamed to a temp file in the target folder with a size limit
   (413) → sha256 matches (400) → already stored? (idempotent: same answer, `duplicate: true`).
3. Under the **shared write lock** (`server/ops/write_lock.py`; 503 `MAINTENANCE` while a backup runs):
   temp file renamed to its final content-addressed name (atomic, same folder) → one transaction:
   validity check, lap row, record evaluation (serialised per track and car model: advisory lock on
   PostgreSQL) → commit. Any failure: rollback, and the file is removed unless a committed lap
   points at it.
4. Every attempt is recorded in `upload_events` with its request id (`server/ops/upload_log.py`).

V0.9.9 additions, in the same order: the temp file is created new-only and never through a symlink
(`O_EXCL | O_NOFOLLOW`, mode 0600) in a folder that must resolve inside the storage root; the file's
footer must announce ≤ 200,000 rows, ≤ 1,000 columns and ≤ 512 MiB uncompressed before anything is
decoded (`telemetry_analysis.check_limits`, also on every later read); the lap row stores the
received size, the upload's request id and the server's MAC; the decision may hold the lap
(`review_status = held`); an audit event `lap.accepted` is appended last in the transaction; after
the commit the original is made read-only (0440).

## The lap check: from file to decision (V0.9.9)

```
file ──► 1 input        schema, ranges, required fields          schemas.py, validation.py
     ──► 2 time axis    order, restarts, duplicates, gaps         validation.py, lap_decision.py
     ──► 3 position     distance vs speed, jumps, acceleration    validation.py, lap_decision.py
     ──► 4 track limits LMU's flags + Garage16's measurements     track_limits.py
     ──► 4b comparison  time, sectors, track, car, copies vs known laps  lap_compare.py (V1.0.9, REVIEW only)
     ──► 5 decision     VALID / INVALID / REVIEW, evidence count  lap_decision.py
     ──► 6 record       laps.validation (findings with place, source, tier, validator versions,
                        data quality, evidence), audit event      lap_check.py, audit.py
                 │
                 ├─ INVALID  is_valid = false: never counts
                 ├─ REVIEW   is_valid = true, review_status = held: stored, analysable, NOT official
                 │           until an admin clears it → then records are evaluated (admin.review_lap)
                 └─ VALID    official at once: records evaluated in the upload transaction
official = is_valid AND review_status NOT IN (held, quarantined, not_scored)  server/laps/official.py
```

One function judges both new uploads and stored laps (`lap_check.check_lap`, used by
`scripts/ops/revalidate_laps.py` and `scripts/ops/trackcheck_eval.py`): the same file, stored inputs and rule
versions give the same verdict. A lap already stored is never taken out of the leaderboards by a
later re-judgement or by a finding linked from its next lap — it stays `pending` (counting
provisionally) until an admin decides or `revalidate_laps --apply --hold` is run on purpose.

## Originals, derived data, integrity (V0.9.9)

| What | Where | Changes? |
|---|---|---|
| the received original | `telemetry_data/driver_<id>/<track>/<car>/<sha256>.parquet`, mode 0440 | never (content-addressed; a retry of the same bytes lands on the same name) |
| its fingerprint | `laps.telemetry_hash` (sha256 of the bytes as received), `telemetry_bytes`, `upload_request_id`, `integrity_mac` | only by `integrity_check --backfill/--resign` (audited) |
| derived data | `laps.validation`, `laps.lap_stats`, analysis cache (memory) | recomputed from the original at any time |
| history | `audit_events` (chained HMAC), `upload_events` (30 days) | append-only (trigger); pruning records its anchor |

Integrity is checked on every analysis access (size, sha256 — cached per unchanged file for at most
10 min, "unchanged" = same size, mtime, ctime, inode — and MAC), by `scripts/ops/integrity_check.py`,
before every re-judgement, and when a backup is restored (`consistency_check --deep`: hash, size,
MAC, audit chain; V0.9.9.1 also the chain head against the manifest's `audit_head`, before the
switch). A failure quarantines the lap.

## Trust boundaries

| From → to | What is trusted | What is checked instead |
|---|---|---|
| desktop client → server | nothing in the content: `is_valid`, reasons, lap time, sector times, the file itself are claims | token before the body, signature (who sent it), schema, plausibility, telemetry duration against the reported time, track-limits signals, data quality, motion physics, comparison with known laps, reuse of a file or a near copy |
| proxy → server | the client address only from configured proxies (ADR-8) | — |
| database ↔ files | neither alone | sha256 + size + MAC tie a lap row to its file and lap time |
| backup → restore | nothing | manifest sha256, every file's hash, every lap's MAC, the audit chain |
| browser → web pages | nothing from other origins | CSP `script-src 'self'`, no framing (`frame-ancestors 'none'`), `nosniff` (Caddy, V1.0.1); the API sets its own headers |
| new account → leaderboards | nothing until the email is confirmed and the driver has a track record | desktop sign-in only with a confirmed email; a new driver's lap that beats the Garage16 Best of others waits in the review queue (ADR-14) |
| admin → server | one shared token (no per-person accounts) | compared in constant time, wrong tokens limited per address (V1.0.9); every admin decision is an audit event |

Not covered: a client that fabricates a completely consistent lap (the driver controls the client; the signature
proves the sender, not the game), and an attacker with the integrity key AND database write access (ADR-12).

## The analysis pipeline

`load_lap` (parquet, memory-mapped) → time must not run backwards (a restart is refused) →
**distance axis** at telemetry rate (`server/analysis/distance_axis.py`: LMU's `lap_dist` where it advances,
the samples in between placed by integrated speed; repeated polls dropped; short NaN gaps bridged
for the axis only) → resampling onto a common distance grid → channels, delta (time at equal
distance), corners (detected on the mean speed of both laps, measured on raw samples, each point
with its resolution `res`), racing line, track surface. Results are cached in memory by file hash
and `ANALYSIS_CACHE_VERSION`; the cache is never a data source (a restart recomputes the same).

The **reference axis is distance along the lap** for every comparison: two laps are compared at the
same metre. Definitions, units and tolerances of every metric: `docs/QUALITY.md`.

## Consistency and recovery

* `server/ops/consistency.py` / `scripts/ops/consistency_check.py`: database ↔ files, figures versions,
  metadata, dangling rows; dry run by default; deletions re-check right before deleting.
* Backup: write lock exclusive → dump + the new files into the store + the list → checks → manifest
  → one rename publishes (`docker/telemetry-store.sh`).
* Restore (`scripts/ops/restore.sh`): check → stage in a new database and volume → validate there
  (migrations, every file's sha256) → swap the databases in one transaction → swap the files →
  verify the running server; any failure returns to the state before (`docs/ROLLBACK.md`).

## Architecture decisions

**ADR-16 Website on Cloudflare Pages, the NAS answers the API (V1.0.2).** The files come from
Cloudflare, versioned under `/v/<hash>/` (cached a year); the Pages function keeps ONE address for
pages and API, so cookies, CSRF checks and CSP stay as they were, and sends the visitor's address
with a shared secret (otherwise every visitor shares one rate limit). Caddy can still serve the
website (the same code), so Pages is a choice, not a dependency.

**ADR-17 The old API paths translated inside the server (V1.0.2).** No redirects (a POST would lose
its body with many clients), one table (`server/api/legacy.py`); the proxies route precisely the old
API paths so that look-alike page addresses (`/leaderboard/<track>`, `/teams`) reach the website
even when a link-preview bot sends `Accept: */*`.

**ADR-21 Only what would count waits for an admin (V1.1).** A lap that only left the track is compared with the driver's own official
laps (same track, car model, class): beating the Team or Garage16 Best implies beating the own one. Otherwise it becomes `not_scored`;
when a best goes away, such laps come back into review (`server/laps/scoring.py`). Suspicions of cheating always go to review.

**ADR-22 A service proves who somebody is, an email address never does (V1.1).** Accounts are tied to the service's fixed user id.
Linking needs a sign-in to the account or a code from its mailbox, typed in the same browser. No token of a service is stored.

**ADR-23 Overlays cannot cost a lap (V1.1).** The telemetry loop only copies numbers into a shared area without a lock; drawing,
files and network live in another process that may crash and is restarted a few times. Only official laps are references.

**ADR-1 One server process, state in memory.** Rate limits and the analysis cache live in the
process (`GARAGE16_WORKERS=1`). For a circle of friends this is enough and needs no Redis; with
more workers each has its own counters (the server logs a warning). Revisit before running several
workers or hosts: a shared limiter (Redis or the proxy's) is then required.

**ADR-2 Telemetry as files, metadata in the database.** Parquet files are large and append-only;
the database holds what is queried. The two are kept together by content addressing, the
transactional upload, the write lock for backups and the consistency check.

**ADR-3 Content-addressed lap files.** The file name is its sha256: retries cannot duplicate files,
a changed file is detectable (`--deep`), restore validation can verify every file.

**ADR-4 The server decides validity.** The client's verdict is one input; LMU's own signals,
Garage16's heuristics and admin decisions are stored separately with their source and rule version
(`laps.validation`, `track_limits.py`). Garage16's own heuristics are tiered: one that is not yet
validated against real recordings sends a lap to the admin review queue instead of invalidating it
(V0.9.3.1; the tiers per rule: Admin → Track-limits review, `GET /admin/track-limits/rules`).

**ADR-5 Distance as the comparison axis.** Laps differ in time, not in track; comparing at equal
distance makes "where" meaningful. LMU refreshes `lap_dist` at a low rate, hence the speed-integrated
axis between its updates (V0.9.5), verified against simulated laps with known values (V0.9.7).

**ADR-6 Backups without stopping the stack.** A short exclusive write lock instead of downtime:
reading continues, uploads wait (the client retries 503), the lock gives up on its own after a
configurable time so a killed backup cannot block uploads.

**ADR-7 Restore by staging and renaming.** Never drop the live database: restore into a new one,
validate, then swap names in one transaction; the old state stays as rollback point until cleaned up.

**ADR-8 Trust forwarding headers only from configured proxies, read from the right.** A header the
client writes himself cannot change the address the rate limits count (`server/core/client_ip.py`).

**ADR-9 The tested tree is the published tree.** The release archive is built from the staged copy
the gate ran on; its hash is in the report (`scripts/release/release_check.py`).

**ADR-10 REVIEW holds, VALID needs evidence (V0.9.9).** A lap that cannot be checked is not valid by
default: missing or unreadable signals, gaps, implausible motion or another driver's file make it
REVIEW, and REVIEW keeps it out of leaderboards and records until an admin decides. Records are
evaluated at that moment, never retroactively announced for laps that were faster in the meantime.
Laps flagged before (`pending`) keep counting so that no stored record changes on an update.

**ADR-11 Integrity by hash + server MAC, not by client signatures (V0.9.9).** The sha256 is taken over
the bytes as received; the server signs (HMAC, its own key, `GARAGE16_INTEGRITY_KEY`, rotatable) the
lap's id, driver, hash, size and lap time. A client cannot produce this proof. It detects any change
after storage and any edit of hash, size or lap time by somebody without the key — including a
manipulated backup. It says nothing about the lap before the upload.

**ADR-12 Audit log as a keyed hash chain (V0.9.9).** Each event's MAC covers the previous MAC and the
event; a trigger refuses updates. Whoever holds the key and the database can rewrite the whole chain:
the head is therefore copied into every backup manifest (kept off the server). The driver id is not
part of the chain so a deletion request can be honoured without breaking it.

**ADR-13 One token per PC, one secret per account (V1.0.1).** `POST /accounts/desktop-login` issues a
token per PC (`device_tokens`, hash only, a name and dates), so connecting a second PC no longer
disconnects the first; the oldest is dropped above `GARAGE16_MAX_DEVICES`. The per-driver token
(`drivers.token_hash`) stays valid for clients connected before and for the "advanced" token login —
`server/accounts/auth.py` accepts both. The client secret (HMAC key) stays per account: queued laps of every PC
keep uploading, and rotating it remains one action. Revoking with a PC's token disconnects only that PC.

**ADR-14 Fair play by review, not by trusting the client (V1.0.1).** The client holds the HMAC key, so
a signature proves the account, not the lap. Besides the telemetry checks (ADR-4, ADR-10) one cheap
rule covers the case that matters most on an open server: a driver with fewer than N official laps
whose lap would beat the Garage16 Best of *others* is held (`server/laps/fair_play.py`) — same mechanism as
REVIEW, records evaluated when an admin clears it. First laps on a combination and slower laps never
wait, so normal use does not reach the admin.

**ADR-15 Accounts that do not reveal themselves (V1.0.1).** Sign-up answers the same for a new and a
registered address (the mailbox learns the difference), unknown addresses cost a password hash on
sign-in, and failed sign-ins and emails are limited per address (hashed, in memory) as well as per
IP. Driver names are unique in a normalised form (`server/accounts/names.py`: NFKC, case-folded, invisible
characters removed) so a newcomer cannot appear as an existing driver; names duplicated before
V1.0.1 keep a NULL key rather than being renamed by a migration.

**ADR-18 A suspicion holds a lap, it never rejects it (V1.0.9).** The comparisons with known laps (time, sectors, length, line, car,
near copies) can be wrong after a game update or for an unusual lap. They therefore only send a lap to the review queue, stay
silent without enough known laps from official results, and are excluded from the automatic release. The hard limits of
`validation.py` are unchanged. Stored laps are not judged again by an update.

**ADR-19 A password change ends what the old password opened (V1.0.9).** A reset ends all web sessions and all open reset links, a
change all other sessions. Connected PCs stay: they hold a token of their own, and queued laps must not get stuck.

**ADR-20 Faults are told once (V1.0.9).** The server checks itself every minute and writes each fault once and one all-clear to a
Discord webhook; the state is a file in the telemetry volume and survives restarts. A failing webhook never disturbs the
server. The NAS cannot report its own total failure: that needs a monitor outside (Admin guide, chapter 13).
