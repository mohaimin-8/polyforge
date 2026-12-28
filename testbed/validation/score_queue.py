"""Score the queue model's committed predictions against the testbed's runs (WP11c).

Measured: per cell and metric, the mean over its valid runs, as score.py does
for WP11 and WP11b. Compared with it, on the same runs:

  batches   the primary prediction (predict_queue.py)
  steps     the declared secondary, held to the same targets
  apart     descriptive: the primary's model without the shared host
  requests_drawn  descriptive: the primary as planned before the dress rehearsal
  WP11b     the simulator's step form as WP11b validated it (predict.py, capacity
            as n ** beta, November's calibration), predicted for these cells
            beforehand like the others

Targets, WP11's, unchanged: on attainment, a median absolute error of at most
25 % and a rank correlation of at least 0.8. Cost is pods x cores x price x time
on both sides, so its agreement is by construction. Intervals: percentile
bootstrap over the cells. Reported beside them: how fast each tier answered
single requests before and after the runs, on the calibration's scale.

    python score_queue.py --runs runs_v3 --cells cells_v3.json --predictions predictions_v3.json \
        --old predictions_v3_wp11b.json --calibration calibration_v3 --after calibration_v3_after \
        --report VALIDATION_V3.md --plot validation_v3_bland_altman.png
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import queue_fit  # noqa: E402
import score  # noqa: E402

METRICS = (*score.METRICS, "hit_rate")
FORMS = {"batches": "Primary: batch by batch, a queue and a shared host",
         "steps": "Declared secondary: a queue and a shared host on counts per 10 s step",
         "apart": "Descriptive: the primary without the shared host",
         "requests_drawn": "Descriptive: the primary as planned before the rehearsal",
         "wp11b": "Descriptive: the simulator's step form of WP11b"}
PRIMARY = "batches"
WITH_TARGETS = (PRIMARY, "steps")
RESAMPLES = 10_000
SEED = 20261227


def form(prediction: Mapping, old: Mapping, name: str) -> Mapping:
    """One cell's prediction under one form."""
    if name == PRIMARY:
        return prediction
    return old if name == "wp11b" else prediction[name]


def measured_cell(runs: Sequence[Path], prediction: Mapping) -> dict:
    each = [score.measure_run(r, prediction["slo_ms"], prediction["scored_s"]) for r in runs]
    mean = {m: float(np.nanmean([x[m] for x in each])) for m in METRICS if m != "cost"}
    attained = [x["attainment"] for x in each]
    return {**mean, "cost": prediction["cost"], "runs": len(each),
            "failed_rate": float(np.mean([x["failed_rate"] for x in each])),
            "attainment_sd": float(np.std(attained, ddof=1)) if len(attained) > 1 else float("nan")}


def intervals(pred: Sequence[float], obs: Sequence[float]) -> dict[str, tuple[float, float]]:
    """95 % percentile intervals of the median absolute % error and of Spearman's rho, cells resampled."""
    p, o = np.asarray(pred), np.asarray(obs)
    rng = np.random.default_rng(SEED)
    errors, rhos = [], []
    for _ in range(RESAMPLES):
        i = rng.integers(len(p), size=len(p))
        errors.append(np.median(np.abs(p[i] - o[i]) / np.maximum(np.abs(o[i]), 1e-12)))
        if np.ptp(p[i]) > 0 and np.ptp(o[i]) > 0:
            rhos.append(score.spearman(p[i], o[i]))
    return {"error": tuple(np.quantile(errors, [0.025, 0.975])), "spearman": tuple(np.quantile(rhos, [0.025, 0.975]))}


def verdict(a: Mapping, targets: Mapping) -> dict:
    error_ok = a["mape_median"] <= targets["median_abs_pct_error_max"]
    rank_ok = a["spearman"] >= targets["rank_correlation_min"]
    return {"error": error_ok, "rank": rank_ok, "both": error_ok and rank_ok}


def score_all(design: Mapping, predictions: Mapping, old: Mapping, runs: Path) -> dict:
    by_cell = {p["cell"]: p for p in predictions["predictions"]}
    old_by_cell = {p["cell"]: p for p in old["predictions"]}
    if len({p["slo_ms"] for p in [*by_cell.values(), *old_by_cell.values()]}) != 1:
        raise SystemExit("the forms were not predicted for the same latency target")
    cells, left_out = {}, {}
    for k in (c["cell"] for c in design["cells"]):
        paths = score.valid_runs(runs / f"cell{k:02d}")
        if by_cell[k].get("requests") == 0:
            left_out[k] = "no request after the warm-up"
        elif not paths:
            left_out[k] = "no valid run"
        else:
            cells[k] = measured_cell(paths, by_cell[k])
    agree = {f: {m: score.agreement([(form(by_cell[k], old_by_cell[k], f)[m], x[m]) for k, x in cells.items()])
                 for m in METRICS} for f in FORMS}
    return {"cells": cells, "left_out": left_out, "agreement": agree, "by_cell": by_cell, "old": old_by_cell,
            "verdicts": {f: verdict(agree[f]["attainment"], design["targets"]) for f in WITH_TARGETS}}


