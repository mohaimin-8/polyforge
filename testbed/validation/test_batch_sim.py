"""The batch-by-batch simulation against cases that can be worked out by hand, and against its own closed form."""

from __future__ import annotations

import dataclasses
import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import batch_fit as bf  # noqa: E402
import batch_sim as bs  # noqa: E402

COSTS = {"small": bs.Costs(bf.line_steps(0.07, 0.04, 4), 0.035, -0.2, 1),
         "mid": bs.Costs((0.13, 0.22, 0.31, 0.30), 0.04, -0.1, 2)}          # four answers sooner done than three
QUIET = bs.Host(COSTS, 0.0)


def run(asks, pods=None, host=QUIET, seed=0, cache=None):
    return bs.simulate(asks, pods or {"small": 1, "mid": 1}, host, np.random.default_rng(seed), cache)


def test_a_request_alone_takes_its_prompt_and_a_batch_per_token():
    latency, hits = run([bs.Ask(5.0, "small", 100, 48)])
    assert latency == [pytest.approx(48 * 0.11 + 3.5 - 0.2)] and hits == [False]
    assert latency[0] == pytest.approx(bf.mean_request_s(dataclasses.asdict(COSTS["small"]), 100, 48))


def test_two_answers_share_the_base_of_every_batch():
    latency, _ = run([bs.Ask(0.0, "small", 40, 10), bs.Ask(0.0, "small", 40, 10)])
    first = 0.07 + 0.04 + 1.2                                   # the first prompt is read alone
    then = first + 0.07 + 2 * 0.04 + 1.2                        # the second one's batch, beside the first's answer
    assert latency[0] == pytest.approx(then + 8 * 0.15)         # nine tokens beside the other answer, one before it
    assert latency[1] == pytest.approx(latency[0] + 0.11)       # its last token has a batch of its own


def test_a_batch_takes_the_time_that_was_measured_for_its_number_of_answers():
    asks = [bs.Ask(0.0, "mid", 0, 30) for _ in range(4)]                 # no prompt to speak of: nothing is read
    three, four = (max(run(asks[:n], {"mid": 1})[0]) for n in (3, 4))
    assert three == pytest.approx(0.13 + 29 * 0.31 + 0.22) and four == pytest.approx(0.13 + 29 * 0.30 + 0.31)
    assert four < three


def test_a_long_prompt_holds_up_its_own_pod_only():
    asks = [bs.Ask(0.0, "small", 40, 10), bs.Ask(0.5, "small", 640, 1)]
    held, _ = run(asks, {"small": 1})
    apart, _ = run([asks[0], bs.Ask(0.5, "mid", 640, 1)])
    alone, _ = run(asks[:1])
    assert apart[0] == pytest.approx(alone[0]) and held[0] > alone[0] + 640 * 0.035 - 0.5


def test_busy_cores_of_other_pods_slow_a_pod():
    host = bs.Host(COSTS, -0.1)
    alone, _ = run([bs.Ask(0.0, "small", 100, 48)], host=host)
    beside, _ = run([bs.Ask(0.0, "small", 100, 48), bs.Ask(0.0, "mid", 900, 48)], host=host)
    assert beside[0] == pytest.approx(alone[0] * math.exp(0.2))         # the mid pod is busy for longer


def test_a_fifth_request_waits_for_a_slot_and_the_first_come_is_served_first():
    asks = [bs.Ask(0.01 * i, "small", 40, 20 + i) for i in range(6)]
    latency, _ = run(asks, {"small": 1})
    ends = [a.t + x for a, x in zip(asks, latency)]
    assert ends[:4] == sorted(ends[:4]) and min(ends[4:]) > ends[1] and ends[4] < ends[5]


def test_who_waits_too_long_leaves_and_costs_nothing_if_never_served():
    host = bs.Host(COSTS, 0.0, slots=1, timeout_s=10.0)
    asks = [bs.Ask(0.0, "small", 240, 100), bs.Ask(1.0, "small", 900, 48), bs.Ask(5.0, "small", 40, 10)]
    latency, _ = run(asks, {"small": 1}, host)
    assert latency[0] == math.inf and latency[1] == math.inf
    first_batch = 0.11 + 240 * 0.035 - 0.2                      # ends at 8.31; then one token per batch of 0.11 s
    dropped = first_batch + math.ceil((10.0 - first_batch) / 0.11) * 0.11
    started = 0.11 + 900 * 0.035 - 0.2                          # the second got the slot before it left at 11 s
    assert latency[2] == math.inf and dropped + started > 15.0
    short = [asks[0], bs.Ask(0.0, "small", 900, 48), asks[2]]   # it leaves together with the first, never served
    latency, _ = run(short, {"small": 1}, host)
    assert latency[2] == pytest.approx(dropped - 5.0 + 10 * 0.11 + 1.2)


def test_the_proxy_prefers_the_pod_with_fewer_requests():
    asks = [bs.Ask(0.001 * i, "small", 40, 48) for i in range(8)]
    means = [np.mean(run(asks, {"small": n}, seed=3)[0]) for n in (1, 2, 4)]
    assert means[0] > means[1] > means[2]


def test_the_cache_answers_before_any_pod_and_learns_every_answer():
    class Second:
        stored: list = []

        def hit(self, i, now):
            return i == 1

        def store(self, i, now):
            self.stored.append((i, now))
    cache = Second()
    latency, hits = run([bs.Ask(0.0, "small", 40, 2), bs.Ask(0.1, "small", 40, 2)], cache=cache)
    assert hits == [False, True] and latency[1] == bs.HIT_S and cache.stored == [(0, latency[0])]


@pytest.mark.parametrize("tier, in_service", [("small", 4), ("mid", 4), ("small", 2)])
def test_a_full_pod_works_at_the_rate_of_the_closed_form_that_the_fit_uses(tier, in_service):
    rng = np.random.default_rng(1)
    asks = [bs.Ask(0.0, tier, int(p), int(a)) for p, a in zip(rng.integers(33, 200, 600), rng.integers(10, 49, 600))]
    host = bs.Host(COSTS, 0.0, slots=in_service, timeout_s=math.inf)
    latency, _ = run(asks, {tier: 1}, host)
    need = bf.mean_request_s(dataclasses.asdict(COSTS[tier]), np.mean([x.prompt for x in asks]),
                             np.mean([x.answer for x in asks]), in_service)
    assert max(latency) / len(asks) == pytest.approx(need, rel=0.01)


def test_a_run_repeats_with_its_seed():
    asks = [bs.Ask(float(t), "small", 60, 20) for t in range(30)]
    assert run(asks, {"small": 3}, seed=5) == run(asks, {"small": 3}, seed=5)
