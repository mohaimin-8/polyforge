"""Public proof of when a file existed: RFC 3161 time stamps on its SHA-256, by two authorities.

For a protocol, or a set of predictions, that is not on GitHub yet when the next step needs it fixed. Each authority
signs the digest with the time on its own clock; only the digest leaves this machine. T0 of a stamped protocol is the
later of the two times, so the random round that small_draw.py names from it is younger than the file by both clocks.

    python timestamps.py stamp PROTOCOL_V3.md --out stamps_v3      # two .tsr files, never overwritten
    python timestamps.py verify PROTOCOL_V3.md --stamps stamps_v3  # signatures, times and T0

By hand: openssl ts -verify -data PROTOCOL_V3.md -in stamps_v3/PROTOCOL_V3.md.digicert.tsr -CAfile <CA bundle>
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Sequence

import certifi

AUTHORITIES = {"digicert": "http://timestamp.digicert.com",
               "globalsign": "http://timestamp.globalsign.com/tsa/r6advanced1"}
TIMEOUT_S = 30.0
STAMPED = re.compile(r"^Time stamp: (\w{3} +\d+ \d\d:\d\d:\d\d)(?:\.\d+)? (\d{4}) GMT$", re.MULTILINE)

Post = Callable[[str, bytes], bytes]


class BadStamp(RuntimeError):
    """A stamp is missing, is not on this file, or its signature does not hold."""


def post(url: str, query: bytes) -> bytes:
    request = urllib.request.Request(url, data=query, headers={"Content-Type": "application/timestamp-query"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as reply:  # noqa: S310 (the two addresses above)
        return reply.read()


def openssl(*args: str) -> str:
    done = subprocess.run(["openssl", "ts", *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise BadStamp((done.stderr or done.stdout).strip()[-400:])
    return done.stdout


def query_for(path: Path) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "query.tsq"
        openssl("-query", "-data", str(path), "-sha256", "-cert", "-out", str(out))
        return out.read_bytes()


def verified_time(path: Path, stamp: Path) -> datetime:
    """The time in the stamp, once its signature, its authority's certificate and the file's digest hold."""
    if not stamp.exists():
        raise BadStamp(f"no {stamp.name}")
    openssl("-verify", "-data", str(path), "-in", str(stamp), "-CAfile", certifi.where())
    found = STAMPED.search(openssl("-reply", "-in", str(stamp), "-text"))
    if found is None:
        raise BadStamp(f"{stamp.name} gives no time")
    return datetime.strptime(" ".join(found.groups()), "%b %d %H:%M:%S %Y").replace(tzinfo=timezone.utc)


def stamp_path(path: Path, folder: Path, authority: str) -> Path:
    return folder / f"{path.name}.{authority}.tsr"


def verify(path: Path, folder: Path) -> dict[str, datetime]:
    return {name: verified_time(path, stamp_path(path, folder, name)) for name in AUTHORITIES}


def t0(times: dict[str, datetime]) -> str:
    return max(times.values()).isoformat().replace("+00:00", "Z")


def stamp(path: Path, folder: Path, send: Post = post) -> dict[str, datetime]:
    """Both authorities' stamps on the file as it is now; an existing stamp is a refusal."""
    if b"\r" in path.read_bytes():
        raise BadStamp(f"{path.name} has Windows line ends: its digest would not be the repository's")
    targets = {name: stamp_path(path, folder, name) for name in AUTHORITIES}
    if there := [t.name for t in targets.values() if t.exists()]:
        raise BadStamp(f"stamped before: {', '.join(there)}")
    folder.mkdir(parents=True, exist_ok=True)
    query = query_for(path)
    for name, target in targets.items():
        target.write_bytes(send(AUTHORITIES[name], query))
    return verify(path, folder)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, option in (("stamp", "--out"), ("verify", "--stamps")):
        p = sub.add_parser(name)
        p.add_argument("files", type=Path, nargs="+")
        p.add_argument(option, dest="folder", type=Path, required=True)
    args = ap.parse_args(argv)
    for path in args.files:
        try:
            times = (stamp if args.cmd == "stamp" else verify)(path, args.folder)
        except BadStamp as err:
            print(f"refused: {path.name}: {err}", file=sys.stderr)
            return 2
        print(f"{path.name}: {', '.join(f'{n} {t:%Y-%m-%dT%H:%M:%SZ}' for n, t in times.items())}; T0 {t0(times)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
