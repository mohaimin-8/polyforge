"""The batch law's costs for the vLLM pools, from a session's own loops (programme 2, WP19 step 2).

The model is WP11c's, unchanged (testbed/validation/batch_sim.py): a replica works batch after batch; a batch holds
one token of every answer under way and the prompt of every request that has just come in; and it takes

    step(answers under way) + over its new prompts: prompt_fixed + per_prompt x tokens.

As on the laptop, the step is measured, here at the numbers in flight of the loops (gpu_load.LEVELS), with straight
lines in between: these cards lower their clock to stay within 70 W, and how far depends on what they do, so that one
answer alone takes longer per token than eight together. A pool has a law of its own, fitted to loops on that pool, so
nothing is left for a pool's replicas to take from each other (gamma = 0).

On the laptop the server reports what each request cost. Here one request at every replica is streamed, so the end of
every batch it has part in is seen. Who else was in that batch, and whose prompt it read, follows from the loop's
record of everyone's coming and going: a request that comes while a batch runs is read in the next one if a slot is
free, and those who wait have their turn in the order they came.

  law     least squares on the times of the batches. Every loop has the same weight, and its mean batch is its unit
  lone    a request's time with a replica to itself follows from the law and its two lengths; L0 is its mean over the
          usable prompts of the data set, whose lengths are known (lengths.csv.gz)

A session does this for itself before its cells (gpu_session.py). To do it again from a session's record:

    python gpu_fit.py --session runs/session0 --tier mid
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, NamedTuple, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "validation"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import batch_fit  # noqa: E402
import batch_sim  # noqa: E402
import gpu_load  # noqa: E402
import queue_sim as qs  # noqa: E402

EDGE_S = 0.010           # the client may hear of two things that ended together in either order, so far apart at most
WARM = "warm"
Lengths = Mapping[int, tuple[int, int]]          # prompt -> tokens to read, tokens to write


@dataclass(frozen=True)
class MeasuredTier(qs.Tier):
    """A tier whose speed at every whole number of requests in service is given: speeds[k], speeds[0] = 0."""
    speeds: tuple[float, ...] = (0.0, 1.0)

    def speed(self, k: float) -> float:
        low = min(int(k), len(self.speeds) - 1)
        high = min(low + 1, len(self.speeds) - 1)
        return self.speeds[low] + (k - low) * (self.speeds[high] - self.speeds[low])


class Seen(NamedTuple):
    """A streamed request at the moment its `written`-th token came; 0 is its start."""
    t: float
    written: int
    prompt: int


@dataclass(frozen=True)
class At:
    """One replica's part in one loop: the batches that were seen there from their start to their end."""
    loop: str
    replicas: int                # of the pool
    replica: int
    in_flight: int
    requests: int
    parts: np.ndarray            # per batch: its new prompts, their tokens, the answers under way
    seconds: np.ndarray          # per batch


