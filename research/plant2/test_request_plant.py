"""H10's plant with every request followed by itself: each rule on a small case, the program that WP11c validated on
the same requests, and the step law as its limit."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "comparators"), str(HERE.parents[1] / "testbed" / "validation")]
import batch_sim  # noqa: E402
import memory_plant as mp  # noqa: E402
import memory_planner  # noqa: E402
import arms  # noqa: E402
import model  # noqa: E402
import request_plant as rp  # noqa: E402
import simulate  # noqa: E402
import tune  # noqa: E402
from harness import sim_backend  # noqa: E402

LAW = mp.Service(l0_s=2.0, theta=0.5)
LAWS = {"small": LAW, "mid": mp.Service(4.0, 0.5), "large": mp.Service(8.0, 0.5)}
NEVER = 1e9


def line(target_s: float = NEVER, reading: float = 1.0) -> rp.RequestLine:
    out = rp.RequestLine(LAWS, reading)
    out.targets.append(target_s)
    return out


def asked(*requests: tuple[float, float]) -> list[rp.Arrival]:
    """Requests with a moment and a size, their picks drawn."""
    picks = np.random.default_rng(1).uniform(size=(len(requests), 2)).tolist()
    return [(*r, *p) for r, p in zip(requests, picks)]


def served(*requests: tuple[float, float], replicas: int = 1, until: float = 10.0,
           reading: float = 1.0) -> rp.RequestLine:
    """Requests (moment, size) sent to a pool of the small tier in one step."""
    out = line(reading=reading)
    out.step(asked(*requests), replicas, "small", until)
    out.finish_all()
    return out


READ = rp.reading_s(LAW)                                    # of a request of mean size


def answer_s(k: int) -> float:
    """What the answer of a request of mean size takes with k in service while nobody's prompt is read."""
    return LAW.time_s(k) - k * READ


def test_a_lone_request_takes_its_size_times_the_lone_time():
    assert served((1.0, 1.0), (7.0, 0.5)).latency == pytest.approx([2.0, 1.0])


@pytest.mark.parametrize("k", (1, 2, 7, 32, mp.SLOTS))
def test_a_replica_kept_at_any_number_of_requests_is_as_fast_as_on_h10_s_plant(k):
    assert served(*[(0.0, 1.0)] * k).latency == pytest.approx([LAW.time_s(k)] * k)


def test_no_answer_advances_faster_in_a_crowd_than_alone_and_in_a_full_replica_as_fast():
    assert all(answer_s(k) >= answer_s(1) - 1e-12 for k in range(1, mp.SLOTS + 1))
    assert answer_s(mp.SLOTS) == pytest.approx(answer_s(1))


def test_a_new_prompt_holds_up_the_answers_of_its_replica():
    first, second = served((0.0, 1.0), (1.0, 1.0)).latency
    before = (1.0 - READ) / answer_s(1)                     # of the first answer, when the second request comes
    together = (1.0 - before) * answer_s(2)
    assert first == pytest.approx(1.0 + READ + together)
    assert second == pytest.approx(READ + together + before * answer_s(1))
    waits = served((0.0, 1.0), (1.0, 40.0)).latency[0]      # a long prompt holds up more
    assert waits == pytest.approx(first + 39 * READ)


def test_without_reading_the_requests_share_the_speed_evenly():
    first, second = served((0.0, 1.0), (1.0, 1.0), reading=0.0).latency
    alone, together = 1.0, 2.0 * math.sqrt(2)               # half of the first is done when the second comes
    assert first == pytest.approx(alone + 0.5 * together)
    assert second == pytest.approx(0.5 * together + 0.5 * 2.0)


def test_who_finds_the_slots_taken_waits_for_the_first_to_leave():
    many = served(*[(0.0, 1.0)] * mp.SLOTS, (0.1, 0.001))
    assert many.latency[:-1] == pytest.approx([LAW.time_s(mp.SLOTS)] * mp.SLOTS, abs=0.001)
    assert many.latency[-1] == pytest.approx(LAW.time_s(mp.SLOTS) - 0.1 + 0.001 * LAW.l0_s)


def test_a_request_leaves_after_the_time_out_and_makes_room():
    out = served((0.0, 100.0), (3.0, 1.0))
    assert out.latency[0] == math.inf
    assert out.latency[1] == pytest.approx(100.0 * READ - 3.0 + READ + answer_s(2))
    assert not out.home and out.waiting == 0


