"""The batch law's costs for the vLLM pools, from gpu_load.py's loops (programme 2, WP19 step 2).

The model is WP11c's, unchanged (testbed/validation/batch_sim.py): a replica works batch after batch; a batch holds
one token of every answer under way and the prompt of every request that has just come in; and it takes

    base + per_answer x answers under way + over its new prompts: prompt_fixed + per_prompt x tokens.

On the laptop the server reports what each request cost. Here the client's clock has to do. A request that writes
`a` tokens stays for a batches, and in a closed loop of several requests for one more, because it comes in when a
batch without it has just begun. The replica never rests meanwhile, so the stay is the sum of what it did:

    base x those batches + per_answer x the tokens it wrote, to this request and to the others
    + prompt_fixed x the prompts it read, this one and the others' + per_prompt x their tokens

and who else was there is known, because the loop's record holds everyone's coming and going.

  costs   least squares on the stays' relative errors, every loop with the same weight, over the loops at one replica
          with no more requests than it has slots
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
from typing import Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "validation"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import batch_fit  # noqa: E402
import batch_sim  # noqa: E402
import gpu_load  # noqa: E402
import queue_fit  # noqa: E402
import queue_sim as qs  # noqa: E402
from queue_fit import Served  # noqa: E402

SLO_FACTOR = 3.0         # the testbed's rule: three times the smaller tier's L0
SLO_TIER = "mid"
COSTS = ("prompt_fixed_s", "per_prompt_s", "base_s", "per_answer_s")
Lengths = Mapping[int, tuple[int, int]]          # prompt -> tokens to read, tokens to write


@dataclass(frozen=True)
class MeasuredTier(qs.Tier):
    """A tier whose speed at every whole number of requests in service is given: speeds[k], speeds[0] = 0."""
    speeds: tuple[float, ...] = (0.0, 1.0)

    def speed(self, k: float) -> float:
        low = min(int(k), len(self.speeds) - 1)
        high = min(low + 1, len(self.speeds) - 1)
        return self.speeds[low] + (k - low) * (self.speeds[high] - self.speeds[low])


@dataclass(frozen=True)
class At:
    """One replica's part in one loop: the requests that came and went while the loop was at its level."""
    loop: str
    tier: str
    replica: int
    in_flight: int
    others: int                  # other replicas that work meanwhile
    window: tuple[float, float]
    all_rows: tuple[Served, ...]

    def __contains__(self, r: Served) -> bool:
        return r.start_s >= self.window[0] and r.end_s <= self.window[1]

    @property
    def rows(self) -> list[Served]:
        return [r for r in self.all_rows if r in self]

    @property
    def mean_answer(self) -> float:
        """Over all that were sent: those that a window cuts off are the long ones."""
        return float(np.mean([r.answer for r in self.all_rows]))


def read_lengths(folder: Path) -> dict[int, tuple[int, int]]:
    with gzip.open(folder / "lengths.csv.gz", "rt", encoding="utf-8") as f:
        return {int(r["prompt"]): (int(r["read"]), int(r["write"])) for r in csv.DictReader(f)}


