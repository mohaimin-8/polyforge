"""The WP11c scorer: every form against the same runs, WP11's targets, its refusals."""

from __future__ import annotations

import csv
import gzip
import json
import sys
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import score_queue as sq  # noqa: E402

TARGETS = {"rank_correlation_min": 0.8, "median_abs_pct_error_max": 0.25,
           "metrics_with_targets": ["attainment", "cost"]}
TRUE = {k: 0.1 + 0.08 * k for k in range(8)}


def write_run(folder: Path, attainment: float, valid: bool = True, n: int = 200) -> None:
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps({"valid": valid, "complete": True, "ac_power": True}), encoding="utf-8")
    with gzip.open(folder / "k6-samples.csv.gz", "wt", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["metric_name", "metric_value", "status", "extra_tags"])
        w.writeheader()
        for i in range(n):
            on_time = i < round(attainment * n)
            tags = {"seq": i, "tenant": "t00", "tier": "small", "cache": "miss", "warmup": "false"}
            w.writerow({"metric_name": "wp10_latency_from_due", "metric_value": 4000 if on_time else 20000,
                        "status": "200", "extra_tags": urlencode(tags)})


def metrics(attainment: float) -> dict:
    return {"mean_latency_s": 5.0, "p95_latency_s": 9.0, "attainment": attainment, "throughput_rps": 200 / 480,
            "hit_rate": 0.0, "cost": 0.1}


@pytest.fixture
def campaign(tmp_path):
    for k, a in TRUE.items():
        for r in range(3):
            write_run(tmp_path / f"cell{k:02d}" / f"run{r}", a + 0.01 * (r - 1))
    write_run(tmp_path / "cell00" / "run3", 1.0, valid=False)
    design = {"targets": TARGETS, "cells": [{"cell": k} for k in TRUE]}
    base = {"slo_ms": 9000.0, "scored_s": 480}
    predictions = {"predictions": [{"cell": k, **base, **metrics(a * 1.1), "steps": metrics(a * 1.4),
                                    "apart": metrics(1.0), "requests_drawn": metrics(a * 1.2)}
                                   for k, a in TRUE.items()]}
    old = {"predictions": [{"cell": k, **base, **metrics(0.9 - a)} for k, a in TRUE.items()]}
    return design, predictions, old, tmp_path


def test_every_form_is_scored_on_the_valid_runs_against_the_same_targets(campaign):
    design, predictions, old, runs = campaign
    result = sq.score_all(design, predictions, old, runs)
    assert [x["runs"] for x in result["cells"].values()] == [3] * 8
    assert result["cells"][0]["attainment"] == pytest.approx(0.1) and result["cells"][0]["attainment_sd"] > 0
    a = result["agreement"]
    assert a["batches"]["attainment"]["mape_median"] == pytest.approx(0.1, abs=0.01)
    assert a["requests_drawn"]["attainment"]["mape_median"] == pytest.approx(0.2, abs=0.01)
    assert a["wp11b"]["attainment"]["spearman"] == pytest.approx(-1.0)
    assert result["verdicts"] == {"batches": {"error": True, "rank": True, "both": True},
                                  "steps": {"error": False, "rank": True, "both": False}}


def test_the_report_states_both_verdicts_and_every_cell(campaign):
    design, predictions, old, runs = campaign
    text = sq.report(design, sq.score_all(design, predictions, old, runs))
    assert "Both targets met." in text and "Not validated." in text and "24 valid runs" in text
    assert sum(line.startswith(f"| {k} | 3 |") for k in TRUE for line in text.splitlines()) == 8


def test_a_cell_without_a_valid_run_or_a_scored_request_is_left_out_and_named(campaign):
    design, predictions, old, runs = campaign
    empty = {k: v for k, v in predictions["predictions"][2].items() if k in ("cell", "slo_ms", "scored_s", "cost")}
    fewer = {"predictions": [{**empty, "requests": 0} if p["cell"] == 2 else p for p in predictions["predictions"]]}
    write_run(runs / "cell08" / "run0", 0.5, valid=False)
    more = {**design, "cells": [*design["cells"], {"cell": 8}]}
    extra = {**metrics(0.5), "cell": 8, "slo_ms": 9000.0, "scored_s": 480}
    result = sq.score_all(more, {"predictions": [*fewer["predictions"], extra]}, {"predictions": [
        *old["predictions"], extra]}, runs)
    assert set(result["cells"]) == set(TRUE) - {2}
    assert "Left out: 2 (no request after the warm-up), 8 (no valid run)." in sq.report(more, result)
    assert "Left out" not in sq.report(design, sq.score_all(design, predictions, old, runs))


def test_forms_with_different_latency_targets_are_refused(campaign):
    design, predictions, old, runs = campaign
    other = {"predictions": [{**p, "slo_ms": 8000.0} for p in old["predictions"]]}
    with pytest.raises(SystemExit, match="same latency target"):
        sq.score_all(design, predictions, other, runs)


def test_the_intervals_hold_the_estimate_and_are_seeded():
    obs = np.linspace(0.1, 0.9, 20)
    pred = obs * (1 + 0.2 * np.sin(np.arange(20)))
    ci = sq.intervals(pred, obs)
    assert ci == sq.intervals(pred, obs)
    assert ci["error"][0] < np.median(np.abs(pred - obs) / obs) < ci["error"][1] and ci["spearman"][1] <= 1.0


def test_the_host_speed_table_compares_single_requests_with_the_calibration_line(tmp_path, campaign):
    line = {"intercept_s": 1.0, "per_prompt_token_s": 0.1, "per_answer_token_s": 0.0}
    for name, seconds in (("before", 2.0), ("after", 2.5)):
        folder = tmp_path / name
        folder.mkdir()
        with gzip.open(folder / "requests.csv.gz", "wt", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, ["point", "tier", "start_s", "end_s", "prompt_n", "prompt_ms", "predicted_n",
                                   "predicted_ms", "error"])
            w.writeheader()
            for tier in ("small", "mid"):
                for point in ("first", "last"):
                    w.writerow({"point": f"{tier}_alone_{point}", "tier": tier, "start_s": 0.0, "end_s": seconds,
                                "prompt_n": 10, "prompt_ms": 1, "predicted_n": 5, "predicted_ms": 1, "error": ""})
        (folder / "meta.json").write_text("{}", encoding="utf-8")
    (tmp_path / "before" / "parameters.json").write_text(
        json.dumps({"tiers": {t: {"line": line} for t in ("small", "mid")}}), encoding="utf-8")
    speeds = sq.alone_speeds(tmp_path / "before", tmp_path / "after")
    assert speeds["mid"] == {"first": 1.0, "last": 1.0, "after": pytest.approx(0.8)}
    design, predictions, old, runs = campaign
    text = sq.report(design, sq.score_all(design, predictions, old, runs), speeds)
    assert "| mid | 1.000 | 1.000 | 0.800 |" in text