class Picks:
    """What the validated program draws its picks from: the plant's own, in the order of the arrivals."""

    def __init__(self, coming: list[rp.Arrival]) -> None:
        self.next = iter([x for _, _, *two in coming for x in two])

    def integers(self, n: int) -> int:
        return int(next(self.next) * n)


TIERS_B = {"small": mp.Service(1.5513, 0.9834), "mid": mp.Service(2.3102, 0.8354), "large": mp.Service(3.1715, 0.8097)}


@pytest.mark.parametrize("busy", (0.6, 1.1))
@pytest.mark.parametrize("tier, tokens, seconds, near", (("small", 48, 120.0, 0.015), ("mid", 48, 120.0, 0.015),
                                                         ("large", 48, 120.0, 0.015), ("mid", 4800, 40.0, 0.0003)))
def test_it_serves_as_the_program_does_that_wp11c_validated(tier, busy, tokens, seconds, near):
    """batch_sim.py works batch after batch; an answer has `tokens` tokens on average, 48 in the measurement behind
    H10's plant. This plant is its limit for answers of many tokens. Three servers with H10's constants."""
    law, fine = TIERS_B[tier], 10_000
    n = round(busy * law.rate(3 * mp.SLOTS, 3) * seconds)
    rng = np.random.default_rng(5)
    coming = [tuple(x) for x in np.column_stack([np.sort(rng.uniform(0.0, seconds, n)),
                                                 rng.lognormal(-0.089, 0.4224, n), rng.uniform(size=(n, 2))]).tolist()]
    ours = rp.RequestLine(TIERS_B)
    ours.targets.append(NEVER)
    ours.step(coming, 3, tier, seconds)
    ours.finish_all()

    read = rp.reading_s(law)
    steps = tuple((law.time_s(k) - k * read) / tokens for k in range(1, mp.SLOTS + 1))
    host = batch_sim.Host({tier: batch_sim.Costs(steps, read / fine, 0.0, 1)}, gamma=0.0, slots=mp.SLOTS,
                          timeout_s=mp.TIMEOUT_S)
    asks = [batch_sim.Ask(t, tier, round(x * fine), max(1, round(x * tokens))) for t, x, *_ in coming]
    theirs, _ = batch_sim.simulate(asks, {tier: 3}, host, Picks(coming))

    ours_s, theirs_s = np.array(ours.latency), np.array(theirs)
    assert np.isfinite(ours_s).all() and np.isfinite(theirs_s).all()
    assert abs(ours_s.mean() / theirs_s.mean() - 1.0) < near
    for target_s in (2.5, 6.25, 20.0):                      # H10's three classes
        assert abs((ours_s <= target_s).mean() - (theirs_s <= target_s).mean()) < 0.02


def test_a_replica_that_goes_finishes_what_it_serves_and_hands_on_what_waits():
    out = line()
    out.step(asked(*[(0.0, 1.0)] * (2 * mp.SLOTS + 40)), 2, "small", 10.0)
    assert out.waiting >= 40 and out.inside == 2 * mp.SLOTS + 40
    out.step([], 1, "small", 20.0)
    assert out.inside < 2 * mp.SLOTS + 40
    out.finish_all()
    assert all(math.isfinite(x) for x in out.latency) and out.waiting == 0


def test_a_pool_that_changes_its_tier_serves_new_requests_by_the_new_law():
    out = line()
    out.step(asked((9.0, 1.0)), 1, "small", 10.0)
    out.step(asked((11.0, 1.0)), 1, "mid", 20.0)
    out.finish_all()
    assert out.latency == pytest.approx([2.0, 4.0])


def test_the_counts_of_every_half_second_are_those_of_the_requests():
    out = line()
    out.step(asked((0.6, 1.0), (1.2, 1.0)), 1, "small", 10.0)
    assert len(out.came) == mp.PER_STEP + 1 and out.replicas == [1] * mp.PER_STEP
    assert out.came[1:4] == [0, 1, 2] and out.left[-1] == 2 and out.inside == 0


LOAD = 16.0


