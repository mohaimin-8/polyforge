"""When did GitHub receive each protocol, by GitHub's own clock, and had its first run begun by then?

A commit's time comes from the author's computer. GitHub logs every push with its own time
(https://github.com/mohaimin-8/polyforge/activity, or `gh api --paginate repos/mohaimin-8/polyforge/activity`), and
docs/push-log-2027-01-02.csv.gz is that log as it stood on that day. The history was rewritten on 2026-09-17, 2026-11-01
and 2026-11-17 (docs/COMMIT_MAP.md), so a commit that the log names is looked up through the three maps.

    python scripts/push_anchors.py --build    # the table docs/push-anchors.csv; needs the run databases (Zenodo)
    python scripts/push_anchors.py            # the page docs/PUSH_ANCHORS.md from the table

Exits nonzero if a protocol reached GitHub after its first run and is not disclosed below.
"""

from __future__ import annotations

import csv
import gzip
import json
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import astuple, dataclass, fields
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DOCS, ANALYSIS, RESULTS = REPO / "docs", REPO / "research" / "analysis", REPO / "eval" / "results"
LOG = DOCS / "push-log-2027-01-02.csv.gz"
TABLE, PAGE = DOCS / "push-anchors.csv", DOCS / "PUSH_ANCHORS.md"
MAPS = ("commit-map.txt", "commit-map-2026-11-01.txt", "commit-map-2026-11-17.txt")

# All branches, and no side branch left out: git drops those on which none of several files changed in the end.
EVERYWHERE = ("--all", "--full-history")

# Programme 2: the file with the public random round that a campaign's seeds come from; no run is older than it.
DRAWS = {
    "research/registration/PROTOCOL.md": "research/registration/confirmatory/draw/draw.json",
    "research/registration/PROTOCOL_LOAD.md": "research/registration/LOAD_DRAW.json",
    "research/registration/PROTOCOL_MEMORY.md": "research/registration/MEMORY_DRAW.json",
    "research/registration/PROTOCOL_QUEUE.md": "research/registration/QUEUE_DRAW.json",
    "testbed/gpu/PROTOCOL_GPU.md": "testbed/gpu/draw.json",
    "testbed/h11/PROTOCOL_H11.md": "testbed/h11/draw.json",
    "testbed/validation/PROTOCOL_V3.md": "testbed/validation/draw_v3.json",
}
STARTED = {"research/registration/CHECK_REQUESTS.md": ("2027-01-01T15:36:55Z", "GitHub's run 53159833737")}
NOT_RUN = {"research/registration/PROTOCOL_H8.md"}
SOAKS = {f"research/analysis/PREREG_LIVE_SOAK_V{v}.md": f"eval/results/live_soak_attempt{n}_evidence/observer.csv"
         for v, n in ((3, 5), (4, 6), (5, 7), (6, 8), (7, 9), (8, 10))}

# The live tests without a protocol of their own: the file that fixed what was expected, and the records of the runs.
PREDICTIONS = {
    "testbed/validation/predictions.json": ("WP11", "testbed/validation/runs/**/run*.json"),
    "testbed/validation/predictions_v2.json": ("WP11b", "testbed/validation/runs_v2/**/run*.json"),
    "testbed/wp12/plans.json": ("WP12", "testbed/wp12/runs/**/run*.json"),
    "research/hvpa/predictions.json": ("WP17's pilot", "testbed/hvpa/pilot_runs/**/*.json"),
    "testbed/validation/predictions_v3.json": ("WP11c", "testbed/validation/runs_v3/**/run*.json"),
}

