"""Two sittings become one calibration, and only if they were measured alike."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import calibrate_queue as cq  # noqa: E402
import join_sittings as js  # noqa: E402
import queue_fit as qf  # noqa: E402
from test_queue_fit import GAMMA, THETA, loop_rows  # noqa: E402

DONE = 16           # loops of the first sitting; the plan has twenty
CLUSTER = {t: {"image": "llama", "args": ["--parallel", "4"], "resources": {"cpu": c}, "ready_replicas": 1}
           for t, c in (("small", "1"), ("mid", "2"))}
CLOCK = {"held_mhz": 1200, "mean_mhz": 1205.0, "mean_watt": 7.0}
AGAIN = ("small_alone_first", "mid_alone_first")


def sitting(folder: Path, plan, seed: int, **changes) -> Path:
    rng = np.random.default_rng(seed)
    folder.mkdir()
    cq.write_rows(folder / "requests.csv.gz", [r for p in plan for r in loop_rows(p, rng)])
    meta = {"host": {"platform": "W"}, "prompts": 9, "slots": 4, "cluster": CLUSTER, "replaced": [],
            "started": f"s{seed}", "finished": f"f{seed}",
            "points": [{**cq.describe(p), "clock": CLOCK} for p in plan], **changes}
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return folder


@pytest.fixture(scope="module")
def two(tmp_path_factory) -> tuple[Path, Path]:
    base, plan = tmp_path_factory.mktemp("sittings"), cq.plan()
    more = {**CLUSTER, "mid": {**CLUSTER["mid"], "ready_replicas": 2}}
    return (sitting(base / "one", plan[:DONE], 1, replaced=[{"name": "small_r1"}]),
            sitting(base / "two", [p for p in plan if p.name in ("warm", *AGAIN)] + list(plan[DONE:]), 2, cluster=more))


def test_the_whole_holds_every_loop_once_and_a_repeated_one_under_a_second_name(two):
    rows, meta = js.joined(two)
    plan = [p.name for p in cq.plan()]
    assert [p["name"] for p in meta["points"]] == plan[:DONE] + [f"{n}_2" for n in AGAIN] + plan[DONE:]
    assert {r["point"] for r in rows} == {p["name"] for p in meta["points"]}
    first = js.read(two[0])[0]
    assert rows[:len(first)] == first and len(rows) > len(first)
    assert (meta["started"], meta["finished"]) == ("s1", "f2")
    assert meta["replaced"] == [{"name": "small_r1", "sitting": 1}]
    assert [s["folder"] for s in meta["sittings"]] == ["one", "two"]
    assert "warm" not in meta["sittings"][1]["loops"]


def test_the_fit_takes_the_whole_like_any_calibration(two, tmp_path):
    assert js.main(["--sittings", *map(str, two), "--out", str(tmp_path / "all")]) == 0
    rows, meta = qf.read_calibration(tmp_path / "all")
    p = qf.fit(rows, meta)
    assert p["gamma"] == pytest.approx(GAMMA, abs=1e-3)
    assert {t: x["theta"] for t, x in p["tiers"].items()} == pytest.approx(THETA, abs=2e-3)
    assert [m["point"] for m in p["alone"]][-4:] == ["small_alone_first_2", "mid_alone_first_2", "small_alone_last",
                                                     "mid_alone_last"]
    assert p["tiers"]["small"]["line"]["requests"] == 3 * cq.ALONE_N
    text = qf.report(p, meta)
    assert "Measured in 2 sittings: `one` (s1 to f1, 16 loops), `two` (s2 to f2, 6 loops)." in text
    with pytest.raises(SystemExit, match="holds a calibration already"):
        js.main(["--sittings", *map(str, two), "--out", str(tmp_path / "all")])


@pytest.mark.parametrize("change, named", [
    ({"prompts": 8}, "prompts"), ({"host": {"platform": "L"}}, "host"),
    ({"cluster": {**CLUSTER, "mid": {**CLUSTER["mid"], "args": ["--parallel", "8"]}}}, "servers"),
    ({"points": [{**cq.describe(p), "clock": {"held_mhz": 2400}} for p in cq.plan()[DONE:]]}, "clock")])
def test_sittings_under_other_conditions_are_refused(two, tmp_path, change, named):
    other = sitting(tmp_path / "other", cq.plan()[DONE:], 3, **change)
    with pytest.raises(SystemExit, match=f"other was not measured like one: {named}$"):
        js.joined((two[0], other))
