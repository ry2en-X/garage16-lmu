"""V1.1.2: the largest request body, checked before anything reads it.

FastAPI reads and parses a JSON body BEFORE it runs the dependencies that check the sign-in and the rate limit, so
without this anybody could make the server parse as much as the proxy lets through (55 MB, for laps). The lap upload
has its own gate (server/api/upload_gate.py) and is left alone.

V1.2.1: an address with a NUL character (%00) is refused here, too: no track or driver has one, and PostgreSQL cannot even look for
it (it was a 500)."""
from __future__ import annotations

from starlette.responses import JSONResponse

MAX_BODY_BYTES = 1024 * 1024
UPLOAD = "/upload"      # /api/v1/laps/upload, /telemetry/upload (clients 1.0.1 and older): the only routes that end so


class BodyLimitMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and ("\x00" in scope["path"] or b"%00" in scope.get("query_string", b"")):
            response = JSONResponse({"detail": "The address contains a character that is not allowed."}, status_code=422)
            return await response(scope, receive, send)
        if scope["type"] != "http" or scope["path"].strip().rstrip("/").lower().endswith(UPLOAD):
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        announced = headers.get(b"content-length", b"")
        if announced.isdigit():                      # the server never hands on more than was announced
            if int(announced) > MAX_BODY_BYTES:
                return await self._refuse(scope, receive, send)
        elif b"transfer-encoding" in headers:        # no length given: read up to the limit, then hand it on
            first, size = [], 0
            while True:
                message = await receive()
                first.append(message)
                size += len(message.get("body") or b"")
                if size > MAX_BODY_BYTES:
                    return await self._refuse(scope, receive, send)
                if message["type"] != "http.request" or not message.get("more_body", False):
                    break
            plain = receive

            async def receive():
                return first.pop(0) if first else await plain()
        await self.app(scope, receive, send)

    @staticmethod
    async def _refuse(scope, receive, send) -> None:
        response = JSONResponse({"detail": "The request is too large."}, status_code=413, headers={"Connection": "close"})
        await response(scope, receive, send)
