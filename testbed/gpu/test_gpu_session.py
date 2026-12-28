"""A session of the GPU test from its loops to its score, on made-up servers."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

import batch_sim as bs
import gpu_cells
import gpu_fit
import gpu_load
import gpu_predict
import gpu_score
import gpu_session

REPLICATIONS = 2


@pytest.fixture(scope="module")
def days() -> dict:
    rng = np.random.default_rng(5)
    return {s: rng.poisson(rate, (2, 8640)) for s, rate in zip(gpu_cells.STREAMS, (40.0, 15.0, 8.0))}


@pytest.fixture(scope="module")
def design(days) -> dict:
    """Six cells, on time within 10 s, whatever the test's own target is."""
    drawn = gpu_cells.draw(gpu_cells.REHEARSAL_MASTER, days, dict.fromkeys(gpu_cells.STREAMS, [3, 40, 200]), n=6)
    return {**drawn, "slo_s": 10.0}


def serve(design: dict, folder: Path, cell: dict, lengths: dict, seed: int, lag: float = 0.0) -> list[dict]:
    """The rows of a run that the primary's own model served."""
    p = json.loads((folder / "parameters.json").read_text(encoding="utf-8"))
    times, chosen = gpu_load.read_schedule(gpu_load.schedule_file(folder, cell["cell"]))
    asks = [bs.Ask(t, cell["tier"], *lengths[i]) for t, i in zip(times, chosen)]
    host = gpu_fit.host(p["pools"][str(cell["replicas"])], cell["tier"], p["slots"])
    latency, _ = bs.simulate(asks, {cell["tier"]: cell["replicas"]}, host, np.random.default_rng([seed, cell["cell"]]))
    return [dict(zip(gpu_load.FIELDS, ("", i, 0, a.t, a.t + lag, a.t + x, 0, a.prompt, a.answer,
                                       "" if x < 100 else "TimeoutError"))) for i, a, x in zip(chosen, asks, latency)]


@pytest.fixture(scope="module")
def runs(made, design, days, tmp_path_factory) -> Path:
    """Two sessions, the client of the second one late in one cell."""
    out, lengths = tmp_path_factory.mktemp("runs"), gpu_fit.read_lengths(made / "lengths.csv.gz")
    cells = {c["cell"]: c for c in design["cells"]}
    for number, models in enumerate(design["sessions"]):
        folder, said = out / f"session{number}", {}
        shutil.copytree(made, folder)
        for tier, order in models:
            gpu_session.prepare(design, [cells[n] for n in order], days, folder / tier, lengths, REPLICATIONS)
            for n in order:
                late = 0.5 if number == 1 and n == 4 else 0.0
                gpu_load.write_rows(folder / tier / f"cell{n:02d}.csv.gz",
                                    serve(design, folder / tier, cells[n], lengths, number, late))
            said[tier] = {"predictions_sha256": "ab12"}
        environment = {"vllm": "0", "torch": "0", "cpus": 4, "gpus": ["T4", "T4"], "commit": "0123456789"}
        gpu_load.write_json(folder / "meta.json", {"engine": "eager", "environment": environment, "runs": said,
                                                   "clock": {"--lock": {"code": 4, "said": "no rights"}}})
    return out


def test_a_light_pool_is_on_time_and_an_overloaded_one_is_not(design, runs):
    load = {f"cell{c['cell']:02d}": (c["load"], c["tier"]) for c in design["cells"]}
    predicted = {n: p for tier in gpu_load.MODELS for n, p in gpu_score.read_json(
        runs / "session0" / tier / "predictions.json").items()}
    assert set(predicted) == set(load)
    by_load = sorted(predicted, key=lambda n: load[n][0])
    for form in ("batches", "steps"):
        assert predicted[by_load[0]][form]["attainment"] > 0.95 > predicted[by_load[-1]][form]["attainment"], form
    assert all(0 <= p["static"]["attainment"] <= 1 and p["requests"] > p["scored"] for p in predicted.values())


def test_only_the_picks_between_two_replicas_are_left_to_chance(design, runs):
    replicas = {f"cell{c['cell']:02d}": c["replicas"] for c in design["cells"] if c["tier"] == "mid"}
    predicted = gpu_score.read_json(runs / "session0" / "mid" / "predictions.json")
    spread = {n: [p["batches"]["attainment_sd_between_runs"] for name, p in predicted.items() if replicas[name] == n]
              for n in (1, 2)}
    assert set(spread[1]) == {0.0} and len(spread[2]) == 2


