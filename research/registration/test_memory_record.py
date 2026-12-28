"""H10's record, computed a second time from PROTOCOL_MEMORY.md's own words, without its runner, scorer or design file.

The claims below are typed from the protocol's section 4 and the seeds follow its section 3, so that a slip in
`memory_design.json`, `memory_campaign.py` or `memory_score.py` would show as a difference from `memory/SCORE.md`.
The verdicts of its check, the same tests on a plant that follows every request (CHECK_REQUESTS.md, `requests/`), are
computed again in the same way as soon as they exist.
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
LOAD, OWN, FIXED = "B load", "B own", "static"
FORGETS = ("joint", "per_knob", "one_knob")
REMEMBERS = tuple(f"{arm}_memory" for arm in FORGETS)
SIMPLE = ("layers", "rules")
CONTROLLERS = (*FORGETS, *SIMPLE, *REMEMBERS)
BELIEFS = tuple(f"{arm}_memory@{speed}" for arm in ("joint", "per_knob") for speed in ("0.5", "0.75", "1.25", "1.5", "2"))
ARMS = {OWN: {*CONTROLLERS, FIXED}, LOAD: {*CONTROLLERS, FIXED, *BELIEFS}}

Sum = dict[str, float]


def within_2_percent(arm: str, of: str) -> list[Sum]:
    return [{of: 1.02, arm: -1.0}, {arm: 1.0, of: -0.98}]


CLAIMS: dict[str, tuple[str, list[Sum]]] = {
    "H10a": (LOAD, [{arm: 1.0, f"{arm}_memory": -1.02} for arm in FORGETS]),
    "H10b": (LOAD, [{"per_knob": 1.0, "joint": -1.02}]),
    "H10c": (LOAD, within_2_percent("per_knob_memory", "joint_memory")),
    "H10d": (LOAD, within_2_percent("one_knob_memory", "joint_memory")),
    "H10e": (LOAD, [{arm: 1.0, "joint_memory": -1.02} for arm in SIMPLE]),
    "H10f": (LOAD, [{FIXED: 1.0, "joint_memory": -1.0}]),
    "H10g": (OWN, [s for arm in CONTROLLERS if arm != "joint" for s in within_2_percent(arm, "joint")]),
    "H10h": (OWN, [{arm: 1.0, FIXED: -1.0} for arm in CONTROLLERS]),
    "H10i": (LOAD, [{"joint": 1.0, "joint_memory@0.75": -1.02}]),
    "H10j": (LOAD, [{"joint_memory@1.25": 1.0, FIXED: -1.0}]),
}


@pytest.fixture(scope="module")
def runs() -> pd.DataFrame:
    return pd.read_csv(HERE / "memory" / "runs.csv.gz", float_precision="round_trip")


@pytest.fixture(scope="module")
def draw() -> dict:
    return json.loads((HERE / "MEMORY_DRAW.json").read_text(encoding="utf-8"))


def table_of(folder: str) -> dict[str, list[str]]:
    """The cells of SCORE.md's table of tests, by claim."""
    lines = (HERE / folder / "SCORE.md").read_text(encoding="utf-8").splitlines()
    rows = [[c.strip() for c in line.strip("|").split(" | ")] for line in lines if line.startswith("| **H10")]
    return {row[0].strip("*"): row[1:] for row in rows}


@pytest.fixture(scope="module", params=("memory", "requests"))
def record(request: pytest.FixtureRequest) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """The runs and the recorded tests of H10, and those of its check."""
    if not (HERE / request.param / "SCORE.md").exists():
        pytest.skip(f"{request.param} is not scored yet")
    return pd.read_csv(HERE / request.param / "runs.csv.gz", float_precision="round_trip"), table_of(request.param)


def values(runs: pd.DataFrame, claim: str) -> list[np.ndarray]:
    """Per sum of the claim, its value on every workload."""
    setting, sums = CLAIMS[claim]
    of = runs[runs.setting == setting].pivot(index="workload", columns="arm", values="J")
    return [sum(weight * of[arm] for arm, weight in s.items()).to_numpy() for s in sums]


def p_of(x: np.ndarray) -> float:
    """One-sided t test that the mean is above zero."""
    t = x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))
    return float(stats.t.sf(t, len(x) - 1))


