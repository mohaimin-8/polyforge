"""The programme-2 paper: its pending guard, its figures' source, its abstract's length."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
THEORY = HERE.parent / "theory"
REPLAY = HERE.parent / "cachereplay" / "out" / "full"
RECORD = HERE.parent / "analysis" / "EXPLORATORY_RERUNS.md"
SCORE = HERE.parent / "registration" / "load" / "SCORE.md"
DRAW = HERE.parent / "registration" / "LOAD_DRAW.json"
ABSTRACT_LIMIT = 250        # Journal of Systems and Software (research/paper-jss/README.md)


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def arxiv():
    return load("make_arxiv", HERE / "make_arxiv.py")


def test_every_section_the_paper_inputs_is_packed(arxiv):
    inputs = re.findall(r"^\\input\{([\w-]+)\}", (HERE / "main.tex").read_text(encoding="utf-8"), re.M)

    assert {f"{name}.tex" for name in inputs} == set(arxiv.SECTIONS)


def test_every_figure_the_paper_includes_is_packed(arxiv):
    text = "".join((HERE / s).read_text(encoding="utf-8") for s in arxiv.SECTIONS)

    assert {f"figures/{f}" for f in re.findall(r"\\ptwofigdir ([\w.]+)\}", text)} == set(arxiv.FIGURES)


def test_a_pending_result_blocks_the_final_archive(arxiv, monkeypatch, capsys):
    monkeypatch.setattr(arxiv, "pending_markers", lambda: ["sec-registered.tex:80: H1"])
    monkeypatch.setattr(arxiv, "run", lambda *a: pytest.fail("built although a result is pending"))

    assert arxiv.main([]) == 2
    assert "still pending" in capsys.readouterr().err


def test_figures_refuse_a_report_whose_tables_disagree(tmp_path, monkeypatch):
    figures = load("make_figures", HERE / "figures" / "make_figures.py")
    report = tmp_path / "DOSE.md"
    report.write_text("## Gain by regime\n\n| k | 1 |\n|---|---|\n| 0 | +0.1 [+0.0, +0.2] |\n\n"
                      "## Mean index and mean one-step loss by regime\n\n| k | 1 |\n|---|---|\n| 1 | 0.1 / 0.2 |\n",
                      encoding="utf-8")
    monkeypatch.setattr(figures, "DOSE", report)

    with pytest.raises(SystemExit, match="different kappas"):
        figures.dose_tables()


@pytest.mark.parametrize("path", [HERE / "sec-index.tex", THEORY / "INDEX_THEORY.md"], ids=["paper", "theory note"])
def test_the_checks_of_the_theorems_are_quoted_from_their_record(path):
    record = (THEORY / "PROPERTY_CHECKS.md").read_text(encoding="utf-8")
    cells = next(line for line in record.splitlines() if line.startswith("| **all** |")).strip("| ").split(" | ")
    boxes, (above, outside) = cells[1], cells[6].split(" of ")
    text = " ".join(path.read_text(encoding="utf-8").split())

    assert re.search(rf"Theorems 1 and 2 (ran )?on {boxes} random boxes", text)
    assert re.search(rf"exceeded the index in {above} of the {outside} (cases|instances) that failed only this", text)


def section(name: str) -> str:
    return " ".join((HERE / f"{name}.tex").read_text(encoding="utf-8").split())


def row(path: Path, *start: str) -> list[str]:
    """The cells of the first table row of a record that starts with these cells."""
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[:len(start)] == list(start):
            return cells
    raise AssertionError(f"{path.name} has no row {start}")


def test_the_cache_curve_is_quoted_from_its_fit_beside_the_replayed_rates():
    ceiling, half, entries = (row(REPLAY / "FIT.md", "all", "costaware", "0.85")[i].split()[0] for i in (3, 4, 6))
    replay = (REPLAY / "REPLAY.md").read_text(encoding="utf-8").split("## all, costaware")[1].splitlines()
    rate = {c[0]: c[3].split()[0] for c in ([x.strip() for x in line.strip("| ").split("|")] for line in replay[:16])
            if len(c) > 3}
    text = section("sec-substrates")

    assert f"has its ceiling at {ceiling} and reaches half of it at {float(half):.2f}\\,MiB" in text
    assert abs(int(entries) - 300) <= 1 and "about 300 entries" in text
    assert f"{rate['8192']} at 8,192 entries, {rate['16384']} at 16,384" in text
    assert f"{rate['unbounded']} without a" in text
    assert "FIT.md" in text and "saturates" not in text


def test_the_two_congestion_runs_are_compared_by_the_same_fit():
    fits = (HERE.parent / "plant2" / "FITS.md").read_text(encoding="utf-8")
    july, november = re.findall(r"power, L0 and mu measured \| a = ([\d.]+) \[([\d.]+), ([\d.]+)\]", fits)
    text = section("sec-substrates")

    for a, low, high in (july, november):
        assert f"${float(a):.2f}$ [{float(low):.2f}, {float(high):.2f}]" in text
    assert float(november[2]) < float(july[1])      # the disagreement the text states


def test_the_population_is_described_as_it_was_drawn(monkeypatch):
    monkeypatch.syspath_prepend(str(HERE.parent / "population"))
    population = load("population_module", HERE.parent / "population" / "population.py")
    real, own, _ = row(HERE.parent / "population" / "POPULATION.md", "azure2024/conv")[1].split(" / ")
    text = section("sec-substrates")
    words = {1.0: "one", 3.0: "three"}

    assert "log-uniformly from {:g} to {:g} requests per second".format(*population.RATE_RANGE) in text
    assert "budget ({} to {} times".format(*(words[b] for b in population.BUDGET_RANGE)) in text
    assert f"{real} at 10\\,s in the real windows, {own} in the tenants" in text
    assert "at random into a tuning half and an evaluation half of 120 each" in text and "stratified" not in text


def test_the_machine_has_the_cores_the_paper_gives_it():
    ours = (HERE.parents[1] / "testbed" / "REPLICATION.md").read_text(encoding="utf-8")

    assert "(4 cores, 8 threads)" in ours
    assert "one laptop with four cores (eight hardware threads)" in section("sec-substrates")
    assert "one four-core host" in section("sec-threats")


def test_mode_a_says_its_replicas_carry_no_load():
    constants = HERE.parent / "plant2" / "CONSTANTS.md"
    demand = (HERE.parents[1] / "eval" / "harness" / "population_workloads.py").read_text(encoding="utf-8")

    assert row(constants, "`wu_ai_scale`", "A")[2] == "0" and "All traffic is `chat`" in demand
    assert "in this mode their replicas carry no load" in section("sec-setting")


def test_mode_b_says_what_a_request_is_and_what_a_replica_serves():
    capacity = row(HERE.parent / "plant2" / "CONSTANTS.md", "`replica_capacity_wu`", "B")

    assert "48 tokens" in capacity[6]
    assert (f"with answers of 48 tokens. One replica serves {float(capacity[2]):.1f} such requests per second on the "
            "small tier" in section("sec-setting"))
    assert "in mode~B every request counts as the 48 tokens its capacity was measured with" in section("sec-substrates")


def test_the_load_figure_draws_the_records_sweep(tmp_path, monkeypatch):
    figures = load("make_figures", HERE / "figures" / "make_figures.py")
    loads, gains = figures.load_sweep()
    assert loads == [1, 2, 4, 8, 16, 32] and set(gains) == {"per-knob", "one knob at a time"}
    assert all(low <= gain <= high for of in gains.values() for gain, low, high in of)

    record = tmp_path / "RECORD.md"
    record.write_text("### From one replica upwards\n\n| load | J(joint) | gain over per-knob, % of J(joint) | gain "
                      "over one knob at a time | refused: joint |\n|---|---|---|---|---|\n"
                      "| 1 | 0.2 | -0.0% [-0.3, +0.3] | +0.1% [-0.1, +0.2] | 1.0% |\n"
                      "| 16 | 0.7 | +15.2% [+12.6, +17.8] | +1.5% [+0.0, +2.9] | 8.4% |\n", encoding="utf-8")
    monkeypatch.setattr(figures, "RECORD", record)
    assert figures.load_sweep() == ([1, 16], {"per-knob": [(0.0, -0.3, 0.3), (15.2, 12.6, 17.8)],
                                              "one knob at a time": [(0.1, -0.1, 0.2), (1.5, 0.0, 2.9)]})


CAMPAIGNS = ("A own", "A own, plant budget", "A native", "B own", "B own, plant budget", "B native")


def percent(cell: str) -> float:
    return float(cell.split("%")[0])


def spread(values: list[float]) -> str:
    return f"{min(values):g} to {max(values):g}\\%"


def rows_under(heading: str, *start: str) -> list[list[str]]:
    """The cells of every table row that starts with these cells, from this line of the record to its next heading."""
    lines = re.split(r"\n##", RECORD.read_text(encoding="utf-8").split(heading, 1)[1])[0].splitlines()
    found = [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines if line.startswith("|")]
    return [cells for cells in found if cells[:len(start)] == list(start)]


def test_what_the_tie_shows_is_counted_in_the_record():
    joint = [row(RECORD, name, "joint") for name in CAMPAIGNS]
    fixed = [rows_under("Nor was there much to win", name)[0] for name in CAMPAIGNS]
    record = " ".join(RECORD.read_text(encoding="utf-8").split())
    text = section("sec-results")

    assert f"held a single replica on {spread([percent(r[2]) for r in joint])} of the tenant-steps" in text
    assert min(percent(r[3]) for r in joint) == 99.9 and "the small tier on at least 99.9\\%" in text
    assert f"in {min(percent(r[9]) for r in joint):g} to {max(percent(r[9]) for r in joint):g}\\% of its runs no knob" in text
    assert "their demand fills 8% of it at the median, 34% at the 90th percentile and 52% at most" in record
    assert "fills 8\\% of that, the largest tenant's 52\\%" in text
    assert f"LB2 lay only {spread([percent(r[3]) for r in fixed])} below the best fixed plan" in text


def test_the_runs_under_load_are_quoted_from_the_record():
    sweep = {r[0]: r for r in rows_under("### From one replica upwards") if r[0].isdigit()}
    whole = {r[1]: r[5].split("%")[0].lstrip("+") for r in rows_under("### The whole tuning budget", "B load")
             if len(r) == 6}
    split = rows_under("### Refusals", "B load, whole tuning budget", "per-knob")[0]
    asked = rows_under("### Refusals", "B load, whole tuning budget", "per-knob")[1]
    text = section("sec-results")

    low, high = sweep["2"][4].split("%")[0].lstrip("+"), re.fullmatch(r"\+([\d.]+)% \[\+([\d.]+), \+([\d.]+)\]",
                                                                    sweep["16"][4]).groups()
    assert f"by {low}\\% of $J$ at twice the load and by {high[0]}\\% [{high[1]}, {high[2]}] at 16 times" in text
    assert f"stays within {max(percent(r[5]) for r in sweep.values()):g}\\% of joint search at every load" in text
    assert (f"Per-knob search then lost {whole['per-knob']}\\%, one knob at a time {whole['one knob at a time']}\\%, "
            f"the independent layers {whole['independent layers']}\\% and the rules {whole['rules']}\\%") in text
    assert (f"higher by {float(split[3]):.3f} on average in the {split[2]} workloads" in text
            and f"by {float(split[5]):.3f} in the other {split[4]}" in text)
    assert f"{percent(asked[4]):.0f}\\% of them came at or after" in text


def test_one_decisions_loss_does_not_show_what_the_run_loses():
    index = [r for r in rows_under("And what the index says of the joint planner's decisions on the way", "B load")
             if len(r) == 7][0]
    text = section("sec-results")

    assert f"lost {percent(index[5]):.2f}\\% of the objective on average" in text
    assert f"on {percent(index[6]):.1f}\\% of the decisions" in text
    assert f"one-step loss of {percent(index[5]):.2f}\\% of the objective stood beside a loss of 15.2\\%" in section(
        "sec-index")


def test_the_specification_curve_is_read_one_comparator_at_a_time():
    curve = {r[0]: r for r in rows_under("### The specification curve, one comparator at a time") if len(r) == 7}
    text = section("sec-results")

    for name, words in (("per-knob", "per-knob search"), ("one knob at a time", "one knob at a time"),
                        ("independent layers", "the independent layers"), ("rules", "the rules")):
        better, worse = (percent(curve[name][i]) for i in (2, 3))
        assert f"{words} {better:g}\\% and {worse:g}\\%" in text, name


def test_what_h3_and_h4_can_show_is_in_the_deviations_log():
    log = (HERE.parent / "registration" / "DEVIATIONS.md").read_text(encoding="utf-8")
    entries = [line for line in log.splitlines() if line.startswith("| 2026-12-25")]

    assert len(entries) == 1 and "H3 and H4" in entries[0]
    assert "DEVIATIONS.md}, 2026-12-25" in section("sec-registered")


def h9_scores() -> dict[str, list[str]]:
    """The cells of H9's table of tests, by the test's name."""
    lines = SCORE.read_text(encoding="utf-8").splitlines()
    rows = [[c.strip() for c in line.strip("| ").split(" | ")] for line in lines if line.startswith("| **H9")]
    return {cells[0].strip("*"): cells for cells in rows}


def h9_readings(heading: str) -> dict[tuple[str, str], list[str]]:
    """The cells of the first table after this line of H9's score, by setting and arm."""
    table = re.split(r"\n\n", SCORE.read_text(encoding="utf-8").split(heading, 1)[1].split("\n\n", 1)[1])[0]
    rows = [[c.strip() for c in line.strip("| ").split(" | ")] for line in table.splitlines()[2:]]
    return {(cells[0], cells[1]): cells for cells in rows}


