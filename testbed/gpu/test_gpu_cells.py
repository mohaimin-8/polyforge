"""The GPU cells from their draw to their score, on pools and streams made up here."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gpu_cells  # noqa: E402
import gpu_fit  # noqa: E402
import gpu_load  # noqa: E402
import gpu_predict  # noqa: E402
import gpu_score  # noqa: E402
import queue_sim as qs  # noqa: E402

DAY_BINS = 8640
PROMPTS = 6000
SLOTS = 8


def tier(l0: float) -> dict:
    speeds = [0.0, *(3.0 * k / (k + 2.0) for k in range(1, SLOTS + 1))]
    return {"l0_s": l0, "sizes": [0.9, 1.0, 1.1], "speeds": speeds, "gamma": -0.05, "capacity_rps": speeds[-1] / l0,
            "line": {"intercept_s": l0, "per_prompt_token_s": 0.0, "per_answer_token_s": 0.0}}


PARAMETERS = {"tiers": {"mid": tier(3.0), "large": tier(4.0)}, "slots": SLOTS, "slo_s": 9.0}


@pytest.fixture(scope="module")
def drawn(tmp_path_factory) -> tuple[Path, dict]:
    rng = np.random.default_rng(5)
    counts = {s: rng.poisson(rate, 3 * DAY_BINS) for s, rate in zip(gpu_cells.STREAMS, (40.0, 15.0, 2.0))}
    population = {"workloads": [{"split": "evaluation", "tenants": [{"stream": s, "window": w}]}
                                for s in gpu_cells.STREAMS for w in (3, 40, 200)]}
    out = tmp_path_factory.mktemp("cells")
    doc = gpu_cells.build(PARAMETERS, PROMPTS, gpu_cells.REHEARSAL_MASTER, population, counts, DAY_BINS, out)
    with pytest.raises(SystemExit, match="drawn once"):
        gpu_cells.build(PARAMETERS, PROMPTS, gpu_cells.REHEARSAL_MASTER, population, counts, DAY_BINS, out)
    return out, doc


def test_the_hypercube_has_one_load_per_stratum_and_even_levels(drawn):
    cells, (low, high) = drawn[1]["cells"], gpu_cells.LOAD
    strata = sorted(int((c["load"] - low) / (high - low) * len(cells)) for c in cells)
    assert strata == list(range(gpu_cells.N))
    assert sorted(Counter((c["tier"], c["replicas"]) for c in cells).values()) == [6, 7, 7]
    assert sorted(Counter(c["stream"] for c in cells).values()) == [6, 7, 7]
    assert drawn[1]["rehearsal"] is True


def test_a_table_holds_the_cells_load_in_order_with_prompts_the_loops_did_not_use(drawn):
    for c in drawn[1]["cells"]:
        times, prompts = gpu_load.read_table(drawn[0] / "inputs" / f"cell{c['cell']:02d}.csv.gz")
        capacity = PARAMETERS["tiers"][c["tier"]]["capacity_rps"] * c["replicas"]
        assert len(times) == c["requests"] == round(c["load"] * capacity * 600)
        assert times == sorted(times) and 0 <= times[0] and times[-1] <= 600
        assert gpu_load.CALIBRATION_PROMPTS <= min(prompts) and max(prompts) < PROMPTS
        assert len(set(prompts)) == min(len(prompts), PROMPTS - gpu_load.CALIBRATION_PROMPTS)


def test_every_round_runs_every_cell_once_and_the_models_take_turns(drawn):
    first, second = drawn[1]["rounds"]
    assert [t for t, _ in first] == [t for t, _ in second][::-1]
    for one in (first, second):
        assert sorted(k for _, own in one for k in own) == list(range(gpu_cells.N))


@pytest.fixture(scope="module")
def predicted(drawn) -> dict:
    parameters = drawn[0] / "parameters.json"
    parameters.write_text(json.dumps(PARAMETERS), encoding="utf-8")
    doc = gpu_predict.predict_all(drawn[0], parameters, workers=2, replications=2)
    (drawn[0] / "predictions.json").write_text(json.dumps(doc), encoding="utf-8")
    return doc


def test_a_light_pool_is_on_time_and_an_overloaded_one_is_not(drawn, predicted):
    load = {c["cell"]: c["load"] for c in drawn[1]["cells"]}
    for form in ("requests", "steps"):
        light = [p[form]["attainment"] for p in predicted["predictions"] if load[p["cell"]] < 0.6]
        heavy = [p[form]["attainment"] for p in predicted["predictions"] if load[p["cell"]] > 1.03]
        assert min(light) > 0.85 and max(heavy) < 0.6, form
    assert all(0 <= p["static"]["attainment"] <= 1 for p in predicted["predictions"])


def write_runs(folder: Path, drawn, late_cell: int | None = None) -> None:
    """Rounds whose cells the primary's own model served."""
    for r in range(2):
        out = folder / f"round{r}"
        out.mkdir(parents=True)
        for c in drawn[1]["cells"]:
            name = f"cell{c['cell']:02d}"
            times, _ = gpu_load.read_table(drawn[0] / "inputs" / f"{name}.csv.gz")
            rng = np.random.default_rng([r, c["cell"]])
            requests = [qs.Request(t, c["tier"], float(rng.choice([0.9, 1.0, 1.1]))) for t in times]
            pool = gpu_fit.plant(PARAMETERS, c["tier"])
            latency, _ = qs.simulate(requests, {c["tier"]: c["replicas"]}, pool, rng)
            lag = 0.5 if r == 1 and c["cell"] == late_cell else 0.0
            gpu_load.write_rows(out / f"{name}.csv.gz", [
                dict(zip(gpu_load.FIELDS, (name, i, 0, t, t + lag, t + x, 0, 9, 9, "" if x < 100 else "TimeoutError")))
                for i, (t, x) in enumerate(zip(times, latency))])
        gpu_load.write_rows(out / "mid_alone_after_0.csv.gz", [
            dict(zip(gpu_load.FIELDS, ("alone_after_0", 0, 0, "", 0.0, 2.0, 0, 9, 9, "")))])


