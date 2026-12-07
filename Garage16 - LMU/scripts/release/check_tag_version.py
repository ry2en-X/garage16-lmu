"""V1.0.4: refuses a release tag whose version is not the client's version in the code.

    python3 scripts/release/check_tag_version.py client-v1.0.4

Reads CLIENT_VERSION from client/uploader/uploader.py (no import: the client's dependencies are not
installed on the CI runner) and LATEST_CLIENT_VERSION from server/core/versioning.py. Exit 0 when the
tag says client-v<CLIENT_VERSION>, else 1 with what to do. Also fails when the server would announce
another newest client than the one being released (every installed client would show "update
available" for a version that does not exist).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _read(path: str, name: str) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    match = re.search(rf'^{name}\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise SystemExit(f"{name} not found in {path}")
    return match.group(1)


def check(tag: str) -> list:
    problems = []
    if not tag.startswith("client-v"):
        return [f"{tag!r} is not a client tag (client-v<version>)."]
    wanted = tag[len("client-v"):]
    client = _read("client/uploader/uploader.py", "CLIENT_VERSION")
    latest = _read("server/core/versioning.py", "LATEST_CLIENT_VERSION")
    if client != wanted:
        problems.append(f"The tag says {wanted}, the code says CLIENT_VERSION = {client!r} "
                        f"(client/uploader/uploader.py). Delete the tag and set it on the commit that "
                        f"holds client {wanted}: git push origin :refs/tags/{tag} && git tag -d {tag}.")
    if latest != client:
        problems.append(f"server/core/versioning.py LATEST_CLIENT_VERSION = {latest!r}, but this release is "
                        f"client {client} — the server would announce a different newest client.")
    return problems


def main(argv) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    problems = check(argv[1])
    for line in problems:
        print("ERROR:", line)
    if not problems:
        print(f"OK: {argv[1]} = CLIENT_VERSION")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