def test_a_session_is_prepared_again_from_its_loops_and_a_changed_prediction_is_refused(design, runs, days, tmp_path):
    folder = Path(shutil.copytree(runs / "session0", tmp_path / "session0"))
    gpu_score.check_session(design, folder, 0, days, REPLICATIONS)
    path = folder / "large" / "predictions.json"
    doc = gpu_score.read_json(path)
    name = next(iter(doc))
    gpu_load.write_json(path, {**doc, name: {**doc[name], "steps": {**doc[name]["steps"], "attainment": 0.123}}})
    with pytest.raises(SystemExit, match="does not follow from the session's loops"):
        gpu_score.check_session(design, folder, 0, days, REPLICATIONS)


def test_the_model_scored_on_its_own_runs_meets_both_targets(design, runs, days, tmp_path, monkeypatch, capsys):
    cells, left_out = gpu_score.by_cell(design, runs)
    assert left_out == ["cell04 in session 1"] and len(cells[4]["each"]) == 1 and len(cells[5]["each"]) == 2
    result = gpu_score.score_all(cells, design["targets"])
    assert result["verdicts"]["batches"]["both"] and result["agreement"]["batches"]["attainment"]["mape_median"] < 0.05
    assert "static" not in result["verdicts"]
    gpu_load.write_json(tmp_path / "cells.json", design)
    checked = []
    monkeypatch.setattr(gpu_score, "check_session", lambda design, folder, number, days: checked.append(folder.name))
    monkeypatch.setattr(gpu_cells, "streams", lambda: (days, {}))
    args = ["--design", str(tmp_path / "cells.json"), "--runs", str(runs), "--report", str(tmp_path / "R.md")]
    assert gpu_score.main(args) == 0 and checked == ["session0", "session1"]
    text = (tmp_path / "R.md").read_text(encoding="utf-8")
    assert "11 runs that count, 1 left out: cell04 in session 1" in text and "no rights" in text and "`ab12`" in text
    drift = [line.split("|") for line in text.splitlines() if "_after |" in line]
    assert len(drift) == 2 * (2 + 4 + 2) and all(0.9 < float(row[-2]) < 1.1 for row in drift)


def test_a_failed_request_is_late_and_does_not_count_as_an_answer():
    rows = [{"due_s": "200", "start_s": "200", "end_s": "201", "error": ""},
            {"due_s": "210", "start_s": "210", "end_s": "330", "error": "TimeoutError"},
            {"due_s": "10", "start_s": "10", "end_s": "99", "error": ""}]
    m = gpu_score.measure(rows, slo_s=5.0, warmup_s=120, duration_s=600)
    assert (m["requests"], m["failed"], m["attainment"], m["mean_latency_s"]) == (2, 1, 0.5, pytest.approx(1.0))


class Pretends:
    """gpu_load.Servers without servers."""

    def __init__(self, tier: str, out: Path) -> None:
        self.tier, self.model, self.out = tier, gpu_load.MODELS[tier], out

    def __enter__(self) -> Pretends:
        return self

    def __exit__(self, *_: object) -> None:
        return None


def test_a_session_predicts_after_its_loops_and_before_its_cells(design, made, days, tmp_path, monkeypatch, capsys):
    steps: list[str] = []
    prompts = [gpu_load.Prompt("", 9, 9)] * 6000

    def loops(servers, plan, prompts, record):
        steps.append(record)
        for path in (made / servers.tier).iterdir():
            if not (servers.out / path.name).exists():
                shutil.copy(path, servers.out / path.name)

    def cells(servers, cells, prompts, pick_seed):
        assert (servers.out / "predictions.json").exists() and (servers.out / "inputs").is_dir()
        steps.append(f"cells {[c['cell'] for c in cells]} seed {pick_seed - design['schedule_seed']}")
        return {}
    for name, stand_in in (("Servers", Pretends), ("measure_loops", loops), ("run_cells", cells)):
        monkeypatch.setattr(gpu_load, name, stand_in)
    monkeypatch.setattr(gpu_predict, "predict_cells",
                        lambda cells, *a, **k: {f"cell{c['cell']:02d}": {} for c in cells})
    shutil.copy(made / "lengths.csv.gz", tmp_path / "lengths.csv.gz")
    tier, order = design["sessions"][1][0]
    record = gpu_session.run_model(tier, order, design, 1, days, tmp_path, prompts)
    assert steps == ["loops.json", f"cells {order} seed {gpu_session.PICKS + 1}", "after.json"]
    assert record["predictions_sha256"] in capsys.readouterr().out


def test_a_registered_session_runs_every_cell(design, tmp_path):
    gpu_load.write_json(tmp_path / "cells.json", {**design, "rehearsal": False})
    with pytest.raises(SystemExit):
        gpu_session.main(["--design", str(tmp_path / "cells.json"), "--session", "0", "--only", "1", "--out",
                          str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()