def tex_rows(name: str, label: str) -> list[list[str]]:
    """The cells of the body of the paper's table with this label."""
    body = (HERE / f"{name}.tex").read_text(encoding="utf-8").split(rf"\label{{{label}}}")[1]
    body = body.split(r"\midrule")[1].split(r"\bottomrule")[0]
    return [[" ".join(c.split()) for c in line.split("&")] for line in body.split(r"\\") if line.strip()]


def signed(cell: str) -> str:
    """A signed number or interval of a record as the paper sets it."""
    return cell.replace("-", "$-$")


def test_h9_is_registered_as_its_draw_says():
    draw = json.loads(DRAW.read_text(encoding="utf-8"))
    text, digest = section("sec-registered"), draw["protocol_sha256"]

    assert f"$C_9 = \\texttt{{{draw['commit'][:7]}}}$" in text
    assert f"$D_9 = \\texttt{{{digest[:8]}\\ldots {digest[-4:]}}}$" in text
    assert f"$T_0$ = {draw['t0']}" in text
    assert f"drand round {draw['round']}, due at {draw['round_due_utc'][11:]}" in text


def test_every_test_of_h9_is_printed_as_it_was_scored():
    printed = {cells[0]: cells for cells in tex_rows("sec-registered", "p2:tab:h9")}
    scores = h9_scores()

    assert list(printed) == list(scores) == [f"H9{letter}" for letter in "abcdefg"]
    for name, cells in scores.items():
        mean, interval, holm, supported = cells[6], cells[7], float(cells[9]), cells[10]
        assert printed[name][2] == f"{signed(mean)} {signed(interval)}", name
        assert printed[name][3] == ("$<$0.001" if holm < 0.001 else f"{holm:.3f}"), name
        assert printed[name][4] == supported, name


