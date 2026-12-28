"""The second count of WP11c and of the GPU test: on the finished records, and on a made-up record of two sessions."""

from __future__ import annotations

import csv
import gzip
import json
import math
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cells_recount as again  # noqa: E402

VALIDATION, GPU = HERE.parent / "validation", HERE.parent / "gpu"
WP11C = {"runs": VALIDATION / "runs_v3", "cells": VALIDATION / "cells_v3.json",
         "predictions": VALIDATION / "predictions_v3.json", "old": VALIDATION / "predictions_v3_wp11b.json"}


def test_wp11c_comes_out_as_its_scorer_said() -> None:
    test = again.wp11c(**WP11C)
    assert len(test.cells) == 20 and sum(len(c.measured) for c in test.cells.values()) == 60
    assert test.left_out == [] and test.objections == []
    report = (VALIDATION / "VALIDATION_V3.md").read_text(encoding="utf-8")
    assert again.differences(test, report) == []
    assert again.meets(test, "batches") and not again.meets(test, "steps")


def test_a_run_that_the_protocol_refuses_is_noticed() -> None:
    folder = WP11C["runs"] / "cell10" / "run0"              # beside its own pods, two of the cell before had ended
    rows, run, check = (again.read_rows(folder / "k6-samples.csv.gz"), again.read_json(folder / "run.json"),
                        again.read_json(folder / "check.json"))
    assert again.laptop_objections(rows, run, check) == []
    for wrong in ({"ac_power_end": False}, {"pools": [2, 1]}, {"clock": {**run["clock"], "steady_share": 0.9}},
                  {"clock": {**run["clock"], "user_cores": 0.7}}, {"clock": {**run["clock"], "host_cores": 1.8}}):
        assert len(again.laptop_objections(rows, {**run, **wrong}, check)) == 1, wrong
    behind = [{**r, "metric_value": "1500"} if r["metric_name"] == "wp10_schedule_lag" else r for r in rows]
    assert again.laptop_objections(behind, run, check) == ["the load generator fell behind"]


def test_a_changed_report_is_noticed() -> None:
    test = again.wp11c(**WP11C)
    report = (VALIDATION / "VALIDATION_V3.md").read_text(encoding="utf-8")
    row = "| attainment | 20 | 2.5% | +1.00 |"
    assert report.count(row) == 1 and again.differences(test, report.replace(row, row.replace("2.5%", "2.4%")))
    line = next(x for x in report.splitlines() if x.startswith("**steps**"))
    assert again.differences(test, report.replace(line, line.replace("Not validated.", "Both targets met.")))


def test_the_gpu_rehearsal_comes_out_as_its_scorer_said() -> None:
    test = again.gpu(GPU / "rehearsal", GPU / "rehearsal" / "ran.json")
    assert len(test.cells) == 10 and test.left_out == [] and test.memory_matters
    assert again.differences(test, (GPU / "rehearsal" / "REHEARSAL.md").read_text(encoding="utf-8")) == []


def write_run(path: Path, latencies: list[float], late: int) -> None:
    """Requests every second from 100 s on, the first `late` of them sent 0.2 s after their time; a latency of None
    is a request without an answer."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", newline="") as f:
        out = csv.writer(f)
        out.writerow(["name", "due_s", "start_s", "end_s", "error"])
        for i, latency in enumerate(latencies):
            due = 100.0 + i
            out.writerow([path.stem, due, due + (0.2 if i < late else 0.0),
                          due + (latency if latency is not None else 120.0), "" if latency is not None else "timeout"])


@pytest.fixture()
def two_sessions(tmp_path: Path) -> tuple[Path, Path]:
    """Two cells in two sessions. Warm-up ends at 120 s, so a run's first 20 requests are not scored."""
    design = {"slo_s": 5.0, "warmup_s": 120, "duration_s": 600, "sessions": [[["mid", [0, 1]]], [["mid", [1, 0]]]],
              "targets": {"median_abs_pct_error_max": 0.25, "rank_correlation_min": 0.8},
              "cells": [{"cell": 0, "tier": "mid", "replicas": 1}, {"cell": 1, "tier": "mid", "replicas": 1}]}
    (tmp_path / "cells.json").write_text(json.dumps(design), encoding="utf-8")
    for session, share in ((0, 0.5), (1, 0.7)):
        own = tmp_path / f"session{session}" / "mid"
        on_time = [9.0] * 20 + [1.0] * int(100 * share) + [9.0] * (90 - int(100 * share)) + [None] * 10
        write_run(own / "cell00.csv.gz", on_time, late=0)
        write_run(own / "cell01.csv.gz", [1.0] * 120, late=2 if session else 0)          # 2 of 120 is more than 1%
        (own / "predictions.json").write_text(json.dumps(
            {f"cell{k:02d}": {f: {"attainment": 0.1 * (session + k + 1)} for f in ("batches", "steps", "static")}
             for k in (0, 1)}), encoding="utf-8")
    return tmp_path, tmp_path / "cells.json"


def test_a_cell_is_the_mean_over_the_sessions_whose_client_kept_its_times(two_sessions: tuple[Path, Path]) -> None:
    test = again.gpu(*two_sessions, forgetting=lambda cell, own: 0.0)
    assert test.cells[0].measured == pytest.approx((0.5, 0.7))
    assert test.cells[0].predicted["batches"] == pytest.approx(0.15)                      # the mean of 0.1 and 0.2
    assert test.cells[1].measured == (1.0,) and test.cells[1].predicted["steps"] == pytest.approx(0.2)
    assert test.left_out == ["cell 1 in session 1"]


def test_the_agreement_on_known_numbers() -> None:
    cells = {k: again.Cell((m,), {"f": p}) for k, (m, p) in enumerate(((0.5, 0.4), (0.8, 0.8), (0.2, 0.1), (0.4, 0.5)))}
    error, rank = again.agreement(cells.values(), "f")
    assert error == pytest.approx((0.2 + 0.25) / 2)                                       # of 20%, 0%, 50% and 25%
    assert rank == pytest.approx(1 - 6 * 2 / (4 * 15))                                    # two neighbours change places
    nothing = [again.Cell((0.0,), {"f": 0.1}), again.Cell((0.5,), {"f": 0.5}), again.Cell((0.9,), {"f": 0.9})]
    assert again.agreement(nothing, "f")[0] == 0.0 and again.error_of(0.1, 0.0) == math.inf
    assert again.error_of(0.0, 0.0) == 0.0


def test_the_command_writes_the_report_and_fails_on_a_difference(tmp_path: Path) -> None:
    said, out = tmp_path / "said.md", tmp_path / "out.md"
    text = (VALIDATION / "VALIDATION_V3.md").read_text(encoding="utf-8")
    inputs = [x for name, path in WP11C.items() for x in (f"--{name}", str(path))]
    call = ["wp11c", *inputs, "--report", str(said), "--out", str(out)]
    said.write_text(text, encoding="utf-8")
    assert again.main(call) == 0 and again.SAME in out.read_text(encoding="utf-8")
    said.write_text(text.replace("| attainment | 20 | 33.8% |", "| attainment | 20 | 23.8% |"), encoding="utf-8")
    assert again.main(call) == 1 and again.SAME not in out.read_text(encoding="utf-8")
