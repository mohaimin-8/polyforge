"""The cells of the GPU test and their schedules, drawn after the protocol is registered (programme 2, WP19 step 2).

As in WP11 (testbed/validation/cells.py, cell_schedules.py): 20 cells by a Latin hypercube, each with 600 s of real
arrivals, the first 120 s not scored. What differs: a cell loads one pool of one model, nothing is cached, and the
load is a share of the rate at which the pool answered a full batch in the calibration loops.

  pool     one or two replicas of the 3B model (one T4 each), or one replica of the 7B model (both T4s)
  stream   the source of the arrivals: real 10 s counts of three request streams, anchored in one window of the
           population's evaluation half, and further days on top until the cell's number of requests is reached
           (cell_schedules.anchored_counts); a request comes at a uniform time inside its 10 s
  load     requests offered over 600 s, over what the pool's full batches answer in 600 s
  prompts  databricks-dolly-15k, those that the loops did not use, in a random order

    python gpu_cells.py --parameters loops/parameters.json --draw draw.json --out cells
    python gpu_cells.py --parameters loops/parameters.json --out DIR       # a rehearsal: a made-up master seed
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import sys
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "validation", HERE.parents[1] / "research" / "registration"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import cell_schedules as cs  # noqa: E402
import gpu_load  # noqa: E402
import small_draw  # noqa: E402

PROTOCOL = HERE / "PROTOCOL_GPU.md"
REHEARSAL_MASTER = hashlib.sha256(b"GPU cells, rehearsal: not a registered draw").hexdigest()
N = 20
ROUNDS = 2
LOAD = (0.50, 1.10)
POOLS = (("mid", 1), ("mid", 2), ("large", 1))
STREAMS = ("azure2024/conv", "azure2024/code", "burstgpt/ChatGPT/api")
TARGETS = {"rank_correlation_min": 0.8, "median_abs_pct_error_max": 0.25, "metrics_with_targets": ["attainment"]}


def design(seed: int, n: int = N) -> list[dict]:
    """A Latin hypercube: one load per stratum, pools and streams as evenly as n allows, each in an own order."""
    rng = np.random.default_rng(seed)
    low, high = LOAD
    loads = low + (rng.permutation(n) + rng.random(n)) / n * (high - low)
    pools, streams = (rng.permutation(n) % len(levels) for levels in (POOLS, STREAMS))
    return [{"cell": i, "load": round(float(loads[i]), 4), "tier": POOLS[pools[i]][0], "replicas": POOLS[pools[i]][1],
             "stream": STREAMS[streams[i]]} for i in range(n)]


def schedule(cell: Mapping, capacity_rps: float, counts: np.ndarray, day_bins: int, windows: Sequence[int],
             prompts: range, seed: int) -> tuple[list[dict], dict]:
    """The cell's requests, (t, prompt), and where they come from."""
    rng = np.random.default_rng([seed, cell["cell"]])
    target = round(cell["load"] * cell["replicas"] * capacity_rps * cs.DURATION_S)
    days = cs.stream_days(counts, day_bins)
    window, day, start = cs.choose_anchor(windows, len(days), day_bins, rng)
    bins, passes = cs.anchored_counts(days, day, start, cs.STEPS, target, rng)
    width = cs.DURATION_S / cs.STEPS
    times = np.sort(np.repeat(np.arange(cs.STEPS), bins) * width + rng.random(target) * width)
    rounds = -(-target // len(prompts))
    chosen = np.concatenate([rng.permutation(np.asarray(prompts)) for _ in range(rounds)])[:target]
    return ([{"t": round(float(t), 4), "prompt": int(i)} for t, i in zip(times, chosen)],
            {"requests": target, "window": window, "day": day, "start_bin": start, "passes": passes,
             "dispersion_10s": round(float(np.var(bins) / np.mean(bins)), 3)})


def order_of_runs(cells: Sequence[Mapping], seed: int) -> dict:
    """Per round a pool's model first and the other after it, the other way round next time; the cells shuffled."""
    rng = np.random.default_rng([seed, len(cells)])
    tiers = sorted({c["tier"] for c in cells})
    rounds = []
    for r in range(ROUNDS):
        own = {t: [c["cell"] for c in cells if c["tier"] == t] for t in tiers}
        rounds.append([[t, [int(x) for x in rng.permutation(own[t])]] for t in (tiers if r % 2 == 0 else tiers[::-1])])
    return {"rounds": rounds, "pick_seeds": [int(x) for x in rng.integers(2 ** 31, size=ROUNDS)]}


def write_table(path: Path, rows: Sequence[Mapping]) -> None:
    """gzip with mtime 0, so the bytes depend on the content only."""
    text = io.StringIO()
    w = csv.DictWriter(text, fieldnames=("t", "prompt"), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as f:
        f.write(text.getvalue().encode("utf-8"))


def build(parameters: Mapping, prompts: int, master: str, population: Mapping, counts: Mapping[str, np.ndarray],
          day_bins: int, out: Path) -> dict:
    """Draw everything and write cells.json and a table per cell; refuses a folder that has cells."""
    if (out / "cells.json").exists():
        raise SystemExit(f"{out / 'cells.json'} exists: the cells are drawn once")
    design_seed, schedule_seed = (small_draw.seed_of(master, f"GPU {what}") for what in ("cells", "schedules"))
    cells = []
    for c in design(design_seed):
        rows, source = schedule(c, parameters["tiers"][c["tier"]]["capacity_rps"], counts[c["stream"]], day_bins,
                                cs.evaluation_windows(population, c["stream"]),
                                range(gpu_load.CALIBRATION_PROMPTS, prompts), schedule_seed)
        write_table(out / "inputs" / f"cell{c['cell']:02d}.csv.gz", rows)
        cells.append({**c, **source})
    doc = {"master_seed": master, "rehearsal": master == REHEARSAL_MASTER, "duration_s": cs.DURATION_S,
           "warmup_s": cs.WARMUP_S, "slo_s": parameters["slo_s"], "targets": TARGETS,
           **order_of_runs(cells, schedule_seed), "cells": cells}
    (out / "cells.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    return doc


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--parameters", type=Path, required=True)
    ap.add_argument("--draw", type=Path, help="small_draw.py's record of the protocol; none: a rehearsal")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    master = small_draw.load(PROTOCOL, args.draw)["master_seed"] if args.draw else REHEARSAL_MASTER
    native = cs.mk.research_module("native")
    population = json.loads(cs.mk.POPULATION.read_text(encoding="utf-8"))
    with np.load(native.COUNTS) as z:
        counts = {s: z[s.replace("/", "__")] for s in STREAMS}
    prompts = json.loads((args.parameters.parent / "meta.json").read_text(encoding="utf-8"))["prompts"]
    doc = build(json.loads(args.parameters.read_text(encoding="utf-8")), prompts, master, population, counts,
                native.DAY_BINS, args.out)
    for c in doc["cells"]:
        print(f"cell {c['cell']:2d}: {c['tier']} x{c['replicas']}, load {c['load']:.2f}, {c['stream']}, "
              f"{c['requests']} requests, dispersion {c['dispersion_10s']:.1f}, {c['passes']} pass(es)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
