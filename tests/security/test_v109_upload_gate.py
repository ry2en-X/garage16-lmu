"""V1.0.9 A3: an upload is looked at BEFORE its body is read (server/api/upload_gate.py).

The attack that worked until V1.0.8: POST /api/v1/laps/upload without signing in made the server read 40 MB
and only then answer 401. Tested over real sockets with both HTTP implementations of uvicorn (httptools is
the one in the Docker image), counting the bytes that reach the server process, and with the real Uploader.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path

import anyio
import httpx
import pytest
import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol
from uvicorn.protocols.http.httptools_impl import HttpToolsProtocol

from server.api import upload_gate
from server.core.config import settings
from tests.helpers.synthetic_lap import make_lap
from tests.helpers.v093 import headers, register, upload_df
from tests.local_servers import free_port

MB = 1024 * 1024
PATHS = ("/api/v1/laps/upload", "/telemetry/upload")
# other spellings the router accepts as the same address (the line feed: "$" in a pattern matches before it)
SPELLINGS = PATHS + ("/api/v1/laps/%75pload", "/telemetry/%75pload", "/api/v1/laps/upload%0A", "/telemetry/upload%0A")
# not the upload address at all: redirected or unknown, but nothing may be read there either
STRANGE = ("/api/v1/laps/upload/", "//api/v1/laps/upload", "/api/v1//laps/upload", "/API/v1/laps/UPLOAD",
           "/api/v1/laps/x/../upload", "/telemetry/upload/", "/api/v1/telemetry/upload")
# What may arrive for a refused upload: the gate's share plus what uvicorn and the socket layer had read ahead
PRACTICALLY_NOTHING = 1 * MB
FILE_PART = (b'--b\r\nContent-Disposition: form-data; name="envelope"\r\n\r\n{}\r\n'
             b'--b\r\nContent-Disposition: form-data; name="signature"\r\n\r\nab\r\n'
             b'--b\r\nContent-Disposition: form-data; name="telemetry"; filename="lap.parquet"\r\n\r\n')


@pytest.fixture(autouse=True)
def _fresh_places():
    upload_gate.reset()
    yield
    assert upload_gate.places.running == 0, "a place was not given back"
    upload_gate.reset()


class Served:
    """The real app behind a real socket; `received` = bytes uvicorn took from the network."""

    def __init__(self, protocol):
        from server.main import app

        outer = self
        self.received = 0

        class Counting(protocol):
            def data_received(self, data):
                outer.received += len(data)
                super().data_received(data)

        self.port = free_port()
        self._server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error",
                                                     http=Counting, lifespan="off"))
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        end = time.time() + 10
        while not self._server.started and time.time() < end:
            time.sleep(0.02)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def stop(self):
        self._server.should_exit = True
        self._thread.join(timeout=5)


@pytest.fixture(params=[HttpToolsProtocol, H11Protocol], ids=["httptools", "h11"])
def served(request, client):
    server = Served(request.param)
    yield server
    server.stop()


def raw_post(server, path, size, *, chunked=False, auth=None, start=None, timeout=20.0):
    """Sends `size` bytes as fast as they are taken, reads the answer at the same time (like a proxy does).
    Around them the parts of a well-formed upload, unless `start` says otherwise.
    Returns (status, headers, json body, bytes the client got rid of)."""
    start = FILE_PART if start is None else start
    finish = b"\r\n--b--\r\n"
    head = [f"POST {path} HTTP/1.1", "Host: x", "Content-Type: multipart/form-data; boundary=b", "Origin: http://localhost:5173",
            "Transfer-Encoding: chunked" if chunked else f"Content-Length: {len(start) + size + len(finish)}"]
    if auth:
        head.append(f"Authorization: Bearer {auth}")
    sock = socket.create_connection(("127.0.0.1", server.port), timeout=timeout)
    sent = [0]

    def as_sent(data):
        return b"%x\r\n%s\r\n" % (len(data), data) if chunked else data

    def push():
        block = b"x" * (64 * 1024)
        piece = as_sent(block)
        try:
            if start:
                sock.sendall(as_sent(start))
            while sent[0] < size:
                sock.sendall(piece)
                sent[0] += len(block)
            sock.sendall(as_sent(finish))
            if chunked:
                sock.sendall(b"0\r\n\r\n")
        except OSError:
            pass

    sock.sendall(("\r\n".join(head) + "\r\n\r\n").encode())
    pusher = threading.Thread(target=push, daemon=True)
    pusher.start()
    data = b""
    try:
        while True:
            part = sock.recv(65536)
            if not part:
                break
            data += part
            if b"\r\n\r\n" in data:
                top, rest = data.split(b"\r\n\r\n", 1)
                length = [ln for ln in top.lower().split(b"\r\n") if ln.startswith(b"content-length:")]
                if length and len(rest) >= int(length[0].split(b":")[1]):
                    break
    finally:
        time.sleep(1.5)                          # an attacker goes on sending after the answer
        sock.close()
        pusher.join(timeout=5)
    top, rest = data.split(b"\r\n\r\n", 1)
    lines = top.decode().split("\r\n")
    head_out = {k.lower(): v.strip() for k, v in (ln.split(":", 1) for ln in lines[1:])}
    return int(lines[0].split()[1]), head_out, json.loads(rest or b"null") if head_out.get("content-type", "").startswith("application/json") else None, sent[0]


# ---------------------------------------------------------------- the attack

@pytest.mark.parametrize("chunked", [False, True], ids=["content-length", "chunked"])
@pytest.mark.parametrize("path", PATHS)
def test_40_mb_without_a_token_are_not_read(served, path, chunked):
    status, head, body, _sent = raw_post(served, path, 40 * MB, chunked=chunked)
    assert status == 401
    assert body == {"detail": "Missing or malformed Authorization header.", "request_id": head["x-request-id"]}
    assert served.received < PRACTICALLY_NOTHING, f"{served.received} bytes were read"
    # the same headers as every other error answer
    assert head["x-content-type-options"] == "nosniff" and head["x-frame-options"] == "DENY"
    assert head["access-control-allow-origin"] == "http://localhost:5173"


@pytest.mark.parametrize("chunked", [False, True], ids=["content-length", "chunked"])
def test_40_mb_with_an_unknown_token_are_not_read(served, chunked):
    status, _head, body, _sent = raw_post(served, PATHS[0], 40 * MB, chunked=chunked, auth="made-up")
    assert (status, body["detail"]) == (401, "Invalid auth token.")
    assert served.received < PRACTICALLY_NOTHING


@pytest.mark.parametrize("path", SPELLINGS + STRANGE)
def test_no_spelling_of_the_address_gets_around_the_gate(client, path):
    """Counted where the app asks for the body: the ASGI receive() calls."""
    from server.main import app
    from urllib.parse import unquote

    taken, sent = [], []

    async def receive():
        taken.append(1)
        return {"type": "http.request", "body": b"x" * MB, "more_body": len(taken) < 40}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": unquote(path), "raw_path": path.encode(), "query_string": b"", "root_path": "", "server": ("x", 80),
             "client": ("203.0.113.5", 1), "headers": [(b"host", b"x"), (b"content-type", b"multipart/form-data; boundary=b"),
                                                       (b"content-length", str(40 * MB).encode())]}
    anyio.run(app, scope, receive, send)
    assert sent[0]["status"] == 401 if path in SPELLINGS else sent[0]["status"] in (307, 404, 405), sent[0]
    assert len(taken) <= 1, f"{len(taken)} MB were asked for"


def test_every_endpoint_that_takes_a_file_has_the_gate():
    """A future second upload endpoint must not repeat the mistake."""
    from fastapi.routing import iter_route_contexts

    from server.main import app

    spec = app.openapi()
    forms = {(m.upper(), p) for p, item in spec["paths"].items() for m, op in item.items()
             if any("form" in kind for kind in (op.get("requestBody") or {}).get("content", {}))}
    assert forms == {("POST", "/api/v1/laps/upload")}
    gated = [c for c in iter_route_contexts(app.routes) if isinstance(getattr(c, "original_route", None), upload_gate.UploadRoute)]
    assert len(gated) == 1


# ---------------------------------------------------------------- limits

def _multipart(size):
    return FILE_PART + b"x" * size + b"\r\n--b--\r\n"


FORM = {"Content-Type": "multipart/form-data; boundary=b"}


def test_a_chunked_body_is_counted_and_stopped_above_the_limit(client, served, monkeypatch):
    account = register(client, "Chunky")
    monkeypatch.setattr(settings, "max_upload_bytes", 2 * MB)
    status, _head, body, _sent = raw_post(served, PATHS[0], 40 * MB, chunked=True, auth=account["auth_token"])
    assert (status, body["detail"]) == (413, upload_gate.TOO_LARGE)
    assert served.received < 2 * MB + upload_gate.FORM_ALLOWANCE + PRACTICALLY_NOTHING


def test_after_a_broken_form_the_rest_is_not_read_either(client, served):
    account = register(client, "Broken")
    status, head, _body, _sent = raw_post(served, PATHS[0], 40 * MB, auth=account["auth_token"], start=b"")
    assert (status, head["connection"]) == (400, "close")
    assert served.received < PRACTICALLY_NOTHING


def test_a_lap_at_the_limit_still_reaches_the_endpoint(client, monkeypatch):
    """The form around the file is not counted against the file's limit; one byte more is still the endpoint's own 413."""
    account = register(client, "Edge")
    monkeypatch.setattr(settings, "max_upload_bytes", 1 * MB)
    answer = client.post(PATHS[0], content=_multipart(1 * MB), headers={**headers(account), **FORM})
    assert answer.status_code == 426 or answer.status_code == 400, answer.text        # read, then refused for its envelope


def test_an_upload_is_counted_once_and_the_answer_says_how_long_to_wait(client, monkeypatch):
    monkeypatch.setitem(settings.rate_limits, "upload", (3, 1000.0))
    account = register(client, "Counted")
    for _ in range(5):                                  # refused ones do not count, as before
        assert client.post(PATHS[0], content=_multipart(10), headers=FORM).status_code == 401
    codes = [client.post(PATHS[i % 2], content=_multipart(10), headers={**headers(account), **FORM}) for i in range(4)]
    assert [a.status_code == 429 for a in codes] == [False, False, False, True], [a.text for a in codes]
    assert codes[3].json()["detail"] == "Rate limit exceeded for 'upload'. Try again later."
    assert 990 <= int(codes[3].headers["Retry-After"]) <= 1000


def _upload_in_background(server, account, size=300_000):
    """An upload whose body never ends: holds a place until the returned function is called."""
    sock = socket.create_connection(("127.0.0.1", server.port), timeout=20)
    sock.sendall((f"POST {PATHS[0]} HTTP/1.1\r\nHost: x\r\nContent-Type: multipart/form-data; boundary=b\r\n"
                  f"Authorization: Bearer {account['auth_token']}\r\nContent-Length: {size}\r\n\r\n").encode() + b"--b\r\n")
    before = upload_gate.places.running
    end = time.time() + 5
    while upload_gate.places.running == before and time.time() < end:
        time.sleep(0.01)
    return sock


def _until_free(places=0):
    end = time.time() + 5
    while upload_gate.places.running > places and time.time() < end:
        time.sleep(0.01)
    assert upload_gate.places.running == places


def test_places_per_driver_and_in_total_and_a_vanished_client_gives_his_back(client, served, monkeypatch):
    monkeypatch.setattr(upload_gate, "WAIT_FOR_PLACE_S", 0.3)
    monkeypatch.setattr(settings, "upload_max_per_driver", 1)
    monkeypatch.setattr(settings, "upload_max_concurrent", 2)
    a, b, c = (register(client, f"Place {n}") for n in "ABC")

    def post(account):
        return httpx.post(served.url + PATHS[0], content=_multipart(10), headers={**headers(account), **FORM}, timeout=20)

    first = _upload_in_background(served, a)
    busy = post(a)
    assert (busy.status_code, busy.json()["detail"]["code"]) == (429, "TOO_MANY_UPLOADS")
    assert busy.headers["Retry-After"] == str(upload_gate.BUSY_RETRY_AFTER_S)
    second = _upload_in_background(served, b)
    full = post(c)
    assert (full.status_code, full.json()["detail"]["code"]) == (503, "UPLOADS_BUSY")
    assert full.headers["Retry-After"] == str(upload_gate.BUSY_RETRY_AFTER_S)
    first.close()                                        # client gone in the middle of the body
    _until_free(1)
    assert post(c).status_code in (400, 426)
    second.close()
    _until_free()


def test_a_short_wait_is_enough_when_a_place_becomes_free(client, served, monkeypatch):
    monkeypatch.setattr(settings, "upload_max_concurrent", 1)
    a, b = register(client, "Wait A"), register(client, "Wait B")
    first = _upload_in_background(served, a)
    threading.Timer(0.5, first.close).start()
    answer = httpx.post(served.url + PATHS[0], content=_multipart(10), headers={**headers(b), **FORM}, timeout=20)
    assert answer.status_code in (400, 426), answer.text


def test_a_stalled_upload_gets_408_and_gives_its_place_back(client, served, monkeypatch):
    monkeypatch.setattr(upload_gate, "IDLE_S", 0.4)
    account = register(client, "Stalled")
    sock = _upload_in_background(served, account)
    assert b" 408 " in sock.recv(4096).split(b"\r\n")[0]             # the client counts 408 as "try again"
    sock.close()
    _until_free()


def test_an_endless_drip_ends_at_the_time_limit(client, served, monkeypatch):
    monkeypatch.setattr(settings, "upload_timeout_s", 0.5)
    account = register(client, "Drip")
    sock = _upload_in_background(served, account)
    started = time.time()
    try:
        while time.time() - started < 5:
            sock.sendall(b"x")
            time.sleep(0.05)
            if upload_gate.places.running == 0:
                break
    except OSError:
        pass
    assert time.time() - started < 3
    sock.close()


def test_the_place_is_given_back_after_an_error_and_after_a_cancelled_request(client, monkeypatch):
    from server.api.v1 import telemetry

    account = register(client, "Crash")
    monkeypatch.setattr(telemetry, "_upload_lap", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        client.post(PATHS[0], content=_multipart(10), headers={**headers(account), **FORM})
    assert upload_gate.places.running == 0

    async def never(*_):
        await anyio.sleep(60)

    async def cancelled():
        scope = {"type": "http", "method": "POST", "path": PATHS[0], "query_string": b"", "app": None, "state": {},
                 "client": ("203.0.113.5", 1), "headers": [(b"authorization", f"Bearer {account['auth_token']}".encode())]}
        with anyio.move_on_after(0.5):
            await upload_gate.UploadGate(never)(scope, never, never)

    anyio.run(cancelled)
    assert upload_gate.places.running == 0


def test_the_token_is_looked_up_outside_the_event_loop_and_the_session_closed(client, monkeypatch):
    seen = []
    real_session, real_who = upload_gate.SessionLocal, upload_gate._who

    class Watched:
        def __enter__(self):
            self.db = real_session()
            return self.db

        def __exit__(self, *_):
            self.db.close()
            seen.append(("closed", self.db.in_transaction()))

    def who(request):
        with pytest.raises(RuntimeError):
            __import__("asyncio").get_running_loop()             # a worker thread has none
        seen.append("thread")
        return real_who(request)

    monkeypatch.setattr(upload_gate, "SessionLocal", Watched)
    monkeypatch.setattr(upload_gate, "_who", who)
    assert client.post(PATHS[0], content=_multipart(10), headers=FORM).status_code == 401
    account = register(client, "Looked Up")
    client.post(PATHS[0], content=_multipart(10), headers={**headers(account), **FORM})
    assert seen == ["thread", ("closed", False)] * 2


# ---------------------------------------------------------------- nothing else changes

def test_a_small_refused_request_looks_exactly_like_any_other_401(client):
    upload = client.post(PATHS[0], content=_multipart(10), headers={**FORM, "Origin": "http://localhost:5173"})
    other = client.get("/api/v1/laps", headers={"Origin": "http://localhost:5173"})
    assert upload.status_code == other.status_code == 401
    assert upload.json()["detail"] == other.json()["detail"]
    skip = {"etag", "cache-control", "x-request-id", "content-length"}
    assert ({k: v for k, v in upload.headers.items() if k not in skip}
            == {k: v for k, v in other.headers.items() if k not in skip})


def test_a_real_lap_still_uploads_on_the_old_path_and_during_a_backup_the_answer_is_maintenance(client):
    from server.ops.write_lock import RETRY_AFTER_S, exclusive

    account = register(client, "Normal")
    assert upload_df(client, account, make_lap(lap_time=90.0))["status"] == "ok"
    with exclusive(settings.telemetry_storage_dir):
        answer = client.post(PATHS[1], content=_multipart(10), headers={**headers(account), **FORM})
    assert answer.status_code == 503 and answer.json()["detail"]["code"] == "MAINTENANCE"
    assert answer.headers["Retry-After"] == str(RETRY_AFTER_S)


def test_the_upload_log_names_what_was_refused_but_is_not_filled_by_retries(client, monkeypatch):
    from server.core.database import SessionLocal
    from server.core.models import UploadEvent

    monkeypatch.setattr(upload_gate, "WAIT_FOR_PLACE_S", 0.0)
    monkeypatch.setattr(settings, "max_upload_bytes", 1000)
    monkeypatch.setattr(upload_gate, "FORM_ALLOWANCE", 1000)
    account = register(client, "Logged")
    for _ in range(3):
        assert client.post(PATHS[0], content=_multipart(3000), headers={**headers(account), **FORM}).status_code == 413
    for _ in range(settings.upload_max_per_driver):
        assert upload_gate.places.take(account["driver_id"]) is None
    for _ in range(3):
        assert client.post(PATHS[0], content=_multipart(10), headers={**headers(account), **FORM}).status_code == 429
    for _ in range(settings.upload_max_per_driver):
        upload_gate.places.give_back(account["driver_id"])
    client.post(PATHS[0], content=_multipart(10), headers=FORM)                  # nobody we know: no row, as before
    with SessionLocal() as db:
        rows = [(e.status_code, e.reason, e.driver_id, e.outcome) for e in db.query(UploadEvent).order_by(UploadEvent.id)]
    assert rows == [(413, upload_gate.TOO_LARGE, account["driver_id"], "rejected"),
                    (429, "TOO_MANY_UPLOADS", account["driver_id"], "rejected")]


# ---------------------------------------------------------------- the real client (its code is unchanged since 1.0.8)

def _uploader(tmp_path: Path, server, account, size):
    from client.telemetry.recorder import LapRecorder
    from client.uploader.uploader import Uploader

    (tmp_path / "lap.parquet").write_bytes(b"\x00" * size)
    meta = tmp_path / "lap.json"
    meta.write_text(json.dumps({
        "track_name": "Le Mans", "car_name": "GT3", "session_type": 10, "lap_number": 1, "lap_time": 90.0,
        "sector_times": [30.0, 30.0, 30.0], "is_valid": True, "started_at": 0.0, "recorded_at": 0,
        "telemetry_file": "lap.parquet", "uploaded": False}), encoding="utf-8")
    return Uploader(LapRecorder(data_dir=str(tmp_path)), backend_url=server.url, auth_token=account["auth_token"],
                    client_secret=account["client_secret"])


def _kept(uploader):
    return len(list(uploader.recorder.pending_uploads())) == 1


@pytest.fixture()
def no_sleep(monkeypatch):
    monkeypatch.setattr("client.uploader.uploader.time.sleep", lambda _s: None)


def test_a_disconnected_pc_is_told_to_sign_in_again_even_with_a_big_lap(client, served, tmp_path, no_sleep):
    account = register(client, "Disconnected")
    client.post("/accounts/revoke", headers=headers(account))
    uploader = _uploader(tmp_path, served, account, 12 * MB)
    assert uploader.run_once() == 0
    assert uploader.auth_rejected and not uploader.unreachable and _kept(uploader)


def test_a_made_up_token_never_costs_the_client_a_lap(client, served, tmp_path, no_sleep):
    """The early 401 can reach a client that still sends as a broken connection. Both are allowed here, and both
    keep the lap."""
    uploader = _uploader(tmp_path, served, {"auth_token": "gone", "client_secret": "x"}, 12 * MB)
    assert uploader.run_once() == 0
    assert (uploader.auth_rejected or uploader.unreachable) and _kept(uploader) and not uploader.refused


def test_a_lap_that_is_too_large_is_given_up_and_does_not_block_the_others(client, served, tmp_path, no_sleep, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_bytes", 5 * MB)
    account = register(client, "Too Large")
    uploader = _uploader(tmp_path, served, account, 9 * MB)
    assert uploader.run_once() == 0
    assert not uploader.unreachable and not _kept(uploader)
    assert uploader.refused["lap.json"][0] == 413


@pytest.mark.parametrize("why", ["places", "rate limit"])
def test_an_overloaded_server_makes_the_client_try_again_later(client, served, tmp_path, no_sleep, monkeypatch, why):
    monkeypatch.setattr(upload_gate, "WAIT_FOR_PLACE_S", 0.0)
    account = register(client, "Overload")
    if why == "places":
        monkeypatch.setattr(settings, "upload_max_concurrent", 1)
        assert upload_gate.places.take(-1) is None
    else:
        monkeypatch.setitem(settings.rate_limits, "upload", (0, 600.0))
    uploader = _uploader(tmp_path, served, account, 12 * MB)
    before = time.monotonic()
    assert uploader.run_once() == 0
    if why == "places":
        upload_gate.places.give_back(-1)
    assert (uploader.server_busy or uploader.unreachable) and not uploader.auth_rejected
    assert _kept(uploader) and not uploader.refused
    assert uploader._paused_until > before + 5


# ---------------------------------------------------------------- the same through the real Caddy (docker/Caddyfile)

from tests.deploy.test_reverse_proxy import _register_via, needs_caddy, proxied  # noqa: E402,F401  (fixture)


@needs_caddy
@pytest.mark.parametrize("token", ["unknown", "revoked", "too large"])
def test_the_answer_reaches_the_client_through_caddy(proxied, tmp_path, no_sleep, monkeypatch, token):  # noqa: F811
    """In production the client talks to Caddy, and Caddy must see the early 401 before the connection behind it ends
    (otherwise: 502)."""
    base, _direct = proxied
    account = _register_via(base, "Through Caddy")
    if token == "unknown":
        account["auth_token"] = "gone"
    elif token == "revoked":
        httpx.post(base + "/accounts/revoke", headers=headers(account))
    else:
        monkeypatch.setattr(settings, "max_upload_bytes", 5 * MB)
    status = httpx.post(base + PATHS[0], content=_multipart(12 * MB), headers={**headers(account), **FORM}, timeout=30)
    assert status.status_code == (413 if token == "too large" else 401), status.text
    (tmp_path / "laps").mkdir()
    server = type("Base", (), {"url": base})
    uploader = _uploader(tmp_path / "laps", server, account, 12 * MB)
    uploader.run_once()
    if token == "too large":
        assert uploader.refused["lap.json"][0] == 413
    else:
        assert uploader.auth_rejected and _kept(uploader)