LATE = {
    "PREREG_EVICTION_PARITY": "committed 37 minutes after its first run; disclosed since 2026-09-26",
    "PREREG_ORDER_PERMUTATION": "committed 4 minutes after its first run; disclosed since 2026-09-26",
    "PREREG_V2": "committed 2 hours before; its text says committed, not pushed. Found in this log on 2027-01-02",
    "PREREG_TIER_RATIO_V2": "committed 3 minutes before; its text says that it was pushed before any run, and by"
                            " GitHub's clock it was not. Found in this log on 2027-01-02",
    "PREREG_REVIEWER_FOLLOWUP": "committed 9 seconds before; disclosed since 2026-11-09",
    "PREREG_TRACE_AUDITED": "committed 2 minutes before; disclosed since 2026-11-09",
    "PREREG_CACHE_SENSITIVITY": "committed 7 seconds before; disclosed since 2026-11-09",
    "PREREG_SHED_ACCOUNTING": "committed 13 seconds before; disclosed since 2026-11-09",
    "PREREG_BUDGET_MATCHED": "committed 57 seconds before; disclosed since 2026-11-09",
}


@dataclass(frozen=True)
class Push:
    time: str
    kind: str
    branch: str
    after: str


@dataclass(frozen=True)
class Row:
    path: str
    text: str       # git's number of the registered text
    committed: str  # by the author's clock
    github: str     # by GitHub's clock
    branch: str
    pushed: str     # the commit that the push ended with, as the log names it
    runs: str       # when the first run began, or a time no run can be older than; empty if it was not recorded
    source: str

    @property
    def name(self) -> str:
        return Path(self.path).stem

    @property
    def is_protocol(self) -> bool:
        return self.path not in PREDICTIONS

    @property
    def is_late(self) -> bool:
        return bool(self.runs) and self.runs <= self.github


def git(*args: str) -> str:
    run = subprocess.run(("git", *args), cwd=REPO, capture_output=True, text=True, encoding="utf-8", check=True)
    return run.stdout.strip()


def read_log(path: Path = LOG) -> list[Push]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as lines:
        return [Push(r["timestamp"], r["kind"], r["branch"], r["after"]) for r in csv.DictReader(lines)]


def read_maps() -> list[dict[str, str]]:
    return [dict(line.split() for line in (DOCS / name).read_text(encoding="utf-8").splitlines()
                 if line and not line.startswith("#")) for name in MAPS]


def today(commit: str, maps: Iterable[dict[str, str]]) -> str:
    for step in maps:
        commit = step.get(commit, commit)
    return commit


def history() -> dict[str, list[str]]:
    return {c: p for c, *p in (line.split() for line in git("log", "--all", "--format=%H %P").splitlines())}


def received(log: Iterable[Push], parents: dict[str, list[str]], maps: list[dict[str, str]]) -> dict[str, Push]:
    """For every commit, the first push after which a branch on GitHub held it."""
    first: dict[str, Push] = {}
    for push in sorted(log, key=lambda p: p.time):
        commit = push.after if push.after in parents else today(push.after, maps)
        todo = [commit] if push.kind != "branch_deletion" and commit in parents else []
        while todo:
            commit = todo.pop()
            if commit not in first:
                first[commit] = push
                todo += parents.get(commit, [])
    return first


def utc(stamp: datetime) -> str:
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def versions(paths: Iterable[str], *refs: str) -> dict[str, list[tuple[str, str, str]]]:
    """Every version of the files in the history, newest first: the commit, its time, git's number of the text."""
    found: dict[str, list[tuple[str, str, str]]] = {path: [] for path in paths}
    commit = when = ""
    for line in git("log", *refs, "--no-renames", "--raw", "--abbrev=40", "--format=%H %cI", "--", *found).splitlines():
        if line.startswith(":"):
            entry, path = line.split("\t")
            if not entry.endswith("D"):
                found[path].append((commit, when, entry.split()[3]))
        elif line:
            commit, when = line.split()
    return found


def registered(path: str, versions_: list[tuple[str, str, str]]) -> tuple[str, str]:
    """The text that counts, and when it was committed: programme 1's first version (amendments follow in the open),
    and programme 2's as it is today, which is the one that carries the time stamps."""
    _, when, text = versions_[-1 if "/analysis/" in path else 0]
    return text, utc(datetime.fromisoformat(when))


def anchor(text: str, versions_: list[tuple[str, str, str]], first: dict[str, Push]) -> Push:
    """The first push that brought exactly this text, on whatever branch."""
    return min((first[c] for c, _, t in versions_ if t == text and c in first), key=lambda p: p.time)