@pytest.fixture
def plant_b():
    """Plant B's constants in force, sixteen real requests counted as one, as in H10's `B load`."""
    form, economy = tune.plant_bundle("B")
    sim_backend._apply_economy(tuple(dict(economy).items()))
    sim_backend._apply_model_form(tuple({k: v / LOAD if k == "replica_capacity_wu" else v
                                         for k, v in dict(form).items()}.items()))
    yield
    model.set_economy()
    model.set_model_form()


def shares(plant: mp.MemoryPlant, rate: float, replicas: int, steps: int = 40) -> np.ndarray:
    state = model.TenantState(replicas=replicas, cache_mb=0, tier="small")
    for _ in range(steps):
        plant.evaluate(model.TenantConfig("a", "premium"), state, model.Demand(rps={mp.KIND: rate}))
    return plant.late_shares(plant.lines["a"])


def test_every_arm_meets_the_same_requests(plant_b):
    few, many = (rp.RequestPlant(LOAD, seed=7) for _ in range(2))
    shares(few, 3.0, 1, 3), shares(many, 3.0, 4, 3)
    assert [s.offered for s in few.lines["a"].steps] == [s.offered for s in many.lines["a"].steps] == [480] * 3
    assert few.lines["a"].born == many.lines["a"].born and few.lines["a"].size == many.lines["a"].size


@pytest.mark.parametrize("busy, near", ((0.5, 0.03), (1.3, 0.08)))
def test_with_many_requests_it_comes_near_to_the_step_law(plant_b, busy, near):
    rate = busy * mp.services(LOAD)["small"].rate(4 * mp.SLOTS, 4) / LOAD
    ours, steps = (shares(plant, rate, 4) for plant in (rp.RequestPlant(LOAD, seed=3), mp.MemoryPlant(LOAD)))
    assert abs(ours[5:].mean() - steps[5:].mean()) < near


def test_a_tenant_that_is_refused_keeps_only_its_cache(plant_b):
    plant, state = rp.RequestPlant(LOAD, seed=1), model.TenantState(replicas=1, cache_mb=512, tier="none")
    for _ in range(20):
        plant.evaluate(model.TenantConfig("a", "premium"), state, model.Demand(rps={mp.KIND: 5.0}))
    assert plant.late_shares(plant.lines["a"]).mean() == pytest.approx(1.0 - model.hit_rate(512), abs=0.05)


def test_a_step_whose_requests_all_hit_the_cache_still_tells_the_planners_what_waits(plant_b):
    plant, state = rp.RequestPlant(LOAD, seed=1), model.TenantState(replicas=1, cache_mb=4096, tier="small")
    config, lone = model.TenantConfig("a", "premium"), model.Demand(rps={mp.KIND: 1.0 / (mp.STEP_S * LOAD)})
    plant.evaluate(config, state, model.Demand(rps={mp.KIND: 60.0}))
    line = plant.lines["a"]
    for _ in range(10):
        plant.evaluate(config, state, lone)
        if line.hits[-1] == 1:                      # the step's only request is a hit
            break
    missing = 1.0 - model.hit_rate(4096)
    assert line.waiting > 0 and line.hits[-1] == line.steps[-1].offered == 1
    assert plant.seen({"a": lone})["a"].rps[mp.KIND] == pytest.approx(
        lone.rps[mp.KIND] + line.waiting / (LOAD * mp.STEP_S * missing))


@pytest.fixture(scope="module")
def one_run():
    args = tune.parse_args(["--plant", "B", "--mix", "own", "--budget", "enforced", "--steps", "12"])
    return tune.build_runs(args, ["pop000"])["pop000"]


@pytest.mark.parametrize("arm", ("rules", "joint_memory"))
def test_an_arm_of_h10_runs_on_it_and_leaves_nothing_behind(one_run, arm):
    memory_planner.register()
    params = arms.sample_configs("joint" if arm == "joint_memory" else arm, 1, 0)[0]
    with mp.installed():
        steps = arms.execute(arm, params, one_run)["metrics"]
    with rp.installed():
        ours, again = (arms.execute(arm, params, one_run)["metrics"] for _ in range(2))
    assert ours == again and 0.0 <= ours["mean_violation"] <= 1.0
    assert abs(ours["mean_violation"] - steps["mean_violation"]) < 0.2
    assert mp.MemoryPlant.running is None and simulate.evaluate_step is model.evaluate_step
