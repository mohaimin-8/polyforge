"""PROTOCOL_QUEUE.md (H12): the tests queue_design.json fixes, on queue/runs.csv.gz -> queue/SCORE.md.

The tests are made and decided as H9's and H10's (load_score.py, memory_score.py): one-sided t tests over the workloads
of weighted sums of the arms' J, a claim that needs several sums standing on the weakest of them, Holm's correction over
every test the design lists. The tables under the tests test nothing.

Before the protocol, `--explored` applies the same tests to the runs on WP9's held-out workloads, which have been looked
at, and says what power they would have on the design's number of new ones -> EXPLORED.md beside those runs.

    python queue_score.py
    python queue_score.py --explored queue/explored
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Mapping, NamedTuple

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis")]
import memory_score as h10s  # noqa: E402
import queue_campaign as campaign  # noqa: E402

h9, tables = h10s.h9, h10s.tables
UNSEEN, TOLD, FRESH, AHEAD, SEES = campaign.queue_sight.ARMS
STATIC = campaign.h10.STATIC
NAMES = {UNSEEN: "unseen", TOLD: "told", FRESH: "fresh", AHEAD: "ahead", SEES: "sees", STATIC: "best fixed plan"}
tables.LABEL = {**tables.LABEL, **NAMES}        # H9's table of the tests uses it
SCORE, EXPLORED = "SCORE.md", "EXPLORED.md"


class Pair(NamedTuple):
    """Two arms, and what lies between them."""
    more: str
    less: str
    what: str


PAIRS = (Pair(AHEAD, SEES, "not being told the queue, with the plant's law"),
         Pair(UNSEEN, TOLD, "not being told the queue, with the registered law"),
         Pair(TOLD, SEES, "the registered law instead of the plant's, told the queue (H10's two planners)"),
         Pair(UNSEEN, AHEAD, "the registered law instead of the plant's, not told the queue"),
         Pair(AHEAD, TOLD, "the plant's law without the queue, instead of the queue with the registered law"),
         Pair(FRESH, AHEAD, "not carrying on what one step ahead leaves to the next"),
         Pair(STATIC, SEES, "never moving"))


def loads_of(runs: pd.DataFrame) -> list[str]:
    return list(dict.fromkeys(runs.setting))


def loads_in(test: Mapping) -> str:
    """The loads that a test is about, as the table names them."""
    return ", ".join(f"`{name}`" for name in dict.fromkeys(s for contrast in test["contrasts"] for s in contrast))


def test_table(results: Mapping[str, Mapping]) -> list[str]:
    """H9's table of the tests, which knows two settings only, with every load named."""
    head, rule, *rows = h9.test_table(results)[:-1]
    named = [row.replace(f"| {h9.setting_of(r)} |", f"| {loads_in(r)} |", 1) for row, r in zip(rows, results.values())]
    return [head, rule, *named, ""]


def worth(runs: pd.DataFrame, pair: Pair) -> pd.DataFrame:
    """Per load: J(more) minus J(less) over the workloads with WP9's bootstrap interval, in % of J(less)."""
    out = []
    for setting in loads_of(runs):
        by = runs[runs.setting == setting].pivot(index="workload", columns="arm", values="J")
        apart, base = by[pair.more] - by[pair.less], by[pair.less].mean()
        low, high = tables.protocol.bootstrap_ci(apart.to_numpy())
        out.append({"setting": setting, **{k: 100 * x / base for k, x in
                                           (("percent", apart.mean()), ("low", low), ("high", high))},
                    "worse": int((apart > 0).sum()), "workloads": len(apart)})
    return pd.DataFrame(out).set_index("setting")


def mean_table(runs: pd.DataFrame) -> list[str]:
    means = runs.pivot_table(index="setting", columns="arm", values="J", sort=False)
    L = ["| mean J | " + " | ".join(NAMES.values()) + " |", "|---|" + "---:|" * len(NAMES)]
    return [*L, *(f"| {s} | " + " | ".join(f"{means.loc[s, arm]:.4f}" for arm in NAMES) + " |"
                  for s in loads_of(runs)), ""]


def worth_table(runs: pd.DataFrame) -> list[str]:
    loads = loads_of(runs)
    L = ["| J of | over | what differs | " + " | ".join(loads) + " |", "|---|---|---|" + "---:|" * len(loads)]
    for pair in PAIRS:
        by = worth(runs, pair)
        cells = (f"{r.percent:+.1f}% [{r.low:+.1f}, {r.high:+.1f}]" for r in by.loc[loads].itertuples())
        L.append(f"| {NAMES[pair.more]} | {NAMES[pair.less]} | {pair.what} | {' | '.join(cells)} |")
    return [*L, ""]


def plant_table(runs: pd.DataFrame) -> list[str]:
    """What waited and what the planners did about it, a row per load and planner."""
    of = runs[runs.arm != STATIC].groupby(["setting", "arm"], sort=False)[
        ["waits", "queue", "refused", "several", "turned"]].mean()
    L = ["| load | planner | steps after which something waits | waiting, over a step's arrivals | steps refused | "
         "steps with several replicas | plans that the other sight would change |", "|---|---|" + "---:|" * 5]
    for (setting, arm), r in of.iterrows():
        turned = "—" if pd.isna(r.turned) else f"{100 * r.turned:.1f}%"
        L.append(f"| {setting} | {NAMES[arm]} | {100 * r.waits:.1f}% | {100 * r.queue:.1f}% | {100 * r.refused:.1f}% | "
                 f"{100 * r.several:.1f}% | {turned} |")
    return [*L, ""]


