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
import batch_fit  # noqa: E402
import batch_sim as bs  # noqa: E402

DAY_BINS = 8640
PROMPTS = 6000
SLOTS = 8
READ, WRITE = 100, 50                # tokens, on average


def tier(base_s: float) -> dict:
    costs = {"steps_s": batch_fit.line_steps(base_s, base_s / 8, SLOTS), "per_prompt_s": 0.0005, "prompt_fixed_s": 0.01,
             "cores": 1}
    needs = [batch_fit.mean_request_s(costs, READ, WRITE, k) for k in range(1, SLOTS + 1)]
    return {"costs": costs, "gamma": -0.05, "l0_s": needs[0], "sigma": 0.3, "capacity_rps": 1 / needs[-1],
            "speeds": [0.0, *(needs[0] / x for x in needs)]}


PARAMETERS = {"tiers": {"mid": tier(0.05), "large": tier(0.07)}, "slots": SLOTS, "slo_s": 8.6}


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
    gpu_load.write_lengths(out / "lengths.csv.gz", [
        gpu_load.Prompt("", int(r), int(w)) for r, w in zip(rng.integers(30, 2 * READ - 30, PROMPTS),
                                                            rng.integers(20, 2 * WRITE - 20, PROMPTS))])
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
    for form in ("batches", "steps"):
        light = [p[form]["attainment"] for p in predicted["predictions"] if load[p["cell"]] < 0.6]
        heavy = [p[form]["attainment"] for p in predicted["predictions"] if load[p["cell"]] > 1.03]
        assert min(light) > 0.85 and max(heavy) < 0.7, form
    assert all(0 <= p["static"]["attainment"] <= 1 for p in predicted["predictions"])
    assert set(predicted["sha256"]) == {"cells.json", "parameters.json", "lengths.csv.gz"}


def test_only_the_picks_between_two_replicas_are_left_to_chance(drawn, predicted):
    replicas = {c["cell"]: c["replicas"] for c in drawn[1]["cells"]}
    spread = {n: [p["batches"]["attainment_sd_between_runs"] for p in predicted["predictions"]
                  if replicas[p["cell"]] == n] for n in (1, 2)}
    assert set(spread[1]) == {0.0} and max(spread[2]) > 0


def write_runs(folder: Path, drawn, late_cell: int | None = None) -> None:
    """Rounds whose cells the primary's own model served."""
    lengths = gpu_fit.read_lengths(drawn[0])
    for r in range(2):
        out = folder / f"round{r}"
        out.mkdir(parents=True)
        for c in drawn[1]["cells"]:
            name = f"cell{c['cell']:02d}"
            times, chosen = gpu_load.read_table(drawn[0] / "inputs" / f"{name}.csv.gz")
            asks = [bs.Ask(t, c["tier"], *lengths[i]) for t, i in zip(times, chosen)]
            rng = np.random.default_rng([r, c["cell"]])
            latency, _ = bs.simulate(asks, {c["tier"]: c["replicas"]}, gpu_fit.host(PARAMETERS, c["tier"]), rng)
            lag = 0.5 if r == 1 and c["cell"] == late_cell else 0.0
            gpu_load.write_rows(out / f"{name}.csv.gz", [
                dict(zip(gpu_load.FIELDS, (name, i, 0, a.t, a.t + lag, a.t + x, 0, a.prompt, a.answer,
                                           "" if x < 100 else "TimeoutError")))
                for i, a, x in zip(chosen, asks, latency)])
        gpu_load.write_rows(out / "mid_alone_after_0.csv.gz", [
            dict(zip(gpu_load.FIELDS, ("alone_after_0", 0, 0, "", 0.0, 2.0, 0, READ, WRITE, "")))])


def test_the_model_scored_on_its_own_runs_meets_both_targets(drawn, predicted, tmp_path, capsys):
    write_runs(tmp_path / "runs", drawn, late_cell=4)
    measured, left_out = gpu_score.measured_cells(drawn[1], tmp_path / "runs")
    assert left_out == ["round1/cell04.csv.gz"] and measured[4]["runs"] == 1 and measured[5]["runs"] == 2
    result = gpu_score.score_all(drawn[1], predicted, measured)
    assert result["verdicts"]["batches"]["both"]
    assert result["agreement"]["batches"]["attainment"]["mape_median"] < 0.05
    loops = tmp_path / "loops"
    loops.mkdir()
    (loops / "parameters.json").write_text(json.dumps(PARAMETERS), encoding="utf-8")
    args = ["--cells", str(drawn[0]), "--runs", str(tmp_path / "runs"), "--loops", str(loops)]
    assert gpu_score.main([*args, "--report", str(tmp_path / "R.md")]) == 0
    text = (tmp_path / "R.md").read_text(encoding="utf-8")
    assert "39 valid runs, 1 left out: round1/cell04.csv.gz" in text
    assert f"| round0 | mid_alone_after_0 | 1 | {PARAMETERS['tiers']['mid']['l0_s'] / 2.0:.3f} |" in text


def test_a_failed_request_is_late_and_does_not_count_as_an_answer():
    rows = [{"due_s": "200", "start_s": "200", "end_s": "201", "error": ""},
            {"due_s": "210", "start_s": "210", "end_s": "330", "error": "TimeoutError"},
            {"due_s": "10", "start_s": "10", "end_s": "99", "error": ""}]
    m = gpu_score.measure(rows, slo_s=5.0, warmup_s=120, duration_s=600)
    assert (m["requests"], m["failed"], m["attainment"], m["mean_latency_s"]) == (2, 1, 0.5, pytest.approx(1.0))