def protocols() -> list[str]:
    programme1 = sorted(p.relative_to(REPO).as_posix() for p in ANALYSIS.glob("PREREG_*.md"))
    return programme1 + sorted([*DRAWS, *STARTED, *NOT_RUN])


def first_live_run(pattern: str) -> str:
    """The earliest start that a test's own run records name."""
    times = (re.search(r'"start_unix": ([\d.]+)', p.read_text(encoding="utf-8")) for p in REPO.glob(pattern))
    return utc(datetime.fromtimestamp(min(float(t[1]) for t in times if t), timezone.utc))


def first_runs() -> dict[str, tuple[str, str]]:
    """Programme 1's protocols with the first run of any of their campaigns, from the timing gate's own sources."""
    import check_prereg_timing as timing

    exports, found = timing._committed_exports(), {}
    for name, stem, db in timing.campaigns():
        run, due = timing.first_run(name, db, exports), timing.draw_due(stem)
        if run is not None:
            hours, _ = timing.host_offset_hours(run[1], RESULTS / f"{name}_evidence")
            when = (utc((run[0] - timedelta(hours=hours)).replace(tzinfo=timezone.utc)), f"first run of {name}")
        elif due is not None:
            when = (utc(due), "the random round of its seeds")
        else:
            continue
        path = f"research/analysis/{stem}.md"
        found[path] = min(found.get(path, when), when)
    return found


