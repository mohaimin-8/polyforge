"""The master seed of a small registered campaign: a public random round younger than the push of its protocol.

WP14 and H8 (seeds.py) leave a day between their push and their round, for a registry entry in between. The small
campaigns that import this module are registered by the push alone, so half an hour is enough:

  1. D = SHA-256 of the protocol file. T0 = when GitHub created the first workflow run of the push that carried it.
  2. The randomness is drand quicknet's first round due at or after T0 + 30 minutes, from two relays that must agree.
     seeds.py fetches and checks it. No other round, no second draw.
  3. Master seed = SHA-256(D || randomness). A run's seed is the first 8 bytes of SHA-256(master || the run's name),
     modulo 2^31 - 1, as in WP14.

So every simulated run follows from the protocol's own bytes and from a number nobody could know when it was public.
The protocol file is never changed after the push, not even by a note at its end: D would change with it.

    python small_draw.py --protocol PREREG_X.md --t0 2026-12-25T08:00:00Z --commit SHA --out X_DRAW.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import seeds  # noqa: E402

DELAY_S = 1800
SEED_RANGE = 2**31 - 1


class Refused(RuntimeError):
    """The draw is not the one the protocol asks for."""


def _round(t0: str, chain: dict) -> int:
    return seeds.round_at_or_after(seeds.parse_time(t0) + DELAY_S, chain["genesis_time"], chain["period"])


def named_round(t0: str, fetch: seeds.Fetch | None = None) -> int:
    return _round(t0, seeds.chain_info(fetch=fetch))


def make(protocol: Path, t0: str, commit: str, out: Path, fetch: seeds.Fetch | None = None,
         now: float | None = None) -> dict:
    """The one draw of this protocol, written to `out`."""
    if out.exists():
        raise Refused(f"{out.name} exists: a draw is made once and never repeated")
    if b"\r" in protocol.read_bytes():
        raise Refused(f"{protocol.name} has Windows line ends: its digest would not be the repository's")
    chain = seeds.chain_info(fetch=fetch)
    record = {**seeds.draw(protocol, _round(t0, chain), fetch=fetch, now=now), **chain, "t0": t0, "commit": commit}
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    return record


def load(protocol: Path, path: Path) -> dict:
    """The committed draw, if it is this protocol's and everything in it follows by the rules above."""
    record = json.loads(path.read_text(encoding="utf-8"))
    digest = seeds.file_digest(protocol)
    if record["protocol_sha256"] != digest:
        raise Refused(f"{path.name} was drawn for another protocol than {protocol.name}")
    named = _round(record["t0"], record)
    if record["round"] != named:
        raise Refused(f"{path.name} holds round {record['round']}, its T0 names round {named}")
    seeds.checked({k: record[k] for k in ("round", "randomness", "signature")}, named, path.name)
    if seeds.master_seed(digest, record["randomness"]) != record["master_seed"]:
        raise Refused(f"the master seed of {path.name} does not follow from its protocol and its round")
    return record


def seed_of(master: str, name: str) -> int:
    return seeds.run_seed(master, name) % SEED_RANGE


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--protocol", type=Path, required=True)
    ap.add_argument("--t0", required=True, help="ISO 8601 with offset: when GitHub created the push's first run")
    ap.add_argument("--commit", required=True, help="the commit that carried the protocol")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        record = make(args.protocol, args.t0, args.commit, args.out)
    except seeds.NotYet as exc:
        print(f"not yet: {exc}", file=sys.stderr)
        return 3
    except (Refused, seeds.DrawError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(f"round {record['round']}, due {record['round_due_utc']}, from {', '.join(record['relays'])}: "
          f"master seed {record['master_seed']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
