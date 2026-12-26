"""The queue model against cases whose answer is known without it."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import queue_sim as qs  # noqa: E402

RNG = np.random.default_rng


def plant(theta: float = 0.0, gamma: float = 0.0, l0: float = 2.0, sizes: tuple[float, ...] = (1.0,), **kw) -> qs.Plant:
    return qs.Plant({"small": qs.Tier(l0, theta, 1, sizes), "mid": qs.Tier(l0, theta, 2, sizes)}, gamma, **kw)


def at(*times: float, tier: str = "small", size: float = 1.0) -> list[qs.Request]:
    return [qs.Request(t, tier, size) for t in times]


def run(requests, pods=None, p=None, cache=None, seed=0):
    return qs.simulate(requests, pods or {"small": 1, "mid": 1}, p or plant(), RNG(seed), cache)


def test_a_request_alone_takes_its_own_size():
    lat, hits = run([qs.Request(5.0, "small", 1.5)])
    assert lat == [pytest.approx(3.0)] and hits == [False]


@pytest.mark.parametrize("theta, expected", [(0.0, 4.0), (1.0, 2.0), (0.5, 2.0 * 2 ** 0.5)])
def test_two_together_share_the_pods_speed(theta, expected):
    lat, _ = run(at(0.0, 0.0), p=plant(theta))
    assert lat == [pytest.approx(expected)] * 2


def test_the_fifth_request_waits_for_a_slot_and_the_wait_is_remembered():
    lat, _ = run(at(0.0, 0.0, 0.0, 0.0, 0.0), p=plant(theta=1.0))
    assert lat == [pytest.approx(2.0)] * 4 + [pytest.approx(4.0)]
    late, _ = run(at(*[0.0] * 9, 11.0), p=plant(theta=0.0))   # 18 s of work, then one more a step later
    assert late[-1] > 2.0


def test_a_busy_pod_of_the_other_tier_slows_this_one():
    p = plant(gamma=-0.2)
    lat, _ = run([qs.Request(0.0, "small", 1.0), qs.Request(0.0, "mid", 10.0)], p=p)
    assert lat[0] == pytest.approx(2.0 * math.exp(0.4))       # mid keeps two cores busy
    alone, _ = run(at(0.0), p=p)
    assert alone[0] == pytest.approx(2.0)


def test_a_request_leaves_at_the_timeout_and_frees_its_slot():
    p = plant(slots=1, timeout_s=3.0)
    lat, _ = run([qs.Request(0.0, "small", 5.0), qs.Request(1.0, "small", 0.25)], p=p)
    assert lat[0] == math.inf
    assert lat[1] == pytest.approx(3.0 - 1.0 + 0.5)


class Memory:
    """Answers request i when an earlier one, i - 1, was stored in time."""

    def __init__(self):
        self.stored: dict[int, float] = {}

    def hit(self, i, now):
        return i - 1 in self.stored and self.stored[i - 1] <= now

    def store(self, i, now):
        self.stored[i] = now


def test_a_hit_is_answered_at_once_and_only_after_the_first_answer_is_stored():
    cache = Memory()
    lat, hits = run(at(0.0, 1.0, 10.0), p=plant(theta=1.0), cache=cache)
    assert hits == [False, False, True] and lat[2] == qs.HIT_S
    assert cache.stored == {0: pytest.approx(2.0), 1: pytest.approx(3.0)}


def test_envoys_two_draws_with_replacement_send_a_quarter_to_the_busier_of_two_pods():
    r = qs._Run([], {"small": 2, "mid": 0}, plant(), RNG(1), qs.NoCache())
    a, b = r.pods["small"]
    b.waiting.extend(range(5))
    share = np.mean([r.pick([a, b]) is b for _ in range(20_000)])
    assert share == pytest.approx(0.25, abs=0.015)


@pytest.mark.parametrize("slots", [1, 10_000])    # first come first served; everybody at once
def test_one_pod_agrees_with_the_m_m_1_queue(slots):
    rng, rho, n = RNG(3), 0.6, 20_000
    times = np.cumsum(rng.exponential(2.0 / rho, n))
    requests = [qs.Request(t, "small", s) for t, s in zip(times, rng.exponential(1.0, n))]
    lat, _ = run(requests, p=plant(slots=slots, timeout_s=math.inf))
    assert np.mean(lat) == pytest.approx(2.0 / (1 - rho), rel=0.08)


def test_lognormal_cdf_has_the_mean_it_is_given():
    x = RNG(0).lognormal(math.log(3.0) - 0.125, 0.5, 200_000)
    assert x.mean() == pytest.approx(3.0, rel=0.01)
    assert qs.lognormal_cdf(4.0, 3.0, 0.5) == pytest.approx(float((x <= 4.0).mean()), abs=0.005)
    assert [qs.lognormal_cdf(x, 3.0, s) for x, s in ((0.0, 0.5), (3.0, 0.0), (2.9, 0.0))] == [0, 1, 0]


def stays(slices, tier="small"):
    return {x.t: x.wait_s + x.service_s for x in slices if x.tier == tier}


def test_the_step_form_gives_the_lone_time_at_a_light_load_and_loses_nobody():
    out = qs.fluid({"small": [0.5] * 6, "mid": [0.0] * 6}, {"small": 1, "mid": 1}, plant(theta=0.3))
    assert sum(x.n for x in out) == pytest.approx(3.0)
    steady = [stay for t, stay in stays(out).items() if 10 < t < 45]
    assert len(steady) == 70 and steady == pytest.approx([2.0] * 70, abs=0.3)


def test_the_step_form_remembers_an_overload():
    p = plant(theta=0.0, timeout_s=1e6)            # one pod finishes 5 requests per step
    out = stays(qs.fluid({"small": [15, 0, 0, 1, 1], "mid": [0] * 5}, {"small": 1, "mid": 1}, p))
    assert out[9.75] == pytest.approx(20.0, abs=1.0)         # 15 requests are 30 s of work, 10 s have gone
    assert out[30.25] == pytest.approx(2.0, abs=1.0)         # the queue has been served
    before = stays(qs.fluid({"small": [15, 0, 1, 0, 0], "mid": [0] * 5}, {"small": 1, "mid": 1}, p))
    assert before[20.25] > 9.0                               # two steps after the burst its queue is still there


def test_who_would_wait_past_the_timeout_has_left_the_queue_of_the_step_form():
    counts = {"small": [60] * 12 + [1] * 6, "mid": [0] * 18}
    out = qs.fluid(counts, {"small": 1, "mid": 1}, plant(theta=0.0, timeout_s=30.0))
    assert 29.0 <= max(x.wait_s for x in out) <= 30.0
    assert stays(out)[175.25] == pytest.approx(2.4, abs=0.2)     # 55 s after the overload nothing is left of it


def test_a_request_of_the_step_form_counts_itself_in_the_crowd_it_finds():
    out = stays(qs.fluid({"small": [2.5] * 12, "mid": [0] * 12}, {"small": 1, "mid": 1}, plant(theta=0.0)))
    assert out[60.25] == pytest.approx(2.0 * 1.5, abs=0.02)      # half a request is there: 0.25/s, 2 s each
    two = stays(qs.fluid({"small": [5.0] * 12, "mid": [0] * 12}, {"small": 2, "mid": 1}, plant(theta=0.0)))
    assert two[60.25] == pytest.approx(2.0, abs=0.02)            # one request in two pods: it finds an empty one


def test_a_request_of_the_step_form_waits_for_a_slot_and_is_then_served_in_a_full_pod():
    out = [x for x in qs.fluid({"small": [40, 0, 0], "mid": [0] * 3}, {"small": 1, "mid": 1},
                               plant(theta=0.0, timeout_s=1e6)) if x.t == 9.75]
    assert out[0].wait_s == pytest.approx((39.0 - 4) * 2.0 - 9.75, abs=0.6)     # 39 of 40 came before, 4 in service
    assert out[0].service_s == pytest.approx(4 * 2.0)


def test_the_step_form_agrees_with_the_requests_when_there_are_many():
    p = qs.Plant({"small": qs.Tier(0.2, 0.3, 1, (1.0,)), "mid": qs.Tier(0.2, 0.3, 2, (1.0,))}, -0.2)
    rng, counts = RNG(5), [60, 80, 120, 90, 60, 40]
    pods = {"small": 1, "mid": 1}
    requests = sorted((qs.Request(10 * k + 10 * u, tier, 1.0) for tier in pods for k, n in enumerate(counts)
                       for u in rng.random(n)), key=lambda r: r.t)
    lat, _ = qs.simulate(requests, pods, p, rng)
    out = qs.fluid({t: counts for t in pods}, pods, p, dt=0.1)
    mean = sum(x.n * (x.wait_s + x.service_s) for x in out) / sum(x.n for x in out)
    assert mean == pytest.approx(float(np.mean(lat)), rel=0.15)
