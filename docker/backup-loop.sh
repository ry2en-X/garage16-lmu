#!/bin/sh
# docker/backup-loop.sh — the `backup` profile service (docker-compose.yml): a CONSISTENT backup
# on an interval, with retention.
#
# The same guarantees as scripts/ops/backup.sh, inside one container (postgres:16-alpine: pg_dump,
# busybox flock, tar, sha256sum):
#   * maintenance is announced in the telemetry volume and the write lock taken EXCLUSIVELY
#     (server/ops/write_lock.py) — new uploads get 503 and are retried by the client, running ones
#     finish first; the dump and the archive are made while the lock is held;
#   * V1.0.2: the telemetry files are copied incrementally into /backups/telemetry-store (only the
#     new ones), the backup folder lists them (docker/telemetry-store.sh) — no full archive per run;
#   * the dump and the store are checked (gzip, pg_dump's completion line, every listed file in the
#     store with its size), a manifest with sizes, SHA-256, schema revision and lap count is
#     written, and only then the folder garage16_<stamp>/ appears (it is built as
#     garage16_<stamp>.partial) — scripts/ops/restore.sh takes that folder;
#   * if this container dies mid-backup the kernel releases the lock; the marker file is removed
#     on the next start, and the server ignores a marker older than 2 hours anyway.
#
# Where backups land: /backups, mounted from ${BACKUP_HOST_PATH:-backup_data} — set it to a real
# path (a second disk, a cloud-synced folder) to have them outside Docker's own storage.
set -u
. /garage16/telemetry-store.sh

DATA=/data/telemetry
LOCK="$DATA/.garage16-write.lock"
MARKER="$DATA/.garage16-maintenance"
INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
RETENTION="${BACKUP_RETENTION_DAYS:-14}"

mkdir -p /backups
rm -f "$MARKER"     # a leftover of a killed run
# This container runs as root — the lock file must keep the owner of the telemetry
# directory (the server's user), or the server cannot open it and every upload fails.
fix_lock_owner() {
    [ -e "$LOCK" ] || : > "$LOCK"
    chown "$(stat -c %u:%g "$DATA")" "$LOCK" 2>/dev/null || true
    chmod 664 "$LOCK" 2>/dev/null || true
}
fix_lock_owner
trap 'rm -f "$MARKER"; exit 130' INT TERM

log() { echo "[backup] $(date -Iseconds) $*"; }

# V1.0.9: "<unix time> <text>" for the server's alarm (server/ops/alerts.py), the same two files as
# scripts/ops/backup.sh writes. Never decides about the backup itself.
FAIL_REASON=""
note_result() {  # $1 = ok | failed, $2 = text
    note="$DATA/.garage16-backup-$1"
    if printf '%s %s\n' "$(date +%s)" "$2" > "$note.tmp" 2>/dev/null; then
        chown "$(stat -c %u:%g "$DATA")" "$note.tmp" 2>/dev/null
        chmod 664 "$note.tmp" 2>/dev/null
        mv "$note.tmp" "$note" && { [ "$1" != ok ] || rm -f "$DATA/.garage16-backup-failed"; } && return 0
    fi
    log "WARNING: the result could not be noted for the server's alarm"
    return 0
}