def headroom_table(design: Mapping) -> list[str]:
    planners = [arm for arm in NAMES if arm != STATIC]
    L = ["| tuned headroom | " + " | ".join(NAMES[a] for a in planners) + " |", "|---|" + "---:|" * len(planners)]
    return [*L, *(f"| {s} | " + " | ".join(f"{of['arms'][a]['headroom']:.2f}" for a in planners) + " |"
                  for s, of in design["settings"].items()), ""]


def where(runs: pd.DataFrame) -> pd.DataFrame:
    """Per load: Spearman's correlation over the workloads of what `ahead` loses to `sees`, in % of J(sees), with how
    often the sight turned a plan of `sees` and with how often something waited there."""
    out = {}
    for setting in loads_of(runs):
        of = runs[runs.setting == setting].set_index(["arm", "workload"])
        sees, ahead = of.loc[SEES], of.loc[AHEAD]
        loss = (ahead.J / sees.J - 1.0).reindex(sees.index)
        out[setting] = {k: loss.corr(sees[k], method="spearman") for k in ("turned", "waits")}
    return pd.DataFrame.from_dict(out, orient="index")


def where_table(runs: pd.DataFrame) -> list[str]:
    def said(x: float) -> str:
        return "—" if pd.isna(x) else f"{x:+.2f}"
    return ["| load | with the plans turned | with the steps after which something waits |", "|---|---:|---:|",
            *(f"| {s} | {said(r.turned)} | {said(r.waits)} |" for s, r in where(runs).iterrows()), ""]


def readings(runs: pd.DataFrame, design: Mapping) -> list[str]:
    done = h9.complete(runs)
    return ["## Readings (no test)", "",
            f"Over the {done.workload.nunique()} workloads in which no run failed. The planners differ in the law by "
            "which they work out how late a candidate's requests would be, and in what they are told of the requests "
            "that wait:", "",
            "| planner | law | a candidate is judged by |", "|---|---|---|",
            "| unseen | the registered model's | the forecast demand, every step by itself |",
            "| told | the registered model's | demand and queue, as if the queue came again, every step by itself |",
            "| fresh | the plant's | the forecast demand, every step by itself and from an empty line |",
            "| ahead | the plant's | the steps ahead in one go, from an empty line |",
            "| sees | the plant's | the steps ahead in one go, from the line as it stands |", "",
            *mean_table(done), "What each difference costs, in % of the second's J, with WP9's bootstrap intervals "
            "over the workloads:", "", *worth_table(done),
            "The headroom that the tuning chose: the times the expected demand for which a planner works out the "
            "lateness.", "", *headroom_table(design),
            "What waited, and what the planners did, in % of the tenant-steps. The last column asks `sees` what it "
            "would have planned without the sight of the queue, and `ahead` what it would have planned with it:", "",
            *plant_table(done),
            "Spearman's correlation over the workloads of what `ahead` loses to `sees`, in % of J(sees), with two "
            "things that happened to `sees`:", "", *where_table(done)]


def report(runs: pd.DataFrame, design: Mapping, draw: Mapping) -> str:
    return "\n".join([
        "# H12: what a planner loses that does not see the waiting requests", "",
        "Written by `research/registration/queue_score.py` from `queue/runs.csv.gz`. The protocol is "
        "`research/registration/PROTOCOL_QUEUE.md`; this file only applies it.", "",
        f"Seeds: drand round {draw['round']:,}, due {draw['round_due_utc']}, the first at least half an hour after "
        f"the protocol was public ({draw['t0']}, commit `{draw['commit'][:7]}`). {h10s.opening(runs)}", "",
        "## Tests", "", f"One-sided t tests over the workloads, Holm's correction over the {len(design['tests'])}, "
        f"alpha {design['alpha']:g}. The claims are the protocol's.", "",
        *test_table(h9.score(runs, design)), *readings(runs, design)])


def explored(runs: pd.DataFrame, design: Mapping) -> str:
    n, strictest = int(design["workloads"]), design["alpha"] / len(design["tests"])
    powers = [f"| {name} | {h10s.weakest_power(test, runs, n, strictest):.2f} |"
              for name, test in design["tests"].items()]
    return "\n".join([
        "# H12 before its protocol: the same tests on workloads that have been looked at", "",
        "Written by `research/registration/queue_score.py --explored`. The runs are those of the design's arms on "
        "WP9's 120 held-out workloads with WP9's own demand, on the plant that follows every request. They can "
        f"suggest, not confirm. {h10s.opening(runs)}", "",
        *test_table(h9.score(runs, design)),
        f"The power on {n} workloads if mean and spread are those seen here, at Holm's strictest threshold "
        f"({strictest:.4f}); for a claim with several sums the smallest:", "",
        "| # | power |", "|---|---:|", *powers, "", *readings(runs, design)])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--explored", type=Path, help="the folder of the runs made before the protocol")
    args = ap.parse_args(argv)
    design = campaign.load_design()
    if args.explored:
        out, runs = args.explored, h9.read_runs(args.explored)
        h9.check_coverage(runs, campaign.h10.explored_jobs(design))
        (out / EXPLORED).write_text(explored(runs, design), encoding="utf-8", newline="\n")
        return 0
    draw = campaign.h9.small_draw.load(campaign.PROTOCOL, campaign.DRAW)
    runs, master = h9.read_runs(campaign.OUT), draw["master_seed"]
    workloads = campaign.draw_workloads(master, int(design["workloads"]))
    h9.check_coverage(runs, campaign.h9.jobs(master, design, workloads))
    (campaign.OUT / SCORE).write_text(report(runs, design, draw), encoding="utf-8", newline="\n")
    for name, r in h9.score(runs, design).items():
        print(f"{name}: {'supported' if r['supported'] else 'not supported'}, {r['claim']}: mean {r['mean']:+.4f}, "
              f"Holm p {r['p_holm']:.2g}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
