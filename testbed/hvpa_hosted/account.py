"""Does the loss that the per-knob planner logs rank what joint control gains? (programme 2, H11)

Every decision of the per-knob arm (A3) logs two numbers of the box it chose from: its one-step loss, which is the J
that the best pair of the box would have saved, and the interaction index. The account under test says that joint
control gains where that loss is large, and that the index alone does not tell where. A schedule's loss and index are
the means over A3's decisions; a decision whose pair did not fit the node has no loss and is left out of the mean. Its
gain is J(A3) - J(A4), on the same machine and the same demand.

  rank    Spearman's correlation of loss and gain inside the regimes: the ranks are taken within each regime, so a
          difference between regimes cannot make it. p is the share of permutations of the losses within the regimes
          that correlate as much or more;
  better  that correlation minus the index's. p is the share of bootstrap samples of the schedules, drawn within the
          regimes, in which it is not above zero. An index that never varies ranks nothing: the difference is then
          undefined and counts as not above zero.

Holm's correction runs over the two. `--runs` gives the same numbers for the records of any plan.

    python account.py --plan pilot_plan.json --runs pilot_runs
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Mapping, NamedTuple, Sequence

import numpy as np
from scipy import stats

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "hvpa"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import main_score  # noqa: E402
import pilot  # noqa: E402

DRAWS, SEED = 20_000, 20261227
CLAIMS = {"rank": "the loss that the per-knob planner logs ranks the gain of joint control",
          "better": "the loss ranks it better than the interaction index"}


class Row(NamedTuple):
    """One schedule: what A3 logged on it, and what A4 gained."""
    regime: str
    k: int
    loss: float
    index: float
    gain: float
    without_loss: int       # decisions whose pair did not fit the node


def finite_mean(values: Sequence[float | None]) -> float:
    known = [v for v in values if v is not None and math.isfinite(v)]
    return sum(known) / len(known) if known else math.nan


def logged(plan: Mapping, runs: Path) -> list[Row]:
    """Every schedule of the plan that has both runs."""
    out = []
    for r in plan["regimes"]:
        for sc in r["schedules"]:
            per_knob, joint = (main_score.record(runs, r["width"], r["sigma"], sc["k"], arm) for arm in ("A3", "A4"))
            if per_knob is None or joint is None:
                continue
            losses = [d.get("loss") for d in per_knob["decisions"]]
            out.append(Row(f"w{r['width']} s{r['sigma']}", sc["k"], finite_mean(losses),
                           finite_mean([d.get("index") for d in per_knob["decisions"]]),
                           pilot.j_live(per_knob) - pilot.j_live(joint),
                           sum(v is None or not math.isfinite(v) for v in losses)))
    return out


def ranks(values: np.ndarray, regime: np.ndarray) -> np.ndarray:
    """Average ranks within each regime along the last axis, around zero and on one scale whatever a regime's size."""
    out = np.empty(values.shape)
    for r in np.unique(regime):
        own = regime == r
        out[..., own] = stats.rankdata(values[..., own], axis=-1) / (own.sum() + 1) - 0.5
    return out


def correlation(x: np.ndarray, y: np.ndarray, regime: np.ndarray) -> np.ndarray:
    a, b = ranks(x, regime), ranks(y, regime)
    with np.errstate(invalid="ignore"):          # nan where one of the two never varies
        return (a * b).sum(-1) / np.sqrt((a * a).sum(-1) * (b * b).sum(-1))


def permutation_p(x: np.ndarray, y: np.ndarray, regime: np.ndarray, rng: np.random.Generator, draws: int) -> float:
    a, b = ranks(x, regime), ranks(y, regime)
    total = np.zeros(draws)
    for r in np.unique(regime):
        own = regime == r
        total += rng.permuted(np.tile(a[own], (draws, 1)), axis=1) @ b[own]
    return float((1 + np.sum(total >= a @ b - 1e-12)) / (draws + 1))


def resampled(regime: np.ndarray, rng: np.random.Generator, draws: int) -> np.ndarray:
    """Bootstrap samples of the schedules, drawn within the regimes: one row of positions per sample."""
    pick = np.empty((draws, len(regime)), dtype=int)
    for r in np.unique(regime):
        own = np.flatnonzero(regime == r)
        pick[:, own] = rng.choice(own, (draws, len(own)))
    return pick


def interval(values: np.ndarray) -> list[float]:
    return [float(v) for v in np.percentile(values, (2.5, 97.5))]


def tests(rows: Sequence[Row], alpha: float, draws: int = DRAWS) -> dict[str, dict]:
    regime = np.array([r.regime for r in rows])
    loss, index, gain = (np.array([getattr(r, name) for r in rows]) for name in ("loss", "index", "gain"))
    rng = np.random.default_rng(SEED)
    p_rank = permutation_p(loss, gain, regime, rng, draws)
    pick = resampled(regime, rng, draws)
    of_loss, of_index = (correlation(v[pick], gain[pick], regime) for v in (loss, index))
    rho, rho_index = (float(correlation(v, gain, regime)) for v in (loss, index))
    found = {"rank": {"value": rho, "ci95": interval(of_loss), "p": p_rank},
             "better": {"value": rho - rho_index, "ci95": interval(of_loss - of_index),
                        "p": float((1 + np.sum(~(of_loss > of_index))) / (draws + 1))}}
    adjusted = main_score.stats.holm({name: t["p"] for name, t in found.items()}, list(found))
    return {name: {"claim": CLAIMS[name], "schedules": len(rows), **t, "p_holm": adjusted[name],
                   "supported": adjusted[name] < alpha} for name, t in found.items()}


def table(found: Mapping[str, Mapping]) -> list[str]:
    def between(low: float, high: float) -> str:
        return f"[{low:+.2f}, {high:+.2f}]" if math.isfinite(low) else "none"
    L = ["| claim | schedules | value | 95% interval | p | Holm p | supported |", "|---|---:|---:|---|---:|---:|---|"]
    return L + [f"| {t['claim']} | {t['schedules']} | {t['value']:+.2f} | {between(*t['ci95'])} | {t['p']:.2g} | "
                f"{t['p_holm']:.2g} | {'yes' if t['supported'] else 'no'} |" for t in found.values()]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", type=Path, required=True)
    ap.add_argument("--runs", type=Path, required=True)
    args = ap.parse_args(argv)
    rows = logged(json.loads(args.plan.read_text(encoding="utf-8")), args.runs)
    print("\n".join(table(tests(rows, alpha=0.05))))
    print(f"{sum(r.without_loss for r in rows)} decisions had no loss: their pair did not fit the node")
    return 0


if __name__ == "__main__":
    sys.exit(main())
