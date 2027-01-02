"""H12's record, computed a second time from PROTOCOL_QUEUE.md's own words, without its runner, scorer or design file.

The claims below are typed from the protocol's section 4 and the seeds follow its section 3, so that a slip in
`queue_design.json`, `queue_campaign.py` or `queue_score.py` would show as a difference from `queue/SCORE.md`.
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
LOADS = ("load 1", "load 2", "load 4", "load 8", "load 16")
UNSEEN, TOLD, FRESH, AHEAD, SEES = (f"joint_{way}" for way in ("unseen", "told", "fresh", "ahead", "sees"))
FIXED = "static"
PLANNERS = (UNSEEN, TOLD, FRESH, AHEAD, SEES)
RUNS, DRAW, SCORE = HERE / "queue" / "runs.csv.gz", HERE / "QUEUE_DRAW.json", HERE / "queue" / "SCORE.md"

Sum = dict[tuple[str, str], float]              # (load, arm) -> weight


def more_than(percent: int, load: str, arm: str, of: str) -> Sum:
    """J(arm) lies above J(of) by more than so many percent."""
    return {(load, arm): 1.0, (load, of): -(1 + percent / 100)}


def less_than(percent: int, load: str, arm: str, of: str) -> Sum:
    """J(arm) lies above J(of) by less than so many percent, or below it."""
    return {(load, of): 1 + percent / 100, (load, arm): -1.0}


def within_2_percent(load: str, arm: str, of: str) -> list[Sum]:
    return [less_than(2, load, arm, of), {(load, arm): 1.0, (load, of): -0.98}]


CLAIMS: dict[str, list[Sum]] = {
    "H12a": [more_than(10, "load 16", AHEAD, SEES), more_than(10, "load 16", UNSEEN, TOLD)],
    "H12b": [s for arm in (UNSEEN, TOLD, FRESH, AHEAD) for s in within_2_percent("load 1", arm, SEES)],
    "H12c": [more_than(2, "load 4", AHEAD, SEES), less_than(10, "load 4", AHEAD, SEES)],
    "H12d": [less_than(5, load, TOLD, SEES) for load in ("load 4", "load 8", "load 16")],
    "H12e": [more_than(0, load, AHEAD, TOLD) for load in ("load 4", "load 8", "load 16")],
    "H12f": [{("load 16", FRESH): 1.0, ("load 16", AHEAD): -2.0, ("load 16", SEES): 1.0}],
    "H12g": [more_than(0, "load 16", FIXED, SEES), more_than(0, "load 16", AHEAD, FIXED)],
}

pytestmark = pytest.mark.skipif(not SCORE.exists(), reason="H12 is not scored yet")


@pytest.fixture(scope="module")
def runs() -> pd.DataFrame:
    return pd.read_csv(RUNS, float_precision="round_trip")


@pytest.fixture(scope="module")
def draw() -> dict:
    return json.loads(DRAW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def recorded() -> dict[str, list[str]]:
    """The cells of SCORE.md's table of tests, by claim."""
    rows = [[c.strip() for c in line.strip("|").split(" | ")] for line in SCORE.read_text(encoding="utf-8").splitlines()
            if line.startswith("| **H12")]
    return {row[0].strip("*"): row[1:] for row in rows}


def values(runs: pd.DataFrame, claim: str) -> list[np.ndarray]:
    """Per sum of the claim, its value on every workload."""
    of = runs.pivot(index="workload", columns=["setting", "arm"], values="J")
    return [sum(weight * of[at] for at, weight in s.items()).to_numpy() for s in CLAIMS[claim]]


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
    digest = hashlib.sha256((HERE / "PROTOCOL_QUEUE.md").read_bytes()).hexdigest()
    assert draw["protocol_sha256"] == digest
    assert hashlib.sha256(bytes.fromhex(draw["signature"])).hexdigest() == draw["randomness"]
    assert hashlib.sha256(bytes.fromhex(digest + draw["randomness"])).hexdigest() == draw["master_seed"]
    earliest = datetime.fromisoformat(draw["t0"]) + timedelta(minutes=30)
    due = draw["genesis_time"] + (draw["round"] - 1) * draw["period"]
    assert due - draw["period"] < earliest.timestamp() <= due


def test_every_arm_ran_once_at_every_load_with_the_drawn_demand(runs: pd.DataFrame, draw: dict) -> None:
    names = [f"pop{i}" for i in range(4000, 4400)]
    assert len(runs) == 12_000 and runs.error.isna().all() and np.isfinite(runs.J).all()
    assert not runs.duplicated(["setting", "arm", "workload"]).any()
    assert set(runs.setting) == set(LOADS) and set(runs.arm) == {*PLANNERS, FIXED} and set(runs.workload) == set(names)
    master = bytes.fromhex(draw["master_seed"])
    first = {w: hashlib.sha256(master + f"demand|{w}".encode()).digest()[:8] for w in names}
    assert (runs.seed == runs.workload.map(lambda w: int.from_bytes(first[w], "big") % (2**31 - 1))).all()


def test_the_verdicts_come_out_the_same(runs: pd.DataFrame, recorded: dict[str, list[str]]) -> None:
    weakest = {claim: max(values(runs, claim), key=p_of) for claim in CLAIMS}
    p = {claim: p_of(x) for claim, x in weakest.items()}
    adjusted = holm(p)
    assert set(recorded) == set(CLAIMS)
    for claim, (*_, workloads, left_out, mean, ci, p_raw, p_holm, supported) in recorded.items():
        x = weakest[claim]
        half = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
        assert (workloads, left_out) == ("400", "0")
        assert mean == f"{x.mean():+.4f}"
        assert re.findall(r"[+-]\d\.\d+", ci) == [f"{x.mean() - half:+.4f}", f"{x.mean() + half:+.4f}"]
        assert float(p_raw) == pytest.approx(p[claim], rel=0.06)
        assert float(p_holm) == pytest.approx(adjusted[claim], rel=0.06)
        assert supported == ("yes" if adjusted[claim] < 0.05 else "no")


def test_the_verdicts_do_not_hang_on_the_t_test(runs: pd.DataFrame, recorded: dict[str, list[str]]) -> None:
    """Wilcoxon's signed-rank test on the same sums, a claim standing on its weakest, supports the same claims."""
    p = {c: max(stats.wilcoxon(x, alternative="greater").pvalue for x in values(runs, c)) for c in CLAIMS}
    assert {c: q < 0.05 for c, q in holm(p).items()} == {c: row[-1] == "yes" for c, row in recorded.items()}
