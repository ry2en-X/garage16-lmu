# Garage16 — deployment & operations reference

The technical reference for running a Garage16 server: access variants, frontend placement,
backups, storage cleanup, moving the server, monitoring, migrations, secrets, every server setting,
credentials, moderation and tests. For the step-by-step on the operator's NAS (in German) see
[`docs/ADMIN_GUIDE.md`](ADMIN_GUIDE.md); for drivers [`docs/FRIENDS_GUIDE.md`](FRIENDS_GUIDE.md).

## Production deployment

Platform-neutral by design: the same `docker-compose.yml` runs on a
Synology NAS or a VPS unchanged — only `.env` values and which `docker
compose` command line you use differ. Two independent choices:

1. **How the outside world reaches you** — Cloudflare Tunnel (no open
   router port, good for a NAS behind home internet) or a direct reverse
   proxy with Caddy's automatic HTTPS (needs a public IP, typical for a
   VPS). See "Access variant" below.
2. **Where the frontend is served from** — bundled with the API behind
   the same Caddy instance (default), or deployed separately to
   Cloudflare Pages (stays untouched across a server move). See
   "Frontend" below.

```
cp .env.example .env      # fill in real secrets — see comments in the file
```

### Access variant A — Cloudflare Tunnel (Synology NAS, no open port)

No inbound port needs to be opened on your router at all — `cloudflared`
makes an outbound-only connection to Cloudflare's edge, which then
carries traffic to this stack.

**One-time Cloudflare setup** (before first `docker compose up`):
1. [Cloudflare Zero Trust dashboard](https://one.dash.cloudflare.com/) →
   Networks → Tunnels → Create a tunnel (choose "Cloudflared").
2. Name it, copy the **token** it gives you into `.env` as
   `CLOUDFLARE_TUNNEL_TOKEN`.
3. Under that tunnel's **Public Hostname** tab: add a hostname (e.g.
   `garage16.yourdomain.com`), pointing at service type `HTTP`, URL
   `reverse_proxy:80` (that's the Docker service name + port from
   `docker-compose.yml` — Cloudflare resolves it because `cloudflared`
   runs on the same Docker network).
4. Leave `CADDY_SITE_ADDRESS` unset in `.env` (defaults to `:80` —
   internal only, no certificate needed; Cloudflare's edge terminates
   the public HTTPS connection).

**Run:**
```
docker compose --profile tunnel up -d
docker compose logs -f server
```

**Quick Tunnel (no account, no domain — for testing).** A container running
`cloudflared tunnel --url http://reverse_proxy:80` gives a random
`https://….trycloudflare.com` address without any Cloudflare account. Cloudflare offers this for
testing and development only, without uptime guarantee, and **the address changes every time that
container is recreated** — every desktop client that has the old address baked in or saved then
loses the server (only a manual "Reconnect account…" with the new address helps; a move announced
via `GARAGE16_MIGRATED_TO` needs the old address to still answer). Do not recreate it casually,
and switch to a named tunnel with your own domain before inviting people broadly
(`docs/ADMIN_GUIDE.md`, chapter 10; `docs/RUNBOOKS.md` has the recovery steps).

**On Synology specifically:** Container Manager (DSM 7.2+) or
Portainer both work directly with this `docker-compose.yml` — in
Container Manager, create a new Project, point it at the folder
containing this file, and it detects the compose file automatically
(Container Manager calls it a "project" and handles `.env` the same
way). One Synology-specific note: Docker's named volumes (`db_data`,
`telemetry_data`, etc.) land under
`/volume1/@docker/volumes/<project>_<volume>/_data` — useful to know if
you ever need to browse them directly in File Station, but you never
need to reference that path in any config file (that's the whole point
of using named volumes instead of NAS-specific bind mounts here).

### Access variant B — Direct reverse proxy (VPS, public IP)

Caddy terminates a real Let's Encrypt certificate directly.

**Prerequisites:** a domain's DNS A/AAAA record pointing at the VPS's
public IP, and ports 80+443 reachable from the internet (most VPS
providers allow this by default; check your provider's firewall/security
group if not).

