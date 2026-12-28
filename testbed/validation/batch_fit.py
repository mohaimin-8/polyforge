"""The costs of a model server's batches, from a calibration's loops alone (programme 2, WP11c).

With k requests in service and every slot of the loop taken, a pod needs for one request (batch_sim.py)

    prompt_fixed + per_prompt x its prompt's tokens + step(k) / k x its answer's tokens

  alone    k = 1: the line through the requests that ran one at a time (queue_fit.lone_line). Its intercept is
           prompt_fixed, its slopes are per_prompt and step(1).
  shared   step(k) as a multiple of step(1), for every other k that a loop kept in service, and one gamma for all:
           least squares on the logarithm of what the pods got done, all loops with equal weight. A k that no loop
           kept is put on the straight line between its neighbours.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from queue_sim import SLOTS

START = 0.35             # where the search begins: every further answer adds this much of a lone batch
ROUNDS = 100
SMALL_STEP = 1e-10
DIGITS = 12              # significant digits of a fitted number that are kept: the last ones differ between machines


def rounded(tree: Any) -> Any:
    """The same tree of mappings and lists, its floats to DIGITS significant digits."""
    if isinstance(tree, float):
        return float(f"{tree:.{DIGITS}g}")
    if isinstance(tree, Mapping):
        return {k: rounded(v) for k, v in tree.items()}
    if isinstance(tree, (list, tuple)):
        return [rounded(v) for v in tree]
    return tree


@dataclass(frozen=True)
class Loop:
    """What the requests that one tier served in a loop's window need with the host to themselves, in seconds per
    second of the window and pod."""
    point: str
    tier: str
    in_service: int          # requests in service in each of its pods
    others: int              # cores that other pods keep busy
    prompts: float           # their prompts
    answers: float           # their answers, each token by itself

    def batch_seconds(self, step: float) -> float:
        """With batches that take `step` times one of a single answer."""
        return self.prompts + self.answers * step / self.in_service


def solve(loops: Sequence[Loop], kinds: Sequence[tuple[str, int]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(the step of every kind and gamma, residuals of the log speed, the Jacobian there) by Gauss-Newton."""
    column = np.array([kinds.index((x.tier, x.in_service)) for x in loops])
    beta = np.array([1.0 + START * (k - 1) for _, k in kinds] + [0.0])
    others = np.array([float(x.others) for x in loops])
    for _ in range(ROUNDS):
        done = np.array([x.batch_seconds(beta[j]) for x, j in zip(loops, column)])
        left = np.log(done) - beta[-1] * others
        jac = np.zeros((len(loops), len(beta)))
        jac[np.arange(len(loops)), column] = [x.answers / x.in_service for x in loops] / done
        jac[:, -1] = -others
        step = np.linalg.lstsq(jac, -left, rcond=None)[0]
        beta = beta + step
        if np.abs(step).max() < SMALL_STEP:
            break
    return beta, left, jac


def fit(loops: Sequence[Loop]) -> dict:
    """Steps and gamma with their standard errors, and every loop beside the law."""
    kinds = sorted({(x.tier, x.in_service) for x in loops})
    freedom = len(loops) - len(kinds) - 1
    if freedom < 1:
        raise ValueError("too few loops for the law")
    beta, left, jac = solve(loops, kinds)
    steps, gamma = dict(zip(kinds, beta[:-1].tolist())), float(beta[-1])
    if out := {f"{t} x{k}": s for (t, k), s in steps.items() if not 0.0 < s <= k}:
        raise ValueError(f"no time of a batch, against a lone one: {out}")
    variance = float(left @ left) / freedom
    errors = np.sqrt(np.diag(np.linalg.inv(jac.T @ jac)) * variance).tolist()
    rows = [{"point": x.point, "tier": x.tier, "in_service": x.in_service, "others": x.others,
             "speed": x.batch_seconds(steps[x.tier, x.in_service]), "fitted": float(np.exp(gamma * x.others))}
            for x in loops]

    def by_tier(values: Sequence[float]) -> dict[str, dict[str, float]]:
        return {t: {str(k): v for (own, k), v in zip(kinds, values) if own == t} for t in sorted({t for t, _ in kinds})}
    return {"steps": by_tier(beta[:-1].tolist()), "gamma": gamma, "residual_sd": float(np.sqrt(variance)),
            "standard_errors": {"steps": by_tier(errors[:-1]), "gamma": errors[-1]}, "loops": rows}


def costs(line: Sequence[float], steps: Mapping[str, float], cores: int) -> dict[str, Any]:
    """batch_sim.Costs, as a mapping, of a lone line (intercept, per prompt token, per answer token) and a tier's
    measured steps."""
    fixed, per_prompt, per_answer = (float(x) for x in line)
    known = {1: 1.0, **{int(k): s for k, s in steps.items()}}
    at = np.interp(range(1, SLOTS + 1), sorted(known), [known[k] for k in sorted(known)])
    return {"steps_s": [per_answer * float(s) for s in at], "per_prompt_s": per_prompt, "prompt_fixed_s": fixed,
            "cores": cores}


def line_steps(base_s: float, per_answer_s: float, slots: int) -> tuple[float, ...]:
    """The steps of a server whose batches do lie on a line."""
    return tuple(base_s + per_answer_s * k for k in range(1, slots + 1))


def mean_request_s(c: Mapping[str, Any], prompt: float, answer: float, in_service: int = 1) -> float:
    """What a pod needs for a request of these lengths with `in_service` like it at a time."""
    return c["prompt_fixed_s"] + c["per_prompt_s"] * prompt + c["steps_s"][in_service - 1] / in_service * answer