def holm(p: dict[str, float]) -> dict[str, float]:
    order, out, floor = sorted(p, key=p.get), {}, 0.0
    for place, name in enumerate(order):
        floor = max(floor, min(1.0, (len(order) - place) * p[name]))
        out[name] = floor
    return out


def test_the_draw_follows_from_the_protocol_and_the_time(draw: dict) -> None:
    digest = hashlib.sha256((HERE / "PROTOCOL_MEMORY.md").read_bytes()).hexdigest()
    assert draw["protocol_sha256"] == digest
    assert hashlib.sha256(bytes.fromhex(draw["signature"])).hexdigest() == draw["randomness"]
    assert hashlib.sha256(bytes.fromhex(digest + draw["randomness"])).hexdigest() == draw["master_seed"]
    earliest = datetime.fromisoformat(draw["t0"]) + timedelta(minutes=30)
    due = draw["genesis_time"] + (draw["round"] - 1) * draw["period"]
    assert due - draw["period"] < earliest.timestamp() <= due


def test_every_arm_ran_once_on_every_workload_with_the_drawn_demand(runs: pd.DataFrame, draw: dict) -> None:
    names = [f"pop{i}" for i in range(3000, 3400)]
    assert len(runs) == 11_200 and runs.error.isna().all() and np.isfinite(runs.J).all()
    assert not runs.duplicated(["setting", "arm", "workload"]).any()
    assert {s: set(of.arm) for s, of in runs.groupby("setting")} == ARMS
    assert set(runs.workload) == set(names)
    master = bytes.fromhex(draw["master_seed"])
    first = {w: hashlib.sha256(master + f"demand|{w}".encode()).digest()[:8] for w in names}
    assert (runs.seed == runs.workload.map(lambda w: int.from_bytes(first[w], "big") % (2**31 - 1))).all()


def test_the_verdicts_come_out_the_same(record: tuple[pd.DataFrame, dict[str, list[str]]]) -> None:
    runs, recorded = record
    of = {claim: values(runs, claim) for claim in CLAIMS}
    weakest = {claim: max(sums, key=p_of) for claim, sums in of.items()}
    p = {claim: p_of(x) for claim, x in weakest.items()}
    adjusted = holm(p)
    assert set(recorded) == set(CLAIMS)
    for claim, (setting, *_, workloads, left_out, mean, ci, p_raw, p_holm, supported) in recorded.items():
        x = weakest[claim]
        half = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
        assert (setting.strip("`"), workloads, left_out) == (CLAIMS[claim][0], "400", "0")
        assert mean == f"{x.mean():+.4f}"
        assert re.findall(r"[+-]\d\.\d+", ci) == [f"{x.mean() - half:+.4f}", f"{x.mean() + half:+.4f}"]
        assert float(p_raw) == pytest.approx(p[claim], rel=0.06)
        assert float(p_holm) == pytest.approx(adjusted[claim], rel=0.06)
        assert supported == ("yes" if adjusted[claim] < 0.05 else "no")


def test_the_check_met_the_demand_of_h10(runs: pd.DataFrame) -> None:
    path = HERE / "requests" / "runs.csv.gz"
    if not path.exists():
        pytest.skip("the check has not run yet")
    keys, check = ["setting", "arm", "workload"], pd.read_csv(path, float_precision="round_trip")
    named = {(setting, arm) for setting, sums in CLAIMS.values() for s in sums for arm in s}
    assert len(named) == 20 and len(check) == 8_000 and not check.duplicated(keys).any()
    assert set(map(tuple, check[["setting", "arm"]].drop_duplicates().to_numpy())) == named
    both = check.merge(runs, on=keys, suffixes=("", "_h10"), validate="one_to_one")
    assert len(both) == 8_000 and (both.seed == both.seed_h10).all()


def test_the_verdicts_do_not_hang_on_the_t_test(runs: pd.DataFrame) -> None:
    """Wilcoxon's signed-rank test on the same sums, a claim standing on its weakest, supports the same claims."""
    recorded = table_of("memory")
    p = {c: max(stats.wilcoxon(x, alternative="greater").pvalue for x in values(runs, c)) for c in CLAIMS}
    assert {c: q < 0.05 for c, q in holm(p).items()} == {c: row[-1] == "yes" for c, row in recorded.items()}
