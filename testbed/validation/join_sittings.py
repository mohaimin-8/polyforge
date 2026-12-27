"""One calibration out of several sittings (programme 2, WP11c).

The laptop can lose its power in the middle of a calibration. The loops that were done stay, and the missing ones are
measured in a second sitting, which like the first begins and ends with single requests: they say whether the host is
as fast as before (queue_fit.py's table of the loops with one request at a time). This writes the sittings' requests
and records as one calibration, in the order in which they were measured. A loop that an earlier sitting holds already
is kept beside it, under its name and the sitting's number. The warm-ups after the first are left out.

    python join_sittings.py --sittings calibration_v3_first calibration_v3_second --out calibration_v3
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path
from typing import Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import calibrate_queue as cq  # noqa: E402

SAME = ("image", "args", "resources")       # of a tier's deployment; the number of its pods is the loops' own


def read(folder: Path) -> tuple[list[dict], dict]:
    """A sitting's rows as they stand in its file, and its record."""
    with gzip.open(folder / "requests.csv.gz", "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f)), json.loads((folder / "meta.json").read_text(encoding="utf-8"))


def conditions(meta: Mapping) -> dict:
    """What has to be alike in all sittings: the host, the model servers, the prompts and the clock."""
    return {"host": meta["host"], "prompts": meta["prompts"], "slots": meta["slots"],
            "servers": {tier: {key: of[key] for key in SAME} for tier, of in meta["cluster"].items()},
            "clock": sorted({(p.get("clock") or {}).get("held_mhz") for p in meta["points"]}, key=str)}


def names(points: Sequence[Mapping], taken: set[str], number: int) -> dict[str, str]:
    """What the loops of sitting `number` are called in the whole; its warm-up is missing if it is not the first."""
    return {p["name"]: p["name"] if p["name"] not in taken else f"{p['name']}_{number}"
            for p in points if number == 1 or p["kind"] != "warm"}


def joined(folders: Sequence[Path]) -> tuple[list[dict], dict]:
    """All sittings as one calibration; refused if they were not measured under the same conditions."""
    rows, points, replaced, sittings = [], [], [], []
    first = read(folders[0])[1]
    for number, folder in enumerate(folders, 1):
        its_rows, meta = read(folder)
        if (ours := conditions(meta)) != (theirs := conditions(first)):
            other = ", ".join(key for key in ours if ours[key] != theirs[key])
            raise SystemExit(f"{folder.name} was not measured like {folders[0].name}: {other}")
        called = names(meta["points"], {p["name"] for p in points}, number)
        rows += [{**r, "point": called[r["point"]]} for r in its_rows if r["point"] in called]
        points += [{**p, "name": called[p["name"]]} for p in meta["points"] if p["name"] in called]
        replaced += [{**p, "sitting": number} for p in meta["replaced"]]
        sittings.append({"folder": folder.name, "started": meta["started"], "finished": meta["finished"],
                         "loops": list(called.values())})
    return rows, {**first, "finished": sittings[-1]["finished"], "points": points, "replaced": replaced,
                  "sittings": sittings}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sittings", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if (args.out / "meta.json").exists():
        raise SystemExit(f"{args.out} holds a calibration already; choose another folder")
    rows, meta = joined(args.sittings)
    args.out.mkdir(parents=True, exist_ok=True)
    cq.write_rows(args.out / "requests.csv.gz", rows)
    (args.out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{args.out.name}: {len(rows)} requests in {len(meta['points'])} loops of {len(args.sittings)} sittings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