def read_table(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_lengths(path: Path) -> dict[int, tuple[int, int]]:
    return {int(r["prompt"]): (int(r["read"]), int(r["write"])) for r in read_table(path)}


def seen_batches(requests: np.ndarray, seen: Sequence[Seen], alone: bool, window: tuple[float, float],
                 lengths: Lengths, slots: int) -> tuple[np.ndarray, np.ndarray]:
    """`requests` holds everyone's start, end and tokens read, in the order they came. A batch counts if the end of
    the one before it was seen too: that tells who was new."""
    start, end, read = requests.T
    parts, seconds = [], []

    def inside(a: float, b: float) -> np.ndarray:
        """The batch from a to b: they had come before it and stayed to its end, as many as there are slots."""
        return np.flatnonzero((start < a - EDGE_S) & (end > b - EDGE_S))[:slots]

    for i in range(1, len(seen)):
        a, b = seen[i - 1], seen[i]
        if b.written != a.written + 1 or a.t < window[0] or b.t > window[1]:
            continue
        if alone:                # nothing runs when it comes: its own prompt is read at once
            own = [lengths[b.prompt][0]] if a.written == 0 else []
            parts.append((len(own), sum(own), 1))
        elif a.written > 1 and seen[i - 2].written == a.written - 1:
            now = inside(a.t, b.t)
            new = np.setdiff1d(now, inside(seen[i - 2].t, a.t))
            parts.append((len(new), read[new].sum(), len(now)))
        else:
            continue
        seconds.append(b.t - a.t)
    return np.array(parts, dtype=float).reshape(-1, 3), np.array(seconds)


def at_replica(name: str, loop: Mapping, replica: int, rows: Sequence[Mapping[str, str]],
               pieces: Sequence[Mapping[str, str]], lengths: Lengths, slots: int) -> At:
    requests = np.array(sorted((float(r["start_s"]), float(r["end_s"]), float(lengths[int(r["i"])][0]))
                               for r in rows if int(r["replica"]) == replica))
    seen = [Seen(float(r["t_s"]), int(r["written"]), int(r["i"])) for r in pieces if int(r["replica"]) == replica]
    k, pool = loop["workers"][replica], sum(1 for x in loop["workers"] if x)
    parts, seconds = seen_batches(requests, seen, k == 1, (loop["skip_s"], loop["seconds"]), lengths, slots)
    if not len(seconds):
        raise ValueError(f"{name}: no batch was seen at replica {replica}")
    return At(name, pool, replica, k, len(requests), parts, seconds)


def read_loops(folder: Path, lengths: Lengths, slots: int, record: str = "loops.json") -> tuple[list[At], int]:
    """Every loop of a model at every replica it used, the warm-up left out, and the number of failed requests."""
    out, failed = [], 0
    for name, loop in json.loads((folder / record).read_text(encoding="utf-8")).items():
        if name == WARM:
            continue
        rows, pieces = read_table(folder / f"{name}.csv.gz"), read_table(folder / f"{name}_batches.csv.gz")
        good = [r for r in rows if not r["error"]]
        failed += len(rows) - len(good)
        told = {int(r["i"]): (int(r["prompt_tokens"]), int(r["answer_tokens"])) for r in good}
        if wrong := [i for i, both in told.items() if both != lengths[i]]:
            raise ValueError(f"{name}: the server counted other lengths for the prompts {wrong[:5]}")
        out += [at_replica(name, loop, replica, rows, pieces, lengths, slots)
                for replica, k in enumerate(loop["workers"]) if k]
    return out, failed


def shares(parts: np.ndarray, levels: Sequence[int]) -> np.ndarray:
    """Per batch, what each number of the law counts: its prompts, their tokens, and how near it is to every level."""
    prompts, tokens, k = parts.T
    near = [np.interp(k, levels, row) for row in np.eye(len(levels))]
    return np.column_stack([prompts, tokens, *near])


def fit_law(loops: Sequence[At]) -> dict:
    levels = sorted({at.in_flight for at in loops})
    units = [at.seconds.mean() * math.sqrt(len(at.seconds)) for at in loops]
    x = np.vstack([shares(at.parts, levels) / unit for at, unit in zip(loops, units)])
    y = np.concatenate([at.seconds / unit for at, unit in zip(loops, units)])
    fixed, per_prompt, *steps = np.linalg.lstsq(x, y, rcond=None)[0].tolist()
    if min(per_prompt, *steps) <= 0:
        raise ValueError(f"no batch law: {per_prompt} s per prompt token, steps {steps}")
    return {"prompt_fixed_s": fixed, "per_prompt_s": per_prompt, "levels": levels, "steps_s": steps}


def loop_row(at: At, law: Mapping) -> dict:
    """Its speed is the law's time for the batches that were seen over the time they took: 1 is as fast as the law."""
    needs = shares(at.parts, law["levels"]) @ np.array([law["prompt_fixed_s"], law["per_prompt_s"], *law["steps_s"]])
    return {"loop": at.loop, "replica": at.replica, "in_flight": at.in_flight, "requests": at.requests,
            "batches": len(at.seconds), "mean_batch_s": float(at.seconds.mean()),
            "longest_batch_s": float(at.seconds.max()), "speed": float(needs.sum() / at.seconds.sum())}


def fit_pool(loops: Sequence[At], lengths: Lengths, slots: int) -> dict:
    law = fit_law(loops)
    steps = np.interp(np.arange(1, slots + 1), law["levels"], law["steps_s"]).tolist()
    costs = {"steps_s": steps, "cores": 1, "per_prompt_s": law["per_prompt_s"], "prompt_fixed_s": law["prompt_fixed_s"]}
    lone = [batch_fit.mean_request_s(costs, read, write) for read, write in lengths.values()]
    prompt, answer = (float(np.mean([x[i] for x in lengths.values()])) for i in (0, 1))
    needs = [batch_fit.mean_request_s(costs, prompt, answer, k) for k in range(1, slots + 1)]
    l0, rows = float(np.mean(lone)), [loop_row(x, law) for x in loops]
    return {"law": law, "costs": costs, "l0_s": l0, "sigma": float(np.std(np.log(lone))),
            "speeds": [0.0, *(l0 / x for x in needs)], "capacity_rps": 1.0 / needs[-1],
            "log_speed_sd": float(np.std(np.log([r["speed"] for r in rows]))), "loops": rows}


def fit(folder: Path, lengths: Lengths, slots: int) -> dict:
    """Every pool of the model whose loops are in the folder, by its number of replicas."""
    loops, failed = read_loops(folder, lengths, slots)
    pools = {str(n): fit_pool([x for x in loops if x.replicas == n], lengths, slots)
             for n in sorted({x.replicas for x in loops})}
    return batch_fit.rounded({"slots": slots, "failed": failed, "pools": pools})


def host(pool: Mapping, tier: str, slots: int) -> batch_sim.Host:
    """The pool for the primary form."""
    return batch_sim.Host({tier: batch_sim.Costs(**pool["costs"])}, 0.0, slots, gpu_load.TIMEOUT_S)


def plant(pool: Mapping, tier: str, slots: int, l0_s: float) -> qs.Plant:
    """The same pool for the step form, for requests that take `l0_s` alone: the law's speed at every number in
    service."""
    sizes = (math.exp(-pool["sigma"]), math.exp(pool["sigma"]))      # their logarithms' spread is all that form uses
    theta = math.log(pool["speeds"][-1]) / math.log(slots)           # not used: `speeds` replaces the power
    own = MeasuredTier(l0_s, theta, 1, sizes, tuple(pool["speeds"]))
    return qs.Plant({tier: own}, 0.0, slots, gpu_load.TIMEOUT_S)


def law_table(tier: str, parameters: Mapping) -> list[str]:
    levels = next(iter(parameters["pools"].values()))["law"]["levels"]
    heads = [*(f"step({k}) ms" for k in levels), "per prompt token ms", "per prompt ms", "L0 s",
             "requests/s and replica with full batches", "spread of the loops' log speed"]
    out = [f"| pool | {' | '.join(heads)} |", "|---|" + "---:|" * len(heads)]
    for n, x in parameters["pools"].items():
        law = x["law"]
        steps = " | ".join(f"{1000 * s:.1f}" for s in law["steps_s"])
        out.append(f"| {tier} x{n} | {steps} | {1000 * law['per_prompt_s']:.4f} | {1000 * law['prompt_fixed_s']:.1f} | "
                   f"{x['l0_s']:.3f} | {x['capacity_rps']:.2f} | {x['log_speed_sd']:.3f} |")
    return out


def loop_table(tier: str, parameters: Mapping) -> list[str]:
    out = ["| pool | loop | replica | in flight | requests | batches seen | mean ms | longest ms | speed |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for n, x in parameters["pools"].items():
        out += [f"| {tier} x{n} | {m['loop']} | {m['replica']} | {m['in_flight']} | {m['requests']} | {m['batches']} | "
                f"{1000 * m['mean_batch_s']:.1f} | {1000 * m['longest_batch_s']:.0f} | {m['speed']:.3f} |"
                for m in x["loops"]]
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--session", type=Path, required=True, help="gpu_session.py's output folder")
    ap.add_argument("--tier", choices=sorted(gpu_load.MODELS), required=True)
    args = ap.parse_args(argv)
    parameters = fit(args.session / args.tier, read_lengths(args.session / "lengths.csv.gz"), gpu_load.SLOTS)
    print("\n".join([*law_table(args.tier, parameters), "", *loop_table(args.tier, parameters)]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
