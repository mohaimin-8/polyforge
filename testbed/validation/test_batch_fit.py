"""The batch costs come back from loops that were made with known ones."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import batch_fit as bf  # noqa: E402

SHARE, GAMMA = {"small": 0.37, "mid": 0.55}, -0.11
POINTS = [("small", k, 0) for k in (2, 3, 4)] + [("mid", k, 0) for k in (2, 3, 4)] + [
    ("small", 4, 1), ("small", 4, 2), ("small", 4, 4), ("mid", 4, 1), ("mid", 4, 3)]


def loops(noise: float = 0.0) -> list[bf.Loop]:
    """Per second and pod, the prompts' and the answers' lone seconds of loops that run at the law's speed."""
    rng, out = np.random.default_rng(2), []
    for tier, k, others in POINTS:
        prompts, answers = 0.4 + 0.1 * rng.random(), 0.6 + 0.1 * rng.random()
        need = prompts + answers * (SHARE[tier] + (1 - SHARE[tier]) / k)
        rate = math.exp(GAMMA * others + noise * rng.standard_normal()) / need
        out.append(bf.Loop(f"{tier}{k}{others}", tier, k, others, prompts * rate, answers * rate))
    return out


def test_the_fit_recovers_shares_and_gamma():
    p = bf.fit(loops())
    assert p["share"] == pytest.approx(SHARE, abs=1e-8) and p["gamma"] == pytest.approx(GAMMA, abs=1e-8)
    assert p["residual_sd"] < 1e-8 and len(p["loops"]) == len(POINTS)


def test_noise_shows_in_the_errors_and_the_table():
    p = bf.fit(loops(0.03))
    assert 0.01 < p["residual_sd"] < 0.06 and set(p["standard_errors"]) == {"small", "mid", "gamma"}
    assert abs(p["gamma"] - GAMMA) < 4 * p["standard_errors"]["gamma"]
    for x in p["loops"]:
        assert x["fitted"] == pytest.approx(math.exp(p["gamma"] * x["others"])) and 0.8 < x["speed"] / x["fitted"] < 1.2


def test_a_law_that_has_no_meaning_or_too_few_loops_is_refused():
    worse = [bf.Loop("a", "small", k, 0, 0.1, 0.5) for k in (2, 3, 4)]       # a full pod slower than one request
    with pytest.raises(ValueError, match="no share"):
        bf.fit([*worse, bf.Loop("b", "small", 4, 1, 0.1, 0.5)])
    with pytest.raises(ValueError, match="too few"):
        bf.fit(loops()[:1] + loops()[6:7])


def test_the_costs_give_back_the_lone_line_and_the_shared_time():
    c = bf.costs((-0.2, 0.035, 0.11), 0.4, 1)
    assert bf.mean_request_s(c, 100, 40) == pytest.approx(-0.2 + 3.5 + 4.4)
    assert bf.mean_request_s(c, 100, 40, 4) == pytest.approx(-0.2 + 3.5 + 4.4 * (0.4 + 0.6 / 4))
    assert c["cores"] == 1 and c["base_s"] + c["per_answer_s"] == pytest.approx(0.11)


def test_rounding_keeps_the_shape_and_twelve_digits():
    tree = {"a": [1 / 3, 2], "b": {"c": "x", "d": np.float64(2 / 3)}, "e": True}
    assert batch_fit.rounded(tree) == {"a": [0.333333333333, 2], "b": {"c": "x", "d": 0.666666666667}, "e": True}
