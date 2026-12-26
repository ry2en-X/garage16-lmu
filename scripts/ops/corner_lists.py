"""scripts/ops/corner_lists.py — the fixed corner numbers of the track layouts (server/analysis/corner_list.py).

    python -m scripts.ops.corner_lists                        what there is
    python -m scripts.ops.corner_lists --forget "<track>"     learn this one anew (the track as LMU names it)

On the NAS inside the server container, with GARAGE16_DB_URL as in docs/ADMIN_GUIDE.md chapter 8 (without it the command
sees an empty stand-in database).

New lists are learned by the server itself once an hour."""

from __future__ import annotations

import argparse

from sqlalchemy import select

from server.analysis import corner_list
from server.core.database import SessionLocal
from server.core.models import Lap


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--forget", metavar="TRACK")
    args = parser.parse_args(argv)
    db = SessionLocal()
    try:
        if args.forget:
            done = corner_list.forget(db, args.forget)
            db.commit()
            learned = corner_list.learn_missing(db) if done else []
            print(f"{args.forget}: " + ("no list" if not done else "learned anew" if args.forget in learned else "forgotten, too few laps for a new one"))
            return 0 if done else 1
        tracks = db.execute(select(Lap.track_name).distinct().order_by(Lap.track_name)).scalars().all()
        known = corner_list.known_of(db, tracks)
        for track in tracks:
            print(f"{track}: " + (f"{len(known[track])} corners at {', '.join(map(str, known[track]))} m" if track in known else "no list yet"))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
