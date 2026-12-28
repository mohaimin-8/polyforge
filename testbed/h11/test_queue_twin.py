"""The twin that holds every request: its pods, its load, its arms, and what the twin that forgets cannot show."""

from __future__ import annotations

import sys
from collections import deque
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import queue_twin as qt  # noqa: E402

PLANT = qt.service_plant.from_calibration(HERE.parent / "hvpa_hosted" / "calibration" / "calibration.json")
W = PLANT.cpu_per_request_s


def held(*arrivals: float) -> qt.Held:
    h = qt.Held(0.0)
    for t in arrivals:
        h.serve(t, 1.0, 1.0)
        h.take(t, W)
    return h


def test_a_lone_request_takes_its_work_on_one_core_and_longer_on_half_a_core():
    for cores, seconds in ((1.0, W), (2.0, W), (0.5, 2 * W)):
        h = held(0.0)
        h.serve(10.0, cores, 1.0)
        assert h.answered == [pytest.approx(seconds)] and h.used == pytest.approx(W * (1 if cores <= 1 else 1))


def test_requests_share_the_cores_equally():
    h = held(0.0, 0.0, 0.0, 0.0)
    h.serve(10.0, 2.0, 1.0)                     # four requests on two cores: half a core each
    assert h.answered == [pytest.approx(2 * W)] * 4 and h.used == pytest.approx(4 * W)


def test_a_change_of_cores_in_the_middle_counts_from_then_on():
    h = held(0.0)
    h.serve(W / 2, 0.5, 1.0)                    # a quarter of the work done
    h.serve(10.0, 1.0, 1.0)
    assert h.answered == [pytest.approx(W / 2 + 0.75 * W)]


def test_a_slower_node_takes_longer():
    h = held(0.0)
    h.serve(10.0, 1.0, 0.8)
    assert h.answered == [pytest.approx(W / 0.8)]


def test_requests_come_evenly_and_none_is_lost_between_the_steps():
    source, times = qt.Arrivals(), []
    for k, rate in enumerate((3.33, 0.2, 7.77, 0.0, 5.0)):
        times += list(source.within(k * qt.DT_S, rate))
    assert len(times) == int(sum((33.3, 2.0, 77.7, 0.0, 50.0)))
    assert times == sorted(times) and np.diff(times[:33]) == pytest.approx(1 / 3.33)


def fixed(r: int, c: float, rate: float, steps: int = 60, **kw) -> dict:
    return qt.run(qt.Fixed(r, c), PLANT, np.full(steps, rate), seed=1, **kw)


def test_an_easy_load_is_on_time_and_costs_its_cores():
    found = fixed(3, 1.0, 10.0)
    assert found["attainment"] > 0.995 and found["requests"] == 6000 and found["dropped"] == 0
    assert found["cost"] == pytest.approx(3.0 * 600 / 3600 * PLANT.price_core_hr)
    assert found["J"] == pytest.approx(found["cost"] + qt.KAPPA * found["late"])


def test_beyond_the_capacity_the_line_grows_to_what_the_load_can_hold():
    found = fixed(1, 1.0, 40.0)
    assert found["dropped"] > 0 and found["attainment"] < 0.1
    assert max(found["waiting"]) == qt.MAX_IN_FLIGHT


def test_what_waits_is_still_there_when_the_load_has_gone_down():
    """The point of this twin: after a burst the twin that forgets is on time at once, this one only when the line has
    been served."""
    burst = np.array([60.0] * 3 + [10.0] * 12)
    here = qt.run(qt.Fixed(1, 1.0), PLANT, burst, seed=1)
    alone = qt.run(qt.Fixed(1, 1.0), PLANT, burst[3:], seed=1)
    assert here["waiting"][3] > 100 and here["late"] > alone["late"] + 60.0 * 30 * 0.9