def begun(path: str, runs: dict[str, tuple[str, str]]) -> tuple[str, str]:
    if path in DRAWS:
        draw = json.loads((REPO / DRAWS[path]).read_text(encoding="utf-8"))
        return draw["round_due_utc"], "the random round of its seeds"
    if path in PREDICTIONS:
        return first_live_run(PREDICTIONS[path][1]), f"first run of {PREDICTIONS[path][0]}"
    if path in SOAKS:
        times = re.findall(r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ", (REPO / SOAKS[path]).read_text(encoding="utf-8"))
        return min(times), "first line of its observer"
    return STARTED.get(path) or runs.get(path) or ("", "never run" if path in NOT_RUN else "not recorded")


def build() -> list[Row]:
    paths = [*protocols(), *PREDICTIONS]
    first, runs, rows = received(read_log(), history(), read_maps()), first_runs(), []
    here, everywhere = versions(paths), versions(paths, *EVERYWHERE)
    for path in paths:
        text, committed = registered(path, here[path])
        push = anchor(text, everywhere[path], first)
        rows.append(Row(path, text, committed, push.time, push.branch, push.after, *begun(path, runs)))
    return rows


def write_table(rows: list[Row]) -> None:
    with TABLE.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow([f.name for f in fields(Row)])
        writer.writerows(astuple(r) for r in rows)


def read_table() -> list[Row]:
    with TABLE.open(encoding="utf-8", newline="") as lines:
        return [Row(**r) for r in csv.DictReader(lines)]


def problems(rows: list[Row], disclosed: dict[str, str]) -> list[str]:
    late = {r.name for r in rows if r.is_late and r.is_protocol}
    return ([f"{n} reached GitHub after its first run and is not disclosed" for n in sorted(late - set(disclosed))]
            + [f"{n} is disclosed as late, and is not" for n in sorted(set(disclosed) - late)])


def minutes(start: str, end: str) -> float:
    begin, stop = (datetime.fromisoformat(t.replace("Z", "+00:00")) for t in (start, end))
    return (stop - begin).total_seconds() / 60


def span(value: float) -> str:
    size = abs(value)
    return (f"{value * 60:+.0f} s" if size < 2 else f"{value:+.0f} min" if size < 120
            else f"{value / 60:+.1f} h" if size < 2880 else f"{value / 1440:+.1f} days")


def head(rows: list[Row], good: int, late: int) -> list[str]:
    log, one = read_log(), sum("/analysis/" in r.path for r in rows)
    begin, end = min(p.time for p in log), max(p.time for p in log)
    open_ = [r for r in rows if not r.runs]
    slowest = 60 * max(minutes(r.committed, r.github) for r in open_ if r.source != "never run")
    return [
        "# When GitHub received each protocol", "",
        "Generated by `scripts/push_anchors.py` from `push-anchors.csv`. A commit's time comes from the author's",
        "computer; the times here are GitHub's. GitHub logs every push to this repository, and anyone can read the log",
        "([activity page](https://github.com/mohaimin-8/polyforge/activity)). `push-log-2027-01-02.csv.gz` is a copy",
        f"of it: {len(log)} entries from {begin} to {end}.",
        "A protocol counts as received with the first push that brought exactly its registered text, on whatever",
        "branch: for programme 1 the first version (amendments follow in the history), for programme 2 the text of",
        "today, which carries the time stamps. Numbers of commits from before the three rewrites of the history are",
        "looked up in the maps that `COMMIT_MAP.md` describes.", "",
        f"- **{len(rows)} protocols**: {one} of programme 1 and {len(rows) - one} of programme 2.",
        f"- For {good + late} of them it is recorded when the first run began, or from when on it could begin.",
        f"  **{good} were on GitHub before that; {late} were not** (first table).",
        f"- For the other {len(open_)} no such time is recorded (one of them was never run). GitHub received each",
        f"  within {slowest:.0f} seconds of its commit.", "",
        "Until 2026-09-17 the repository was private: a push before that date proves when GitHub had the text, not",
        "that others could read it.", "",
    ]


def live(rows: list[Row]) -> list[str]:
    """The predictions of the live tests that had no protocol of their own."""
    late = [PREDICTIONS[r.path][0] for r in rows if r.is_late]
    return [
        "## Predictions of the live tests without a protocol of their own", "",
        "These tests are exploratory. What was expected was committed before each of them. By GitHub's clock the files",
        f"of {', '.join(late[:-1])} and {late[-1]} arrived only after the first run, with the push of",
        "2026-11-17, so their order rests on times that the author controls.", "",
        "| test | file | committed | on GitHub | first run | on GitHub before |", "|---|---|---|---|---|---|",
        *(f"| {PREDICTIONS[r.path][0]} | `{r.path}` | {r.committed} | {r.github} | {r.runs} | "
          f"{'**no**' if r.is_late else 'yes'} |" for r in rows), "",
    ]


def page(everything: list[Row]) -> str:
    rows, predictions = ([r for r in everything if r.is_protocol is kind] for kind in (True, False))
    late = sorted((r for r in rows if r.is_late), key=lambda r: r.committed)
    good = sorted((r for r in rows if r.runs and not r.is_late), key=lambda r: r.github)
    open_ = sorted((r for r in rows if not r.runs), key=lambda r: r.github)
    lines = [
        *head(rows, len(good), len(late)),
        f"## Not on GitHub before the first run: {len(late)}", "",
        "| protocol | committed | on GitHub | first run | what is said of it |", "|---|---|---|---|---|",
        *(f"| `{r.name}` | {r.committed} | {r.github} | {r.runs} | {LATE.get(r.name, '**not disclosed**')} |"
          for r in late), "",
        "For these the order of text and run rests on times that the author controls, or is the wrong way round.", "",
        "## On GitHub before the first run", "",
        "| protocol | on GitHub | the first run, after that | known from |", "|---|---|---:|---|",
        *(f"| `{r.name}` | {r.github} | {span(minutes(r.github, r.runs))} | {r.source} |" for r in good), "",
        "## Begin of the runs not recorded", "",
        "| protocol | committed | on GitHub | |", "|---|---|---|---|",
        *(f"| `{r.name}` | {r.committed} | {r.github} | {r.source} |" for r in open_), "",
        *live(predictions),
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if "--build" in argv:
        write_table(build())
    rows = read_table()
    late = sum(r.is_late for r in rows if r.is_protocol)
    PAGE.write_text(page(rows), encoding="utf-8", newline="\n")
    found = problems(rows, LATE)
    print(f"{len(rows) - len(PREDICTIONS)} protocols, {late} reached GitHub after their first run", *found, sep="\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
