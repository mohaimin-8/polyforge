"""The costs of a model server's batches, from a calibration's loops alone (programme 2, WP11c).

With k requests in service and every slot of the loop taken, a pod needs for one request (batch_sim.py)

    prompt_fixed + per_prompt x its prompt's tokens + (base / k + per_answer) x its answer's tokens

  alone    k = 1: the line through the requests that ran one at a time (queue_fit.lone_line). Its intercept is
           prompt_fixed, its slopes are per_prompt and base + per_answer.
  shared   which share of base + per_answer is per_answer, that is how much each further answer adds to a batch,
           shows in the loops with several requests in service. One share per tier and one gamma for all, least
           squares on the logarithm of what the pods got done, all loops with equal weight.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

START = 0.35             # where the search for a share begins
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

    def batch_seconds(self, share: float) -> float:
        return self.prompts + self.answers * (share + (1.0 - share) / self.in_service)


def solve(loops: Sequence[Loop]) -> tuple[dict[str, float], float, np.ndarray, np.ndarray]:
    """(share per tier, gamma, residuals of the log speed, the Jacobian there) by Gauss-Newton."""
    tiers = sorted({x.tier for x in loops})
    beta = np.array([START] * len(tiers) + [0.0])
    others = np.array([float(x.others) for x in loops])
    for _ in range(ROUNDS):
        done = np.array([x.batch_seconds(beta[tiers.index(x.tier)]) for x in loops])
        left = np.log(done) - beta[-1] * others
        slope = np.array([x.answers * (1.0 - 1.0 / x.in_service) for x in loops]) / done
        jac = np.column_stack([*(np.where([x.tier == t for x in loops], slope, 0.0) for t in tiers), -others])
        step = np.linalg.lstsq(jac, -left, rcond=None)[0]
        beta = beta + step
        if np.abs(step).max() < SMALL_STEP:
            break
    return dict(zip(tiers, beta[:-1].tolist())), float(beta[-1]), left, jac


def fit(loops: Sequence[Loop]) -> dict:
    """Shares and gamma with their standard errors, and every loop beside the law."""
    shares, gamma, left, jac = solve(loops)
    if out := {t: s for t, s in shares.items() if not 0.0 < s <= 1.0}:
        raise ValueError(f"no share of a batch's time: {out}")
    freedom = len(loops) - jac.shape[1]
    if freedom < 1:
        raise ValueError("too few loops for the law")
    variance = float(left @ left) / freedom
    errors = np.sqrt(np.diag(np.linalg.inv(jac.T @ jac)) * variance)
    rows = [{"point": x.point, "tier": x.tier, "in_service": x.in_service, "others": x.others,
             "speed": x.batch_seconds(shares[x.tier]), "fitted": float(np.exp(gamma * x.others))} for x in loops]
    return {"share": shares, "gamma": gamma, "residual_sd": float(np.sqrt(variance)),
            "standard_errors": dict(zip([*shares, "gamma"], errors.tolist())), "loops": rows}


def costs(line: Sequence[float], share: float, cores: int) -> dict[str, float]:
    """batch_sim.Costs, as a mapping, of a lone line (intercept, per prompt token, per answer token) and a share."""
    fixed, per_prompt, per_answer = (float(x) for x in line)
    return {"base_s": per_answer * (1.0 - share), "per_answer_s": per_answer * share, "per_prompt_s": per_prompt,
            "prompt_fixed_s": fixed, "cores": cores}


def mean_request_s(c: Mapping[str, float], prompt: float, answer: float, in_service: float = 1) -> float:
    """What a pod needs for a request of these lengths with `in_service` like it at a time."""
    return (c["prompt_fixed_s"] + c["per_prompt_s"] * prompt
            + (c["base_s"] / in_service + c["per_answer_s"]) * answer)
