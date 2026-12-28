"""WP14's second count, tried on a made-up campaign with known answers, and on the real one as soon as it is there.

The made-up campaign is built by the campaign's own job list and scored by its own scorer: the recount has to agree
with them, although it shares no code with them, and has to notice every kind of slip put into the folder below.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import confirm  # noqa: E402
import wp14_campaign as campaign  # noqa: E402
import wp14_recount as recount  # noqa: E402
import wp14_score as score  # noqa: E402

RECORD, WORKLOADS, SHARDS = HERE / "confirmatory", 6, 16
FAILED = ("dose|w4q2|agentic|whale|decoupled", "comp|B|per_knob|c10|pop1002")
SIGNATURE = "ab" * 48                    # made up: no round has it
RANDOMNESS = hashlib.sha256(bytes.fromhex(SIGNATURE)).hexdigest()
DIGEST = hashlib.sha256((HERE / "PROTOCOL.md").read_bytes()).hexdigest()
MASTER = hashlib.sha256(bytes.fromhex(DIGEST + RANDOMNESS)).hexdigest()


def outcome(job: dict, rng: np.random.Generator) -> dict:
    """A made-up result: a gain that grows with the step's width, two arms that are the same on most of plant A's
    workloads, a per-knob arm that is dearer on plant B, and two runs that failed."""
    if job["identity"] in FAILED:
        return {"J": float("nan"), "error": "ValueError: made up"}
    if job["part"] == "dose":
        x = 0.1 + job["width"] * (0.05 + job["kappa"]) / 8 + rng.normal(0, 0.02)
        gain = -0.002 + 0.02 * x + rng.normal(0, 0.002) if job["search"] == "decoupled" else 0.0
        return {"J": 0.5 + gain, "decisions": 960, "theorem_applies": 900, "theorem_violations": 0,
                "index": x if job["search"] == "joint" else 0.0}
    number = int(job["workload"][3:]) - campaign.FIRST_WORKLOAD
    dearer = {"joint": 0.0, "per_knob": 0.001 * (number == 1) if job["plant"] == "A" else 0.1 + 0.02 * number}
    usd = 1.5 + 0.1 * number + dearer.get(job["arm"], 0.2 + rng.normal(0, 0.05))
    violation, jain = 0.02 + 0.001 * number, 0.99
    return {"J": usd / (120 * 8) / 0.01 + 2.0 * violation + 0.5 * (1.0 - jain), "total_cost_usd": usd,
            "mean_violation": violation, "mean_jain": jain}


def written(job: dict, result: dict) -> dict:
    """A row as the campaign writes it."""
    row = {**job, "error": "", **result}
    if job["part"] == "comp":
        row.update(granularities="+".join(job["granularities"]), params=json.dumps(job["params"], sort_keys=True))
    return row


@pytest.fixture(scope="module")
def design() -> dict:
    """The frozen design with fewer drawn workloads."""
    frozen = json.loads(campaign.DESIGN.read_text(encoding="utf-8"))
    return {**frozen, "comp": {**frozen["comp"], "workloads": WORKLOADS}}


@pytest.fixture(scope="module")
def plan(design: dict) -> tuple[list[dict], list[dict]]:
    return campaign.plan(MASTER, design)


@pytest.fixture(scope="module")
def made_up(tmp_path_factory: pytest.TempPathFactory, design: dict, plan: tuple[list[dict], list[dict]]) -> Path:
    """A folder as the workflow's artifact unpacks to, with made-up results."""
    root = tmp_path_factory.mktemp("wp14") / "confirmatory"
    design_file = root.parent / "design.json"
    design_file.write_text(json.dumps(design), encoding="utf-8")
    (jobs, drawn), rng = plan, np.random.default_rng(7)
    rows = [written(j, outcome(j, rng)) for j in jobs]
    for i in range(SHARDS):
        (root / f"shard-{i}").mkdir(parents=True)
        campaign.write_rows(root / f"shard-{i}" / "rows.csv", rows[i::SHARDS])
        campaign.write_population(root / f"shard-{i}" / "population.json", drawn)
    (root / "draw").mkdir()
    (root / "draw" / "draw.json").write_text(json.dumps(
        {"round": recount.ROUND, "protocol_sha256": DIGEST, "signature": SIGNATURE, "randomness": RANDOMNESS,
         "master_seed": MASTER, "t0": recount.T0, "commit": recount.COMMIT}), encoding="utf-8")
    assert score.main(["--master", MASTER, "--results", str(root), "--out", str(root / "score"),
                       "--design", str(design_file)]) == 0
    confirm.seal(root)
    return root


def changed(made_up: Path, tmp_path: Path, shard: int, change) -> Path:
    """A copy of the made-up folder with one shard's rows changed after the scoring."""
    root = tmp_path / "confirmatory"
    shutil.copytree(made_up, root)
    path = root / f"shard-{shard}" / "rows.csv"
    change(pd.read_csv(path, float_precision="round_trip")).to_csv(path, index=False, lineterminator="\n")
    return root


