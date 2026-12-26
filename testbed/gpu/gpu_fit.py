"""The queue model's parameters for the vLLM pools, from gpu_load.py's loops (programme 2, WP19 step 2).

The model is WP11c's (testbed/validation/queue_sim.py) with one change: how fast a replica works with k requests in
its batch is the measured curve, not a power of k, which these curves do not follow (research/gpu/SERVING_CURVES.md).
Nothing measured in a cell takes part.

  alone    a request's lone time is a line in its prompt and answer tokens, fitted to the requests that ran one at a
           time (queue_fit.lone_line). L0 and the sizes are those lone times over every request of the loops.
  speed    the lone seconds a replica gets through per second at each level, over the level's window; a full batch
           takes the levels at and above SLOTS together. Between the levels the logarithm of the speed is read off a
           line in the logarithm of k.
  gamma    the change of a replica's log speed while the other replica works too, from the loops on both.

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
from typing import Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "validation"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import gpu_load  # noqa: E402
import queue_fit  # noqa: E402
import queue_sim as qs  # noqa: E402
from queue_fit import Served  # noqa: E402

SLO_FACTOR = 3.0         # the testbed's rule: three times the smaller tier's L0
SLO_TIER = "mid"


@dataclass(frozen=True)
class MeasuredTier(qs.Tier):
    """A tier whose speed at every whole number of requests in service is given: speeds[k], speeds[0] = 0."""
    speeds: tuple[float, ...] = (0.0, 1.0)

    def speed(self, k: float) -> float:
        low = min(int(k), len(self.speeds) - 1)
        high = min(low + 1, len(self.speeds) - 1)
        return self.speeds[low] + (k - low) * (self.speeds[high] - self.speeds[low])


def read_loops(folder: Path) -> tuple[list[Served], dict, dict[str, int]]:
    """Every answered request, the run's own record, and the failures per loop."""
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    rows, failed = [], {}
    for name, loop in meta["runs"].items():
        with gzip.open(folder / f"{name}.csv.gz", "rt", encoding="utf-8") as f:
            all_rows = list(csv.DictReader(f))
        failed[name] = sum(1 for r in all_rows if r["error"])
        rows += [Served(f"{name}/{r['replica']}", loop["tier"], float(r["start_s"]), float(r["end_s"]),
                        float(r["prompt_tokens"]), float(r["answer_tokens"]), float(r["end_s"]) - float(r["start_s"]))
                 for r in all_rows if not r["error"]]
    return rows, meta, failed


def level_speeds(rows: Sequence[Served], meta: Mapping, tier: str, line: Sequence[float]) -> list[dict]:
    """The speed of every replica in every loop of a fixed level."""
    out = []
    for name, loop in meta["runs"].items():
        if loop["tier"] != tier or not name.removeprefix(f"{tier}_").startswith(("level_", "both_")):
            continue
        busy = sum(1 for k in loop["workers"] if k)
        for replica, k in enumerate(loop["workers"]):
            if k:
                own = [r for r in rows if r.point == f"{name}/{replica}"]
                speed = queue_fit.speed(own, line, (loop["skip_s"], loop["seconds"]), 1)
                out.append({"loop": name, "replica": replica, "in_flight": k, "others": busy - 1,
                            "requests": len(own), "speed": speed})
    return out


def curve(levels: Sequence[Mapping], slots: int) -> tuple[float, ...]:
    """speeds[k] for k = 0..slots from the loops at one replica."""
    at: dict[int, list[float]] = {1: [0.0]}
    for x in levels:
        if x["others"] == 0:
            at.setdefault(min(x["in_flight"], slots), []).append(math.log(x["speed"]))
    if slots not in at:
        raise ValueError(f"no loop fills a batch of {slots}")
    ks = sorted(at)
    logs = np.interp(np.log(np.arange(1, slots + 1)), np.log(ks), [float(np.mean(at[k])) for k in ks])
    return (0.0, *(float(x) for x in np.exp(logs)))


def coupling(levels: Sequence[Mapping], speeds: Sequence[float]) -> float:
    """The mean change of log speed per other busy replica; 0 for a pool that has only one."""
    together = [math.log(x["speed"] / speeds[min(x["in_flight"], len(speeds) - 1)]) / x["others"]
                for x in levels if x["others"]]
    return float(np.mean(together)) if together else 0.0


