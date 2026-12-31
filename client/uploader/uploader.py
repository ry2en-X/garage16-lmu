"""
uploader.py — Watches for locally-recorded laps that haven't been uploaded
yet, packages them (telemetry + metadata + a signature), and POSTs them to
the backend's /telemetry/upload endpoint.

Signing: the anti-cheat design in the architecture doc wants every upload
hashed/signed client-side. We don't have a real key-management story here
yet (that needs a decision: per-install keypair? account-bound API token?),
so this implements a placeholder HMAC signature using a locally-stored
client secret, clearly marked so it's swapped for the real scheme before
this ships to real users. As-is, this stops naive tampering with the
upload payload in transit, not a determined attacker with the secret. See
server/core/security.py's docstring: this is authentication + integrity, not
anti-cheat, even once a real key-management story replaces this
placeholder.

Retry policy: only *transient* failures are retried (network errors, 408,
429, 5xx) — the kind where trying again later might actually succeed. A
permanent 4xx (bad request, invalid signature, payload too large, client
too old, ...) will fail exactly the same way on every retry, so it's
marked `rejected` on disk (see recorder.mark_rejected) instead of retried
forever — V0.5.2/early V0.6.0 kept offering these every 15s cycle with no
way for a human to notice or intervene.

401 is handled separately from other permanent failures (see _AuthAbort):
an invalid/revoked token means every other pending lap in this cycle
would fail identically, so run_once() aborts the whole cycle rather than
burning through the queue for nothing.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import random
import re
import time
import uuid
from pathlib import Path
from typing import Callable, Iterator, NamedTuple, Optional

import requests

from client.telemetry.lap_clock import MEASURED
from client.telemetry.recorder import LapRecorder
from client.api_paths import fall_back, url_for

logger = logging.getLogger("garage16.uploader")

CLIENT_VERSION = "1.2.1.1"
DEFAULT_BACKEND_URL = "https://api.example-lmu-garage.invalid"  # placeholder, replace with real backend
UPLOAD_ENDPOINT = "/api/v1/laps/upload"   # V1.0.2; servers before 1.0.2: /telemetry/upload (client/api_paths.py)
MAX_RETRIES = 5
RETRY_BACKOFF_SECONDS = 3
# V1.0.7: without any answer (no network, server switched off) five tries per lap only cost time — with 20 waiting laps a
# round took a quarter of an hour. Two tries, then the whole round stops and the next one waits longer each time.
MAX_TRIES_NO_ANSWER = 2
PAUSE_FIRST_S, PAUSE_MAX_S = 15.0, 300.0
# The gateway in front of the server (Cloudflare 52x, Caddy 502/503/504) or the rate limit speaks: true for every lap
_SERVER_BUSY = {429, 502, 503, 504, *range(520, 531)}
# Statuses worth retrying at once: request timeout, rate limiting, and any server error. 401 and 426 are handled separately.
_TRANSIENT_STATUS_CODES = {408, 429}
# V1.2.1: only these say something about the ONE lap: it will never be accepted, so it is given up. Every other 4xx (a locked
# account, a wrong redirect, a protection page of Cloudflare: 403, 404, 405, 409, 421 …) is true for all laps and passes: the
# round ends, the laps stay. Until V1.2.0 one such answer emptied the whole queue for good.
LAP_REFUSED = {400, 413, 422}
# Why the server takes no laps at the moment (Uploader.blocked); client/gui/status.py has the words
BLOCKED_QUOTA, BLOCKED_STORAGE, BLOCKED_LOCKED, BLOCKED_OTHER = "quota", "storage", "locked", "refused"
_BLOCKED_CODES = {"DRIVER_QUOTA": BLOCKED_QUOTA, "STORAGE_FULL": BLOCKED_STORAGE}
AUTH_PAUSE_S = 900.0             # after "401" the same lap was sent every 15 s; a new sign-in or "Try now" ends the pause

# Allowlist of fields the server's LapMetadata schema actually accepts
# (server/laps/schemas.py) — NOT a denylist of local-only fields. A denylist
# has to be remembered and updated every time a new local bookkeeping
# field is added (this is exactly how the P0-1 bug happened: `uploaded`
# was added to the metadata dict and nobody remembered to exclude it
# here). An allowlist fails safe: a new local field (like V0.6.0's
# `rejected`/`rejected_reason`) is silently dropped here instead of
# crashing every upload with a 400.
#
# Added car_class/car_model — the reverse risk of the allowlist
# design applies here: a field ADDED to the server schema that ISN'T
# added here just silently never gets sent, no error either way. Adding
# a new server-accepted field means updating both schemas.py AND this
# set, deliberately, not automatically.
_SERVER_FIELDS = {
    "track_name", "car_name", "session_type", "lap_number", "lap_time",
    "sector_times", "is_valid", "started_at", "recorded_at",
    "ambient_temp", "track_temp", "sample_count", "telemetry_file",
    "car_class", "car_model",
}

# Accepted by servers from 0.9.3 on. A 0.9.2 server rejects unknown fields
# ("Extra inputs are not permitted"), so the uploader sends these, and if the server
# turns them down it repeats the SAME upload once without them and remembers that for
# this run (see upload_one). Nothing is lost either way: the telemetry file — which is
# what the server checks — is identical.
_V093_FIELDS = {
    "vehicle_model", "tail_samples", "track_grip_level", "fixed_setup",
    "track_limits_steps_per_point", "track_limits_steps_per_penalty",
    "game_lap_state", "grid_vehicles",
}
# Accepted by servers from 0.9.3.1 on — the client's reason codes and the late
# window after the finish line (client/telemetry/lap_verdict.py). A 0.9.3 server refuses
# it like a 0.9.2 server refuses the 0.9.3 fields, so the uploader steps down ONE level at a
# time: everything -> without the 0.9.3.1 fields -> the 0.9.2 metadata (V0.9.4: one level more
# on top, see _V094_FIELDS).
_V0931_FIELDS = {"lap_report"}
_EXTRA_FIELDS_REFUSED = "Extra inputs are not permitted"

# The car and the session at the end of the lap (pit stops, compound, damage, tank,
# position, time left) for the Stint Analyzer. Refused by a 0.9.3.1 server -> one level lower.
_V094_FIELDS = {"lap_context"}

# V1.1: LMU's version number, and that the lap time was measured by the client because LMU gave none
# (client/telemetry/lap_clock.py). Refused by every server before 1.1.0 -> one level lower.
_V110_FIELDS = {"game_version", "lap_time_source"}
# A lap with a measured time must not go up without that mark: an older server would store the time as LMU's.
# It is held back until GET /health names this version, and never counts as refused.
MEASURED_LAPS_SINCE = (1, 1, 0)

# metadata levels, newest first (index = Uploader.metadata_level)
_LEVELS = (
    _SERVER_FIELDS | _V093_FIELDS | _V0931_FIELDS | _V094_FIELDS | _V110_FIELDS,
    _SERVER_FIELDS | _V093_FIELDS | _V0931_FIELDS | _V094_FIELDS,
    _SERVER_FIELDS | _V093_FIELDS | _V0931_FIELDS,
    _SERVER_FIELDS | _V093_FIELDS,
    _SERVER_FIELDS,
)


# Chunk size for hashing and for streaming the multipart body. A lap
# file is several MiB; reading it in 1 MiB pieces keeps the extra RAM at
# O(chunk) instead of O(file) — and the file is read straight from disk each
# time, never copied into one big bytes object.
STREAM_CHUNK_BYTES = 1024 * 1024


def sha256_file(path: Path, chunk_size: int = STREAM_CHUNK_BYTES) -> str:
    """Hex sha256 of a file, read in chunks. Same digest as
    hashlib.sha256(path.read_bytes()) without holding the file in memory."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


