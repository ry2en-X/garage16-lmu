"""upload_gate.py — who may send a lap, decided BEFORE its body is read (V1.0.9).

FastAPI parses the whole multipart form before it runs a dependency, so an upload without a valid
token was read completely (40 MB to the temp folder) and only then answered with 401. This gate is a
plain ASGI layer around the upload route: it looks at the headers, asks the database for the token in
a worker thread, and only then lets anybody read the body.

Order for one upload:

    1. the token            401 / 403, exactly the answers of server/accounts/auth.py
    2. a free place         503 for the whole server, 429 for one driver, after a short wait
    3. the rate limit       bucket "upload", per address and per driver (counted here and only here)
    4. the size             413 from Content-Length; without one the bytes are counted as they arrive
    5. the endpoint         server/api/v1/telemetry.py, unchanged (backup = 503 MAINTENANCE as before)

It hangs on the ROUTE (UploadRoute.handle), not on a comparison of paths: the old path is translated
before routing (server/api/legacy.py), and whatever spelling the router accepts as the upload address
(%75pload, a trailing line feed, …) goes through the gate, because the gate is what the router found.

What the clients 1.0.6 to 1.0.8 make of the answers (client/uploader/uploader.py): 401 = "reconnect
your account", 429 / 503 / 408 = try again later, 413 = this lap is given up, no answer at all
= "server not reachable", try again later. An early answer can reach a client that is still sending as
a broken connection. That only ever means "try again" and the lap stays on the PC, but it must not
hide an answer the client has to act on. So for a caller we KNOW (the token belongs to an account, but
the PC was disconnected or the account locked; or the lap is too large) the body is read and thrown
away first, within the same limits as a real upload, and the answer arrives as it always did.
Everybody else gets the answer at once, and nothing more than DISCARD_BYTES is taken from him.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Dict, Optional

import anyio
from fastapi import HTTPException, Request, status
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from server.accounts.auth import get_current_driver
from server.accounts.sessions import SESSION_COOKIE_NAME
from server.core.config import settings
from server.core.database import SessionLocal
from server.core.rate_limit import enforce
from server.ops.upload_log import reason_of, record_upload

logger = logging.getLogger("garage16.upload_gate")

TOO_LARGE = "Telemetry file too large."      # the words of server/api/v1/telemetry.py
# The form around the file: envelope, signature, part headers. python-multipart takes at most 1 MiB per field.
FORM_ALLOWANCE = 2 * 1024 * 1024 + 64 * 1024
WAIT_FOR_PLACE_S = 8.0            # the client gives up a request after 30 s without progress
MAX_WAITING = 32                  # more waiting uploads than this are sent away at once
POLL_S = 0.1
BUSY_RETRY_AFTER_S = 15
MIN_BYTES_PER_S = 16 * 1024        # V1.1.2: slower than this on average (128 kbit/s) and the place goes to somebody else
SLOW_GRACE_S = 20.0               # counted from here on, so a short pause at the start costs nothing
IDLE_S = 30.0                     # no byte for this long: the sender is gone (the client's own timeout)
# After an early answer the connection stays open for a moment, so that the proxy or client reads the answer
# before the connection closes under its feet; at most this much of the body is taken meanwhile.
DISCARD_BYTES = 64 * 1024
DISCARD_S = 1.0
LOG_EVERY_S = 60.0                # one upload-log row per driver and reason in this time


class UploadPlaces:
    """How many uploads run right now, in total and per driver (in this process: GARAGE16_WORKERS is 1).
    A thread lock and polling instead of asyncio primitives, because those belong to one event loop."""

    def __init__(self, total: Optional[int] = None) -> None:
        self._total = total                   # None: GARAGE16_UPLOAD_MAX_CONCURRENT
        self._lock = threading.Lock()
        self._drivers: Dict[int, int] = {}
        self._waiting = 0

    def _in_total(self) -> int:
        return self._total or max(1, settings.upload_max_concurrent)

    def _per_driver(self) -> int:
        return max(1, settings.upload_max_per_driver)

    def _busy(self, full: str) -> HTTPException:
        """What somebody hears who got no place in time."""
        code, name, text = (
            (status.HTTP_429_TOO_MANY_REQUESTS, "TOO_MANY_UPLOADS", "Too many laps of this account are being uploaded at once")
            if full == "driver" else
            (status.HTTP_503_SERVICE_UNAVAILABLE, "UPLOADS_BUSY", "The server is busy with other uploads"))
        return HTTPException(code, {"code": name, "message": f"{text}. The lap is kept and sent again shortly."},
                             headers={"Retry-After": str(BUSY_RETRY_AFTER_S)})

    @property
    def running(self) -> int:
        with self._lock:
            return sum(self._drivers.values())

    def take(self, driver_id: int) -> Optional[str]:
        """None = you have a place now (give_back() is due); otherwise what is full: "driver" or "server"."""
        with self._lock:
            if self._drivers.get(driver_id, 0) >= self._per_driver():
                return "driver"
            if sum(self._drivers.values()) >= self._in_total():
                return "server"
            self._drivers[driver_id] = self._drivers.get(driver_id, 0) + 1
            return None

    def give_back(self, driver_id: int) -> None:
        with self._lock:
            left = self._drivers.get(driver_id, 0) - 1
            if left > 0:
                self._drivers[driver_id] = left
            else:
                self._drivers.pop(driver_id, None)

    async def wait_for(self, driver_id: int, seconds: float) -> None:
        """Takes a place, waiting up to `seconds` for one. Raises 429 / 503 with Retry-After."""
        full = self.take(driver_id)
        if full is None:
            return
        with self._lock:
            may_wait = self._waiting < MAX_WAITING
            self._waiting += may_wait
        if may_wait:
            try:
                deadline = time.monotonic() + seconds
                while full is not None and time.monotonic() < deadline:
                    await asyncio.sleep(POLL_S)
                    full = self.take(driver_id)      # no await between a taken place and the caller's try
            finally:
                with self._lock:
                    self._waiting -= 1
        if full is None:
            return
        raise self._busy(full)


places = UploadPlaces()
# V1.1.2: disconnected PCs and locked accounts, whose laps are only thrown away, do not take the places of real uploads
refused_places = UploadPlaces(2)


class _Body:
    """The request body on its way to whoever reads it: counted, and never waited for without end."""

    def __init__(self, receive, limit: int):
        self._receive = receive
        self._limit = limit
        self._started = time.monotonic()
        self._deadline = self._started + settings.upload_timeout_s
        self.received = 0
        self.ended = False                                # complete, or the client is gone
        self.refused: Optional[HTTPException] = None      # why reading was stopped here

    async def receive(self):
        if self.ended:                                    # only "is the client still there?" from here on
            return await self._receive()
        message = None
        with anyio.move_on_after(max(0.0, min(IDLE_S, self._deadline - time.monotonic()))):
            message = await self._receive()
        if message is None:
            raise self._refuse(status.HTTP_408_REQUEST_TIMEOUT, "The upload took too long. The lap is kept and sent again.")
        self.received += len(message.get("body") or b"")
        self.ended = message["type"] != "http.request" or not message.get("more_body", False)
        if self.received > self._limit:
            raise self._refuse(status.HTTP_413_CONTENT_TOO_LARGE, TOO_LARGE)
        counted = time.monotonic() - self._started - SLOW_GRACE_S
        if not self.ended and counted > 0 and self.received < counted * MIN_BYTES_PER_S:
            raise self._refuse(status.HTTP_408_REQUEST_TIMEOUT, "The upload is too slow. The lap is kept and sent again.")
        return message

    def _refuse(self, code: int, detail: str) -> HTTPException:
        # an HTTPException goes through FastAPI's form parsing untouched and becomes an ordinary error answer
        self.refused = HTTPException(code, detail)
        return self.refused

    async def throw_away(self) -> None:
        """Reads to the end without keeping anything. Stops quietly at the limits."""
        try:
            while not self.ended:
                await self.receive()
        except HTTPException:
            pass


def _content_length(request: Request) -> Optional[int]:
    try:
        return max(0, int(request.headers["content-length"]))
    except (KeyError, ValueError):
        return None                                       # chunked: counted while it arrives


def _who(request: Request) -> int:
    """The driver's id, or the 401 / 403 of get_current_driver. In a worker thread, in a session of its own that is
    closed before the first byte of the body is read (a slow upload must not hold a database connection)."""
    with SessionLocal() as db:
        return get_current_driver(request, authorization=request.headers.get("authorization"),
                                  session_cookie=request.cookies.get(SESSION_COOKIE_NAME), db=db).id


async def _answer(request: Request, receive, send, exc: HTTPException, *, close: bool) -> None:
    """The error answer, made by the app's own handler (same body and headers as an error of an endpoint).
    close: the body was not read; the connection ends after it instead of swallowing the rest."""
    handler = request.app.exception_handlers[StarletteHTTPException]
    response = await handler(request, exc)
    if close:
        response.headers["Connection"] = "close"
    await response(request.scope, receive, _lingering(receive, send) if close else send)


def _lingering(receive, send):
    """`send` that holds back the END of the answer for a moment: closing while the other side still sends resets
    the connection, and the answer can get lost with it (Caddy would report 502 instead of the 401)."""
    async def lingering_send(message):
        if message["type"] == "http.response.body" and not message.get("more_body"):
            await send({**message, "more_body": True})
            taken, end = 0, time.monotonic() + DISCARD_S
            with anyio.move_on_after(DISCARD_S):
                while taken < DISCARD_BYTES:
                    more = await receive()
                    taken += len(more.get("body") or b"")
                    if more["type"] != "http.request" or not more.get("more_body"):
                        end = 0.0
                        break
                await asyncio.sleep(max(0.0, end - time.monotonic()))
            message = {"type": "http.response.body", "body": b"", "more_body": False}
        await send(message)
    return lingering_send


_logged: Dict[tuple, float] = {}


async def _log(request: Request, exc: HTTPException, driver_id: int, started: float, size: Optional[int]) -> None:
    """One row in the upload log (Admin -> Operations). A client that keeps trying does not fill it."""
    now, key = time.monotonic(), (driver_id, exc.status_code)
    for old in [k for k, at in _logged.items() if now - at >= LOG_EVERY_S]:
        del _logged[old]
    if key in _logged:
        return
    _logged[key] = now
    await run_in_threadpool(
        record_upload, request_id=getattr(request.state, "request_id", None), driver_id=driver_id, started=started,
        status_code=exc.status_code, outcome="rejected", reason=reason_of(exc.detail), file_bytes=size)


class UploadGate:
    """Pure ASGI around the upload endpoint."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        started = time.monotonic()
        request = Request(scope, receive)
        size = _content_length(request)
        limit = settings.max_upload_bytes + FORM_ALLOWANCE
        try:
            driver_id = await run_in_threadpool(_who, request)
        except HTTPException as exc:
            await self._turn_away(request, receive, send, exc, size, limit)
            return
        try:
            await places.wait_for(driver_id, WAIT_FOR_PLACE_S)
        except HTTPException as exc:
            await _log(request, exc, driver_id, started, size)
            await _answer(request, receive, send, exc, close=True)
            return
        try:
            try:
                enforce(request, "upload", per_driver=True)
            except HTTPException as exc:
                await _answer(request, receive, send, exc, close=True)
                return
            if size is not None and size > limit:
                await self._too_large(request, receive, send, driver_id, started, size, limit)
                return
            body = _Body(receive, limit)
            await self.app(scope, body.receive, self._close_if_unread(body, receive, send))
            if body.refused is not None:
                await _log(request, body.refused, driver_id, started, body.received)
        finally:
            places.give_back(driver_id)

    @staticmethod
    def _close_if_unread(body: _Body, receive, send):
        """The endpoint's answers pass unchanged. One that comes before the body ended (stopped here, or the form is
        broken) ends the connection like the refusals above."""
        lingering = _lingering(receive, send)

        async def passed_on(message):
            if body.ended:
                await send(message)
                return
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), (b"connection", b"close")]}
            await lingering(message)
        return passed_on

    @staticmethod
    async def _turn_away(request: Request, receive, send, exc: HTTPException, size: Optional[int], limit: int) -> None:
        """No valid token. A known account's PC (disconnected, account locked) must learn that it has to sign in
        again: his body is thrown away first, but only as a normal upload would be allowed in. Everybody else is
        answered at once."""
        if size is not None and size <= DISCARD_BYTES:            # nothing worth refusing to read
            await _Body(receive, DISCARD_BYTES).throw_away()
            await _answer(request, receive, send, exc, close=False)
            return
        known = getattr(request.state, "refused_driver_id", None)
        if known is not None and size is not None and size <= limit and refused_places.take(known) is None:
            try:
                enforce(request, "upload", per_driver=False)
                body = _Body(receive, limit)
                await body.throw_away()
                await _answer(request, receive, send, exc, close=body.refused is not None)
                return
            except HTTPException:                                 # rate limit used up: no more reading for him either
                pass
            finally:
                refused_places.give_back(known)
        await _answer(request, receive, send, exc, close=True)

    @staticmethod
    async def _too_large(request: Request, receive, send, driver_id: int, started: float, size: int, limit: int) -> None:
        """413 must arrive: the client gives this one lap up. As a broken connection it would try it again for ever,
        and the laps behind it would wait. Read and thrown away up to twice the limit, then the answer."""
        exc = HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, TOO_LARGE)
        await _log(request, exc, driver_id, started, size)
        readable = size <= 2 * limit
        body = _Body(receive, 2 * limit)
        if readable:
            await body.throw_away()
        await _answer(request, receive, send, exc, close=not readable or body.refused is not None)


class UploadRoute(APIRoute):
    """The upload endpoint's route: the gate, then the endpoint."""

    async def handle(self, scope, receive, send) -> None:
        if scope["method"] not in (self.methods or ()):
            await super().handle(scope, receive, send)            # 405, nothing is read
            return
        await UploadGate(super().handle)(scope, receive, send)


def reset() -> None:
    """Test helper."""
    global places
    places = UploadPlaces()
    _logged.clear()
