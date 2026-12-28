"""The planner's two models: what each expects, and how the three ways to choose differ."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
for p in (HERE, REPO / "research" / "hvpa"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import lattice  # noqa: E402
import outlook  # noqa: E402
from service_plant import Plant, from_calibration  # noqa: E402

PLANT = from_calibration(REPO / "testbed" / "hvpa_hosted" / "calibration" / "calibration.json")
KAPPA = lattice.KAPPA


def seen(rate: float, waiting: float = 0.0, ready: int = 2, replicas: int = 2, cpu: float = 0.5) -> outlook.Seen:
    return outlook.Seen(rate, waiting, ready, replicas, cpu)


@pytest.mark.parametrize("plant", [Plant(), PLANT])
@pytest.mark.parametrize("rate", [1.0, 12.0, 30.0, 70.0])
@pytest.mark.parametrize("way", ["joint", "apart"])
def test_the_model_that_forgets_decides_as_h8s_planners(plant, rate, way):
    for replicas, cpu in ((2, 0.5), (3, 1.0), (6, 0.5), (1, 2.0)):
        for width in (1, 2, 4):
            now = seen(rate, waiting=500.0, ready=0, replicas=replicas, cpu=cpu)
            mine, _ = outlook.decide(plant, now, width, way, False, KAPPA)
            assert mine == lattice.decide(plant, rate, replicas, cpu, width, way == "joint")[0]


def test_nothing_waiting_and_spare_capacity_make_nobody_late():
    assert outlook.late_remembering(PLANT, seen(5.0, ready=3), 3, 1.0) < 0.5


def test_a_line_makes_newcomers_late_until_it_is_served():
    at = [outlook.late_remembering(PLANT, seen(20.0, waiting=w, ready=3), 3, 1.0) for w in (0.0, 100.0, 300.0)]
    assert at == sorted(at) and at[2] > at[0] + 50


def test_pods_that_are_not_ready_do_not_serve_at_first():
    ready, starting = (outlook.late_remembering(PLANT, seen(40.0, ready=n), 3, 1.0) for n in (3, 1))
    assert starting > ready


def test_a_line_that_is_left_has_its_price_so_that_a_flood_is_no_reason_to_shrink():
    flood = seen(30.0, waiting=400.0, ready=2, replicas=2, cpu=1.0)
    chosen, _ = outlook.decide(PLANT, flood, 4, "joint", True, KAPPA)
    assert chosen[0] * chosen[1] == pytest.approx(3.0)          # the most that the node holds
    left = [outlook.late_remembering(PLANT, flood, r, c) for r, c in ((1, 0.25), (2, 0.5), (3, 1.0))]
    assert left == sorted(left, reverse=True)


def test_without_a_line_the_two_models_agree_about_a_steady_load():
    for rate in (5.0, 15.0, 30.0):
        now = seen(rate, waiting=0.0, ready=3, replicas=3, cpu=1.0)
        forgets, remembers = (outlook.late(PLANT, now, 3, 1.0, m) for m in (False, True))
        assert remembers == pytest.approx(forgets, abs=0.02 * rate * outlook.HORIZON_S)


def test_the_best_capacity_is_that_of_the_best_allocation_on_the_node():
    fits = [r * PLANT.capacity_rps(c, PLANT.efficiency_total([c] * r)) for r in range(1, 9) for c in PLANT.cpu_levels
            if r * c <= PLANT.node_cpu]
    assert outlook.best_capacity(PLANT) == pytest.approx(max(fits))


def test_in_order_the_second_knob_knows_what_the_first_one_does():
    tried = 0
    for rate in (8.0, 20.0, 35.0, 60.0):
        for replicas, cpu in ((2, 0.5), (3, 1.0), (6, 0.5), (4, 0.25)):
            now = seen(rate, ready=replicas, replicas=replicas, cpu=cpu)
            (r, c), info = outlook.decide(PLANT, now, 4, "order", False, KAPPA)
            apart, _ = outlook.decide(PLANT, now, 4, "apart", False, KAPPA)
            assert r == apart[0]                                  # the first knob does not know of the second
            assert lattice.fits(r, c, PLANT.node_cpu) or (r, c) == (replicas, cpu)
            tried += not info["fits"]
    assert tried                                                 # some pair of the knobs apart did not fit


def test_the_log_says_what_the_other_ways_would_have_chosen():
    now = seen(40.0, ready=2)
    chosen, info = outlook.decide(PLANT, now, 4, "apart", False, KAPPA)
    assert info["apart"] == chosen and info["joint"] == outlook.decide(PLANT, now, 4, "joint", False, KAPPA)[0]
    assert info["fits"] is lattice.fits(*chosen, PLANT.node_cpu)
    assert info["loss"] is None if not info["fits"] else info["loss"] >= 0


def test_a_higher_price_of_lateness_never_buys_less_cpu():
    now = seen(25.0, ready=2)
    cores = [r * c for r, c in (outlook.decide(PLANT, now, 4, "joint", True, k)[0] for k in (1e-6, 1e-5, 1e-4))]
    assert cores == sorted(cores)


def test_an_unknown_way_is_refused():
    with pytest.raises(ValueError, match="sideways"):
        outlook.decide(PLANT, seen(10.0), 2, "sideways", True, KAPPA)