audit_head_from_dump() {  # $1 = db.sql.gz -> "<id> <mac>" of the newest audit row, or nothing
    gzip -dc "$1" | awk -F '\t' '
        /^COPY public\.audit_events \(/ {
            h = $0; sub(/^COPY public\.audit_events \(/, "", h); sub(/\) FROM stdin;.*$/, "", h)
            n = split(h, c, ", "); ci = 0; cm = 0
            for (i = 1; i <= n; i++) { if (c[i] == "id") ci = i; if (c[i] == "mac") cm = i }
            inside = 1; next
        }
        inside && $0 == "\\." { inside = 0; next }
        inside && ci && cm { if ($ci + 0 > best) { best = $ci + 0; mac = $cm } }
        END { if (best > 0) print best " " mac }'
}

one_backup() {
    stamp=$(date +%Y%m%d_%H%M%S)
    final="/backups/garage16_${stamp}"
    work="${final}.partial"
    FAIL_REASON="the backup folder cannot be written"
    mkdir -p "$work" || return 1
    chmod 700 "$work" /backups 2>/dev/null || true          # V1.2: e-mail addresses and password hashes are in the dump
    FAIL_REASON="dump or copying the files failed"

    log "announcing maintenance, waiting for running uploads..."
    fix_lock_owner
    echo backup > "$MARKER"
    # --no-privileges: see scripts/ops/backup.sh (the bot's own database role)
    # everything between here and the end of the flock runs with the write lock held exclusively
    if ! flock -x "$LOCK" sh -c '
        set -e
        pg_dump --no-privileges | gzip > "$1/db.sql.gz"
        psql -Atc "select version_num from alembic_version" > "$1/.schema"
        psql -Atc "select count(*) from laps" > "$1/.laps"
        . /garage16/telemetry-store.sh
        store_add "$2" /backups/telemetry-store "$1/telemetry-files.txt" > "$1/.store"
    ' sh "$work" "$DATA"; then
        rm -f "$MARKER"
        log "ERROR: dump or archive failed — nothing published"
        rm -rf "$work"
        return 1
    fi
    rm -f "$MARKER"
    log "write lock released"
    FAIL_REASON="the backup did not pass its checks"

    if ! gzip -t "$work/db.sql.gz" || ! gzip -dc "$work/db.sql.gz" | tail -n 5 | grep -q "PostgreSQL database dump complete" \
            || ! store_check /backups/telemetry-store "$work/telemetry-files.txt"; then
        log "ERROR: the backup did not pass its checks — nothing published"
        rm -rf "$work"
        return 1
    fi
    read -r files new_files data_bytes < "$work/.store"
    schema=$(tr -d '[:space:]' < "$work/.schema")
    laps=$(tr -d '[:space:]' < "$work/.laps")
    # Head of the audit chain (server/ops/audit.py); From the dump itself (see
    # scripts/ops/backup.sh — audit rows are also written outside the upload write lock)
    audit_head="null"
    head_row=$(audit_head_from_dump "$work/db.sql.gz")
    if [ -n "$head_row" ]; then
        audit_head="{\"id\": ${head_row%% *}, \"mac\": \"${head_row#* }\"}"
    fi
    rm -f "$work/.schema" "$work/.laps" "$work/.store"
    db_sha=$(sha256sum "$work/db.sql.gz" | cut -d' ' -f1)
    tel_sha=$(sha256sum "$work/telemetry-files.txt" | cut -d' ' -f1)
    cat > "$work/manifest.json.tmp" <<EOF
{
  "format": 2,
  "created_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "program_version": "$(sed -n 's/^VERSION = "\(.*\)"/\1/p' /garage16/main.py 2>/dev/null)",
  "schema_revision": "${schema}",
  "consistent": true,
  "lap_count": ${laps:-0},
  "audit_head": ${audit_head},
  "database": {"file": "db.sql.gz", "bytes": $(wc -c < "$work/db.sql.gz" | tr -d ' '), "sha256": "${db_sha}"},
  "telemetry": {"file": "telemetry-files.txt", "store": "../telemetry-store", "bytes": $(wc -c < "$work/telemetry-files.txt" | tr -d ' '), "sha256": "${tel_sha}", "files": ${files:-0}, "new_files": ${new_files:-0}, "data_bytes": ${data_bytes:-0}}
}
EOF
    FAIL_REASON="the finished backup could not be put in place"
    { mv "$work/manifest.json.tmp" "$work/manifest.json" && mv "$work" "$final"; } || return 1
    log "backup OK: $final (schema $schema, $laps laps, $files files, $new_files of them new)"
}

log "Starting backup loop (interval: ${INTERVAL}s, retention: ${RETENTION} days)"
while true; do
    if one_backup; then note_result ok "$schema"; else note_result failed "$FAIL_REASON"; fi
    find /backups -maxdepth 1 -type d -name 'garage16_*' ! -name '*.partial' -mtime "+${RETENTION}" \
        -exec test -e '{}/manifest.json' ';' -exec rm -rf '{}' ';'
    find /backups -maxdepth 1 -type d -name 'garage16_*.partial' -mtime +1 -exec rm -rf '{}' ';'
    # backups of the V0.8.8–V0.9.7 loop (two loose files per run) age out the same way
    find /backups -maxdepth 1 -name 'garage16_*.sql.gz' -mtime "+${RETENTION}" -delete
    find /backups -maxdepth 1 -name 'garage16_*.tar.gz' -mtime "+${RETENTION}" -delete
    # The store keeps only the files a remaining backup still lists
    store_prune /backups/telemetry-store /backups || log "WARNING: cleaning the telemetry store failed"
    [ "${BACKUP_ONCE:-0}" = "1" ] && exit 0
    sleep "$INTERVAL"
done