def test_the_seed_decides_where_requests_go_and_nothing_else():
    same, again, other = (qt.run(qt.Fixed(3, 0.5), PLANT, np.full(60, 25.0), seed=s) for s in (1, 1, 2))
    assert same == again and other["late"] != same["late"] and other["requests"] == same["requests"]


def test_a_pod_that_is_taken_away_loses_what_it_holds():
    class Shrinks(qt.Fixed):
        def act(self, cl, view, plant):
            if view.now == 100.0:
                cl.scale_to(1, 0.5, view.now)

    lost, kept = (qt.run(arm, PLANT, np.array([22.0] * 10 + [1.0] * 50), seed=1)
                  for arm in (Shrinks(2, 0.5), qt.Fixed(2, 0.5)))
    assert lost["lost"] > 0 and kept["lost"] == 0 and lost["late"] >= lost["lost"]


def test_a_full_load_generator_sends_nothing_to_new_pods_either():
    class Grows(qt.Fixed):
        def act(self, cl, view, plant):
            if view.now == 100.0:
                cl.scale_to(3, 1.0, view.now)

    found = qt.run(Grows(1, 1.0), PLANT, np.full(14, 60.0), seed=1)
    alone = qt.run(qt.Fixed(1, 1.0), PLANT, np.full(14, 60.0), seed=1)
    assert found["waiting"][9] == qt.MAX_IN_FLIGHT and max(found["waiting"]) == qt.MAX_IN_FLIGHT
    assert 0 < found["dropped"] < alone["dropped"]


def test_planners_read_the_last_half_minute_and_decide_every_30_s():
    reads = []

    class Reads(qt.Planner):
        def choose(self, plant, seen):
            reads.append(seen)
            return (2, 1.0), {}

    arm = Reads("joint", True, 2, 1.5, qt.KAPPA)
    qt.run(arm, PLANT, np.arange(1.0, 25.0), seed=1)
    assert [d["t_s"] for d in arm.log] == [40.0 + 30 * i for i in range(7)]
    assert reads[0].rate == pytest.approx(1.5 * np.mean([2.0, 3.0, 4.0]))
    assert (reads[0].replicas, reads[0].cpu) == qt.INITIAL and (reads[1].replicas, reads[1].cpu) == (2, 1.0)


@pytest.mark.parametrize("way", ["joint", "apart", "order"])
@pytest.mark.parametrize("remembers", [False, True])
def test_every_planner_grows_with_the_load_and_shrinks_after_it(way, remembers):
    arm = qt.Planner(way, remembers, 2, 1.5, qt.KAPPA)
    found = qt.run(arm, PLANT, np.array([5.0] * 30 + [40.0] * 40 + [5.0] * 50), seed=1)
    cores = np.array(found["cores"])
    assert cores[60:70].mean() > 2.0 * cores[20:30].mean() and cores[-10:].mean() < 0.6 * cores[60:70].mean()


def test_the_vpa_gives_new_pods_the_size_that_the_quiet_past_needed():
    load = np.array([4.0] * 40 + [40.0] * 20)
    alone, pair = (qt.run(qt.Keda(PLANT, 0.5, 0.5, 300.0, vpa), PLANT, load, seed=1) for vpa in (False, True))
    assert alone["pods"] == pair["pods"] and alone["cores"][:41] == pair["cores"][:41]
    assert alone["cores"][45] == 3.0 and pair["cores"][45] == pytest.approx(0.5 + 6 * 0.25)
    assert pair["late"] > 3 * alone["late"]


