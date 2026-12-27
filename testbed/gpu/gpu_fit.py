"""The batch law's costs for the vLLM pools, from gpu_load.py's loops (programme 2, WP19 step 2).

The model is WP11c's, unchanged (testbed/validation/batch_sim.py): a replica works batch after batch; a batch holds
one token of every answer under way and the prompt of every request that has just come in; and it takes

    base + per_answer x answers under way + over its new prompts: prompt_fixed + per_prompt x tokens.

On the laptop the server reports what each request cost. Here one request at every replica is streamed, so the end of
every batch it has part in is seen. Who else was in that batch, and whose prompt it read, follows from the loop's
record of everyone's coming and going: a request that comes while a batch runs is read in the next one if a slot is
free, and those who wait have their turn in the order they came.

  costs   least squares on the times of the batches, over the loops at one replica. Every loop has the same weight,
          and its mean batch is its unit
  gamma   what the other replica takes from a replica's log speed, from the loops at both
  lone    a request's time with a replica to itself follows from the costs and its two lengths; L0 is its mean over
          the usable prompts of the data set, whose lengths are known (lengths.csv.gz)

    python gpu_fit.py --loops loops        # loops/parameters.json, loops/LOOPS.md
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

SLO_FACTOR = 3.0         # the testbed's rule: three times the smaller tier's L0
SLO_TIER = "mid"
EDGE_S = 0.010           # the client may hear of two things that ended together in either order, so far apart at most
LAW = ("prompt_fixed_s", "per_prompt_s", "base_s", "per_answer_s")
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
    tier: str
    replica: int
    in_flight: int
    others: int                  # other replicas that work meanwhile
    requests: int
    parts: np.ndarray            # per batch, what each number of LAW is multiplied by
    seconds: np.ndarray          # per batch


def read_table(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_lengths(folder: Path) -> dict[int, tuple[int, int]]:
    return {int(r["prompt"]): (int(r["read"]), int(r["write"])) for r in read_table(folder / "lengths.csv.gz")}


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
            parts.append((len(own), sum(own), 1, 1))
        elif a.written > 1 and seen[i - 2].written == a.written - 1:
            now = inside(a.t, b.t)
            new = np.setdiff1d(now, inside(seen[i - 2].t, a.t))
            parts.append((len(new), read[new].sum(), 1, len(now)))
        else:
            continue
        seconds.append(b.t - a.t)
    return np.array(parts, dtype=float).reshape(-1, len(LAW)), np.array(seconds)


def at_replica(name: str, loop: Mapping, replica: int, rows: Sequence[Mapping[str, str]],
               pieces: Sequence[Mapping[str, str]], lengths: Lengths, slots: int) -> At:
    requests = np.array(sorted((float(r["start_s"]), float(r["end_s"]), float(lengths[int(r["i"])][0]))
                               for r in rows if int(r["replica"]) == replica))
    seen = [Seen(float(r["t_s"]), int(r["written"]), int(r["i"])) for r in pieces if int(r["replica"]) == replica]
    k, busy = loop["workers"][replica], sum(1 for x in loop["workers"] if x)
    parts, seconds = seen_batches(requests, seen, k == 1, (loop["skip_s"], loop["seconds"]), lengths, slots)
    if not len(seconds):
        raise ValueError(f"{name}: no batch was seen at replica {replica}")
    return At(name, loop["tier"], replica, k, busy - 1, len(requests), parts, seconds)


def read_loops(folder: Path) -> tuple[list[At], dict, dict[str, int]]:
    """Every loop at every replica it used, the run's own record, and the failures per loop."""
    meta, lengths = json.loads((folder / "meta.json").read_text(encoding="utf-8")), read_lengths(folder)
    out, failed = [], {}
    for name, loop in meta["runs"].items():
        rows, pieces = read_table(folder / f"{name}.csv.gz"), read_table(folder / f"{name}_batches.csv.gz")
        good = [r for r in rows if not r["error"]]
        failed[name] = len(rows) - len(good)
        told = {int(r["i"]): (int(r["prompt_tokens"]), int(r["answer_tokens"])) for r in good}
        if wrong := [i for i, both in told.items() if both != lengths[i]]:
            raise ValueError(f"{name}: the server counted other lengths for the prompts {wrong[:5]}")
        out += [at_replica(name, loop, replica, rows, pieces, lengths, meta["slots"])
                for replica, k in enumerate(loop["workers"]) if k]
    return out, meta, failed


def fit_law(loops: Sequence[At]) -> dict[str, float]:
    units = [at.seconds.mean() * math.sqrt(len(at.seconds)) for at in loops]
    x = np.vstack([at.parts / unit for at, unit in zip(loops, units)])
    y = np.concatenate([at.seconds / unit for at, unit in zip(loops, units)])
    law = dict(zip(LAW, np.linalg.lstsq(x, y, rcond=None)[0].tolist()))
    if min(law["base_s"], law["per_answer_s"], law["per_prompt_s"]) <= 0:
        raise ValueError(f"no batch law: {law}")
    return law


def kind(name: str) -> str:
    return name.split("_")[1]


def loop_row(at: At, law: Mapping[str, float]) -> dict:
    """Its speed is the law's time for the batches that were seen over the time they took: 1 is as fast as the law."""
    needs = at.parts @ np.array([law[c] for c in LAW])
    return {"loop": at.loop, "replica": at.replica, "in_flight": at.in_flight, "others": at.others,
            "requests": at.requests, "batches": len(at.seconds), "mean_batch_s": float(at.seconds.mean()),
            "longest_batch_s": float(at.seconds.max()), "speed": float(needs.sum() / at.seconds.sum())}