class StreamingMultipart:
    """A multipart/form-data request body that streams one file from disk.

    Why not `requests.post(files=...)`: requests assembles the whole multipart
    body as a single bytes object before sending, i.e. the file is held in RAM
    (measured: ~2x the file size at peak). This object instead exposes read()
    / __iter__ / __len__, which requests turns into a streamed body with an
    exact Content-Length (no chunked transfer encoding, so the reverse proxy
    and the server see an ordinary upload).

    The parquet file is NOT compressed again on the way: it already is
    Parquet+zstd, a second layer would cost CPU and save next to nothing.

    Use as a context manager so the file handle is always closed. Create a new
    instance for every attempt (a retry must start from byte 0).
    """

    def __init__(self, fields: dict, file_field: str, path: Path, filename: Optional[str] = None,
                 content_type: str = "application/octet-stream", chunk_size: int = STREAM_CHUNK_BYTES):
        self.boundary = uuid.uuid4().hex
        self.content_type = f"multipart/form-data; boundary={self.boundary}"
        self._chunk_size = chunk_size
        self._path = Path(path)
        self._handle = None
        name = filename or self._path.name
        head = []
        for key, value in fields.items():
            head.append(
                f"--{self.boundary}\r\n"
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                f"{value}\r\n"
            )
        head.append(
            f"--{self.boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{name}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        )
        self._head = "".join(head).encode("utf-8")
        self._tail = f"\r\n--{self.boundary}--\r\n".encode("utf-8")
        self._file_size = 0
        self._stage = 0  # 0 = head, 1 = file, 2 = tail, 3 = done
        self._head_pos = 0
        self._tail_pos = 0
        self._file_left = 0

    def __enter__(self) -> "StreamingMultipart":
        self._handle = self._path.open("rb")
        # fstat on the OPEN handle: the size we promise in Content-Length is the
        # size of exactly the file we are going to read.
        self._file_size = os.fstat(self._handle.fileno()).st_size
        self._file_left = self._file_size
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def __len__(self) -> int:
        return len(self._head) + self._file_size + len(self._tail)

    def read(self, size: int = -1) -> bytes:
        if self._handle is None:
            raise ValueError("StreamingMultipart must be used inside a `with` block")
        if size is None or size < 0:
            size = len(self)
        out = bytearray()
        while len(out) < size and self._stage < 3:
            room = size - len(out)
            if self._stage == 0:
                piece = self._head[self._head_pos:self._head_pos + room]
                self._head_pos += len(piece)
                out += piece
                if self._head_pos >= len(self._head):
                    self._stage = 1
            elif self._stage == 1:
                want = min(room, self._file_left, self._chunk_size)
                piece = self._handle.read(want) if want > 0 else b""
                if want > 0 and not piece:
                    raise OSError(f"{self._path.name} became shorter while uploading")
                self._file_left -= len(piece)
                out += piece
                if self._file_left <= 0:
                    self._stage = 2
            else:
                piece = self._tail[self._tail_pos:self._tail_pos + room]
                self._tail_pos += len(piece)
                out += piece
                if self._tail_pos >= len(self._tail):
                    self._stage = 3
        return bytes(out)

    def __iter__(self) -> Iterator[bytes]:
        while True:
            chunk = self.read(self._chunk_size)
            if not chunk:
                return
            yield chunk


def _is_transient_status(status_code: int) -> bool:
    return status_code in _TRANSIENT_STATUS_CODES or status_code >= 500


def _detail(resp):
    """What the Garage16 server says about a refusal; None when the answer is not one of its own (a proxy, an error page)."""
    try:
        body = resp.json()
    except (ValueError, AttributeError):
        return None
    detail = body.get("detail") if isinstance(body, dict) else None
    return detail if isinstance(detail, (str, dict, list)) and detail else None


def is_about_the_lap(resp) -> bool:
    """Will this lap never be accepted? A file too large is too large for whoever says so; "bad request" only counts from Garage16."""
    return resp.status_code == 413 or (resp.status_code in LAP_REFUSED and _detail(resp) is not None)


def blocked_reason(resp) -> Optional[str]:
    """Why no lap is taken, when the answer says so: a BLOCKED_… word."""
    detail = _detail(resp)
    if isinstance(detail, dict) and detail.get("code") in _BLOCKED_CODES:
        return _BLOCKED_CODES[detail["code"]]
    if 400 <= resp.status_code < 500 and not _is_transient_status(resp.status_code):
        return BLOCKED_LOCKED if resp.status_code == 403 and "locked" in str(detail or "") else BLOCKED_OTHER
    return None


def _flag(value) -> Optional[bool]:
    """A yes/no the server sent, or None when it did not say (older servers) or sent something else."""
    return value if isinstance(value, bool) else None


def _version(text) -> tuple:
    match = re.match(r"(\d+)\.(\d+)(?:\.(\d+))?", str(text or ""))
    return tuple(int(part or 0) for part in match.groups()) if match else (0,)


def is_measured(meta_path: Path) -> bool:
    """Is this a lap with a time the client measured? An unreadable file is no such lap: the upload says what is wrong."""
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(meta, dict) and meta.get("lap_time_source") == MEASURED


def lap_facts(meta_path: Path) -> Optional[tuple]:
    """V1.0.8: (lap number, track, lap time) of a saved lap, for a message about it. None: the file does not say."""
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return int(meta["lap_number"]), str(meta["track_name"]), float(meta["lap_time"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


class ServerLap(NamedTuple):
    """What the server answered for one uploaded lap. None = the answer does not say: garage16_best from servers
    before 1.0.6, is_valid / personal_best from servers before 1.0.6 (WP-11d), in_review from servers before 1.0.8,
    not_scored and counts from servers before 1.1 (counts is then worked out: counts_for_server)."""
    lap_id: int
    garage16_best: Optional[bool] = None
    is_valid: Optional[bool] = None
    personal_best: Optional[bool] = None
    in_review: Optional[bool] = None
    not_scored: Optional[bool] = None
    counts: Optional[bool] = None


def counts_for_server(answer: dict) -> Optional[bool]:
    """Does the lap count for the server? A server before 1.1 does not say `counts`: then a lap that is invalid, in
    review or not scored does not. None: the answer says nothing about it."""
    counts = _flag(answer.get("counts"))
    if counts is not None:
        return counts
    if answer.get("is_valid") is False or answer.get("in_review") is True or answer.get("not_scored") is True:
        return False
    return _flag(answer.get("is_valid"))


class _AuthAbort(Exception):
    """Internal signal: the auth token itself is bad (401) — abort the
    whole run_once() cycle rather than retrying every other pending lap
    with the same dead token."""


class UnusableLap(Exception):
    """The lap's own file says it cannot be uploaded and never will be (its telemetry file is gone or not named).
    Retrying every 15 seconds would change nothing: run_once() marks it and says so once."""


class UpdateRequired(Exception):
    """The server answered 426 UPDATE_REQUIRED: this client is older than
    the server's minimum. Like _AuthAbort it stops the whole upload cycle
    (every remaining lap would fail identically) — but unlike a
    permanent rejection, the lap is NOT marked rejected: nothing is wrong
    with the lap itself, so it stays pending and uploads after the friend
    updates."""

    def __init__(self, min_version, download_url):
        super().__init__("update required")
        self.min_version = min_version
        self.download_url = download_url


def pause_after(failures: int, rand: Optional[Callable[[], float]] = None) -> float:
    """How long to wait after `failures` rounds without success in a row: 15, 30, 60 … 300 s, each somewhere between half
    and all of it, so that not every client comes back in the same second after an outage."""
    longest = min(PAUSE_FIRST_S * 2 ** max(failures - 1, 0), PAUSE_MAX_S)
    return longest * (0.5 + 0.5 * (rand or random.random)())


def _retry_after(resp) -> Optional[float]:
    try:
        seconds = float((getattr(resp, "headers", None) or {}).get("Retry-After"))
    except (TypeError, ValueError):
        return None
    return min(seconds, 3600.0) if seconds > 0 else None


class Uploader:
    def __init__(
        self,
        recorder: LapRecorder,
        backend_url: str = DEFAULT_BACKEND_URL,
        client_secret: Optional[str] = None,
        auth_token: Optional[str] = None,
    ):
        self.recorder = recorder
        self.backend_url = backend_url.rstrip("/")
        # Set by run_once() when the server answers 426 UPDATE_REQUIRED;
        # client/main.py's upload loop reads and reports it.
        self.update_required = None
        # Set by run_once() when the server answers 401 (login revoked/
        # invalid) — client/main.py shows a 'Reconnect account' prompt.
        self.auth_rejected = False
        # client_secret signs payloads; auth_token identifies the driver's account.
        # Both should come from a config file / secure storage, not hardcoded.
        self.client_secret = (client_secret or "unset-dev-secret").encode()
        self.auth_token = auth_token
        # The server's id of the lap uploaded last (the client window offers
        # "Analyse last lap" for it). None until a lap was uploaded in this run.
        self.last_uploaded_lap_id: Optional[int] = None
        # V1.0.4: laps the server already had from another recording (UploadResponse.duplicate_of
        # "same_lap") — client/main.py says once "is Garage16 running twice?"
        self.same_lap_twice = 0
        # V1.0.6, for the window (client/main.py): how many recorded laps the server does not have
        # yet (None before the first look), whether the last attempt got no answer at all, and
        # on_lap(file name, "uploading" | "uploaded" | "rejected" | "waiting" | "held") for each step
        self.waiting: Optional[int] = None
        # What the server answered per uploaded lap (file name -> ServerLap); the window takes its entry when it is
        # told "uploaded"
        self.server_laps: dict = {}
        # V1.0.6 WP-11d: laps that can never be uploaded because their telemetry file is missing (file names)
        self.unusable: set = set()
        self.refused: dict = {}                  # V1.0.8: meta file name -> (HTTP status or None, lap_facts) of a lap given up for good; the reader takes it out
        self.unreachable = False
        self.server_busy = False                 # V1.0.7: the last answer was "try later" for everybody (_SERVER_BUSY)
        self.blocked: Optional[str] = None       # V1.2.1: why the server takes no laps (BLOCKED_…), None = it does
        self.blocked_status: Optional[int] = None
        self._retry_after: Optional[float] = None
        self._failed_rounds = 0
        self._paused_until = 0.0                 # time.monotonic(); run_once() does nothing before
        self._lap_pauses: dict = {}              # file name -> (failures, not before): one lap the server stumbles over (HTTP 500)
        self.on_lap: Optional[Callable[[str, str], None]] = None
        self._rejected = False
        # How much metadata the server takes (index into _LEVELS): 0 = all (1.1.0 server), 1 = without the 1.1
        # fields (0.9.4), 2 = without lap_context (0.9.3.1), 3 = without the 0.9.3.1 fields (0.9.3), 4 = 0.9.2.
        # Lowered when a server refuses unknown fields, until it names another version.
        self.metadata_level = 0
        # V1.1: the version GET /health named (None: not asked yet), and how many of the waiting laps have a
        # measured time and wait for a server that knows such laps
        self.server_version: Optional[str] = None
        self.held_back = 0
        self._held_told: set = set()

    @property
    def legacy_metadata(self) -> bool:
        """V0.9.3 name: True once the server only takes the 0.9.2 metadata."""
        return self.metadata_level >= len(_LEVELS) - 1

    @legacy_metadata.setter
    def legacy_metadata(self, value: bool) -> None:
        self.metadata_level = len(_LEVELS) - 1 if value else 0

    def set_server_version(self, version: Optional[str]) -> None:
        """What the server says it runs. Another version than before may take more metadata."""
        if version != self.server_version:
            self.metadata_level = 0
        self.server_version = version

    @property
    def takes_measured_laps(self) -> bool:
        return self.metadata_level == 0 and _version(self.server_version) >= MEASURED_LAPS_SINCE

    def _tell(self, meta_path: Path, step: str) -> None:
        """News for the window. A problem there must never stop an upload."""
        if self.on_lap is None:
            return
        try:
            self.on_lap(meta_path.name, step)
        except Exception:  # noqa: BLE001
            logger.exception("Upload news not delivered")

    def _sign(self, payload_bytes: bytes) -> str:
        return hmac.new(self.client_secret, payload_bytes, hashlib.sha256).hexdigest()

    def _build_payload(self, meta_path: Path, legacy: Optional[bool] = None, level: Optional[int] = None) -> dict:
        raw_metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        name = raw_metadata.get("telemetry_file") if isinstance(raw_metadata, dict) else None
        if not isinstance(name, str) or not name or Path(name).name != name:
            raise UnusableLap("the lap file names no telemetry file")
        parquet_path = meta_path.parent / name
        if not parquet_path.is_file():
            raise UnusableLap(f"the telemetry file {name} is missing")

        # Hash the raw telemetry bytes so the server can detect any
        # mismatch between what was recorded and what arrived. Streamed in
        # chunks: the file is never held in memory just to be hashed.
        telemetry_hash = sha256_file(parquet_path)

        if level is None:
            level = self.metadata_level if legacy is None else (len(_LEVELS) - 1 if legacy else 0)
        allowed = _LEVELS[min(max(level, 0), len(_LEVELS) - 1)]
        wire_metadata = {k: v for k, v in raw_metadata.items() if k in allowed}

        envelope = {
            "metadata": wire_metadata,
            "telemetry_hash": telemetry_hash,
            "client_version": CLIENT_VERSION,
            "sent_at": time.time(),
        }
        envelope_bytes = json.dumps(envelope, sort_keys=True).encode()
        signature = self._sign(envelope_bytes)

        return {
            "envelope": envelope,
            "signature": signature,
            "telemetry_path": parquet_path,
        }

    def upload_one(self, meta_path: Path) -> bool:
        self._rejected = False
        payload = self._build_payload(meta_path)
        fields = {
            "envelope": json.dumps(payload["envelope"]),
            "signature": payload["signature"],
        }
        level = self.metadata_level
        sent_extended = set(payload["envelope"]["metadata"]) - _SERVER_FIELDS
        headers = {}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"

        for attempt in range(1, MAX_RETRIES + 1):
            url = url_for(self.backend_url, UPLOAD_ENDPOINT)
            try:
                # Streamed from disk with an exact Content-Length (see
                # StreamingMultipart); a fresh body object per attempt.
                with StreamingMultipart(fields, "telemetry", payload["telemetry_path"]) as body:
                    resp = requests.post(
                        url, data=body, timeout=30,
                        headers={**headers, "Content-Type": body.content_type},
                    )
                if fall_back(self.backend_url, UPLOAD_ENDPOINT, resp):
                    # A server before 1.0.2 — the same lap again on its old path, at once
                    logger.info("The server is older than 1.0.2 — uploading on its old path.")
                    resp = None
                    with StreamingMultipart(fields, "telemetry", payload["telemetry_path"]) as body:
                        resp = requests.post(
                            url_for(self.backend_url, UPLOAD_ENDPOINT), data=body, timeout=30,
                            headers={**headers, "Content-Type": body.content_type},
                        )
                self.unreachable = False
                self.server_busy = resp.status_code in _SERVER_BUSY
                if self.server_busy:
                    self._retry_after = _retry_after(resp)
                    self.blocked = blocked_reason(resp)
                    if self.blocked is not None:         # the storage is full: sending the file four times more changes nothing
                        logger.warning("The server takes no more laps for now (%s) — keeping %s.", self.blocked, meta_path.name)
                        return False
                if resp.status_code == 200:
                    answer, server_valid = {}, None
                    try:
                        answer = resp.json()
                        flag = answer.get("is_valid")
                        server_valid = flag if isinstance(flag, bool) else None
                    except (ValueError, AttributeError):
                        answer = {}  # the id is a convenience; the upload itself succeeded
                    lap_id = answer.get("lap_id")
                    lap_id = lap_id if isinstance(lap_id, int) and not isinstance(lap_id, bool) else None
                    counts = counts_for_server(answer)
                    self.recorder.mark_uploaded(meta_path, server_valid=server_valid, server_counts=counts, server_lap_id=lap_id)
                    logger.info("Uploaded %s", meta_path.name)
                    if lap_id is not None:
                        self.last_uploaded_lap_id = lap_id
                        self.server_laps[meta_path.name] = ServerLap(
                            lap_id, _flag(answer.get("garage16_best")), server_valid, _flag(answer.get("personal_best")),
                            _flag(answer.get("in_review")), _flag(answer.get("not_scored")), counts)
                    if answer.get("duplicate_of") == "same_lap":
                        # V1.0.4: the server already had this lap from another recording — a
                        # second Garage16 on this PC (or a second installation) records too
                        self.same_lap_twice += 1
                        logger.warning("The server already had %s from another recording — is Garage16 "
                                       "running twice?", meta_path.name)
                    return True

                if resp.status_code == 401:
                    # The token itself is bad (revoked, locked account, or
                    # never was valid) — every other pending lap in this
                    # cycle would fail identically. Abort the cycle
                    # instead of burning through the whole queue for
                    # nothing; run_once() catches this and stops.
                    logger.error(
                        "Upload rejected with 401 (token invalid/revoked/locked) for "
                        "%s — aborting this upload cycle. Reconnect your account "
                        "(button in the Garage16 window, or `--reconfigure` for developers).",
                        meta_path.name,
                    )
                    raise _AuthAbort()

                if resp.status_code == 426:
                    min_version, download_url = None, None
                    try:
                        detail = resp.json().get("detail")
                        if isinstance(detail, dict):
                            from client.edition import download_url_for_this_edition

                            min_version = detail.get("min_client_version")
                            download_url = download_url_for_this_edition(detail, "download_url", "app_download_url")
                    except ValueError:
                        pass
                    logger.error(
                        "Server requires a newer client (UPDATE_REQUIRED, minimum %s) — "
                        "keeping %s pending, not marking it rejected.",
                        min_version, meta_path.name,
                    )
                    raise UpdateRequired(min_version, download_url)

                if resp.status_code == 400 and _EXTRA_FIELDS_REFUSED in resp.text and \
                        payload["envelope"]["metadata"].get("lap_time_source") == MEASURED:
                    # The server named 1.1 but does not take the mark after all: keep the lap, never send it unmarked
                    self.metadata_level = max(level, 1)
                    logger.info("Server refused the mark of a measured lap time — %s waits.", meta_path.name)
                    return False

                if resp.status_code == 400 and sent_extended and _EXTRA_FIELDS_REFUSED in resp.text:
                    # talking to an older server: the same lap, one metadata level lower
                    # (0.9.4 -> 0.9.3.1 -> 0.9.3 -> 0.9.2), remembered for this run
                    while level < len(_LEVELS) - 1:
                        level += 1
                        payload = self._build_payload(meta_path, level=level)
                        if set(payload["envelope"]["metadata"]) != set(json.loads(fields["envelope"])["metadata"]):
                            break
                    logger.info("Server refused newer metadata — uploading %s with level %d.", meta_path.name, level)
                    self.metadata_level = max(self.metadata_level, level)
                    fields = {"envelope": json.dumps(payload["envelope"]), "signature": payload["signature"]}
                    sent_extended = set(payload["envelope"]["metadata"]) - _SERVER_FIELDS
                    continue

                if not _is_transient_status(resp.status_code) and not is_about_the_lap(resp):
                    self.blocked, self.blocked_status = blocked_reason(resp), resp.status_code
                    logger.warning("The server refuses uploads (HTTP %d %s) — keeping %s and all others, trying again later.",
                                   resp.status_code, resp.text[:200], meta_path.name)
                    return False

                if not _is_transient_status(resp.status_code):
                    # Permanent failure: this exact request will fail the
                    # same way every time (invalid metadata, file too
                    # large, ...). Mark it rejected so pending_uploads()
                    # stops offering it every cycle.
                    reason = f"HTTP {resp.status_code}: {resp.text[:200]}"
                    logger.error(
                        "Upload permanently rejected for %s: %s — marking rejected, "
                        "not retrying.",
                        meta_path.name, reason,
                    )
                    self.recorder.mark_rejected(meta_path, reason)
                    self.refused[meta_path.name] = (resp.status_code, lap_facts(meta_path))
                    self._rejected = True
                    return False

                logger.warning(
                    "Upload failed transiently (attempt %d/%d) for %s: HTTP %d %s",
                    attempt, MAX_RETRIES, meta_path.name, resp.status_code, resp.text[:200],
                )
            except requests.RequestException as exc:
                self.unreachable = True
                logger.warning(
                    "Upload failed (attempt %d/%d) for %s: %s",
                    attempt, MAX_TRIES_NO_ANSWER, meta_path.name, exc,
                )
                if attempt >= MAX_TRIES_NO_ANSWER:
                    return False
            time.sleep(RETRY_BACKOFF_SECONDS * attempt)

        logger.error("Giving up on %s after %d attempts (will retry next cycle)", meta_path.name, MAX_RETRIES)
        return False

    def run_once(self) -> int:
        """Uploads all currently-pending laps. Returns count of successful
        uploads. Isolates exceptions per lap — a single corrupt/poisoned
        lap file (e.g. missing parquet, unreadable JSON) no longer aborts
        the whole cycle and blocks every lap after it in iteration order;
        it's logged and skipped, and the rest of the queue still runs.
        The one exception is _AuthAbort: a bad token would fail
        identically for every remaining lap, so that DOES stop the cycle
        rather than retrying it N times for nothing."""
        successes = 0
        if time.monotonic() < self._paused_until:
            self._count_waiting()
            return 0
        self.update_required = None  # re-evaluated fresh every cycle
        self.auth_rejected = False
        self.unreachable = self.server_busy = False
        self.blocked = self.blocked_status = None
        self._retry_after = None
        try:
            pending = list(self.recorder.pending_uploads())
        except Exception:  # noqa: BLE001 — whatever is wrong with the folder, the loop (and its cleanup) goes on
            logger.exception("The list of laps to upload could not be read")
            pending = []
        self.waiting = len(pending)
        self.held_back = 0
        self._lap_pauses = {p.name: self._lap_pauses[p.name] for p in pending if p.name in self._lap_pauses}
        for meta_path in pending:
            if not self.takes_measured_laps and is_measured(meta_path):      # only this lap waits, the others go on
                self.held_back += 1
                if meta_path.name not in self._held_told:
                    self._held_told.add(meta_path.name)
                    logger.info("%s has no lap time from LMU — it waits for a server from 1.1.0 on.", meta_path.name)
                    self._tell(meta_path, "held")
                continue
            failures, not_before = self._lap_pauses.get(meta_path.name, (0, 0.0))
            if time.monotonic() < not_before:
                continue
            self._rejected = False
            self._tell(meta_path, "uploading")
            try:
                uploaded = self.upload_one(meta_path)
                if uploaded:
                    successes += 1
                if uploaded or self._rejected:
                    self.waiting -= 1
                self._tell(meta_path, "uploaded" if uploaded else "rejected" if self._rejected else "waiting")
                if uploaded:
                    self._failed_rounds = 0
                    self._lap_pauses.pop(meta_path.name, None)
                elif self.unreachable or self.server_busy or self.blocked:       # every other lap would meet the same: the round ends here
                    self._pause()
                    break
                elif not self._rejected:
                    self._lap_pauses[meta_path.name] = (failures + 1, time.monotonic() + pause_after(failures + 1))
            except UnusableLap as exc:
                self._mark_unusable(meta_path, str(exc))
                self.waiting -= 1
                self._tell(meta_path, "rejected")
            except _AuthAbort:
                self.auth_rejected = True
                self._paused_until = time.monotonic() + AUTH_PAUSE_S
                self._tell(meta_path, "waiting")
                break
            except UpdateRequired as exc:
                self.update_required = exc
                self._tell(meta_path, "waiting")
                break
            except Exception:
                logger.exception(
                    "Unexpected error uploading %s — skipping this lap, "
                    "continuing with the rest of the queue.",
                    meta_path.name,
                )
                self._tell(meta_path, "waiting")
        return successes

    def _count_waiting(self) -> None:
        """During a pause: laps saved meanwhile wait, too."""
        try:
            self.waiting = sum(1 for _ in self.recorder.pending_uploads())
        except Exception:  # noqa: BLE001 — only a number for the window
            logger.exception("The list of laps to upload could not be read")

    def _pause(self) -> None:
        self._failed_rounds += 1
        seconds = self._retry_after or pause_after(self._failed_rounds)
        self._paused_until = time.monotonic() + seconds
        logger.info("The server does not take laps right now — next try in %d s. The laps stay on this PC.", round(seconds))

    def try_now(self) -> None:
        """The server answered again (health request) or the login changed: no reason to wait any longer."""
        self._paused_until = 0.0
        self._failed_rounds = 0
        self._lap_pauses = {}

    def _mark_unusable(self, meta_path: Path, reason: str) -> None:
        """Marks a lap that can never be uploaded (once: it is not offered again) and says so in the log."""
        logger.error("%s cannot be uploaded: %s — marking it, not trying again.", meta_path.name, reason)
        self.unusable.add(meta_path.name)
        self.refused[meta_path.name] = (None, lap_facts(meta_path))
        try:
            self.recorder.mark_rejected(meta_path, f"Local problem: {reason}")
        except (OSError, ValueError):
            logger.warning("Could not mark %s", meta_path.name, exc_info=True)

    def run_forever(self, poll_seconds: int = 15) -> None:
        logger.info("Uploader watching for pending laps every %ds", poll_seconds)
        while True:
            uploaded = self.run_once()
            if uploaded:
                logger.info("Uploaded %d lap(s) this cycle", uploaded)
            time.sleep(poll_seconds)