**Set in `.env`:**
```
CADDY_SITE_ADDRESS=garage16.example.com
```
(leave `CLOUDFLARE_TUNNEL_TOKEN` blank — the `tunnel` profile isn't
started in this variant, so it's simply unused either way)

**Run:**
```
docker compose -f docker-compose.yml -f docker-compose.vps.yml up -d
docker compose logs -f server
```

`docker-compose.vps.yml` only adds one thing on top of the base file:
publishing ports 80/443 on `reverse_proxy` (see that file's comments).
Everything else — images, volumes, healthchecks, migrations-on-start —
is identical to variant A.

### Umstieg NAS → VPS (switching variants later)

No code changes, no rebuild of the application images. On the new host:
1. Copy `.env`, `docker-compose.yml`, `docker-compose.vps.yml`, and
   `docker/` over.
2. Restore the database and telemetry volumes from a backup (see
   "Backups" below) — or start fresh if this is a clean move.
3. Update `.env`: set `CADDY_SITE_ADDRESS` to your domain, clear
   `CLOUDFLARE_TUNNEL_TOKEN` (or keep both set and just run whichever
   command line you want — unused variables don't hurt).
4. `docker compose -f docker-compose.yml -f docker-compose.vps.yml up -d`
   instead of the `--profile tunnel` command.
5. Point the domain's DNS at the new host and update
   `GARAGE16_CORS_ORIGINS` / `GARAGE16_FRONTEND_URL` if the domain
   changed. Desktop clients do NOT need reconfiguring by hand any more:
   set `GARAGE16_MIGRATED_TO` on the old server and they follow
   automatically — see "Moving the server later" below. **The new
   server must use the SAME `GARAGE16_SECRET_KEY` as the old one:** it
   encrypts every driver's stored client secret, so with a different key the
   restored secrets can't be decrypted and every desktop upload fails its
   signature check.

### The website on Cloudflare Pages (V1.0.2, the default for garage16.de)

The NAS then answers only the API; HTML, JavaScript, CSS, fonts and images come from Cloudflare.
Pages and API stay on ONE address (`garage16.de`): the Pages function (`web/functions/_middleware.js`)
passes `/api/*`, `/health` and the old API paths of desktop clients 1.0.x on to the NAS, so cookies,
CSRF checks and the CSP work unchanged, and it fills in each page's title and link preview from
`GET /api/v1/public/page-meta`.

1. **Tunnel hostname for the API.** In Zero Trust → Networks → Tunnels → your tunnel → Public
   Hostnames add `api.garage16.de` → `http://reverse_proxy:80` (Caddy still forwards to the app; the
   web blocks of the Caddyfile are simply unused). Keep the existing `garage16.de` hostname until
   step 3 is live.
2. **Secret for the visitor's address.** `python -c "import secrets; print(secrets.token_urlsafe(32))"`
   → `GARAGE16_EDGE_KEY=<value>` in the NAS's `.env`, `docker compose up -d server`. Without it every
   visitor arrives from Cloudflare's address and all share one rate limit.
3. **Pages project.** Workers & Pages → Create → Pages → *Direct Upload* (the GitHub Action deploys),
   name `garage16` (or set the repository variable `CLOUDFLARE_PAGES_PROJECT`). Settings →
   Environment variables (Production): `GARAGE16_API_ORIGIN=https://api.garage16.de`,
   `GARAGE16_EDGE_KEY=<the same value>`. Custom domains → add `garage16.de` (this replaces the
   tunnel's `garage16.de` hostname — remove that one).
4. **GitHub.** Repository → Settings → Secrets and variables → Actions: `CLOUDFLARE_API_TOKEN` (a
   token with *Cloudflare Pages: Edit*) and `CLOUDFLARE_ACCOUNT_ID`. From then on
   `.github/workflows/pages.yml` deploys after every green CI run on `main` (or by hand: Actions →
   pages → Run workflow). The build (`python -m scripts.release.build_web`) puts the files under
   `/v/<content hash>/` (cached a year), writes `_headers` (the same security headers as Caddy) and
   `_routes.json` (the function only runs for pages and the API).
5. **Check.** `https://garage16.de/health` → `{"status":"ok",…}`; a page such as
   `https://garage16.de/leaderboard` shows; `curl -s https://garage16.de/driver/<name> | grep '<title>'`
   shows the driver's name.

Clients and bookmarks need nothing: the address stays `garage16.de`. A client still configured with
a `….trycloudflare.com` address keeps talking to the NAS directly — Caddy serves the website and
the API there as before.

**Without Pages** (the website stays on the NAS): nothing to do — `docker/Caddyfile` serves `web/`,
the versioned files with a year of caching and the page titles (`/api/v1/public/page`, the server
reads `index.html` from the read-only mount `./web:/srv/web`).

### Cloudflare rules in front of the NAS (V1.0.2, free plan)

* **Cache Rule** (Caching → Cache Rules): *URI Path starts with* `/api/v1/public/` → *Eligible for
  cache*, Edge TTL *Use cache-control header if present*. The server answers those paths with
  `Cache-Control: public, max-age=30` (catalog and page titles 60, legal data 3600) and an ETag
  (`server/api/caching.py`): 100 visitors a minute cost the NAS one or two requests.
  Browser Cache TTL: *Respect existing headers*.
* **Rate limiting rule** (Security → WAF → Rate limiting rules): *URI Path* is in
  `/api/v1/accounts/login`, `/api/v1/accounts/signup`, `/api/v1/accounts/desktop-login`,
  `/api/v1/accounts/register`, `/api/v1/accounts/password-reset/request` (and the old
  `/accounts/…` twins) *or* starts with `/api/v1/laps/upload` / `/telemetry/upload`; *per IP*;
  e.g. 20 requests per 10 seconds → *Block* for 10 seconds (the free plan allows one rule with a
  10-second period). The server's own limits (`GARAGE16_RATELIMIT_*`) stay as the second stage.

### Backups

Two options — pick based on your setup, and re-read "Umstieg NAS → VPS"
above if you might migrate later (the containerized option travels with
you unchanged; the NAS-native one doesn't).

**Option 1 — NAS-native (Synology Task Scheduler):**
Control Panel → Task Scheduler → Create → Scheduled Task → User-defined
script. Run daily, script:
```sh
cd /volume1/docker/garage16   # wherever this project lives on your NAS
./scripts/ops/backup.sh /volume2/backups/garage16
```
(`scripts/ops/backup.sh` already handles `pg_dump` + the telemetry files
together — see that script's header comment. Point the destination
argument at your second disk/volume.) Ties you to
Synology's scheduler; re-do this step manually on a VPS.

**Option 2 — Containerized (works identically on NAS and VPS):**
```
docker compose --profile backup up -d
```
Runs `docker/backup-loop.sh` on a loop (default: daily, 14-day
retention — both configurable via `BACKUP_INTERVAL_SECONDS` /
`BACKUP_RETENTION_DAYS` in `.env`), dumping the DB and archiving
telemetry storage together into `${BACKUP_HOST_PATH}` (set this to a
real path — a second disk's mount point, a cloud-sync folder — or leave
it as a Docker-managed volume). No host-level cron or Task Scheduler
needed at all; the same `docker compose --profile backup up -d`
continues working unchanged after a NAS → VPS move.

Both write one folder `garage16_<stamp>/` (dump, file list, `manifest.json` with SHA-256, schema
revision, lap count) from ONE moment: the write lock (`server/ops/write_lock.py`) holds new uploads
off with 503 (the client retries) while running ones finish; the folder only appears once
everything is checked.

**Incremental since V1.0.2 (manifest format 2).** Telemetry files never change after the upload, so
they are kept ONCE in `<backup dir>/telemetry-store/`; a backup copies only the files that are new
since the last one and lists all files of that moment in `telemetry-files.txt` (`<bytes> <path>`).
The database is still dumped completely every time. Cleaning up removes backup folders older than
the retention (old-format folders with `telemetry.tar.gz` too) and then every stored file that no
remaining backup lists (`docker/telemetry-store.sh`). Copying a backup elsewhere therefore means
copying its folder **and** `telemetry-store/`. `restore.sh` takes both formats.

Either way: **periodically test a real restore**, not just that the
backup file exists. `./scripts/ops/restore.sh <backup-folder>` stages the backup in a new database and
volume, validates it there (migrations, every file's SHA-256), and only then switches — ending in
the validated backup or the state before, never a mix (`--rollback <stamp>`, `--cleanup <stamp>`)
— see `docs/ROLLBACK.md`.

### Tracks, classes and cars — nothing to enter by hand (V0.8.9)

Nobody has to maintain track, class or car lists. `server/catalog/catalog.py` holds a
small seeded list (12 tracks with search keywords, the 6 LMU classes with the
spellings LMU uses) so every known track and class exists before its first
lap, and everything else is **learned from uploaded laps**: a track layout
appears the first time LMU sends it, an unknown track or class becomes its own
entry, and cars are tied to the class LMU reports for them. LMU's raw class
string is kept in `laps.car_class_raw` (the readable name, e.g. "Hypercar" for
LMU's "Hyper", is in `laps.car_class`).

The seeded lists are best-effort. To see what LMU really sends on YOUR server
(and where a name or grouping should be adjusted in `server/catalog/catalog.py`):
```sh
docker compose exec -T db psql -U garage16 -d garage16 -c "SELECT track_name, car_class_raw, car_class, car_model, count(*) FROM laps GROUP BY 1,2,3,4 ORDER BY 1,2,4;"
```

### Telemetry storage cleanup

`scripts/ops/telemetry_cleanup.py` (V0.7.2) reports two kinds of drift
between the DB and the telemetry storage directory: a `Lap` row whose
file has gone missing (never auto-resolved — that's a data-loss event
worth a human looking at, not a silent fix), and a file on disk with no
matching `Lap` row (a genuine cleanup candidate, but only once it's
older than an hour — recent files might just be mid-upload, see the
script's own docstring for why that matters). Dry-run by default:
```sh
python -m scripts.ops.telemetry_cleanup          # reports only, deletes nothing
python -m scripts.ops.telemetry_cleanup --execute  # actually deletes confirmed orphans
```
**On a Docker deployment (NAS/VPS) use exactly this** — `docker compose exec`
does NOT inherit the database URL the container's entrypoint builds for the
server, so it has to be passed explicitly (otherwise the tool would look at
an empty SQLite default and every file would look orphaned; since V0.8.8 it
prints which database it uses and refuses `--execute` when that looks wrong):
```sh
docker compose exec -T server sh -c 'GARAGE16_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}" python -m scripts.ops.telemetry_cleanup'
# read the output first — only then, if the orphans are what you expect:
docker compose exec -T server sh -c 'GARAGE16_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}" python -m scripts.ops.telemetry_cleanup --execute'
```
Same caution as any destructive tool: read its dry-run output before ever
passing `--execute`.

### Moving the server later (NAS → VPS/domain)

Friends' clients keep the server address in exactly one place — their own
saved config (`client/config.py`) — and follow a move **automatically**;
nobody re-installs, re-registers or types a command. What you do:

1. Stand up the new instance (same Docker Compose, new host/domain,
   restore the DB — see Backup/Restore above) **with the same
   `GARAGE16_SECRET_KEY` in its `.env`** (without it the restored client
   secrets are undecryptable). It must be reachable via **https://**
   (Cloudflare Tunnel or Caddy both give you that).
2. On the **old** instance set `GARAGE16_MIGRATED_TO` to the new URL
   and restart it. It keeps working normally — this isn't a hard
   cutover — but `GET /health` now advertises the new address.
3. Every running client checks `/health` at startup and every ~10
   minutes. When it sees the move it verifies the new server answers,
   saves the new address, and switches — auth token, client secret,
   recorded laps, account and teams carry over untouched (they belong to
   the account, which lives in the database you restored). The friend
   just sees a line in the activity list.
4. When everyone has switched, decommission the old instance.

**Security model — why HTTPS on both ends is required.** A client only
follows a move announced over an `https://` connection to a server whose
certificate it verified, and only into another `https://` address; over
plain `http://` the announcement could be forged by anyone on the network,
so it is **not** followed automatically (the friend sees a notice to ask
you for the new address). The new address is probed with an unauthenticated
`GET /health` before anything is saved, and no credentials are sent to it
during that check. A malformed, unreachable or non-Garage16 target is
ignored and the working configuration is left untouched. Trust anchor:
the old server's TLS identity — if you can't trust what your own server
says, you have bigger problems. Developers/admins can still move a
plain-HTTP (LAN) client by hand with `python -m client.main --follow-migration`.

**A client that is too old for the new server** gets an `UPDATE_REQUIRED`
answer (HTTP 426), shows a plain-language banner, keeps every lap it
recorded meanwhile (they upload after the update), and offers an "Open
download page" button when `GARAGE16_CLIENT_DOWNLOAD_URL` is set. See
`docs/CLIENT_BUILD.md` for building and publishing the installer.

### Monitoring

Each service has a container-level healthcheck (`docker compose ps`
shows `healthy`/`unhealthy` per service — see `docker-compose.yml`):
`db` (`pg_isready`), `server` (`GET /health`, which itself checks DB
connectivity — see `server/main.py`), `discord_bot` (a heartbeat file
touched every poll cycle, since a bot has no port to probe directly —
see `discord_bot/bot.py`'s `_touch_heartbeat()`), and `reverse_proxy`
(Caddy's own admin API).

For actually being notified of an outage rather than having to run
`docker compose ps` yourself, the simplest option is an external
uptime-ping service hitting your public `/health` endpoint and posting
to a Discord webhook on failure — e.g.
[UptimeRobot](https://uptimerobot.com)'s free tier (HTTP(S) monitor +
its built-in Discord-webhook integration), checked every 5 minutes, no
extra container needed. A self-hosted alternative
([Uptime Kuma](https://github.com/louislam/uptime-kuma)) is a fine
upgrade later if you want history/dashboards, but is arguably more
infrastructure than a friends-and-league-sized deployment needs right
now — start with the external free-tier option and revisit only if it's
not enough.

### Database migrations

Run automatically as an explicit deploy step, before the app starts —
see `docker/entrypoint.sh` / `docker/entrypoint-discord-bot.sh` (both run
`alembic upgrade head`, a no-op if already at head). This happens
identically on every `docker compose up`, on NAS or VPS. See
`alembic/README.md` for the manual/local-dev equivalent.

### Secrets: .env vs Docker secrets

Every credential works either way, chosen per-value, no code changes:
- **Plain `.env`** (default, simplest — fine for a closed
  friends/league deployment): set the value directly, as shown in
  `.env.example`.
- **Docker secrets** (file-based, avoids credentials sitting in a
  Compose-visible environment variable, and secrets management via a
  team-shared vault becomes possible via a wrapper on top of it later):
  uncomment the `secrets:` blocks in `docker-compose.yml` (bottom of the
  file, plus one per service that needs them), create the referenced
  files under `./secrets/` (gitignored — see `.gitignore`) with just the
  raw secret value inside, and leave the corresponding plain `.env`
  values blank. `docker/entrypoint.sh` / `docker/entrypoint-discord-bot.sh`
  resolve either form transparently — see those files' comments.

## Server environment variables

Since V1.0.2 every setting is called `GARAGE16_<NAME>`; the old name `LMU_GARAGE_<NAME>` is still
read when the new one is not set (`server/core/env.py`, and the nested defaults in
`docker-compose.yml`), so an existing `.env` works unchanged. New in V1.0.2:
`GARAGE16_EDGE_KEY` (the secret shared with the Pages function, see above; empty = the visitor
header is ignored) and `GARAGE16_WEB_DIR` (where the server finds `index.html` for the page
titles; docker-compose.yml sets `/srv/web`).

All optional except where noted "REQUIRED in production" — sensible dev
defaults apply otherwise. Full list with production notes: `.env.example`.

| Variable | Purpose | Dev default |
|---|---|---|
| `GARAGE16_DB_URL` | Database connection string (Docker: assembled from `POSTGRES_*` pieces by the entrypoint script instead — see "Secrets" above) | `sqlite:///./lmu_garage_server.db` |
| `GARAGE16_STORAGE_DIR` | Where uploaded telemetry files land | `./server_telemetry_storage` |
| `GARAGE16_MAX_UPLOAD_BYTES` | Per-upload size cap | 50 MB |
| `GARAGE16_SECRET_KEY` | Fernet key encrypting `client_secret` at rest — **REQUIRED in production** | insecure built-in dev key (loudly logged) |
| `GARAGE16_REGISTRATION_SECRET` | If set (and registration is not open), sign-up needs this secret (`X-Registration-Secret`) — production needs it **or** `GARAGE16_OPEN_REGISTRATION=1` | unset — registration open |
| `GARAGE16_LLM_MAX_CONCURRENT` | V1.2.1.1: requests of AI assistants answered at the same time, all drivers together, one per driver (`server/llm/places.py`); more wait up to 20 s, then `503` / `429` with `Retry-After` | 2 |
| `GARAGE16_UPLOAD_MAX_CONCURRENT` / `GARAGE16_UPLOAD_MAX_PER_DRIVER` | V1.0.9: laps received and checked at the same time, in total / per driver (`server/api/upload_gate.py`); more wait up to 8 s, then `503` / `429` with `Retry-After` | 6 / 2 |
| `GARAGE16_UPLOAD_TIMEOUT_S` | V1.0.9: the longest time one upload may take, then `408` (the client tries again) | 600 |
| `GARAGE16_DRIVER_QUOTA_GB` | V1.1.2: disk space the laps of one driver may use; above it `503` and the laps wait on his PC. 0 = no limit | 20 |
| `GARAGE16_UPLOAD_MIN_FREE_GB` | V1.1.2: below this free space no lap is taken (`503`, the laps wait on the PCs). 0 = no limit | 5 |
| `GARAGE16_ADMIN_TOKEN` | Token for the `/admin/*` moderation endpoints (`X-Admin-Token`) — unset means those endpoints 503. V1.0.9: use at least 32 random characters; a shorter one still works, with a warning at every start and in the admin area | unset |
| `GARAGE16_RATELIMIT_ADMINTOKEN_MAX` / `_WINDOW` | V1.0.9: WRONG admin tokens per address and window (seconds), then `429`; right ones never count, and a token of 32 characters or more always gets in | 20 / 900 |
| `GARAGE16_REQUIRE_HTTPS` | If `1`/`true`, rejects requests not forwarded as HTTPS by a reverse proxy | unset — off |
| `GARAGE16_ENV` | Only the literal string `development` gets dev defaults; anything else (including unset) is treated as production and hard-fails without real secrets | `development` |
| `GARAGE16_CORS_ORIGINS` | Comma-separated allowed origins for the web frontend — include the Cloudflare Pages domain here if the frontend is deployed separately | `http://localhost:5173` |
| `GARAGE16_MIN_CLIENT_VERSION` | Uploads from an older `client_version` are rejected with 400 | `0.5.3` |
| `GARAGE16_LOG_FORMAT` | `text` or `json` | `text` |
| `GARAGE16_DB_POOL_SIZE` / `GARAGE16_DB_MAX_OVERFLOW` | PostgreSQL connections: kept open / opened on top when needed (ignored for SQLite). Their sum minus 5 is how many requests are worked on at once, the others wait up to 20 s | 10 / 35 |
| `GARAGE16_INTEGRITY_KEY` | V0.9.9: key of the server's MACs over stored laps and the audit log (`server/laps/integrity.py`); comma-separated for rotation (first signs, all verify). Empty = derived from `GARAGE16_SECRET_KEY`. | empty |
| `GARAGE16_AUDIT_RETENTION_DAYS` | V0.9.9: days the audit log is kept (minimum 30). | 365 |
| `GARAGE16_TRUSTED_PROXIES` | V0.9.8: whose `X-Forwarded-For` is believed (addresses / networks, or `private`); read from the right, so a header the visitor writes himself never changes the address the rate limits count (`server/core/client_ip.py`). docker-compose sets `private` (the app publishes no port). Empty = the socket address. | empty (compose: `private`) |
| `GARAGE16_RATELIMIT_*_MAX` / `_WINDOW` | Per-bucket rate limits (register, login, upload, …; V1.0.1: `LOGINACCOUNT` = failed sign-ins per email address, `EMAILADDRESS` = emails sent to one address) — see `server/core/config.py` / `server/core/rate_limit.py` | see `server/core/config.py` |
| `GARAGE16_OPEN_REGISTRATION` | V1.0: `1` = anybody may sign up on the website (terms + minimum age). A production server needs this **or** `GARAGE16_REGISTRATION_SECRET`. | unset |
| `GARAGE16_MIN_AGE` | V1.0: minimum age asked at sign-up | 16 |
| `GARAGE16_OPERATOR_NAME` / `_ADDRESS` / `_EMAIL` | V1.0: operator shown on the Legal page (address lines separated by `|`) — kept in `.env`, never in the repository | unset |
| `GARAGE16_GITHUB_REPO` | V1.0: the download buttons default to this repository's newest release (empty = off) | `ry2en-X/garage16-lmu` |
| `GARAGE16_REQUIRE_EMAIL_VERIFICATION` | V1.0.1: the desktop client connects only after the email was confirmed (`0` = off) | `1` |
| `GARAGE16_UNVERIFIED_ACCOUNT_DAYS` | V1.0.1: sign-ups never confirmed (no laps, no team) are deleted after this many days (`0` = never) | 7 |
| `GARAGE16_NEW_DRIVER_REVIEW_LAPS` | V1.0.1: a driver with fewer official laps whose lap beats the Garage16 Best of others is held for an admin (`server/laps/fair_play.py`, `0` = off) | 10 |
| `GARAGE16_LAP_TIME_TOLERANCE_S` | V1.0.9: seconds the telemetry of a lap and its reported time may differ before the lap waits for an admin (`server/laps/lap_decision.py`, `0` = off) | 0.5 |
| `GARAGE16_MAX_DEVICES` | V1.0.1: PCs one account may have connected at once (the one used longest ago is disconnected) | 5 |
| `GARAGE16_LATEST_CLIENT_VERSION` | V1.0.1: the newest desktop client; older clients show "a new version is available" | the client released with the server |
| `GARAGE16_BACKGROUND_TASKS` | V1.0.6: the server's own background tasks (automatic release of held laps when the admin switched it on, warm-up of the circuit outlines); `0` = off | on |
| `GARAGE16_AUTO_RELEASE_INTERVAL_S` / `GARAGE16_AUTO_RELEASE_FIRST_S` | V1.0.6: seconds between two runs of the automatic release / until the first run after the start | 900 / 60 |
| `GARAGE16_PREWARM_DELAY_S` | V1.0.6: seconds after the start until the circuit outlines are warmed up | 5 |
| `GARAGE16_ALERT_WEBHOOK_URL` | V1.0.9: address of a Discord webhook; the server reports its own faults there (`server/ops/alerts.py`, `docs/ADMIN_GUIDE.md` chapter 13). A secret. | empty (off) |
| `GARAGE16_ALERT_BACKUP_MAX_AGE_H` | V1.0.9: hours after which the last good backup is reported as too old (`0` = never) | 36 |
| `GARAGE16_DISK_WARN_FREE_MB` | Free space below which `/health/ready` warns and the alarm is raised | 2048 |
| `GARAGE16_BOT_DB_PASSWORD` | V1.0.9: the Discord bot signs in to PostgreSQL as its own role with only the rights it needs (`server/ops/bot_role.py`); set up at every start of the server | empty (off) |
| `GARAGE16_GOOGLE_CLIENT_ID` / `_SECRET`, `GARAGE16_DISCORD_CLIENT_ID` / `_SECRET` | V1.1: sign-in with Google / Discord; both of a pair or the service is off (warning in the log). Return address `<GARAGE16_FRONTEND_URL>/api/v1/auth/<google|discord>/callback`. The secrets are secrets; Discord's client secret is not the bot token. | empty (off) |
| `GARAGE16_STEAM_LOGIN` | V1.1: `1` = sign-in with Steam (OpenID 2.0, no key). The server's clock must be right. | off |
| `GARAGE16_REFERENCE_TIMES` | V1.1: fetch the reference times of Ohne Speed once a day (`0` = off; stored times stay). Also off with `GARAGE16_BACKGROUND_TASKS=0`. | 1 |
| `GARAGE16_CLIENT_RELEASES` | V1.1.2: read the newest desktop client from the GitHub releases once an hour, so a client fix needs no server update (`0` = off; `GARAGE16_LATEST_CLIENT_VERSION` wins) | 1 |
| `CADDY_SITE_ADDRESS` | Reverse proxy access variant switch — `:80` (Tunnel) or a real domain (direct/VPS) | `:80` |
| `CLOUDFLARE_TUNNEL_TOKEN` | Only used with `--profile tunnel` (Variant A) | unset |
| `BACKUP_HOST_PATH` / `BACKUP_INTERVAL_SECONDS` / `BACKUP_RETENTION_DAYS` | Only used with `--profile backup` | see `.env.example` |

**Before running this anywhere but localhost:** set `GARAGE16_SECRET_KEY`,
`GARAGE16_ADMIN_TOKEN`, and either `GARAGE16_REGISTRATION_SECRET` (closed circle) or
`GARAGE16_OPEN_REGISTRATION=1` (open sign-up), and put a TLS-terminating reverse proxy in front
of it (this process only ever speaks plain HTTP itself). `GARAGE16_ENV` unset or anything other
than `development` hard-fails at startup when these are missing — see `server/core/config.py`.



## Outgoing connections and sign-in (V1.1)

The server connects out over HTTPS to the sign-in services that are set up (Google, Discord, Steam) and, for the reference times,
to `docs.google.com` and `*.googleusercontent.com`. The addresses a service returns to are built from `GARAGE16_FRONTEND_URL`, never
from the `Host` header, so it must be exactly the public address. Behind Cloudflare Pages redirects and cookies pass through the Pages
function unchanged. New Steam drivers and every emailed code need SMTP. `GET /api/v1/admin/operations` reports the last fetch of the
reference times under `references`. Updating: the client keeps laps with a measured time until the server reports 1.1.0, so the order
of server and client updates does not matter.

## Credential lifecycle

Since V1.0 a driver signs up on the website with name, email and password (`POST /api/v1/accounts/signup`;
V1.0.1: the same answer for every address, the browser is not signed in until the email is
confirmed). The desktop client connects with the same email and password
(`POST /api/v1/accounts/desktop-login`) and receives:

- an **auth token for that PC** (V1.0.1, `device_tokens`: one per PC, up to
  `GARAGE16_MAX_DEVICES`; listed and disconnectable under Account → Connected PCs,
  `GET/DELETE /api/v1/accounts/devices`), and
- the account's **client secret** (HMAC key for uploads; the same on every PC).

**V1.0.9, changing the password** (`server/accounts/password_security.py`): a reset ends every web session and
every other open reset link; a change while signed in ends all OTHER web sessions and the open reset links. Open
Discord link codes end in both cases, and the owner gets an email. Connected PCs and an LLM key stay valid on
purpose: they are credentials of their own (Account → Connected PCs / LLM).

**V1.1:** an account may have no password (Google, Discord, Steam). Desktop clients can also connect with a short code confirmed in
the browser. A reset for an address that was never confirmed, or with "end all access", ends linked services, the bot link, connected
PCs and AI keys as well.

**V1.0.9, uploads** (`server/api/upload_gate.py`): token, free places, rate limit and size are checked before the body
is read. Without a valid token the answer comes at once and the connection is closed, so nothing of a large body is
taken. A client that is still sending may see that as a broken connection; it keeps the lap and tries again.
A PC that was disconnected in the account, and a lap that is too large, still get their answer after the body was
received (and thrown away), because the client has to act on it.

The client stores both encrypted with the Windows Data Protection API (V1.0.1,
`client/secret_store.py`). Further endpoints:

- `POST /api/v1/accounts/rotate-token` / `POST /api/v1/accounts/rotate-secret` — new per-driver token / secret
  (the old token-only accounts and the "advanced" token login use them).
- `POST /api/v1/accounts/revoke` — with a PC's token: disconnects that PC; with the per-driver token:
  kills it (the web login with email and password keeps working).
- `POST /api/v1/accounts/accept-terms` — accept the current terms (V1.0.1; the website asks after
  signing in when they changed).
- `GET /api/v1/accounts/me/export` — self-service data export; `DELETE /api/v1/accounts/me` — full deletion.

## Moderation

`/admin/*` endpoints (bearer-token-gated via `GARAGE16_ADMIN_TOKEN`):
lock/unlock a driver, soft-invalidate a lap with a reason, review/resolve
driver-submitted lap reports (`POST /api/v1/laps/{id}/report`), delete
a driver and all their data, and decide the review queue (`GET /admin/review`): laps the
track-limits check could not decide, and (V1.0.1, `server/laps/fair_play.py`) laps of new drivers that
would beat the Garage16 Best of others. See `server/api/v1/admin.py`.

## Running tests

**The release gate (V0.9.7)** — what decides whether a state may be released:

```
bash scripts/dev/setup_test_env.sh          # .venv with the exact versions of constraints.txt + jsdom
. .venv/bin/activate
python -m scripts.release.release_check         # whole suite, strict: a skipped test is a failure
python -m scripts.release.release_check --zip Garage16_Lmu.zip   # ... and the archive, only if green
```

It first checks the environment (every Python package, Node + jsdom, tkinter, bash/gzip,
xvfb-run, caddy) and stops with **exit code 6 — "environment incomplete, nothing was tested"**
when something is missing, instead of letting those tests skip themselves into a green-looking
run. Installed versions are compared with `constraints.txt` (the versions the Docker images
install). The report lands in `release/TEST_REPORT.md` (+ JUnit XML, `environment.json` with a
hash over the released files) and goes into the release archive. `.github/workflows/ci.yml` runs
the same gate on every push, plus the suite against PostgreSQL and the Docker image builds; the
client build (`build-client.yml`) only starts after it passed.

Without the gate:

```
pip install -r requirements-dev.txt -r server/requirements.txt -r client/requirements.txt -c constraints.txt
python -m pytest -m "not slow"     # the quick run for every day, about a minute and a half (V1.0.2)
python -m pytest                   # everything
```

The tests are ordered by topic (`tests/accounts/`, `tests/analysis/`, `tests/api/`, `tests/laps/`,
`tests/leaderboard/`, `tests/ops/`, `tests/web/`, …; the browser suites in `tests/js/`). "slow" are
the ones that start other programs or walk long chains (jsdom suites, migration chain, real Caddy,
backup drill, client build, mutation keys) — `SLOW_TESTS` in `tests/conftest.py`. Before a release
the whole suite runs (the gate above).

`tests/conftest.py` isolates each test run into a fresh temp SQLite DB
and storage directory — nothing touches the repo-root `lmu_garage_server.db`
you get from running the server locally.

A handful of modules (`tests/client/test_lmu_structs.py`, `…/test_parser.py`,
`tests/laps/test_validation.py`, `tests/client/test_uploader_retry.py`, `…/test_recorder.py`) need
only pandas/numpy/requests + stdlib — they also run without pytest via
`python -m tests.run_stdlib_tests`. Everything else (integration,
concurrency, moderation, rate-limit tests) needs the full stack
(`fastapi`, `httpx` for `TestClient`) and only runs under `pytest`.

`tests/laps/test_concurrency.py` verifies the SQLite race-safety path for real
(two threads, real HTTP requests, real DB). **The PostgreSQL
`pg_advisory_xact_lock` path is now also verified for real** (V0.8.3) —
run `./scripts/dev/test_against_postgres.sh` against a real PostgreSQL
instance (see that script's header for how to set one up in ~2 minutes)
to run the full suite, including the concurrency tests, against it. Do
this once before a production deploy and after any change touching
`server/core/database.py` or `server/laps/records.py` — SQLite alone can't catch a
Postgres-specific regression there.

`tests/db/test_migrations.py` runs the full Alembic chain (upgrade head,
downgrade base, upgrade head again) against a fresh SQLite DB as part of
the normal `pytest` run — every future migration gets this round-trip
check automatically, not just the one being actively written.

## LMU shared-memory verification (needs Windows + LMU)

`client/lmu/structs.py`'s scoring struct is independently offset-verified;
several other assumptions (scoring/telemetry sync timing, `count_lap_flag`
semantics, `mmap` "not running" detection, car identity/encoding,
staleness detection) are not, and can't be from this development
environment (no Windows, no LMU). `docs/LMU_VERIFICATION_PROTOCOL.md` has
a concrete test procedure for each open item, and `scripts/dev/dump_shared_memory.py`
is the read-only diagnostic tool those procedures use. Set
`GARAGE16_DEBUG=1` when running the real client to get the matching
debug log lines from `client/telemetry/parser.py`.

The protocol's items were run against real LMU sessions on the developer's PC; repeat the relevant
ones after a change to the shared-memory structs or the parser.

## Known limitations

- `server/core/rate_limit.py` is in-process only — correct for a single `uvicorn` worker,
  under-protective with several workers (each has its own counters). See that module's docstring.
- The upload endpoint's DB transaction spans lap insert + record evaluation together (by design,
  for atomicity — see `routers/telemetry.py`).
- The Windows installers are built by GitHub Actions but **not code-signed** — Windows SmartScreen
  warns ("More info" → "Run anyway"). Every release carries `SHA256SUMS.txt`.
- The HMAC signature proves which account sent a lap, not that it was really driven (the client
  holds the key). Protection against forged laps is the server's own check of the telemetry plus
  the review queue (`server/laps/lap_check.py`, `server/laps/fair_play.py`).
- Verified on real hardware so far: Variant A (Cloudflare Tunnel) on a Synology NAS, a real
  backup + restore drill, real LMU laps. Not verified: Variant B (VPS), Docker secrets, the
  `--profile backup` loop.
- See `discord_bot/DISCORD_INTEGRATION.md` and `alembic/README.md` for component-specific detail.
