"""V1.1.2: a restored database must not bring back what was ended after the backup.

scripts/ops/restore.sh runs this on the staged copy (GARAGE16_DB_URL) before it goes live, with the database that is
still live as `--live`. In the staged copy it ends every browser sign-in, open reset link and code, and takes over from
the live database: locked accounts, disconnected PCs, deleted AI keys, replaced or revoked auth tokens. Passwords are NOT
taken over (the restore may be there to undo a change of them); drivers who changed theirs are counted and named.

    python -m scripts.ops.after_restore --live postgresql+psycopg://.../garage16
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

import sqlalchemy as sa

from server.core.models import (
    ApiKey, ClientSignIn, DeviceToken, Driver, EmailVerificationToken, LinkCode, PasswordResetToken, Session, SignInFlow,
)

OPEN_PROOFS = (PasswordResetToken, EmailVerificationToken, LinkCode, SignInFlow, ClientSignIn)


def end_sign_ins(staged: sa.Connection, now: datetime) -> int:
    for model in OPEN_PROOFS:
        staged.execute(sa.delete(model))
    return staged.execute(sa.update(Session).where(Session.revoked_at.is_(None)).values(revoked_at=now)).rowcount


def take_over(staged: sa.Connection, live: sa.Connection, now: datetime) -> dict:
    """What the live database knows and the backup does not. Read column by column: the live schema may be older."""
    done = {"locked": 0, "pcs": 0, "ai_keys": 0, "tokens": 0, "passwords": []}
    old = {row.id: row for row in staged.execute(sa.select(
        Driver.id, Driver.is_locked, Driver.token_hash, Driver.token_revoked_at, Driver.password_hash))}
    for new in live.execute(sa.select(Driver.id, Driver.is_locked, Driver.token_hash, Driver.token_revoked_at, Driver.password_hash)):
        row = old.get(new.id)
        if row is None:
            continue
        change = {}
        if new.is_locked and not row.is_locked:
            change["is_locked"] = True
            done["locked"] += 1
        if row.token_revoked_at is None and (new.token_revoked_at is not None or new.token_hash != row.token_hash):
            change["token_revoked_at"] = now
            done["tokens"] += 1
        if new.password_hash != row.password_hash:
            done["passwords"].append(new.id)
        if change:
            staged.execute(sa.update(Driver).where(Driver.id == new.id).values(**change))
    for model, column, name in ((DeviceToken, DeviceToken.token_hash, "pcs"), (ApiKey, ApiKey.key_hash, "ai_keys")):
        ended = [h for (h,) in live.execute(sa.select(column).where(model.revoked_at.is_not(None)))]
        for i in range(0, len(ended), 500):
            done[name] += staged.execute(sa.update(model).where(column.in_(ended[i:i + 500]), model.revoked_at.is_(None))
                                         .values(revoked_at=now)).rowcount
    return done


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--live", required=True, help="URL of the database that is live until now")
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sa.create_engine(os.environ["GARAGE16_DB_URL"]).begin() as staged:
        print(f"Ended browser sign-ins: {end_sign_ins(staged, now)} (everybody signs in again on the website)")
        try:
            with sa.create_engine(args.live).connect() as live, staged.begin_nested():
                done = take_over(staged, live, now)
        except sa.exc.SQLAlchemyError as exc:
            print(f"WARNING: the live database could not be read ({type(exc).__name__}). Locks and disconnected PCs from after "
                  "the backup are NOT taken over: check them in the admin area.")
            return 0
    print(f"Taken over: {done['locked']} locked accounts, {done['pcs']} disconnected PCs, {done['ai_keys']} deleted AI keys, "
          f"{done['tokens']} replaced auth tokens")
    if done["passwords"]:
        print(f"NOTE: {len(done['passwords'])} drivers changed their password after the backup; the older one counts again. "
              f"Ask them to set a new one. Driver ids: {', '.join(map(str, done['passwords'][:50]))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
