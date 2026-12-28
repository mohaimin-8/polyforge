"""H10 with every request followed by itself: which runs are made, in parts, and what the report says of them."""

from __future__ import annotations

import hashlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import request_check as rc  # noqa: E402

DESIGN = rc.h10.load_design()


def test_the_program_is_the_one_that_the_protocol_was_stamped_with():
    named = re.findall(r"^\| `(.+?)` \| `([0-9a-f]{64})` \|$", (HERE / "CHECK_REQUESTS.md").read_text(encoding="utf-8"),
                       re.MULTILINE)
    assert len(named) == 3
    for path, digest in named:
        text = (HERE.parents[1] / path).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(text).hexdigest() == digest, path


def test_the_runs_are_h10s_own_of_the_twenty_arms_that_its_tests_name():
    todo = rc.jobs(DESIGN)
    assert len(rc.named_arms(DESIGN)) == 20 and len(todo) == 8000
    recorded = rc.memory_score.h9.read_runs(rc.h10.OUT).set_index(["setting", "arm", "workload"])["seed"]
    assert all(recorded[j["setting"], j["arm"], j["workload"]] == j["seed"] for j in todo[::97])


def test_the_trial_s_workloads_are_none_of_h10s():
    trial = {j["workload"] for j in rc.looked_at(DESIGN, 8)}
    assert len(trial) == 8 and not trial & {j["workload"] for j in rc.jobs(DESIGN)}


def test_only_a_trial_can_leave_the_prompts_out(tmp_path):
    assert {j["reading"] for j in rc.looked_at(DESIGN, 1, 0.0)} == {0.0}
    assert not any("reading" in j for j in rc.jobs(DESIGN))
    with pytest.raises(SystemExit):
        rc.main(["run", "--reading", "0", "--out", str(tmp_path)])
    assert not list(tmp_path.iterdir())


def test_a_whole_part_is_not_run_again_a_broken_one_is_and_a_run_that_raises_is_recorded(tmp_path, monkeypatch):
    todo = [{"setting": "B own", "arm": f"no such arm {k}", "workload": "pop000", "seed": 1} for k in range(6)]
    whole, cut, absent = (tmp_path / f"part{k:02d}" / rc.h9.RUNS for k in range(3))
    for path in (whole, cut):
        path.parent.mkdir()
    rc.h9.knobs.write_csv(pd.DataFrame(todo[0::3]).assign(error="as it was"), whole)
    cut.write_bytes(whole.read_bytes()[:40])                    # what a power cut can leave
    rc.run_parts(todo, DESIGN, tmp_path, 3, 1, None)
    assert (pd.read_csv(whole).error == "as it was").all()
    for path, k in ((cut, 1), (absent, 2)):
        rows = pd.read_csv(path)
        assert list(rows.arm) == [j["arm"] for j in todo[k::3]] and rows.error.str.contains("KeyError").all()


def test_the_longest_runs_of_a_part_come_first(tmp_path, monkeypatch):
    every = rc.jobs(DESIGN)
    todo = [j for j in every if j["workload"] == every[0]["workload"]]
    monkeypatch.setattr(rc, "run_or_error", lambda job, design: {**job, "J": 1.0, "error": ""})
    monkeypatch.setattr(rc, "ProcessPoolExecutor", lambda *_, **__: ThreadPoolExecutor(1))
    rc.run_parts(todo, DESIGN, tmp_path, 1, 1, None)
    arms = pd.read_csv(tmp_path / "part00" / rc.h9.RUNS).arm.tolist()
    assert len(arms) == 20 and arms[:2] == ["static"] * 2 and "static" not in arms[2:]


@pytest.fixture()
def before() -> pd.DataFrame:
    return rc.memory_score.h9.read_runs(rc.h10.OUT)


def test_the_report_counts_the_claims_that_come_out_as_in_h10(before):
    named = pd.MultiIndex.from_tuples(rc.named_arms(DESIGN))
    same = before[pd.MultiIndex.from_frame(before[["setting", "arm"]]).isin(named)]
    text = rc.report(same, DESIGN, same, "A test.")
    assert "**10 of the 10 claims come out as in H10**." in text and "8,000 runs, 0 failed" in text
    worse = same.assign(J=np.where(same.arm == "joint_memory", same.J * 1.5, same.J))
    assert "all but" in rc.report(worse, DESIGN, same, "A test.")
