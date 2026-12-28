"""The sample size of H11: made-up campaigns are judged by the registered scorer's rules."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import h11_power as hp  # noqa: E402
import h11_score as hs  # noqa: E402
import seven_arms as sa  # noqa: E402

CELLS, MADE, ARMS = 18, 16, len(sa.ARMS)
EFFECT = np.log([1.0, 1.0, 1.10, 1.4, 1.0, 1.15, 1.25])       # joint, forgets, order, apart, keda, keda_vpa, fixed


def made_up(noise: float, bias: float = 0.0) -> hp.Known:
    rng = np.random.default_rng(8)
    holds = rng.normal(-1.9, 0.3, (CELLS, MADE, 1)) + EFFECT
    return hp.Known(holds, holds + rng.normal(0.0, 0.3, holds.shape), rng.normal(bias, noise, (18, ARMS)))


def test_the_p_values_are_the_scorers():
    live = hp.campaigns(made_up(0.1), 2, 3, False, np.random.default_rng(1))[0]
    p = hp.p_values(live)
    of = pd.DataFrame([{"number": n, "arm": arm, "J": np.exp(live[1, n, a])}
                       for n in range(live.shape[1]) for a, arm in enumerate(sa.ARMS)])
    found = hs.verdicts(of)
    assert set(found) == set(p) and all(p[name][1] == pytest.approx(found[name]["p"]) for name in p)


def test_a_campaign_has_every_cell_equally_often_and_no_schedule_twice():
    k = made_up(0.0)
    numbers = np.arange(CELLS * MADE, dtype=float).reshape(CELLS, MADE, 1) * np.ones(ARMS)
    live, holds, _ = hp.campaigns(k._replace(holds=numbers), 3, 5, True, np.random.default_rng(1))
    assert live.shape == (5, 54, ARMS) and np.allclose(live, holds)
    for one in holds[:, :, 0]:
        assert len(set(one)) == 54 and (np.bincount((one // MADE).astype(int)) == 3).all()


def test_power_grows_with_the_effect_and_with_the_schedules():
    k = made_up(0.12)
    few, many = (hp.power(k, copies, True, count=300, twins=10) for copies in (2, 5))
    assert few["H11a"] > 0.95 and few["H11d"] < 0.10                # a large effect and none
    assert many["H11c"] >= few["H11c"] and many["H11h"] > 0.9
    assert many["H11i"] > 0.5 and many["H11j"] > 0.5


def test_a_belief_says_what_is_true(tmp_path):
    k = made_up(0.05, bias=0.2)
    apart, joint = k.errors.mean(axis=0)[[sa.ARMS.index("apart"), sa.ARMS.index("joint")]]
    assert hp.effects(k, True)["H11a"] == pytest.approx(np.log(1.4))
    assert hp.effects(k, False)["H11a"] == pytest.approx(np.log(1.4) + apart - joint)
    found = {(centred, copies): hp.power(k, copies, centred, count=50, twins=3)
             for centred in hp.BELIEFS.values() for copies in hp.COPIES}
    text = hp.report(k, found)
    assert all(f"| {CELLS * c} |" in text for c in hp.COPIES) and "nan" not in text