def fit_tier(rows: Sequence[Served], meta: Mapping, tier: str) -> dict:
    own = [r for r in rows if r.tier == tier and not r.point.startswith(f"{tier}_warm/")]
    alone = [r for r in own if r.point.startswith(f"{tier}_alone_")]
    line, r2 = queue_fit.lone_line(alone)
    seconds = [queue_fit.lone_seconds(r, line) for r in own]
    l0 = float(np.mean(seconds))
    levels = level_speeds(rows, meta, tier, line)
    speeds = curve(levels, meta["slots"])
    return {"l0_s": l0, "sizes": [round(s / l0, 6) for s in seconds], "speeds": [round(s, 6) for s in speeds],
            "gamma": coupling(levels, speeds), "capacity_rps": speeds[-1] / l0, "levels": levels,
            "alone_mean_s": float(np.mean([r.service_s for r in alone])),
            "line": {"intercept_s": float(line[0]), "per_prompt_token_s": float(line[1]),
                     "per_answer_token_s": float(line[2]), "r2": r2, "requests": len(alone)}}


def fit(rows: Sequence[Served], meta: Mapping) -> dict:
    tiers = {tier: fit_tier(rows, meta, tier) for tier in gpu_load.MODELS}
    return {"tiers": tiers, "slots": meta["slots"], "slo_s": SLO_FACTOR * tiers[SLO_TIER]["l0_s"],
            "environment": meta["environment"]}


def plant(parameters: Mapping, tier: str) -> qs.Plant:
    """The model of one tier's pool. Its replicas count as one core each, so gamma is per other busy replica."""
    p, slots = parameters["tiers"][tier], parameters["slots"]
    theta = math.log(p["speeds"][-1]) / math.log(slots)          # not used: `speeds` replaces the power
    own = MeasuredTier(p["l0_s"], theta, 1, tuple(p["sizes"]), tuple(p["speeds"]))
    return qs.Plant({tier: own}, p["gamma"], slots, gpu_load.TIMEOUT_S)


def report(p: Mapping, meta: Mapping, failed: Mapping[str, int]) -> str:
    env = p["environment"]
    out = ["# WP19 step 2: the calibration loops", "",
           "Generated by `testbed/gpu/gpu_fit.py` from the loops of `gpu_load.py`. No cell takes part.", "",
           f"vLLM {env['vllm']}, torch {env['torch']}, {env['cpus']} processors, {'; '.join(env['gpus'])}. Commit "
           f"`{env['commit'][:7]}`. {sum(failed.values())} requests failed.", "",
           "| tier | L0 s | ran alone, mean s | s per prompt token | s per answer token | R2 of the line | "
           "saturated requests/s | change per other busy replica |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for tier, x in p["tiers"].items():
        a = x["line"]
        out.append(f"| {tier} | {x['l0_s']:.3f} | {x['alone_mean_s']:.3f} | {a['per_prompt_token_s']:.5f} | "
                   f"{a['per_answer_token_s']:.4f} | {a['r2']:.3f} | {x['capacity_rps']:.2f} | "
                   f"{math.exp(x['gamma']) - 1:+.1%} |")
    out += ["",
            f"The latency target of the cells is {SLO_FACTOR:g} times the {SLO_TIER} tier's L0: {p['slo_s']:.3f} s.",
            "",
            "| loop | replica | in flight | other busy replicas | requests | speed | seconds per request |",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for x in p["tiers"].values():
        out += [f"| {m['loop']} | {m['replica']} | {m['in_flight']} | {m['others']} | {m['requests']} | "
                f"{m['speed']:.2f} | {x['l0_s'] * m['in_flight'] / m['speed']:.2f} |" for m in x["levels"]]
    return "\n".join([*out, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--loops", type=Path, required=True, help="gpu_load.py's output folder")
    args = ap.parse_args(argv)
    rows, meta, failed = read_loops(args.loops)
    parameters = fit(rows, meta)
    written = json.dumps(parameters, indent=1) + "\n"
    (args.loops / "parameters.json").write_text(written, encoding="utf-8", newline="\n")
    text = report(parameters, meta, failed)
    (args.loops / "LOOPS.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
