"""The cells of the GPU test, drawn after the protocol is registered (programme 2, WP19 step 2).

As in WP11 (testbed/validation/cells.py, cell_schedules.py): 20 cells by a Latin hypercube, each with 600 s of real
arrivals, the first 120 s not scored. What differs: a cell loads one pool of one model, nothing is cached, and the
load is a share of the rate at which the pool answers with full batches. Every session measures that rate on its own
cards first. So the draw fixes the cells, their places in the real streams and every seed, and a session makes the
schedules from them (write_schedules): with the same cards they would be the same to the last request.

  pool     one or two replicas of the 3B model (one T4 each), or one replica of the 7B model (both T4s)
  stream   the source of the arrivals: real 10 s counts of three request streams, anchored in one window of the
           population's evaluation half, and further days on top until the cell's number of requests is reached
           (cell_schedules.anchored_counts); a request comes at a uniform time inside its 10 s
  load     requests offered over 600 s, over what the pool's full batches answer in 600 s
  prompts  databricks-dolly-15k, those that the loops did not use, in a random order

    python gpu_cells.py --draw draw.json --out cells.json
    python gpu_cells.py --out DIR/cells.json       # a rehearsal: a made-up master seed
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
SESSIONS = 2
LOAD = (0.60, 1.30)          # the rehearsal's, and its latency target; the protocol names the registered ones
SLO_S = 10.0
POOLS = (("mid", 1), ("mid", 2), ("large", 1))
STREAMS = ("azure2024/conv", "azure2024/code", "burstgpt/ChatGPT/api")
TARGETS = {"rank_correlation_min": 0.8, "median_abs_pct_error_max": 0.25, "metrics_with_targets": ["attainment"]}


def streams() -> tuple[dict[str, np.ndarray], dict[str, list[int]]]:
    """Every stream's whole days of 10 s counts, and its windows in the population's evaluation half."""
    native = cs.mk.research_module("native")
    population = json.loads(cs.mk.POPULATION.read_text(encoding="utf-8"))
    with np.load(native.COUNTS) as z:
        days = {s: cs.stream_days(z[s.replace("/", "__")], native.DAY_BINS) for s in STREAMS}
    return days, {s: cs.evaluation_windows(population, s) for s in STREAMS}


def hypercube(seed: int, n: int = N) -> list[dict]:
    """A Latin hypercube: one load per stratum, pools and streams as evenly as n allows, each in an own order."""
    rng = np.random.default_rng(seed)
    low, high = LOAD
    loads = low + (rng.permutation(n) + rng.random(n)) / n * (high - low)
    pools, sources = (rng.permutation(n) % len(levels) for levels in (POOLS, STREAMS))
    return [{"cell": i, "load": round(float(loads[i]), 4), "tier": POOLS[pools[i]][0], "replicas": POOLS[pools[i]][1],
             "stream": STREAMS[sources[i]]} for i in range(n)]


def order_of_runs(cells: Sequence[Mapping], seed: int) -> list[list[list]]:
    """Per session its models, one first and the other way round next time, each with its cells shuffled."""
    rng = np.random.default_rng([seed, len(cells)])
    tiers = [t for t in gpu_load.MODELS if any(c["tier"] == t for c in cells)]
    own = {t: [c["cell"] for c in cells if c["tier"] == t] for t in tiers}
    return [[[t, [int(x) for x in rng.permutation(own[t])]] for t in tiers[::-1 if s % 2 else 1]]
            for s in range(SESSIONS)]


def draw(master: str, days: Mapping[str, np.ndarray], windows: Mapping[str, Sequence[int]], n: int = N) -> dict:
    """The cells with their places in the streams, the order of the runs and the seeds."""
    cell_seed, schedule_seed = (small_draw.seed_of(master, f"GPU {what}") for what in ("cells", "schedules"))
    cells = []
    for c in hypercube(cell_seed, n):
        rng = np.random.default_rng([schedule_seed, c["cell"]])
        window, day, start = cs.choose_anchor(windows[c["stream"]], *days[c["stream"]].shape, rng)
        cells.append({**c, "window": window, "day": day, "start_bin": start})
    return {"master_seed": master, "rehearsal": master == REHEARSAL_MASTER, "schedule_seed": schedule_seed,
            "duration_s": cs.DURATION_S, "warmup_s": cs.WARMUP_S, "slo_s": SLO_S, "targets": TARGETS,
            "sessions": order_of_runs(cells, schedule_seed), "cells": cells}


def schedule(cell: Mapping, capacity_rps: float, days: np.ndarray, prompts: range,
             seed: int) -> tuple[list[tuple[float, int]], dict]:
    """The cell's requests, (time, prompt), for a pool whose replicas answer `capacity_rps` with full batches."""
    rng = np.random.default_rng([seed, cell["cell"], 1])
    target = round(cell["load"] * cell["replicas"] * capacity_rps * cs.DURATION_S)
    bins, passes = cs.anchored_counts(days, cell["day"], cell["start_bin"], cs.STEPS, target, rng)
    width = cs.DURATION_S / cs.STEPS
    times = np.sort(np.repeat(np.arange(cs.STEPS), bins) * width + rng.random(target) * width)
    rounds = -(-target // len(prompts))
    chosen = np.concatenate([rng.permutation(np.asarray(prompts)) for _ in range(rounds)])[:target]
    return ([(round(float(t), 4), int(i)) for t, i in zip(times, chosen)],
            {"requests": target, "passes": passes, "dispersion_10s": round(float(np.var(bins) / np.mean(bins)), 3)})


def write_table(path: Path, rows: Sequence[tuple[float, int]]) -> None:
    """gzip with mtime 0, so the bytes depend on the content only."""
    text = io.StringIO()
    w = csv.writer(text, lineterminator="\n")
    w.writerow(("t", "prompt"))
    w.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as f:
        f.write(text.getvalue().encode("utf-8"))


def write_schedules(design: Mapping, cells: Sequence[Mapping], pools: Mapping[str, Mapping], prompts: int,
                    days: Mapping[str, np.ndarray], folder: Path) -> dict[str, dict]:
    """The schedules of one model's cells for the pools as they were just measured (gpu_fit.fit)."""
    said = {}
    for c in cells:
        rows, said[gpu_load.cell_name(c["cell"])] = schedule(
            c, pools[str(c["replicas"])]["capacity_rps"], days[c["stream"]],
            range(gpu_load.CALIBRATION_PROMPTS, prompts), design["schedule_seed"])
        write_table(gpu_load.schedule_file(folder, c["cell"]), rows)
    return said


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--draw", type=Path, help="small_draw.py's record of the protocol; none: a rehearsal")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: the cells are drawn once")
    master = small_draw.load(PROTOCOL, args.draw)["master_seed"] if args.draw else REHEARSAL_MASTER
    design = draw(master, *streams())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    gpu_load.write_json(args.out, design)
    for c in design["cells"]:
        print(f"cell {c['cell']:2d}: {c['tier']} x{c['replicas']}, load {c['load']:.2f}, {c['stream']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
