"""places.py — V1.2.1.1: how many requests of AI assistants the server answers at the same time.

Every request needs the one worker, the database and often a telemetry file. However many drivers let their assistants ask,
only GARAGE16_LLM_MAX_CONCURRENT (2) are answered at once, one per driver; the others wait in the event loop, without a thread
and without a database connection. So uploads and the website keep the rest of the server to themselves.
Counted after the key and the rate limit (server/llm/access.py, server/core/rate_limit.py)."""

from __future__ import annotations

from typing import AsyncIterator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from server.api.upload_gate import UploadPlaces
from server.core.config import settings
from server.core.database import get_db

WAIT_S = 20.0
RETRY_AFTER_S = 10


class LlmPlaces(UploadPlaces):
    def _in_total(self) -> int:
        return max(1, settings.llm_max_concurrent)

    def _per_driver(self) -> int:
        return 1

    def _busy(self, full: str) -> HTTPException:
        code, name, text = ((status.HTTP_429_TOO_MANY_REQUESTS, "TOO_MANY_LLM_REQUESTS", "Too many requests with the keys of this account at once")
                            if full == "driver" else
                            (status.HTTP_503_SERVICE_UNAVAILABLE, "LLM_BUSY", "The server is busy with requests of other assistants"))
        return HTTPException(code, {"code": name, "message": f"{text}. Try again in {RETRY_AFTER_S} seconds."}, headers={"Retry-After": str(RETRY_AFTER_S)})


places = LlmPlaces()


async def llm_place(request: Request, db: Session = Depends(get_db)) -> AsyncIterator[None]:
    """FastAPI dependency, declared after the one that knows the driver: holds a place for as long as the request takes."""
    driver_id = request.state.driver_id
    if places.take(driver_id) is not None:
        await run_in_threadpool(db.rollback)         # the key is checked: the connection goes back while this request waits
        await places.wait_for(driver_id, WAIT_S)
    try:
        yield
    finally:
        places.give_back(driver_id)