def test_the_model_scored_on_its_own_runs_meets_both_targets(drawn, predicted, tmp_path, capsys):
    write_runs(tmp_path / "runs", drawn, late_cell=4)
    measured, left_out = gpu_score.measured_cells(drawn[1], tmp_path / "runs")
    assert left_out == ["round1/cell04.csv.gz"] and measured[4]["runs"] == 1 and measured[5]["runs"] == 2
    result = gpu_score.score_all(drawn[1], predicted, measured)
    assert result["verdicts"]["requests"]["both"]
    assert result["agreement"]["requests"]["attainment"]["mape_median"] < 0.05
    loops = tmp_path / "loops"
    loops.mkdir()
    (loops / "parameters.json").write_text(json.dumps(PARAMETERS), encoding="utf-8")
    args = ["--cells", str(drawn[0]), "--runs", str(tmp_path / "runs"), "--loops", str(loops)]
    assert gpu_score.main([*args, "--report", str(tmp_path / "R.md")]) == 0
    text = (tmp_path / "R.md").read_text(encoding="utf-8")
    assert "39 valid runs, 1 left out: round1/cell04.csv.gz" in text
    assert "| round0 | mid_alone_after_0 | 1 | 1.500 |" in text


def test_a_failed_request_is_late_and_does_not_count_as_an_answer():
    rows = [{"due_s": "200", "start_s": "200", "end_s": "201", "error": ""},
            {"due_s": "210", "start_s": "210", "end_s": "330", "error": "TimeoutError"},
            {"due_s": "10", "start_s": "10", "end_s": "99", "error": ""}]
    m = gpu_score.measure(rows, slo_s=5.0, warmup_s=120, duration_s=600)
    assert (m["requests"], m["failed"], m["attainment"], m["mean_latency_s"]) == (2, 1, 0.5, pytest.approx(1.0))
