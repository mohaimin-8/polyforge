"""H11's scorer on made-up runs whose answer is known."""

from __future__ import annotations

import gzip
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import h11_plan  # noqa: E402
import h11_score as hs  # noqa: E402
import seven_arms as sa  # noqa: E402

SETTINGS = {str(s): {arm: [1.0] for arm in sa.ARMS} for s in h11_plan.SIGMAS}
PLAN = h11_plan.plan("made up", SETTINGS, 2, np.random.default_rng(3))
FACTOR = {"joint": 1.0, "forgets": 1.1, "order": 1.12, "apart": 1.4, "keda": 1.0, "keda_vpa": 1.2, "fixed": 1.25}


def record(number: int, arm: str, j: float, problems: tuple = ()) -> dict:
    return {"arm": arm, "J": j, "cost": 0.8 * j, "late": round(0.2 * j / sa.KAPPA), "requests": 20000,
            "seconds": 2400.0, "problems": list(problems), "stolen": 0.001,
            "controllers_s": 40.0 if arm.startswith("keda") else None,
            "planner": {"decisions": [{"t": 38.0, "took_s": 0.02}], "errors": 0} if arm in sa.PLANNERS else None,
            "readings": [[0, 1, 1, 1.0, 0], [5, 2, 2, 2.0, 1]]}


@pytest.fixture
def made(tmp_path) -> tuple[Path, pd.DataFrame]:
    """Downloaded artifacts, one folder per schedule and attempt, and what the twins had expected."""
    rng, expected = np.random.default_rng(5), []
    for s in PLAN["schedules"]:
        base, folder = 0.15 * math.exp(rng.normal(0, 0.3)), tmp_path / f"runs-{s['number']}-1" / str(s["number"])
        folder.mkdir(parents=True)
        for arm in sa.ARMS:
            j = base * FACTOR[arm] * math.exp(rng.normal(0, 0.03))
            (folder / f"{arm}.json").write_text(json.dumps(record(s["number"], arm, j)), encoding="utf-8")
            expected.append({"number": s["number"], "arm": arm, "J": base * FACTOR[arm], "J_sd": 0.001,
                             "attainment": 0.95, "J_forgets": base * math.exp(rng.normal(0, 0.4)),
                             "attainment_forgets": 0.99})
        (folder / "machine.json").write_text("{}", encoding="utf-8")
    return tmp_path, pd.DataFrame(expected)


def test_the_first_attempt_with_seven_measurements_is_kept(made, tmp_path):
    root, _ = made
    (root / "runs-4-1" / "4" / "keda.json").unlink()                    # the machine was lost on the way
    again = root / "runs-4-2" / "4"
    again.mkdir(parents=True)
    for arm in sa.ARMS:
        (again / f"{arm}.json").write_text(json.dumps(record(4, arm, 7.0)), encoding="utf-8")
    bad = root / "runs-5-1" / "5" / "joint.json"
    bad.write_text(json.dumps(record(5, "joint", 1.0, ("k6 ended with Failed",))), encoding="utf-8")
    out = tmp_path / "kept"
    said = hs.collect(PLAN, root, out)
    assert said["incomplete"] == {"4 (attempt 1)": "no run of keda", "5 (attempt 1)": "joint: k6 ended with Failed"}
    assert said["missing"] == [5]
    assert json.loads(gzip.decompress((out / "4" / "joint.json.gz").read_bytes()))["J"] == 7.0
    assert (out / "4" / "joint.json.gz").read_bytes()[4:8] == b"\0" * 4                # no time in it


@pytest.fixture
def table(made, tmp_path) -> pd.DataFrame:
    root, expected = made
    hs.collect(PLAN, root, tmp_path / "kept")
    return hs.table(PLAN, tmp_path / "kept", expected)


def test_the_table_has_every_run_beside_what_was_expected(table):
    assert len(table) == 7 * 36 and table["J_twin"].notna().all() and set(table["place"]) == set(range(7))
    row = table.iloc[0]
    assert row["attainment"] == pytest.approx(1 - row["late"] / 20000) and row["dead"] == 1
    assert row["place"] == PLAN["schedules"][int(row["number"])]["order"].index(row["arm"])


def test_a_contrast_is_the_paired_t_test_on_the_log_ratio(table):
    found, wide = hs.contrast(table, "apart", "joint"), table.pivot(index="number", columns="arm", values="J")
    d = np.log(wide["apart"] / wide["joint"])
    t = stats.ttest_1samp(d, 0.0, alternative="greater")
    assert (found["n"], found["mean"], found["p"]) == (36, pytest.approx(d.mean()), pytest.approx(t.pvalue))
    low, high = stats.t.interval(0.95, 35, d.mean(), stats.sem(d))
    assert (found["low"], found["high"]) == (pytest.approx(low), pytest.approx(high))
    assert found["mean"] == pytest.approx(math.log(1.4), abs=0.03)
    assert found["p_wilcoxon"] == pytest.approx(stats.wilcoxon(d, alternative="greater").pvalue)


