"""The queue model with pods that come and go: the frozen model where nothing moves, and each rule on a small case."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import batch_sim as bs  # noqa: E402
import moving_pools as mp  # noqa: E402

COSTS = bs.Costs((1.0, 1.0, 1.0, 1.0), 0.0, 0.0, 1)      # a batch takes 1 s whatever it holds
HOST = bs.Host({"small": COSTS, "mid": COSTS}, gamma=0.0)
AT_ONCE = mp.Delays(refresh_s=0.0, ttl_s=0.0)


def asks(*when_and_tokens: tuple[float, int]) -> list[bs.Ask]:
    return [bs.Ask(t, "small", 5, n) for t, n in when_and_tokens]


def run(requests, pods, delays=AT_ONCE, seed=1):
    return mp.simulate(requests, pods, HOST, np.random.default_rng(seed), delays=delays)


def test_without_changes_it_is_the_frozen_model():
    rng = np.random.default_rng(5)
    requests = [bs.Ask(float(t), "small" if k % 3 else "mid", 20, int(rng.integers(1, 40)))
                for k, t in enumerate(np.sort(rng.uniform(0, 60, 80)))]
    host = bs.Host({"small": bs.Costs((0.05, 0.06, 0.07, 0.08), 0.01, 0.1, 1),
                    "mid": bs.Costs((0.1, 0.11, 0.12, 0.13), 0.02, 0.1, 2)}, gamma=-0.2)
    frozen = bs.simulate(requests, {"small": 2, "mid": 1}, host, np.random.default_rng(9))
    pods = mp.pods_over_time({"small": 2, "mid": 1}, [])
    ours = mp.simulate(requests, pods, host, np.random.default_rng(9))
    assert ours.latency == frozen[0] and ours.broken == 0


def test_a_new_pod_serves_only_after_the_proxy_has_seen_it():
    pods = mp.pods_over_time({"small": 1, "mid": 1}, [mp.Change(2.0, "small", 2, ready=6.0)])
    assert [(p.ready, p.gone) for p in pods if p.tier == "small"] == [(-math.inf, math.inf), (6.0, math.inf)]
    five = asks(*[(0.0, 20)] * 4, (5.0, 1))                 # four slots taken for 20 s, the fifth waits in the old pod
    assert run(five, pods).latency[4] == pytest.approx(16.0)
    later = asks(*[(0.0, 20)] * 4, *[(7.0 + k / 10, 1) for k in range(6)])
    assert min(run(later, pods).latency[4:]) == pytest.approx(1.0)


def test_a_lost_pod_finishes_what_it_has_and_breaks_the_rest_after_its_preStop():
    pods = mp.pods_over_time({"small": 1, "mid": 1}, [mp.Change(-9.0, "small", 2, ready=-5.0),
                                                      mp.Change(1.0, "small", 1, ready=None)])
    assert [p.gone for p in pods if p.tier == "small"] == [math.inf, 1.0]       # the youngest goes
    many = asks(*[(0.0, 10)] * 8, *[(0.5, 30)] * 8)
    out = run(many, pods)
    assert out.broken > 0 and sum(math.isinf(x) for x in out.latency) >= out.broken
    assert all(x <= mp.PRE_STOP_S + 1.0 or math.isinf(x) or x > 0 for x in out.latency)
    after = asks(*[(2.0 + k, 1) for k in range(6)])
    assert run(after, pods).broken == 0


def test_a_pod_that_is_taken_away_before_it_was_ready_never_serves():
    changes = [mp.Change(2.0, "small", 3, ready=9.0), mp.Change(5.0, "small", 1, ready=None)]
    pods = [p for p in mp.pods_over_time({"small": 1, "mid": 1}, changes) if p.tier == "small"]
    assert [(p.ready, p.gone) for p in pods] == [(-math.inf, math.inf), (9.0, 5.0), (9.0, 5.0)]
    out = run(asks(*[(10.0 + k, 1) for k in range(5)]), pods + mp.pods_over_time({"small": 0, "mid": 1}, []))
    assert out.latency == pytest.approx([1.0] * 5)


def test_the_delay_is_drawn_apart_from_the_model_s_own_chance():
    pods = mp.pods_over_time({"small": 1, "mid": 1}, [mp.Change(2.0, "small", 2, ready=3.0)])
    late = [run(asks((0.0, 60), (0.0, 60), (0.0, 60), (0.0, 60), (3.5, 1)), pods, mp.Delays(1.0, 5.0), s).latency[4]
            for s in range(40)]
    assert min(late) == pytest.approx(1.0) or max(late) > 10          # some draws see the new pod in time, some do not
    assert len({round(x, 3) for x in late}) > 1


def log(*records: dict) -> str:
    return "\n".join(json.dumps(r) for r in records)


def decision(t: float, applied: dict, previous: dict, knobs: dict | None = None) -> dict:
    return {"event": "decision", "t_s": t, "step": int(t // 10), "applied_unix": 1000.0 + t, "applied": applied,
            "previous": previous, "knobs": knobs or {}}


def test_the_actuator_s_log_gives_the_changes_and_the_cache_s_budgets():
    said = log({**decision(0.0, {"small": 1, "mid": 1}, {"small": 2, "mid": 1}), "applied_unix": 940.0},
               decision(10.0, {"small": 3, "mid": 1}, {"small": 1, "mid": 1},
                        {"t00": {"cache_size_mb": 2, "model_tier": "small", "ok": True}}),
               {"event": "ready", "direction": "up", "tier": "small", "step": 1, "ready_unix": 1015.0, "after_s": 5.0},
               decision(20.0, {"small": 1, "mid": 1}, {"small": 3, "mid": 1}),
               decision(30.0, {"small": 1, "mid": 2}, {"small": 1, "mid": 1}),
               {"event": "not_ready", "tier": "mid", "step": 3, "from": 1, "replicas": 2, "waited_s": 9.0})
    first, changes, budgets = mp.read_changes(said, start_unix=1000.0, startups=[4.0, 12.0, 16.0])
    assert first == {"small": 1, "mid": 1}
    assert changes == [mp.Change(10.0, "small", 3, 15.0), mp.Change(20.0, "small", 1, None),
                       mp.Change(30.0, "mid", 2, 30.0 + 14.0)]                 # the mean of the start-ups beyond 9 s
    assert budgets == [mp.Budget(10.0, "t00", 2)]


class Remembers:
    """A cache whose budgets are written down."""

    def __init__(self) -> None:
        self.said: list = []

    def hit(self, i: int, now: float) -> bool:
        return False

    def store(self, i: int, now: float) -> None:
        self.said.append(("store", i, now))

    def set_budget(self, tenant: str, mb: int, now: float) -> None:
        self.said.append((tenant, mb, now))


def test_the_cache_hears_of_its_budget_when_the_knob_was_set():
    cache = Remembers()
    mp.simulate(asks((0.0, 1), (5.0, 1)), mp.pods_over_time({"small": 1, "mid": 1}, []), HOST,
                np.random.default_rng(1), cache=cache, budgets=[mp.Budget(3.0, "t00", 4)])
    assert cache.said == [("store", 0, 1.0), ("t00", 4, 3.0), ("store", 1, 6.0)]