def test_it_finds_the_same_as_the_scorer(made_up: Path, tmp_path: Path) -> None:
    found = recount.count(made_up)
    assert found.faults == [] and found.differences == [] and found.failed == len(FAILED)
    assert len(found.rows) == 4 + 20 + 16                     # the tests, H2's regimes, every arm beside the joint one
    out = tmp_path / "RECOUNT.md"
    assert recount.main(["--results", str(made_up), "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert recount.SAME in text and "decides nothing" in text


def test_the_jobs_are_those_of_the_protocol(plan: tuple[list[dict], list[dict]]) -> None:
    jobs, drawn = plan
    classes = recount.classes_of({"workloads": drawn})
    assert recount.planned(bytes.fromhex(MASTER), classes) == {j["identity"]: j["seed"] for j in jobs}
    talks = sum(c == "conversation" for c in classes.values())
    assert len(jobs) == 800 + 13 * WORKLOADS + talks          # section 4: 1,560 + c of them for 120 workloads


def test_a_result_changed_after_the_scoring_is_noticed(made_up: Path, tmp_path: Path) -> None:
    def dearer(rows: pd.DataFrame) -> pd.DataFrame:
        joint = (rows.part == "comp") & (rows.arm == "joint")
        assert joint.any()
        return rows.assign(J=rows.J + 0.01 * joint)

    found = recount.count(changed(made_up, tmp_path, 0, dearer))
    assert any("shard-0/rows.csv" in x for x in found.faults)                      # the seal
    assert any("cost, violation and fairness" in x for x in found.faults)          # J against its parts
    assert found.differences                                                       # the tables


def test_a_missing_run_and_a_wrong_seed_are_noticed(made_up: Path, tmp_path: Path) -> None:
    found = recount.count(changed(made_up, tmp_path / "a", 3, lambda rows: rows.iloc[1:]))
    assert any("1 missing" in x for x in found.faults)
    found = recount.count(changed(made_up, tmp_path / "b", 3, lambda rows: rows.assign(seed=rows.seed + 1)))
    assert any("another seed" in x for x in found.faults)


def test_a_failed_run_leaves_its_pair_out(made_up: Path, plan: tuple[list[dict], list[dict]]) -> None:
    rows, classes = recount.read_rows(made_up), recount.classes_of({"workloads": plan[1]})
    assert len(recount.pairs(rows, classes, "A", "per_knob", "overall")) == WORKLOADS
    assert len(recount.pairs(rows, classes, "B", "per_knob", "overall")) == WORKLOADS - 1
    points = [r.points for r in recount.drawn_regimes(rows, bytes.fromhex(MASTER))]
    assert sorted(points) == [19] + 19 * [20]


def test_a_draw_that_does_not_follow_from_the_protocol_is_noticed() -> None:
    draw = {"round": recount.ROUND, "protocol_sha256": DIGEST, "signature": SIGNATURE, "randomness": RANDOMNESS,
            "master_seed": MASTER, "t0": recount.T0, "commit": recount.COMMIT}
    assert recount.draw_faults(draw) == []
    for key, wrong in (("round", recount.ROUND + 1), ("randomness", "00" * 32), ("master_seed", "11" * 32),
                       ("protocol_sha256", "22" * 32), ("commit", "f" * 40)):
        assert recount.draw_faults({**draw, key: wrong}), key


def test_the_round_is_the_first_due_a_day_after_t0() -> None:
    assert recount.round_after(recount.T0) == recount.ROUND == 34183619


def test_the_tests_on_known_numbers() -> None:
    d = np.array([0.3, 0.1, 0.4, -0.1, 0.5, 0.2])
    t = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
    assert recount.p_above(d, 0.0) == pytest.approx(stats.t.sf(t, 5))
    assert recount.p_above(np.zeros(5), -0.1) == 0.0 and recount.p_above(np.zeros(5), 0.0) == 1.0
    assert recount.holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})
    flips = recount.p_by_signs(np.array([1.0, 2.0, 3.0, 4.0, 5.0]), draws=20_000)
    assert flips == pytest.approx(1 / 32, abs=0.006)                               # one of the 32 ways to set the signs


def test_the_real_campaign_counts_the_same() -> None:
    if not (RECORD / "SHA256SUMS").exists():
        pytest.skip("WP14 has not run yet")
    found = recount.count(RECORD)
    assert found.faults == [] and found.differences == []
    classes = recount.classes_of(json.loads((RECORD / "shard-0" / "population.json").read_text(encoding="utf-8")))
    talks = sum(c == "conversation" for c in classes.values())
    assert len(classes) == 120 and found.runs == 2360 + talks                      # section 4