def test_equivalence_needs_both_sides(table):
    same, other = hs.equivalence(table, "keda", "joint", 0.10), hs.equivalence(table, "forgets", "joint", 0.05)
    assert same["p"] < 1e-6 and other["p"] > 0.5
    assert same["low90"] > -math.log(1.1) and same["high90"] < math.log(1.1)
    assert same["p_wilcoxon"] < 1e-6 and other["p_wilcoxon"] > 0.5


def test_the_claims_are_corrected_together(table):
    verdicts = hs.verdicts(table)
    names = [c.name for c in hs.CLAIMS]
    assert set(names) < set(verdicts) and all(verdicts[n]["supported"] for n in names)
    raw = {n: verdicts[n]["p"] for n in verdicts}
    assert all(verdicts[n]["p_holm"] >= raw[n] for n in raw)
    flipped = table.assign(J=np.where(table["arm"] == "apart", 0.5 * table["J"], table["J"]))
    assert not hs.verdicts(flipped)["H11a"]["supported"]


def test_the_twin_that_was_right_is_told_from_the_one_that_was_not(table):
    good, bad = (hs.agreement(table, twin) for twin in ("J_twin", "J_forgets"))
    assert good["spearman"] > 0.95 > bad["spearman"] and good["median_abs_log_error"] < 0.05
    found = hs.twin_tests(*hs.by_schedule(table), draws=300)
    assert found["H11i"]["supported"] and found["H11j"]["supported"]
    assert found["H11i"]["rank"][0] == pytest.approx(good["spearman"])
    assert found["H11i"]["error"][0] == pytest.approx(math.expm1(good["median_abs_log_error"]))
    assert found["H11j"]["rank"][0] == pytest.approx(good["spearman"] - bad["spearman"])
    for test in found.values():
        assert all(low <= at <= high for at, low, high in (test["rank"], test["error"]))


def test_a_twin_has_to_be_good_at_both(table):
    live, holds, forgets = hs.by_schedule(table)
    assert not hs.twin_tests(live, 1.3 * holds, forgets, draws=200)["H11i"]["supported"]         # ranks, but is wrong
    same = hs.twin_tests(live, holds, holds, draws=200)["H11j"]
    assert same["rank"] == (0.0, 0.0, 0.0) and not same["supported"]


def test_the_price_of_a_twins_advice():
    live = np.array([[1.0, 2.0], [3.0, 2.0]])
    assert hs.advice(live, live) == 0.0 and hs.advice(live, live[:, ::-1]) == pytest.approx((1.0 + 0.5) / 2)


def test_the_averages_are_those_of_the_other_schedules_of_the_same_volatility(table):
    said, row = hs.averages(table), table[(table["arm"] == "keda") & (table["sigma"] == 0.2)].iloc[3]
    others = table[(table["arm"] == "keda") & (table["sigma"] == 0.2) & (table["number"] != row["number"])]
    assert said[row.name] == pytest.approx(others["J"].sum() / others["requests"].sum() * row["requests"])
    assert said.index.equals(table.index) and said.notna().all()


def test_the_order_of_the_arms_within_a_schedule_is_judged_by_itself(table):
    other_scale = table.assign(J_twin=table["J"] * (1.0 + table["number"]))
    found = hs.agreement(other_scale, "J_twin")
    assert found["within"] == pytest.approx(1.0) and found["spearman"] < 0.9


def test_the_twins_stand_beside_the_averages(table):
    rows = [r for r in hs.twin_rows(table, draws=50) if r.startswith("| none: the averages")]
    a = hs.agreement(table.assign(J_averages=hs.averages(table)), "J_averages")
    assert len(rows) == 1 and f"| {a['spearman']:+.3f} | {a['within']:+.3f} |" in rows[0]


def test_the_report_names_every_arm_and_every_claim(table):
    text = hs.report(PLAN, table, {"incomplete": {}, "missing": []}, "A title", draws=100)
    assert text.startswith("# A title\n") and all(label in text for label in sa.LABELS.values())
    assert all(c.name in text for c in (*hs.CLAIMS, *hs.EQUAL)) and all(name in text for name in hs.TWIN_CLAIMS)
    assert "nan" not in text


def test_the_claims_for_parts_of_the_demands(table):
    rows = hs.group_rows(table)
    assert len(rows) == 2 + 3 + 6 and all(row.count("|") == rows[0].count("|") for row in rows)
    calm = table[table["sigma"] == 0.05]
    row = next(r for r in rows if r.startswith("| volatility 0.05 | 12 |"))
    assert hs.percent(float(hs.log_ratio(calm, "apart", "joint").mean())) in row
