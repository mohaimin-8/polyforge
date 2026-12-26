"""The GPU cells against their predictions (programme 2, WP19 step 2; PROTOCOL_GPU.md).

A run is one cell in one round (gpu_load.py cells). It counts if its client sent 99% of the requests within
LATE_S of their time; a run that does not is repeated once, whatever it shows. Latency runs from a request's own
time to the end of its answer, and a request without an answer is late. A cell's measured value is the mean over its
valid runs.

Targets, WP11's, unchanged: on attainment, a median absolute error of at most 25% and a rank correlation of at least
0.8, for the primary and for the declared secondary. Intervals: percentile bootstrap over the cells.

    python gpu_score.py --cells cells --runs runs --loops loops --report GPU_VALIDATION.md
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "validation"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import queue_fit  # noqa: E402
import score  # noqa: E402
import score_queue  # noqa: E402

LATE_S = 0.1
FORMS = {"requests": "Primary: every request, a queue with memory", "steps": "Declared secondary: the same laws on "
         "counts per 10 s step", "static": "Descriptive: the simulator's registered step form"}
WITH_TARGETS = ("requests", "steps")
METRICS = ("mean_latency_s", "p95_latency_s", "attainment", "throughput_rps")


def read_run(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def measure(rows: Sequence[Mapping], slo_s: float, warmup_s: float, duration_s: float) -> dict:
    """One run's metrics, and the share of its requests sent on time."""
    prompt = np.mean([float(r["start_s"]) - float(r["due_s"]) <= LATE_S for r in rows])
    scored = [r for r in rows if float(r["due_s"]) >= warmup_s]
    answered = sorted(float(r["end_s"]) - float(r["due_s"]) for r in scored if not r["error"])
    return {"sent_on_time": float(prompt), "requests": len(scored), "failed": len(scored) - len(answered),
            "mean_latency_s": float(np.mean(answered)), "p95_latency_s": score.quantile(answered, 0.95),
            "attainment": sum(x <= slo_s for x in answered) / len(scored),
            "throughput_rps": len(answered) / (duration_s - warmup_s)}


def measured_cells(design: Mapping, runs: Path) -> tuple[dict[int, dict], list[str]]:
    """Every cell's mean over its valid runs, and the runs that do not count."""
    out, left_out = {}, []
    for c in design["cells"]:
        each = []
        for path in sorted(runs.glob(f"*/cell{c['cell']:02d}.csv.gz")):
            run = measure(read_run(path), design["slo_s"], design["warmup_s"], design["duration_s"])
            if run["sent_on_time"] >= 0.99:
                each.append(run)
            else:
                left_out.append(f"{path.parent.name}/{path.name}")
        if each:
            out[c["cell"]] = {**{m: float(np.mean([r[m] for r in each])) for m in METRICS}, "runs": len(each),
                              "failed": sum(r["failed"] for r in each), "between": [r["attainment"] for r in each]}
    return out, left_out


def score_all(design: Mapping, predictions: Mapping, measured: Mapping[int, Mapping]) -> dict:
    by_cell = {p["cell"]: p for p in predictions["predictions"]}
    agree = {f: {m: score.agreement([(by_cell[k][f][m], x[m]) for k, x in measured.items()]) for m in METRICS}
             for f in FORMS}
    return {"agreement": agree, "by_cell": by_cell,
            "verdicts": {f: score_queue.verdict(agree[f]["attainment"], design["targets"]) for f in WITH_TARGETS}}


def drift(runs: Path, parameters: Mapping) -> list[str]:
    """Per round and replica, the speed of single requests after the cells, 1 being the loops' own line."""
    out = ["| round | loop | requests | speed |", "|---|---|---:|---:|"]
    for path in sorted(runs.glob("*/*_alone_after_*.csv.gz")):
        a = parameters["tiers"][path.name.split("_")[0]]["line"]
        line = (a["intercept_s"], a["per_prompt_token_s"], a["per_answer_token_s"])
        rows = [r for r in read_run(path) if not r["error"]]
        alone = [max(queue_fit.SHORTEST_S, line[0] + line[1] * float(r["prompt_tokens"]) + line[2]
                     * float(r["answer_tokens"])) for r in rows]
        took = sum(float(r["end_s"]) - float(r["start_s"]) for r in rows)
        loop = path.name.removesuffix(".csv.gz")
        out.append(f"| {path.parent.name} | {loop} | {len(rows)} | {sum(alone) / took:.3f} |")
    return out


def report(design: Mapping, result: Mapping, measured: Mapping[int, Mapping], left_out: Sequence[str],
           speeds: Sequence[str]) -> str:
    t, cells = design["targets"], {c["cell"]: c for c in design["cells"]}
    runs = sum(x["runs"] for x in measured.values())
    out = ["# WP19 step 2: the queue model against vLLM on real GPUs", "",
           "Generated by `testbed/gpu/gpu_score.py`. Protocol: `PROTOCOL_GPU.md`. The predictions were committed "
           f"before the runs. {len(measured)} cells, {runs} valid runs, {len(left_out)} left out"
           f"{': ' + ', '.join(left_out) if left_out else ''}. On time: within {design['slo_s']:.3f} s.", "",
           "## Verdicts", "", *(x for f in WITH_TARGETS for x in (score_queue.verdict_line(f, result, t), ""))]
    for f, title in FORMS.items():
        used = t if f in WITH_TARGETS else {**t, "metrics_with_targets": []}
        out += [f"## {title}", "", *score.table_rows(result["agreement"][f], used), ""]
    out += ["## Per cell", "", "| cell | pool | load | stream | attainment, each run | requests | steps | static | "
            "mean s | requests | steps | failed |", "|---:|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for k, x in measured.items():
        c, p = cells[k], result["by_cell"][k]
        out.append(f"| {k} | {c['tier']} x{c['replicas']} | {c['load']:.2f} | {c['stream']} | "
                   f"{', '.join(f'{a:.3f}' for a in x['between'])} | {p['requests']['attainment']:.3f} | "
                   f"{p['steps']['attainment']:.3f} | {p['static']['attainment']:.3f} | {x['mean_latency_s']:.2f} | "
                   f"{p['requests']['mean_latency_s']:.2f} | {p['steps']['mean_latency_s']:.2f} | {x['failed']} |")
    return "\n".join([*out, "", "## Did the machines drift?", "", *speeds, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cells", type=Path, required=True)
    ap.add_argument("--runs", type=Path, required=True, help="a folder per round, gpu_load.py's output")
    ap.add_argument("--loops", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    args = ap.parse_args(argv)
    design, predictions, parameters = (json.loads(p.read_text(encoding="utf-8")) for p in (
        args.cells / "cells.json", args.cells / "predictions.json", args.loops / "parameters.json"))
    measured, left_out = measured_cells(design, args.runs)
    if len(measured) < len(design["cells"]):
        raise SystemExit(f"cells without a valid run: {sorted(set(range(len(design['cells']))) - set(measured))}")
    text = report(design, score_all(design, predictions, measured), measured, left_out, drift(args.runs, parameters))
    args.report.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