def verdict_line(name: str, result: Mapping, targets: Mapping) -> str:
    a, v = result["agreement"][name]["attainment"], result["verdicts"][name]
    ci = intervals(a["pred"], a["obs"])
    met = {k: "met" if ok else "NOT met" for k, ok in v.items()}
    return (f"**{name}**: median absolute error of attainment {a['mape_median']:.1%} [{ci['error'][0]:.1%}, "
            f"{ci['error'][1]:.1%}] (target at most {targets['median_abs_pct_error_max']:.0%}: {met['error']}), "
            f"Spearman {a['spearman']:+.2f} [{ci['spearman'][0]:+.2f}, {ci['spearman'][1]:+.2f}] (target at least "
            f"{targets['rank_correlation_min']}: {met['rank']}). "
            f"{'Both targets met.' if v['both'] else 'Not validated.'}")


def alone_speeds(calibration: Path, after: Path) -> dict[str, dict[str, float]]:
    """Per tier, the lone seconds done per second by its single requests: before, at the calibration's end, after."""
    tiers = json.loads((calibration / "parameters.json").read_text(encoding="utf-8"))["tiers"]
    before, _ = queue_fit.read_calibration(calibration)
    later, _ = queue_fit.read_calibration(after)

    def speed(rows: Sequence[queue_fit.Served], point: str, tier: str) -> float:
        own, a = [r for r in rows if r.point == point], tiers[tier]["line"]
        line = (a["intercept_s"], a["per_prompt_token_s"], a["per_answer_token_s"])
        return sum(queue_fit.lone_seconds(r, line) for r in own) / sum(r.end_s - r.start_s for r in own)
    return {t: {"first": speed(before, f"{t}_alone_first", t), "last": speed(before, f"{t}_alone_last", t),
                "after": speed(later, f"{t}_alone_last", t)} for t in tiers}


def speed_lines(speeds: Mapping[str, Mapping[str, float]]) -> list[str]:
    out = ["## The host's speed", "",
           "One request at a time, against the calibration's own line (1 = as fast as the calibration's mean).", "",
           "| tier | calibration, first | calibration, last | after the runs |", "|---|---:|---:|---:|"]
    return [*out, *(f"| {t} | {s['first']:.3f} | {s['last']:.3f} | {s['after']:.3f} |" for t, s in speeds.items()), ""]


def left_out_lines(result: Mapping) -> list[str]:
    named = ", ".join(f"{k} ({why})" for k, why in result["left_out"].items())
    return [f"Left out: {named}.", ""] if named else []


def report(design: Mapping, result: Mapping, speeds: Mapping[str, Mapping[str, float]] | None = None) -> str:
    t, cells = design["targets"], result["cells"]
    runs = sum(x["runs"] for x in cells.values())
    out = ["# WP11c: a queue model of the testbed against the testbed", "",
           "Generated by `testbed/validation/score_queue.py`. Protocol: `PROTOCOL_V3.md`. The predictions were "
           f"committed before the runs. {len(cells)} cells, {runs} valid runs. Intervals: percentile bootstrap over "
           "the cells.", "", *left_out_lines(result), "## Verdicts", "",
           *(x for f in WITH_TARGETS for x in (verdict_line(f, result, t), ""))]
    for f, title in FORMS.items():
        used = t if f in WITH_TARGETS else {**t, "metrics_with_targets": []}
        out += [f"## {title}", "", *score.table_rows(result["agreement"][f], used), ""]
    sd = np.nanmean([x["attainment_sd"] for x in cells.values()])
    out += ["## Per cell", "",
            f"The attainment of a cell's runs differs with a mean standard deviation of {sd:.3f}.", "",
            "| cell | runs | attainment measured (sd) | batches | steps | apart | requests, drawn | WP11b | "
            "mean s measured | batches | steps | hits measured | batches | failed |",
            "|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k, x in cells.items():
        p, o = result["by_cell"][k], result["old"][k]
        out.append(f"| {k} | {x['runs']} | {x['attainment']:.3f} ({x['attainment_sd']:.3f}) | {p['attainment']:.3f} | "
                   f"{p['steps']['attainment']:.3f} | {p['apart']['attainment']:.3f} | "
                   f"{p['requests_drawn']['attainment']:.3f} | {o['attainment']:.3f} | "
                   f"{x['mean_latency_s']:.2f} | {p['mean_latency_s']:.2f} | {p['steps']['mean_latency_s']:.2f} | "
                   f"{x['hit_rate']:.3f} | {p['hit_rate']:.3f} | {x['failed_rate']:.3f} |")
    return "\n".join([*out, "", *(speed_lines(speeds) if speeds else [])])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=Path, required=True)
    ap.add_argument("--cells", type=Path, required=True)
    ap.add_argument("--predictions", type=Path, required=True)
    ap.add_argument("--old", type=Path, required=True, help="predict.py --replica-scaling fitted, on the same cells")
    ap.add_argument("--calibration", type=Path, default=None, help="the calibration that gave the parameters")
    ap.add_argument("--after", type=Path, default=None, help="its single requests, repeated after the runs")
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--plot", type=Path, default=None, help="Bland-Altman plots of the primary")
    args = ap.parse_args(argv)
    design, predictions, old = (json.loads(p.read_text(encoding="utf-8"))
                                for p in (args.cells, args.predictions, args.old))
    result = score_all(design, predictions, old, args.runs)
    if len(result["cells"]) < 3:
        raise SystemExit("fewer than three cells have a valid run")
    text = report(design, result, alone_speeds(args.calibration, args.after) if args.after else None)
    args.report.write_text(text, encoding="utf-8", newline="\n")
    if args.plot:
        score.plot(result["agreement"][PRIMARY], args.plot)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