def read_loops(folder: Path) -> tuple[list[At], dict, dict[str, int]]:
    """Every loop at every replica it used, the run's own record, and the failures per loop."""
    meta, lengths = json.loads((folder / "meta.json").read_text(encoding="utf-8")), read_lengths(folder)
    out, failed = [], {}
    for name, loop in meta["runs"].items():
        with gzip.open(folder / f"{name}.csv.gz", "rt", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        good = [r for r in rows if not r["error"]]
        failed[name] = len(rows) - len(good)
        if wrong := [r["i"] for r in good if (int(r["prompt_tokens"]), int(r["answer_tokens"])) != lengths[int(r["i"])]]:
            raise ValueError(f"{name}: the server counted other lengths for the prompts {wrong[:5]}")
        busy = sum(1 for k in loop["workers"] if k)
        for replica, k in enumerate(loop["workers"]):
            own = tuple(Served(name, loop["tier"], float(r["start_s"]), float(r["end_s"]), float(r["prompt_tokens"]),
                               float(r["answer_tokens"]), float(r["end_s"]) - float(r["start_s"]))
                        for r in good if int(r["replica"]) == replica)
            if k:
                out.append(At(name, loop["tier"], replica, k, busy - 1, (loop["skip_s"], loop["seconds"]), own))
    return out, meta, failed


def parts(at: At) -> np.ndarray:
    """What each of COSTS is multiplied by in the stays of a loop's requests. A prompt is read about one batch after it
    has come in; an answer's tokens are spread evenly from there to its end."""
    start, end, prompt, answer = (np.array([getattr(r, k) for r in at.all_rows])
                                  for k in ("start_s", "end_s", "prompt", "answer"))
    out = []
    for i, r in enumerate(at.all_rows):
        if r not in at:
            continue
        batches = r.answer + (1.0 if at.in_flight > 1 else 0.0)
        wait = (r.end_s - r.start_s) / batches if at.in_flight > 1 else 0.0
        others = np.arange(len(start)) != i
        read = others & (start + wait > r.start_s) & (start + wait < r.end_s)
        beside = np.clip(np.minimum(end, r.end_s) - np.maximum(start + wait, r.start_s), 0.0, None)
        written = float((answer * beside / np.maximum(end - start - wait, wait + 1e-9))[others].sum())
        out.append([1.0 + read.sum(), r.prompt + prompt[read].sum(), batches, r.answer + written])
    return np.array(out)


def fit_costs(loops: Sequence[At]) -> dict[str, float]:
    x, y = [], []
    for at in loops:
        stay = np.array([r.end_s - r.start_s for r in at.rows])
        weight = 1.0 / (stay * math.sqrt(len(stay)))
        x.append(parts(at) * weight[:, None])
        y.append(stay * weight)
    costs = dict(zip(COSTS, np.linalg.lstsq(np.vstack(x), np.concatenate(y), rcond=None)[0].tolist()))
    if min(costs["base_s"], costs["per_answer_s"], costs["per_prompt_s"]) <= 0:
        raise ValueError(f"no batch law: {costs}")
    return {**costs, "cores": 1}


def answers_in_a_batch(in_flight: int, mean_answer: float, slots: int) -> float:
    """On average, in a closed loop. One request alone is always there and a waiting one fills a free slot at once;
    otherwise every request is away for one batch between two answers."""
    if in_flight == 1 or in_flight > slots:
        return min(in_flight, slots)
    return in_flight * mean_answer / (mean_answer + 1.0)


def speed(at: At, costs: Mapping[str, float], slots: int) -> float:
    """What the replica got done in the loop's window, in the law's seconds per second: 1 is as fast as the law."""
    (lo, hi), together = at.window, answers_in_a_batch(at.in_flight, at.mean_answer, slots)
    done = sum(queue_fit.inside(r, (lo, hi)) * batch_fit.mean_request_s(costs, r.prompt, r.answer, together)
               for r in at.all_rows)
    return done / (hi - lo)


def kind(name: str) -> str:
    return name.split("_")[1]


def fit_tier(loops: Sequence[At], lengths: Lengths, slots: int, tier: str) -> dict:
    own = [x for x in loops if x.tier == tier and kind(x.loop) != "warm"]
    costs = fit_costs([x for x in own if not x.others and x.in_flight <= slots])
    rows = [{"loop": x.loop, "replica": x.replica, "in_flight": x.in_flight, "others": x.others,
             "requests": len(x.rows), "mean_stay_s": float(np.mean([r.service_s for r in x.rows])),
             "speed": speed(x, costs, slots)} for x in own]
    both = [math.log(r["speed"]) / r["others"] for r in rows if r["others"]]
    single = [math.log(r["speed"]) for r in rows if not r["others"]]
    lone = [batch_fit.mean_request_s(costs, read, write) for read, write in lengths.values()]
    prompt, answer = (float(np.mean([x[i] for x in lengths.values()])) for i in (0, 1))
    l0 = float(np.mean(lone))
    needs = [batch_fit.mean_request_s(costs, prompt, answer, k) for k in range(1, slots + 1)]
    return {"costs": costs, "gamma": float(np.mean(both)) if both else 0.0, "l0_s": l0,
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
        c = x["costs"]
        out.append(f"| {tier} | {1000 * c['base_s']:.2f} | {1000 * c['per_answer_s']:.3f} | "
                   f"{1000 * c['per_prompt_s']:.4f} | {1000 * c['prompt_fixed_s']:.1f} | {x['l0_s']:.3f} | "
                   f"{x['capacity_rps']:.2f} | {math.exp(x['gamma']) - 1:+.1%} |")
    spread = ", ".join(f"{t} {x['log_speed_sd']:.3f}" for t, x in p["tiers"].items())
    out += ["", f"The latency target of the cells is {SLO_FACTOR:g} times the {SLO_TIER} tier's L0: {p['slo_s']:.3f} s.",
            "", "Speed: what the replica got done, over the law at the same number of requests. The standard deviation "
            f"of its logarithm over the loops at one replica: {spread}.", "",
            "| loop | replica | in flight | other busy replicas | requests | mean stay s | speed |",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for x in p["tiers"].values():
        out += [f"| {m['loop']} | {m['replica']} | {m['in_flight']} | {m['others']} | {m['requests']} | "
                f"{m['mean_stay_s']:.2f} | {m['speed']:.3f} |" for m in x["loops"]]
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
