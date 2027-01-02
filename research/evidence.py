"""EVIDENCE.md: every registered claim of programme 2 with what came out of it, read from the score files.

    python research/evidence.py

Claims, numbers and verdicts are the records' own; only the headings and the closing list are written here.
`test_evidence.py` keeps the page current and counts the claims in the raw score files, so that none can be left out.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "research" / "EVIDENCE.md"
REG, LIVE = "research/registration", "testbed/h11"
LEDGER, MASTER = "research/analysis/HYPOTHESIS_LEDGER.md", "research/analysis/RESULTS_MASTER.md"
ANCHORS, QUEUE_NOTES = "docs/PUSH_ANCHORS.md", f"{REG}/QUEUE_NOTES.md"
CARDS, PLANTS = "testbed/gpu/GPU_VALIDATION.md", "testbed/validation_recount/PLANTS.md"
TESTBED = "testbed/validation/VALIDATION_V3.md"
STEPS = {"WP11": ("testbed/validation/VALIDATION.md", "the simulator's step model"),
         "WP11b": ("testbed/validation/VALIDATION_V2.md", "the same, capacity a power of the replicas")}
FORMS = {"batches": "`batches`: every request, batch after batch", "steps": "`steps`: counts per 10 s step",
         "forgets": "`forgets`: `steps`, every step starting empty"}
VERDICT = re.compile(r"^\*\*(\w+)\*\*: median absolute error of attainment (.+?) \(target.*?Spearman (.+?) \(target.*?"
                     r"\)\. (Both targets met|Not validated)\.", re.M)


@dataclass(frozen=True)
class Claim:
    name: str
    words: str
    tested: str
    measured: str
    supported: bool


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.replace("**", "").strip().strip("|").split("|")]


def tables(path: Path) -> list[list[dict[str, str]]]:
    """Every table of a record, its rows by column."""
    found: list[list[dict[str, str]]] = []
    head: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            head = []
        elif not head:
            head = cells(line)
            found.append([])
        elif set(line) - set("|-: "):
            found[-1].append(dict(zip(head, cells(line), strict=True)))
    return found


def table(path: str, *columns: str) -> list[dict[str, str]]:
    """The first table of a record with these columns."""
    return next(t for t in tables(ROOT / path) if t and set(columns) <= set(t[0]))


def simulated(score: str) -> list[Claim]:
    return [Claim(r["#"], r["claim"], r["tested, per workload"], f"{r['mean']} {r['95% CI']}", r["supported"] == "yes")
            for r in table(score, "#", "claim", "mean", "supported")]


def confirmatory(score: str) -> list[Claim]:
    protocol = (ROOT / REG / "PROTOCOL.md").read_text(encoding="utf-8")
    words = dict(re.findall(r"^\| (H[1-4]) \| ([^|]+) \|", protocol, re.M))
    return [Claim(r["Hypothesis"], words[r["Hypothesis"]], r["Test"], r["Estimate"], r["Supported"] == "yes")
            for r in table(score, "Hypothesis", "Supported")]


def live(score: str) -> list[Claim]:
    words = dict(re.findall(r"^- \*\*(H11\w)\*\*: (.+?)\.$", (ROOT / score).read_text(encoding="utf-8"), re.M))
    found = []
    for r in table(score, "claim", "live", "supported"):
        name, tested = r["claim"].split(" ", 1)
        found.append(Claim(name, words[name], tested, f"{r['live']} ({r['95% interval']})", r["supported"] == "yes"))
    for r in table(score, "claim", "rank correlation", "supported"):
        name, tested = r["claim"].split(" ", 1)
        measured = f"rank correlation {r['rank correlation']}; error {r['typical error']}"
        found.append(Claim(name, words[name], tested, measured, r["supported"] == "yes"))
    return found


@dataclass(frozen=True)
class Test:
    name: str
    title: str
    prefix: str
    claims: int
    runs: str
    protocol: str
    score: str
    second: str
    read: Callable[[str], list[Claim]] = simulated
    again: bool = False


TESTS = (
    Test("WP14", "the confirmatory simulation campaign", "H", 4, "2,416", f"{REG}/PROTOCOL.md",
         f"{REG}/confirmatory/score/SCORE.md", f"{REG}/CONFIRMATORY_RECOUNT.md", confirmatory),
    Test("H9", "the same comparison at 16 times the demand, simulated", "H9", 7, "3,000", f"{REG}/PROTOCOL_LOAD.md",
         f"{REG}/load/SCORE.md", f"{REG}/test_load_record.py"),
    Test("H10", "a simulated service that remembers the waiting requests", "H10", 10, "11,200",
         f"{REG}/PROTOCOL_MEMORY.md", f"{REG}/memory/SCORE.md", f"{REG}/test_memory_record.py"),
    Test("H10's check", "its runs again, every request followed by itself", "H10", 10, "8,000",
         f"{REG}/CHECK_REQUESTS.md", f"{REG}/requests/SCORE.md", f"{REG}/test_memory_record.py", again=True),
    Test("H11", "seven ways to scale a live service on Kubernetes", "H11", 10, "504", f"{LIVE}/PROTOCOL_H11.md",
         f"{LIVE}/main/H11.md", "testbed/h11_recount/RECOUNT.md", live),
    Test("H12", "what the sight of the waiting requests is worth, simulated", "H12", 7, "12,000",
         f"{REG}/PROTOCOL_QUEUE.md", f"{REG}/queue/SCORE.md", f"{REG}/test_queue_record.py"),
)


def claims(test: Test) -> list[Claim]:
    return test.read(test.score)


def link(path: str) -> str:
    return f"[{Path(path).name}]({Path(os.path.relpath(ROOT / path, PAGE.parent)).as_posix()})"


def markdown(head: Iterable[str], rows: Iterable[Iterable[str]]) -> list[str]:
    head = list(head)
    return [f"| {' | '.join(head)} |", "|" + "---|" * len(head), *(f"| {' | '.join(r)} |" for r in rows), ""]


def overview() -> list[str]:
    rows = []
    for t in TESTS:
        got = claims(t)
        rows.append((t.name, t.title, t.runs, f"{sum(c.supported for c in got)} of {len(got)}", link(t.protocol),
                     link(t.score), link(t.second)))
    return markdown(("test", "what it is", "runs", "supported", "protocol", "score", "counted again"), rows)


def beside(name: str) -> list[str]:
    """The readings of a record that its tests stand on, without a test of their own."""
    if name == "H9":
        rows = table(f"{REG}/load/SCORE.md", "setting", "arm", "% of J(joint)")
        return ["Each way of control against joint control, in % of joint control's J (no test). `B load` is plant B",
                "at 16 times WP9's demand; `and quality` puts a price on lost answer quality:", "",
                *markdown(("setting", "control", "difference"),
                          ((r["setting"], r["arm"], r["% of J(joint)"]) for r in rows))]
    if name == "H10's check":
        both = table(f"{REG}/requests/SCORE.md", "setting", "arm", "mean J, every request")
        rows = [r for r in both if r["setting"] == "B load"]
        return ["Mean J at 16 times WP9's demand, by H10's step law and with every request followed (no test):", "",
                *markdown(("control", "H10", "every request followed"),
                          ((r["arm"], r["mean J, step law (H10)"], r["mean J, every request"]) for r in rows))]
    if name == "H11":
        rows = table(f"{LIVE}/main/H11.md", "arm", "mean J (USD)", "late requests")
        columns = ("arm", "mean J (USD)", "late requests")
        return ["What each way cost (no test):", "", *markdown(columns, ([r[c] for c in columns] for r in rows))]
    if name == "H12":
        rows = table(f"{REG}/queue/SCORE.md", "J of", "over", "what differs")
        return ["What each difference costs, by the demand as a multiple of WP9's (no test):", "",
                *markdown(rows[0], (r.values() for r in rows))]
    return []


def simulators() -> list[str]:
    rows = []
    for name, (file, words) in STEPS.items():
        r = next(x for x in table(file, "metric", "target met") if x["metric"] == "attainment")
        met = "yes" if r["target met"] == "yes" else "**no**"
        rows.append((name, "the testbed", words, r["median abs. % error"], r["Spearman"], met, link(file)))
    for name, system, file in (("WP11c", "the testbed", TESTBED), ("WP19", "two T4 cards", CARDS)):
        for form, error, rank, said in VERDICT.findall((ROOT / file).read_text(encoding="utf-8")):
            met = "yes" if said.startswith("Both") else "**no**"
            rows.append((name, system, FORMS[form], error, rank, met, link(file)))
    return ["## Simulators against real systems", "",
            "The share of requests that are answered in time, predicted before the runs. The targets: a median error",
            "of at most 25% and a rank correlation of at least 0.8.", "",
            *markdown(("test", "against", "model", "median error", "rank correlation", "both met", "score"), rows)]


def limits() -> list[str]:
    by_name = {c.name: c for t in TESTS if not t.again for c in claims(t)}
    arms = table(TESTS[1].score, "setting", "arm", "% of J(joint)")
    load = {(r["setting"], r["arm"]): r["% of J(joint)"] for r in arms}
    queue = {(r["J of"], r["over"]): r["load 16"] for r in table(TESTS[5].score, "J of", "over")}
    plants = {r["form"]: r["median absolute error of attainment [95%]"] for r in table(PLANTS, "form", "what it is")}
    live_, memory = link(TESTS[4].score), link(TESTS[3].score)
    return [
        "## What these records do not show", "",
        "- That joint control beats KEDA on a live cluster. KEDA cost less:",
        f"  {by_name['H11g'].measured}, H11g in {live_}.",
        "  Supported is only that the two lie within 10% of each other.",
        "- That the sight of the waiting requests pays in the live service:",
        f"  {by_name['H11d'].measured}, H11d in {live_}.",
        "- That forgetting the waiting requests costs the 41% of H10. With a tuned headroom the same planner loses",
        f"  {queue['told', 'sees']} at 16 times the demand ({link(TESTS[5].score)}; {link(QUEUE_NOTES)} says why).",
        f"- That per-knob control ties with joint control at any load. At 16 times the demand it costs"
        f" {load['B load', 'per-knob']}",
        f"  ({link(TESTS[1].score)}), and H10c falls once every request is followed by itself ({memory}).",
        f"- That a planner was tested on GPUs. The test on two T4 cards is one of the queue model, in 20 cells"
        f" ({link(CARDS)}).",
        "- That a registered test validates the plants of H10 and H12. Their errors on those cells,",
        f"  {plants['`H10`']} and {plants['`H12`']}, were worked out after the score ({link(PLANTS)}).",
        "- That everything was on GitHub before its first run. Programme 2's protocols were. Nine of programme 1's 66",
        "  protocols were not, nor were the predictions of the exploratory live tests WP11, WP11b, WP12 and WP17's",
        f"  pilot, which were committed before their first runs and pushed after them ({link(ANCHORS)}).", "",
    ]


def page() -> str:
    first = [c for t in TESTS if not t.again for c in claims(t)]
    failed = [c.name for c in first if not c.supported]
    check = [c.name for t in TESTS if t.again for c in claims(t) if not c.supported]
    lines = [
        "# Programme 2: every registered claim, and what came out", "",
        "Generated by `research/evidence.py`. The claims, the numbers and the verdicts are read from the score files;",
        "a test counts the claims there, so that none can be left out. J is the cost of a run, its lateness and its",
        "unfairness together (in H11: the cores' price and a price per late request); lower is better. Where a claim",
        "has several parts, all have to hold, and the line shows the weakest.", "",
        f"**{len(first)} registered claims, {len(first) - len(failed)} supported.** Not supported:"
        f" {' and '.join(failed)}. A later check of H10 confirms all but {' and '.join(check)}.", "",
        *overview(),
        f"Programme 1's tests are in {link(LEDGER)} and {link(MASTER)}.",
        f"{link(ANCHORS)} says when GitHub received each protocol.", "",
    ]
    for t in TESTS:
        rows = ((c.name, c.words, c.tested, c.measured, "yes" if c.supported else "**no**") for c in claims(t))
        lines += [f"## {t.name}: {t.title}", "",
                  *markdown(("claim", "what it says", "tested", "measured, with its interval", "supported"), rows),
                  *beside(t.name)]
    return "\n".join([*lines, *simulators(), *limits()])


if __name__ == "__main__":
    PAGE.write_text(page(), encoding="utf-8", newline="\n")
    print(PAGE.relative_to(ROOT).as_posix())