def test_what_the_arms_did_under_load_is_h9s_reading():
    gains, work = h9_readings("Every arm against joint control"), h9_readings("What the arms did with their knobs")
    names = {"joint": "joint search", "per-knob": "per-knob search", "one knob at a time": "one knob at a time",
             "independent layers": "independent layers", "rules": "rules"}
    printed = {cells[0]: cells for cells in tex_rows("sec-registered", "p2:tab:load")}

    assert list(printed) == list(names.values())
    for arm, words in names.items():
        for first, setting in ((1, "B load"), (4, "B load and quality")):
            lost = "---"
            if arm != "joint":
                cells = gains[setting, arm]
                joint, low, high = float(cells[2]), *map(float, cells[4].strip("[]").split(", "))
                lost = (f"{percent(cells[5].lstrip('+')):.1f} [{100 * low / joint:.1f}, {100 * high / joint:.1f}]"
                        .replace("-", "$-$"))
            use = work[setting, arm]
            assert printed[words][first:first + 3] == [lost, f"{percent(use[4]):.1f}", use[2]], (setting, arm)


@pytest.mark.parametrize("name", ["main", "sec-intro", "sec-registered", "sec-conclusion"])
def test_h9s_loss_is_the_same_in_every_part_of_the_paper(name):
    cells = h9_readings("Every arm against joint control")["B load", "per-knob"]
    joint, low, high = float(cells[2]), *map(float, cells[4].strip("[]").split(", "))

    assert f"lost {percent(cells[5].lstrip('+')):.1f}\\% [{100 * low / joint:.1f}, {100 * high / joint:.1f}]" in section(name)


def test_the_benchmark_has_the_option_the_paper_names():
    bench = (HERE.parent / "benchmark" / "bench.py").read_text(encoding="utf-8")

    assert "Its option \\texttt{-{}-load} multiplies the work of a request" in section("sec-artifacts")
    assert '"--load"' in bench and "--load 16" in (HERE.parent / "PROGRAMME2.md").read_text(encoding="utf-8")


def test_abstract_is_within_the_journal_limit():
    tex = (HERE / "main.tex").read_text(encoding="utf-8")
    body = tex.split(r"\begin{abstract}")[1].split(r"\end{abstract}")[0]
    body = re.sub(r"\\pending\{([^}]*)\}", r"\1", body)
    words = [w for w in re.split(r"[\s~]+", re.sub(r"\\[a-zA-Z]+|[{}$]", " ", body)) if re.search(r"\w", w)]

    assert len(words) <= ABSTRACT_LIMIT, len(words)
