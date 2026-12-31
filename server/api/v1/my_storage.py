"""server/api/v1/my_storage.py — V1.2.1: what the signed-in driver's laps take up, and deleting them (server/laps/storage_use.py).

  GET    /accounts/me/storage           the share of the disk, by group and by track and car
  POST   /accounts/me/storage/preview   how many laps and bytes a choice means; changes nothing
  POST   /accounts/me/storage/delete    deletes exactly the laps of a preview (409 when they changed meanwhile)"""

from __future__ import annotations

from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.core.database import get_db
from server.core.models import Driver
from server.core.rate_limit import rate_limit
from server.laps import best_laps, storage_use
from server.ops.write_lock import RETRY_AFTER_S, MaintenanceActive

router = APIRouter(tags=["account"])
_limit = rate_limit("analysis", per_driver=True)


class Choice(BaseModel):
    groups: List[Literal["invalid", "not_scored", "counting"]] = Field(min_length=1, max_length=3)
    track_name: Optional[str] = Field(default=None, max_length=200)
    car_model: Optional[str] = Field(default=None, max_length=120)
    older_than_days: Optional[int] = Field(default=None, ge=0, le=36500)


class Confirmed(Choice):
    """The choice again with the preview's answer: nobody deletes anything else than he has seen. `selection` says which laps
    these were (V1.2.1.1). Without it, from a page that was loaded before the update, the answer is 409: look again."""
    laps: int = Field(ge=1)
    up_to_id: int = Field(ge=1)
    selection: Optional[str] = Field(default=None, max_length=64)


def _deleting(call) -> dict:
    try:
        result = call()
    except storage_use.Changed:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "LAPS_CHANGED", "message": "Your laps have changed in the meantime. Nothing was deleted, please look again."}) from None
    except IntegrityError:        # reported or marked at this very moment
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "LAPS_CHANGED", "message": "Something else changed one of these laps right now. Please try again."}) from None
    except OperationalError as exc:        # PostgreSQL ended one of two that waited for each other
        if getattr(exc.orig, "sqlstate", None) != "40P01":
            raise
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "LAPS_CHANGED", "message": "Something else changed one of these laps right now. Please try again."}) from None
    except MaintenanceActive:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "MAINTENANCE", "message": "A backup is running — try again in a few minutes."},
                            headers={"Retry-After": str(RETRY_AFTER_S)}) from None
    best_laps.forget()
    return result


@router.get("/accounts/me/storage")
def my_storage(driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db), _rl: None = Depends(_limit)) -> dict:
    return storage_use.usage(db, driver.id)


@router.post("/accounts/me/storage/preview")
def preview(body: Choice, driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db), _rl: None = Depends(_limit)) -> dict:
    return storage_use.preview(db, driver.id, body.groups, body.track_name, body.car_model, body.older_than_days)


@router.post("/accounts/me/storage/delete")
def delete(body: Confirmed, request: Request, driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
           _rl: None = Depends(_limit)) -> dict:
    return _deleting(lambda: storage_use.delete_chosen(db, driver.id, body.groups, body.selection, body.up_to_id, body.track_name, body.car_model,
                                                       body.older_than_days, request_id=getattr(request.state, "request_id", None)))

