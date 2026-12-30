"""
recorder.py — Persists completed Lap objects to local disk.

Design goal (per the architecture doc): keep full raw telemetry locally,
only compress for transport. This module just handles the "write it to
disk reliably" half; uploader/uploader.py handles compression + transport.

Layout on disk:

    <data_dir>/
        <track>/<car>/
            lap_<unix_ts>_<lap_number>_<uuid8>.parquet   # telemetry samples
            lap_<unix_ts>_<lap_number>_<uuid8>.json      # lap metadata

The uuid8 suffix exists because unix-second timestamp + lap_number alone
isn't actually collision-proof: two laps recorded in the same wall-clock
second (e.g. two very short laps, or two separate sessions on the same
track/car whose lap counters happen to line up) would otherwise silently
overwrite each other's files.

Parquet keeps file size and read/parse cost low for potentially
hundreds of thousands of laps over a driver's history, and pandas/pyarrow
are already common in this kind of pipeline (see xlsx/csv tooling docs).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import time
import uuid
from dataclasses import fields
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from . import compact_file
from .channels import EXTENDED_COLUMNS
from .lap_clock import MEASURED
from .parser import Lap, TelemetrySample

logger = logging.getLogger("garage16.recorder")
_LAP_NAME = re.compile(r"^lap_(\d+)_(\d+)_")

# zstd level for lap files (V0.9.1: pinned explicitly — before, the level was
# whatever pyarrow's default happened to be, which is 1). Measured with
# scripts/dev/benchmark_pipeline.py on a synthetic 15,000-sample lap with sensor-like
# noise (NOT a real LMU recording): level 3 was ~1 % smaller than level 1 at no
# meaningful extra write time, levels 5 and 7 gained another ~1 % for 40-60 %
# more write time. Reading is unaffected by the level. The saver runs on a
# background thread, so the write time is not on the recording hot path either
# way. Real laps may compress differently — re-run the benchmark on real files
# before changing this again. Row groups were measured too and make files
# bigger and reads slower for this access pattern, so the default (one group) stays.
PARQUET_ZSTD_LEVEL = 3


_HTTP_REASON = re.compile(r"HTTP (\d{3})\b")


def _slugify(name: str) -> str:
    name = name.strip().lower()
    name = re.sub(r"[^a-z0-9_-]+", "_", name)
    return re.sub(r"_+", "_", name).strip("_") or "unknown"


def _atomic_write_text(path: Path, text: str) -> None:
    """Write `text` to `path` without ever leaving a truncated/partial file
    in its place if the process dies mid-write (crash, power loss, killed
    process): write to a temp file in the same directory first, then
    os.replace() it into place — an atomic rename on both POSIX and
    Windows, so `path` is either the old complete content or the new
    complete content, never something in between.
    """
    tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp_path.write_text(text, encoding="utf-8")
        os.replace(tmp_path, path)
    except OSError:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


# V1.0.7: a lap of Le Mans with all channels takes about 6 MB; below this the window warns, long before laps are lost
LOW_DISK_BYTES = 500 * 1024 * 1024


class LapFileDamaged(OSError):
    """The telemetry file just written cannot be read back, or not all of it is there."""


def verify_lap_file(path: Path, rows: int, columns) -> None:
    """Opens the file again (its footer only — a few milliseconds): every sample and every column must be in it."""
    try:
        with pq.ParquetFile(path) as file:
            found, names = file.metadata.num_rows, set(file.schema_arrow.names)
    except (pa.ArrowException, OSError, ValueError) as exc:
        raise LapFileDamaged(f"{path.name} cannot be read back ({type(exc).__name__})") from exc
    missing = [c for c in columns if c not in names]
    if found != rows or missing:
        raise LapFileDamaged(f"{path.name}: {found} of {rows} samples, missing columns: {', '.join(missing[:5]) or 'none'}")


class LapRecorder:
    def __init__(self, data_dir: str = "./lmu_garage_data"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.compact = False                 # V1.2: write format 2 (compact_file.py); main.py sets it when the server reads it
        self._done: dict = {}                # uploaded laps: path -> (last change, size) of the file when it said so
        self._damaged_told: set = set()      # damaged lap files already mentioned in the log

    def save(self, lap: Lap) -> Optional[Path]:
        """Writes the lap's telemetry + metadata to disk. Returns the metadata path,
        or None if the lap has no samples or no time (the server takes neither). Since V1.1
        the parser measures the time LMU does not give and names every lap it leaves out
        (client/telemetry/lap_clock.py), so None is the exception; client/main.py tells the driver."""
        if not lap.samples:
            return None
        if lap.lap_time <= 0:
            logger.warning(
                "Discarding lap with non-positive lap_time (%.3f) for %s/%s — "
                "not a real completed lap (likely a session/lap-number artifact).",
                lap.lap_time, lap.track_name, lap.car_name,
            )
            return None

        track_slug = _slugify(lap.track_name)
        car_slug = _slugify(lap.car_name)
        out_dir = self.data_dir / track_slug / car_slug
        out_dir.mkdir(parents=True, exist_ok=True)

        stamp = int(time.time())
        # uuid suffix makes this collision-proof even when two laps finish
        # in the same wall-clock second with the same lap_number — see
        # module docstring.
        base_name = f"lap_{stamp}_{lap.lap_number}_{uuid.uuid4().hex[:8]}"
        parquet_path = out_dir / f"{base_name}.parquet"
        meta_path = out_dir / f"{base_name}.json"

        df = self._build_dataframe(lap)
        # Parquet write itself isn't wrapped in the tmp+replace dance like
        # the JSON metadata below: pending_uploads() only ever discovers a
        # lap via its *.json sidecar, and that file is written last (after
        # this succeeds), so a crash here just leaves an orphaned .parquet
        # with no matching .json — invisible to the uploader, not a
        # half-written file it could try to read.
        # BYTE_STREAM_SPLIT stores the n-th byte of every float together, which
        # zstd then compresses far better: a 4-minute lap with all extended
        # channels is ~6 MB instead of ~14 MB, and writing is faster too.
        # Only plain float columns are listed (the tuple columns are nested
        # lists, which this encoding does not apply to); dictionary encoding is
        # off because it would take precedence over the split encoding.
        float_columns = [c for c in df.columns if str(df[c].dtype) in ("float32", "float64")]
        try:
            if self.compact:
                written = compact_file.write(df, parquet_path)
            else:
                written = df.columns
                df.to_parquet(
                    parquet_path, compression="zstd", compression_level=PARQUET_ZSTD_LEVEL, index=False,
                    use_dictionary=False, use_byte_stream_split=float_columns,
                )
            verify_lap_file(parquet_path, len(df), written)
        except Exception:
            self._discard(parquet_path)          # V1.0.7: half a file helps nobody and takes the space of the next try
            raise

        metadata = {
            "track_name": lap.track_name,
            "car_name": lap.car_name,
            "session_type": lap.session_type,
            "lap_number": lap.lap_number,
            "lap_time": lap.lap_time,
            "sector_times": lap.sector_times,
            "is_valid": lap.is_valid,
            "started_at": lap.started_at,
            "recorded_at": stamp,
            "ambient_temp": lap.ambient_temp,
            "track_temp": lap.track_temp,
            "sample_count": len(lap.samples),
            "telemetry_file": parquet_path.name,
            "car_class": lap.car_class or None,
            "car_model": lap.car_model or None,
            "uploaded": False,
        }
        # Only what the lap actually has, so an older server (and the uploader's
        # compatibility mode) sees exactly the V0.9.2 metadata when these are empty
        extra = {
            "vehicle_model": getattr(lap, "vehicle_model", "") or None,
            "tail_samples": getattr(lap, "tail_samples", 0) or None,
            "track_grip_level": getattr(lap, "track_grip_level", None),
            "fixed_setup": getattr(lap, "fixed_setup", None),
            "track_limits_steps_per_point": getattr(lap, "track_limits_steps_per_point", None),
            "track_limits_steps_per_penalty": getattr(lap, "track_limits_steps_per_penalty", None),
            "game_lap_state": getattr(lap, "game_lap_state", None) or None,
            "grid_vehicles": getattr(lap, "grid_vehicles", None) or None,
            # The client's reasons and the late window after the line
            "lap_report": getattr(lap, "lap_report", None) or None,
            # The car and the session at the end of the lap (Stint Analyzer)
            "lap_context": getattr(lap, "lap_context", None) or None,
            # V1.1: only said when the time is not LMU's (missing = "lmu")
            "lap_time_source": MEASURED if getattr(lap, "lap_time_source", None) == MEASURED else None,
            "game_version": version if (version := getattr(lap, "game_version", None) or 0) > 0 else None,      # the server refuses < 0
        }
        metadata.update({key: value for key, value in extra.items() if value is not None})
        try:
            _atomic_write_text(meta_path, json.dumps(metadata, indent=2))
        except OSError:
            self._discard(parquet_path)
            raise

        return meta_path

    @staticmethod
    def _discard(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove the incomplete file %s", path.name)

    def free_bytes(self) -> Optional[int]:
        """Free space where the laps are kept, None when it cannot be told."""
        try:
            return shutil.disk_usage(self.data_dir).free
        except OSError:
            return None

    @staticmethod
    def _build_dataframe(lap: Lap) -> pd.DataFrame:
        """Core columns exactly as before V0.9.0 (same names and types, so
        older servers/tools read the file unchanged), plus — when the samples
        carry them — every extended channel as float32 columns.

        Built column by column instead of via dataclasses.asdict() per sample:
        asdict() deep-copies recursively, which at ~160 values x ~15,000
        samples would take seconds. This takes a fraction of that."""
        samples = lap.samples
        core_names = [f.name for f in fields(TelemetrySample) if f.name != "ext"]
        df = pd.DataFrame({name: [getattr(s, name) for s in samples] for name in core_names})

        if any(s.ext is not None for s in samples):
            width = len(EXTENDED_COLUMNS)
            # one preallocated float32 block, filled row by row (rows are float32 arrays since
            # V0.9.1; tuples from older code paths fill the same way) — no second full copy
            block = np.full((len(samples), width), np.nan, dtype=np.float32)
            for i, s in enumerate(samples):
                if s.ext is not None and len(s.ext) == width:
                    block[i] = s.ext
            ext = pd.DataFrame(block, columns=list(EXTENDED_COLUMNS), copy=False)
            df = pd.concat([df, ext], axis=1)
        return df

    def pending_uploads(self):
        """Yields metadata paths for laps not yet marked uploaded or rejected, in the order they were recorded
        (the file name carries the time; a name without it falls back to the file's modification time).

        A damaged file (not UTF-8, cut off, not a JSON object) is skipped and told once in the log — it never
        holds up the others, and it stays on disk."""
        found = []
        try:
            for meta_path, stamp in self._meta_files():
                if self._done.get(meta_path) == stamp:         # V1.2: uploaded, and not written since: no need to open it again
                    continue
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    if not isinstance(meta, dict):
                        raise ValueError("not a JSON object")
                except (ValueError, OSError) as exc:          # UnicodeDecodeError and JSONDecodeError are ValueErrors
                    self._tell_damaged(meta_path, exc)
                    continue
                if meta.get("uploaded", False) or meta.get("rejected", False):
                    self._done[meta_path] = stamp
                    continue
                found.append((self._recorded_order(meta_path), meta_path))
        except OSError:
            logger.warning("The lap folder could not be read completely", exc_info=True)
        found.sort(key=lambda item: item[0])
        for _, meta_path in found:
            yield meta_path

    def _meta_files(self):
        """(path, (time of the last change, size)) of every JSON file. The folder listing itself holds both on Windows, so the
        1,800 files of a year of laps cost no opening."""
        folders = [self.data_dir]
        while folders:
            try:
                entries = list(os.scandir(folders.pop()))
            except FileNotFoundError:
                continue
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    folders.append(Path(entry.path))
                elif entry.name.endswith(".json"):
                    try:
                        stat = entry.stat()
                    except OSError:
                        continue
                    yield Path(entry.path), (stat.st_mtime_ns, stat.st_size)

    @staticmethod
    def _recorded_order(meta_path: Path) -> tuple:
        match = _LAP_NAME.match(meta_path.name)
        if match:
            return (float(match.group(1)), int(match.group(2)), meta_path.name)
        try:
            return (meta_path.stat().st_mtime, 0, meta_path.name)
        except OSError:
            return (0.0, 0, meta_path.name)

    def _tell_damaged(self, meta_path: Path, exc: Exception) -> None:
        """One line per damaged file for as long as this program runs (the queue is read every 15 seconds)."""
        if meta_path in self._damaged_told:
            return
        self._damaged_told.add(meta_path)
        logger.warning("Skipping the damaged lap file %s (%s: %s) — the other laps are not affected.",
                       meta_path.name, type(exc).__name__, exc)

    def mark_uploaded(self, meta_path: Path, server_valid: Optional[bool] = None,
                      server_counts: Optional[bool] = None, server_lap_id: Optional[int] = None) -> None:
        """`server_valid`: the server's own verdict when its answer gave one; `server_counts`: whether the lap counts for
        it (a valid lap may wait for an admin or be not scored). A lap it does not count is kept out of the comparison
        with "your best lap" (own_best.py). `server_lap_id`: to find the lap when an admin decides later."""
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["uploaded"] = True
        if isinstance(server_valid, bool):
            meta["server_is_valid"] = server_valid
        if isinstance(server_counts, bool):
            meta["server_counts"] = server_counts
        if server_lap_id is not None:
            meta["server_lap_id"] = server_lap_id
        meta["uploaded_at"] = int(time.time())  # when the retention clock starts
        _atomic_write_text(meta_path, json.dumps(meta, indent=2))

    def note_decision(self, track_name: str, server_lap_id: int, counts: bool) -> Optional[str]:
        """An admin decided about an uploaded lap (client/review_news.py). Returns the name of the lap's file, None when
        it is not on this PC (or was uploaded by a client before 1.1, which did not note the server's number)."""
        for meta_path in (self.data_dir / _slugify(track_name)).glob("*/*.json"):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if not isinstance(meta, dict) or meta.get("server_lap_id") != server_lap_id:
                    continue
                meta["server_is_valid"] = meta["server_counts"] = counts
                _atomic_write_text(meta_path, json.dumps(meta, indent=2))
                return meta_path.name
            except (OSError, ValueError):
                logger.warning("Could not note the decision about a lap in %s", meta_path.name)
        return None

    def cleanup_uploaded(self, retention_days: float, now: Optional[float] = None) -> list:
        """Deletes the local telemetry FILE of laps that were uploaded more than
        `retention_days` ago and returns the paths it removed.

        Why it is safe to do at all: once the server has accepted a lap it keeps the
        one canonical copy, and the local JSON sidecar — which is what the upload
        queue reads — stays, so the lap is never offered again. Why it is
        conservative:
          * `retention_days <= 0` turns it off completely (keep everything forever);
          * only laps the server confirmed (`uploaded`) are touched — never a pending
            one, never a rejected one (those stay for a human to inspect);
          * a lap uploaded before V0.9.1 has no `uploaded_at`: the sidecar's own
            modification time (rewritten at upload) stands in for it;
          * only a plain `*.parquet` file name next to its own sidecar is ever
            deleted — whatever a (possibly hand-edited) sidecar says, it cannot make
            this delete something elsewhere.
        The JSON is rewritten with `telemetry_removed: true`; running it again is a no-op.
        """
        if not retention_days or retention_days <= 0:
            return []
        current = time.time() if now is None else now
        cutoff = current - retention_days * 86400.0
        removed = []
        for meta_path in self.data_dir.rglob("*.json"):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if not isinstance(meta, dict) or meta.get("uploaded") is not True or meta.get("rejected"):
                    continue
                if meta.get("telemetry_removed"):
                    continue
                name = meta.get("telemetry_file")
                if not isinstance(name, str) or not name.endswith(".parquet") or Path(name).name != name:
                    continue
                uploaded_at = meta.get("uploaded_at")
                if not isinstance(uploaded_at, (int, float)) or isinstance(uploaded_at, bool):
                    uploaded_at = meta_path.stat().st_mtime
                if uploaded_at > cutoff:
                    continue
                target = meta_path.parent / name
                if target.is_symlink():
                    continue  # never follow a link out of the data folder
                if target.exists():
                    target.unlink()
                    removed.append(target)
                meta["telemetry_removed"] = True
                meta["telemetry_removed_at"] = int(current)
                _atomic_write_text(meta_path, json.dumps(meta, indent=2))
            except (OSError, ValueError):
                logger.warning("Local cleanup skipped %s", meta_path.name, exc_info=True)
        return removed

    def release_rejected(self, only=None) -> int:
        """V1.2.1: puts refused laps back into the queue and says how many. `only`: a check of the HTTP status the server had
        answered; None = every lap the server refused. Laps with a problem on this PC (the telemetry file is gone) stay out."""
        released = 0
        for meta_path, _ in list(self._meta_files()):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if not isinstance(meta, dict) or meta.get("rejected") is not True or meta.get("uploaded"):
                    continue
                status = _HTTP_REASON.match(str(meta.get("rejected_reason") or ""))
                if status is None or (only is not None and not only(int(status.group(1)))):
                    continue
                if not (meta_path.parent / Path(str(meta.get("telemetry_file"))).name).is_file():
                    continue
                del meta["rejected"], meta["rejected_reason"]
                _atomic_write_text(meta_path, json.dumps(meta, indent=2))
                self._done.pop(meta_path, None)
                released += 1
            except (OSError, ValueError):
                logger.warning("Could not put %s back into the queue", meta_path.name, exc_info=True)
        return released

    def mark_rejected(self, meta_path: Path, reason: str) -> None:
        """Marks a lap as permanently rejected by the server (a 4xx that
        will never succeed on retry: bad signature, invalid metadata,
        payload too large, client too old). V0.5.2/early V0.5.3 kept
        retrying these forever every 15s — this stops that, while still
        keeping the file on disk (not deleted) so a human can inspect why
        via the metadata JSON's `rejected_reason` field."""
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["rejected"] = True
        meta["rejected_reason"] = reason
        _atomic_write_text(meta_path, json.dumps(meta, indent=2))
