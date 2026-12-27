"""What WP11's calibration of November says to the queue model (programme 2, WP11c).

Two uses, both of its loops on real prompts alone (calibration/, written by
load_curve.py), never of a cell:

  parameters  the queue model's parameters at November's speed, for the 40
              cells that ran at that speed (known_cells.py). L0 and the sizes
              are those of the single requests; theta is what a pod with every
              slot taken gets done against one request alone; gamma is what
              the cores of further replicas take from a pod. The batch law
              (batch_fit.py) comes from the same loops and their own requests.
  slower      how much longer the same single requests take under a later
              calibration: its line on their tokens, over their latency in
              November. The latency target of WP11 and WP11b times the small
              tier's value is the target at the later speed, so a request has
              the same room in both.

    python november.py --out november_parameters.json
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import batch_fit  # noqa: E402
import queue_fit  # noqa: E402
import queue_sim as qs  # noqa: E402

CALIBRATION = HERE / "calibration"
SLO_MS = 9724.032596486088      # predictions.json and predictions_v2.json: 3 x the small tier's fitted L0
REPLICAS = {"small": (2, 3), "mid": (2,)}


def curve(tier: str, replicas: int, folder: Path = CALIBRATION) -> dict:
    return json.loads((folder / f"{tier}_r{replicas}" / "load_curve_meta.json").read_text(encoding="utf-8"))


def loop_requests(tier: str, replicas: int, phase: str, folder: Path = CALIBRATION) -> list[queue_fit.Served]:
    with (folder / f"{tier}_r{replicas}" / "load_curve_requests.csv").open(encoding="utf-8", newline="") as f:
        return [queue_fit.Served(r["phase"], tier, 0.0, float(r["latency_s"]), float(r["prompt_n"]),
                                 float(r["predicted_n"]), (float(r["prompt_ms"]) + float(r["predicted_ms"])) / 1000)
                for r in csv.DictReader(f) if r["phase"] == phase and r["latency_s"]]


def single_requests(tier: str, folder: Path = CALIBRATION) -> list[queue_fit.Served]:
    """The real prompts that ran one at a time."""
    return loop_requests(tier, 1, "baseline_trace", folder)


def full_requests(tier: str, replicas: int) -> list[queue_fit.Served]:
    """The real prompts of the loop that kept every slot of a pool taken."""
    return loop_requests(tier, replicas, "capacity_trace")


def lone_line(tier: str) -> list[float]:
    return [float(x) for x in queue_fit.lone_line(single_requests(tier))[0]]


def full_loop(tier: str, replicas: int) -> batch_fit.Loop:
    """What a pool's full loop got done: it answered its requests at mu_trace_rps."""
    fixed, per_prompt, per_answer = lone_line(tier)
    rows, others = full_requests(tier, replicas), (replicas - 1) * qs.CORES[tier]
    pod_seconds = len(rows) / curve(tier, replicas)["mu_trace_rps"] * replicas
    return batch_fit.Loop(f"{tier}_r{replicas}", tier, qs.SLOTS, others,
                          sum(fixed + per_prompt * r.prompt for r in rows) / pod_seconds,
                          sum(per_answer * r.answer for r in rows) / pod_seconds)


def tier_parameters(tier: str, steps: Mapping[str, float]) -> dict:
    meta, alone = curve(tier, 1), [r.end_s for r in single_requests(tier)]
    l0, line = sum(alone) / len(alone), lone_line(tier)
    answers = [*single_requests(tier), *(r for n in (1, *REPLICAS[tier]) for r in full_requests(tier, n))]
    return {"l0_s": l0, "theta": math.log(meta["mu_trace_rps"] * l0) / math.log(qs.SLOTS), "cores": qs.CORES[tier],
            "sizes": [round(s / l0, 6) for s in alone], "answers": [round(r.answer) for r in answers],
            "line": dict(zip(("intercept_s", "per_prompt_token_s", "per_answer_token_s"), line)),
            "batch": batch_fit.costs(line, steps, qs.CORES[tier])}


def gamma() -> float:
    """Change of log capacity per replica with every core that a tier's further replicas keep busy, a line through
    one replica's."""
    points = [((n - 1) * qs.CORES[t], math.log(curve(t, n)["mu_trace_rps"] / n / curve(t, 1)["mu_trace_rps"]))
              for t, counts in REPLICAS.items() for n in counts]
    return sum(x * y for x, y in points) / sum(x * x for x, _ in points)


def parameters() -> dict:
    batches = batch_fit.fit([full_loop(t, n) for t in queue_fit.TIERS for n in (1, *REPLICAS[t])])
    tiers = {t: tier_parameters(t, batches["steps"][t]) for t in queue_fit.TIERS}
    return {**batch_fit.rounded({"tiers": tiers, "gamma": gamma(), "batches": batches}), "slo_ms": SLO_MS}


def slower(later: Mapping) -> dict[str, float]:
    """Per tier, the time that November's single requests take under a later calibration's parameters, over the time
    they took."""
    out = {}
    for tier, p in later["tiers"].items():
        a, rows = p["line"], single_requests(tier)
        line = (a["intercept_s"], a["per_prompt_token_s"], a["per_answer_token_s"])
        out[tier] = sum(queue_fit.lone_seconds(r, line) for r in rows) / sum(r.end_s for r in rows)
    return out


def slo_ms(p: Mapping) -> float:
    """The latency target that goes with these parameters."""
    return float(p["slo_ms"]) if "slo_ms" in p else round(SLO_MS * slower(p)["small"], 3)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    p = parameters()
    args.out.write_text(json.dumps(p, indent=1) + "\n", encoding="utf-8", newline="\n")
    for t, x in p["tiers"].items():
        print(f"{t}: L0 {x['l0_s']:.3f} s, theta {x['theta']:.3f}, {len(x['sizes'])} sizes")
    print(f"gamma {p['gamma']:+.4f}, target {p['slo_ms']:.3f} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