def test_beside_the_vpa_keda_decides_as_h8s_twin_does(monkeypatch):
    """Same rules as twin.HpaVpa, but for three facts of the live system that H8's twin has otherwise: the first
    recommendation of a new HPA, KEDA asking Prometheus at every sync, and the moment when the arm starts."""
    monkeypatch.setattr(qt, "FIRST_S", 0.0)
    monkeypatch.setattr(qt.twin, "KEDA_POLL_S", qt.twin.HPA_SYNC_S)

    class Older(qt.Fixed):
        def __init__(self) -> None:
            self.pair = qt.twin.HpaVpa("rate", PLANT, "default", target=0.4)

        def start(self, cl):
            self.pair.start(cl)
            self.pair.history = qt.k8s_hpa.PoolHistory(recommendations=((0.0, len(cl.pods)),))

        def act(self, cl, view, plant):
            self.pair.act(cl, view.now, view.rate, view.usage, plant)

    load = qt.demand("burst_train", 0.4, 3, PLANT, 0.6)
    assert qt.run(Older(), PLANT, load, 1) == qt.run(qt.Keda(PLANT, qt.INITIAL[1], 0.4, 300.0, True), PLANT, load, 1)


@pytest.mark.parametrize("vpa", [False, True])
def test_keda_starts_when_the_planners_do(vpa):
    found = qt.run(qt.Keda(PLANT, 0.5, 0.5, 0.0, vpa), PLANT, np.full(30, 40.0), seed=1)
    first = int(qt.FIRST_S / qt.DT_S)
    assert set(found["pods"][:first]) == {2} and found["pods"][first] > 2
    calm = qt.run(qt.Keda(PLANT, 0.5, 0.5, 0.0, vpa), PLANT, np.full(30, 1.0), seed=1)
    assert set(calm["pods"][:first]) == {2} and calm["pods"][first] == 1         # no window, so at once


def test_keda_asks_for_the_rate_at_every_sync():
    """Every 15 s, not every 30 s: only then does the HPA see the step below at its second sync."""
    load = np.array([5.0] * 5 + [40.0] * 10)
    found = qt.run(qt.Keda(PLANT, 0.5, 0.5, 300.0), PLANT, load, seed=1)
    assert found["pods"][4] == 2 and found["pods"][5] == 2 and found["pods"][7] > 2


def test_keda_alone_keeps_the_size_of_its_pods_and_follows_the_rate():
    for cpu in (0.25, 0.5, 1.0):
        arm = qt.Keda(PLANT, cpu, 0.5, 300.0)
        found = qt.run(arm, PLANT, np.array([5.0] * 40 + [25.0] * 60), seed=1)
        assert found["cores"][0] == pytest.approx(1.0) and {c / cpu % 1 for c in found["cores"]} == {0.0}
        for step, rate in ((35, 5.0), (-1, 25.0)):
            wanted = min(8.0, rate / arm.target_rps)
            assert wanted / 1.1 <= found["pods"][step] < wanted + 1              # the HPA's tolerance is 10%
        assert found["pods"][32] == arm.pods                                     # none goes in the first 5 minutes


def test_a_shorter_window_takes_pods_away_sooner():
    load = np.array([25.0] * 30 + [5.0] * 60)
    default, short = (qt.run(qt.Keda(PLANT, 0.5, 0.5, w), PLANT, load, seed=1)["pods"] for w in (300.0, 60.0))
    assert default[:30] == short[:30] and default[45] > short[45] and default[-1] == short[-1]


def test_the_demand_is_a_share_of_h8s_and_the_same_for_every_arm():
    whole, half = (qt.demand("step_up", 0.2, 7, PLANT, share) for share in (1.0, 0.5))
    assert len(whole) == qt.STEPS and half == pytest.approx(whole / 2, abs=1e-3)
    assert not np.array_equal(whole, qt.demand("step_up", 0.2, 8, PLANT, 1.0))
    calm = qt.demand("step_up", 0.0, 7, PLANT, 1.0)
    assert calm[0] == pytest.approx(qt.workloads.base_rps(PLANT), abs=1e-3)
    assert calm[-1] == pytest.approx(3 * calm[0], abs=1e-3)


def test_a_twin_run_leaves_h8s_twin_as_it_was():
    before = qt.twin.STARTUP_S
    fixed(2, 0.5, 5.0, steps=3)
    assert qt.twin.STARTUP_S == before and isinstance(qt.Held(0.0).line, deque)
