"""The campaigns' plants on the GPU test's cells: their law and their serving on small cases, and two cells of the
record."""

from __future__ import annotations

import math
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import plants_on_cards as poc  # noqa: E402
import predict_queue  # noqa: E402
import queue_sim as qs  # noqa: E402

GPU = HERE.parent / "gpu"
POOL = poc.Pool(poc.law_of(lone_s=2.0, full_rps=10.0), sigma=0.0, replicas=1)


def asked(times: list[float], size: float = 1.0) -> poc.Requests:
    return poc.Requests(np.array(times), np.full(len(times), size))


def evenly(per_second: float, seconds: int) -> poc.Requests:
    return asked(np.arange(0.5 / per_second, seconds, 1.0 / per_second).tolist())


def test_the_law_goes_through_a_lone_request_and_a_full_replica():
    law = poc.law_of(lone_s=2.0, full_rps=10.0)
    assert law.rate(1, 1) == pytest.approx(0.5) and law.rate(64, 1) == pytest.approx(10.0)
    assert law.rate(8, 1) == pytest.approx(math.sqrt(0.5 * 10.0))                 # 8 is half way on a log scale
    assert poc.law_of(lone_s=2.0, full_rps=10.0).rate(128, 2) == pytest.approx(20.0)


@pytest.mark.parametrize("serve", poc.PLANTS.values())
def test_a_request_alone_is_on_time_if_the_target_is_longer_than_it_takes(serve):
    alone = asked([1.0, 101.0, 201.0])
    assert serve(alone, POOL, 2.2, 30).sum() == pytest.approx(3.0)       # H10's plant spreads it over its step, so it
    #                                                                      meets up to a fifth of itself
    assert serve(alone, POOL, 1.9, 30).sum() == pytest.approx(0.0)


@pytest.mark.parametrize("serve", poc.PLANTS.values())
def test_what_a_pool_cannot_answer_waits_and_is_late_in_the_steps_after(serve):
    load = evenly(per_second=15.0, seconds=300)                                   # 1.5 times what the replica answers
    within = serve(load, POOL, 8.0, 30)
    assert within[:1].sum() > 0.0 and within[10:].sum() == pytest.approx(0.0)
    both = serve(load, replace(POOL, replicas=2), 8.0, 30)                        # 0.75 times what two answer
    assert both[10:].sum() > 0.9 * 15.0 * 200


def test_the_attainment_leaves_the_warm_up_out():
    within, came = np.array([0.0, 0.0, 6.0, 3.0]), np.array([10, 10, 10, 20])
    assert poc.attainment(within, came, warm_up_steps=2) == pytest.approx(0.3)


@pytest.fixture(scope="module")
def two_cells() -> dict[int, dict[str, float]]:
    design = poc.again.read_json(GPU / "cells.json")
    return {n: poc.predicted(design["cells"][n], 0, GPU / "runs", design) for n in (1, 12)}


def test_h10s_plant_is_the_tests_step_form_but_for_the_speed_law(two_cells):
    """The step form's own program (queue_sim.fluid), given the power law, says the same of both cells."""
    design = poc.again.read_json(GPU / "cells.json")
    for n, said in two_cells.items():
        cell = design["cells"][n]
        requests, pool, _ = poc.of_session(cell, 0, GPU / "runs")
        tier = qs.Tier(pool.law.l0_s, pool.law.theta, 1, (math.exp(-pool.sigma), math.exp(pool.sigma)))
        plant = qs.Plant({"card": tier}, 0.0, 64)
        served = qs.fluid({"card": requests.per_step(60)}, {"card": cell["replicas"]}, plant)
        form = predict_queue.step_metrics(served, 0.0, plant, design["slo_s"])
        assert said["H10"] == pytest.approx(form["attainment"], abs=0.02)


def test_the_report_holds_these_cells_as_they_come_out(two_cells):
    design = poc.again.read_json(GPU / "cells.json")
    rows = [[c.strip() for c in x.strip("|").split("|")]
            for x in (HERE / "PLANTS.md").read_text(encoding="utf-8").splitlines() if x.startswith("| ")]
    shown = {int(r[0]): r for r in rows if r[0].isdigit() and len(r) == 9}
    assert set(shown) == set(range(20))
    for n, first in two_cells.items():
        second = poc.predicted(design["cells"][n], 1, GPU / "runs", design)
        assert shown[n][-2:] == [f"{(first[p] + second[p]) / 2:.3f}" for p in ("H10", "H12")]
