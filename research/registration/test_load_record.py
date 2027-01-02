"""H9's record, computed a second time from PROTOCOL_LOAD.md's own words, without its runner, scorer or design file.

The claims below are typed from the protocol's section 4 and the seeds follow its section 3, so that a slip in
`load_design.json`, `load_campaign.py` or `load_score.py` would show as a difference from `load/SCORE.md`. It was
written after that score, so it can find a mistake in it, but it is not blind.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

HERE = Path(__file__).resolve().parent
LOAD, PRICED = "B load", "B load and quality"
ARMS = ("joint", "per_knob", "one_knob", "layers", "rules")
TERMS = ["cost_term", "violation_term", "unfairness_term", "quality_term"]

Sum = dict[tuple[str, str, str], float]         # (setting, value, arm) -> weight

CLAIMS: dict[str, list[Sum]] = {
    "H9a": [{(LOAD, "J", "per_knob"): 1.0, (LOAD, "J", "joint"): -1.02}],
    "H9b": [{(LOAD, "J", "per_knob"): 1.0, (LOAD, "J", "joint"): 1.0, (LOAD, "J", "one_knob"): -2.0}],
    "H9c": [{(LOAD, "J", "joint"): 1.02, (LOAD, "J", "one_knob"): -1.0},
            {(LOAD, "J", "one_knob"): 1.0, (LOAD, "J", "joint"): -0.98}],
    "H9d": [{(LOAD, "refused", "per_knob"): 1.0, (LOAD, "refused", "joint"): -1.0}],
    "H9e": [{(LOAD, "J", "per_knob"): 1.0, (LOAD, "J", "joint"): -1.0,
             (PRICED, "J", "per_knob"): -2.0, (PRICED, "J", "joint"): 2.0}],
    "H9f": [{(PRICED, "J", "per_knob"): 1.0, (PRICED, "J", "joint"): -1.0}],
    "H9g": [{(LOAD, "J", "per_knob"): 1.0, (LOAD, "J", "layers"): -1.0}],
}


@pytest.fixture(scope="module")
def runs() -> pd.DataFrame:
    of = pd.read_csv(HERE / "load" / "runs.csv.gz", float_precision="round_trip")
    return of.assign(refused=of.tier_none / of.tenant_steps)


@pytest.fixture(scope="module")
def draw() -> dict:
    return json.loads((HERE / "LOAD_DRAW.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def recorded() -> dict[str, list[str]]:
    """The cells of SCORE.md's table of tests, by claim."""
    lines = (HERE / "load" / "SCORE.md").read_text(encoding="utf-8").splitlines()
    rows = [[c.strip() for c in line.strip("|").split(" | ")] for line in lines if line.startswith("| **H9")]
    return {row[0].strip("*"): row[1:] for row in rows}


def values(runs: pd.DataFrame, claim: str) -> list[np.ndarray]:
    """Per sum of the claim, its value on every workload."""
    of = runs.pivot(index="workload", columns=["setting", "arm"], values=["J", "refused"])
    return [sum(weight * of[(value, setting, arm)] for (setting, value, arm), weight in s.items()).to_numpy()
            for s in CLAIMS[claim]]


def p_of(x: np.ndarray) -> float:
    """One-sided t test that the mean is above zero."""
    return float(stats.t.sf(x.mean() / (x.std(ddof=1) / np.sqrt(len(x))), len(x) - 1))


def holm(p: dict[str, float]) -> dict[str, float]:
    order, out, floor = sorted(p, key=p.get), {}, 0.0
    for place, name in enumerate(order):
        floor = max(floor, min(1.0, (len(order) - place) * p[name]))
        out[name] = floor
    return out


def test_the_draw_follows_from_the_protocol_and_the_time(draw: dict) -> None:
    digest = hashlib.sha256((HERE / "PROTOCOL_LOAD.md").read_bytes()).hexdigest()
    assert draw["protocol_sha256"] == digest
    assert hashlib.sha256(bytes.fromhex(draw["signature"])).hexdigest() == draw["randomness"]
    assert hashlib.sha256(bytes.fromhex(digest + draw["randomness"])).hexdigest() == draw["master_seed"]
    earliest = datetime.fromisoformat(draw["t0"]) + timedelta(minutes=30)
    due = draw["genesis_time"] + (draw["round"] - 1) * draw["period"]
    assert due - draw["period"] < earliest.timestamp() <= due


def test_every_arm_ran_once_in_both_settings_with_the_drawn_demand(runs: pd.DataFrame, draw: dict) -> None:
    names = [f"pop{i}" for i in range(2000, 2300)]
    assert len(runs) == 3_000 and runs.error.isna().all() and np.isfinite(runs.J).all()
    assert not runs.duplicated(["setting", "arm", "workload"]).any()
    assert set(runs.setting) == {LOAD, PRICED} and set(runs.arm) == set(ARMS) and set(runs.workload) == set(names)
    assert (runs.tenant_steps == 8 * 120).all()
    master = bytes.fromhex(draw["master_seed"])
    first = {w: hashlib.sha256(master + f"demand|{w}".encode()).digest()[:8] for w in names}
    assert (runs.seed == runs.workload.map(lambda w: int.from_bytes(first[w], "big") % (2**31 - 1))).all()


def test_the_objective_is_the_sum_of_its_terms_and_lost_quality_costs_in_one_setting_only(runs: pd.DataFrame) -> None:
    assert np.allclose(runs[TERMS].sum(axis=1), runs.J, rtol=1e-12, atol=1e-12)
    assert (runs.quality_term[runs.setting == LOAD] == 0).all()
    priced = runs[runs.setting == PRICED]
    assert np.allclose(priced.quality_term, priced.mean_quality_loss, rtol=1e-12, atol=1e-12)


def test_the_verdicts_come_out_the_same(runs: pd.DataFrame, recorded: dict[str, list[str]]) -> None:
    weakest = {claim: max(values(runs, claim), key=p_of) for claim in CLAIMS}
    p = {claim: p_of(x) for claim, x in weakest.items()}
    adjusted = holm(p)
    assert set(recorded) == set(CLAIMS)
    for claim, (*_, workloads, left_out, mean, ci, p_raw, p_holm, supported) in recorded.items():
        x = weakest[claim]
        half = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
        assert (workloads, left_out) == ("300", "0")
        assert mean == f"{x.mean():+.4f}"
        assert re.findall(r"[+-]\d\.\d+", ci) == [f"{x.mean() - half:+.4f}", f"{x.mean() + half:+.4f}"]
        assert float(p_raw) == pytest.approx(p[claim], rel=0.06)
        assert float(p_holm) == pytest.approx(adjusted[claim], rel=0.06)
        assert supported == ("yes" if adjusted[claim] < 0.05 else "no")


def test_the_verdicts_do_not_hang_on_the_t_test(runs: pd.DataFrame, recorded: dict[str, list[str]]) -> None:
    """Wilcoxon's signed-rank test on the same sums, a claim standing on its weakest, supports the same claims."""
    p = {c: max(stats.wilcoxon(x, alternative="greater").pvalue for x in values(runs, c)) for c in CLAIMS}
    assert {c: q < 0.05 for c, q in holm(p).items()} == {c: row[-1] == "yes" for c, row in recorded.items()}