def fit_tier(loops: Sequence[At], lengths: Lengths, slots: int, tier: str) -> dict:
    own = [x for x in loops if x.tier == tier and kind(x.loop) != "warm"]
    law = fit_law([x for x in own if not x.others])
    costs = {"steps_s": batch_fit.line_steps(law["base_s"], law["per_answer_s"], slots), "cores": 1,
             "per_prompt_s": law["per_prompt_s"], "prompt_fixed_s": law["prompt_fixed_s"]}
    rows = [loop_row(x, law) for x in own]
    both = [math.log(r["speed"]) / r["others"] for r in rows if r["others"]]
    single = [math.log(r["speed"]) for r in rows if not r["others"]]
    lone = [batch_fit.mean_request_s(costs, read, write) for read, write in lengths.values()]
    prompt, answer = (float(np.mean([x[i] for x in lengths.values()])) for i in (0, 1))
    l0 = float(np.mean(lone))
    needs = [batch_fit.mean_request_s(costs, prompt, answer, k) for k in range(1, slots + 1)]
    return {"law": law, "costs": costs, "gamma": float(np.mean(both)) if both else 0.0, "l0_s": l0,
            "sigma": float(np.std(np.log(lone))), "speeds": [0.0, *(l0 / x for x in needs)],
            "capacity_rps": 1.0 / needs[-1], "log_speed_sd": float(np.std(single)), "loops": rows}


def fit(loops: Sequence[At], lengths: Lengths, meta: Mapping) -> dict:
    tiers = {tier: fit_tier(loops, lengths, meta["slots"], tier) for tier in gpu_load.MODELS}
    out = batch_fit.rounded({"tiers": tiers, "slo_s": round(SLO_FACTOR * tiers[SLO_TIER]["l0_s"], 3)})
    return {**out, "slots": meta["slots"], "engine": meta["engine"], "environment": meta["environment"]}


def host(parameters: Mapping, tier: str) -> batch_sim.Host:
    """One tier's pool for the primary form. A replica counts as one core, so gamma is per other busy replica."""
    p = parameters["tiers"][tier]
    return batch_sim.Host({tier: batch_sim.Costs(**p["costs"])}, p["gamma"], parameters["slots"], gpu_load.TIMEOUT_S)


def plant(parameters: Mapping, tier: str) -> qs.Plant:
    """The same pool for the step form: the law's speed at every number of requests in service."""
    p, slots = parameters["tiers"][tier], parameters["slots"]
    sizes = (math.exp(-p["sigma"]), math.exp(p["sigma"]))        # their logarithms' spread is all that form uses
    theta = math.log(p["speeds"][-1]) / math.log(slots)          # not used: `speeds` replaces the power
    own = MeasuredTier(p["l0_s"], theta, 1, sizes, tuple(p["speeds"]))
    return qs.Plant({tier: own}, p["gamma"], slots, gpu_load.TIMEOUT_S)


def clock_line(meta: Mapping) -> str:
    said = "; ".join(f"`{k}`: {v['said'] or 'done'}" for k, v in meta["clock"].items())
    return f"Asked to hold the cards' clock at {gpu_load.HELD_MHZ} MHz, the driver answered: {said}."


def report(p: Mapping, meta: Mapping, failed: Mapping[str, int]) -> str:
    env = p["environment"]
    out = ["# WP19 step 2: the calibration loops", "",
           "Generated by `testbed/gpu/gpu_fit.py` from the loops of `gpu_load.py`. No cell takes part.", "",
           f"vLLM {env['vllm']} (`{p['engine']}`), torch {env['torch']}, {env['cpus']} processors, "
           f"{'; '.join(env['gpus'])}. Commit `{env['commit'][:7]}`. {sum(failed.values())} requests failed. "
           + clock_line(meta), "",
           "| tier | fixed part of a batch, ms | per answer under way, ms | per prompt token, ms | per prompt, ms | "
           "L0 s | requests/s with full batches | change while the other replica works |",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for tier, x in p["tiers"].items():
        c = x["law"]
        out.append(f"| {tier} | {1000 * c['base_s']:.2f} | {1000 * c['per_answer_s']:.3f} | "
                   f"{1000 * c['per_prompt_s']:.4f} | {1000 * c['prompt_fixed_s']:.1f} | {x['l0_s']:.3f} | "
                   f"{x['capacity_rps']:.2f} | {math.exp(x['gamma']) - 1:+.1%} |")
    spread = ", ".join(f"{t} {x['log_speed_sd']:.3f}" for t, x in p["tiers"].items())
    out += ["", f"The latency target of the cells is {SLO_FACTOR:g} times the {SLO_TIER} tier's L0: "
            f"{p['slo_s']:.3f} s.", "",
            "Speed: the law's time for the batches that were seen, over the time they took. The standard deviation of "
            f"its logarithm over the loops at one replica: {spread}.", "",
            "| loop | replica | in flight | other busy replicas | requests | batches seen | mean ms | longest ms | "
            "speed |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for x in p["tiers"].values():
        out += [f"| {m['loop']} | {m['replica']} | {m['in_flight']} | {m['others']} | {m['requests']} | "
                f"{m['batches']} | {1000 * m['mean_batch_s']:.1f} | {1000 * m['longest_batch_s']:.0f} | "
                f"{m['speed']:.3f} |" for m in x["loops"]]
    return "\n".join([*out, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--loops", type=Path, required=True, help="gpu_load.py's output folder")
    args = ap.parse_args(argv)
    loops, meta, failed = read_loops(args.loops)
    parameters = fit(loops, read_lengths(args.loops), meta)
    written = json.dumps(parameters, indent=1) + "\n"
    (args.loops / "parameters.json").write_text(written, encoding="utf-8", newline="\n")
    text = report(parameters, meta, failed)
    (args.loops / "LOOPS.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
