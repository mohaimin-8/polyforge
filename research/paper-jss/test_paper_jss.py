"""The journal manuscript: its own tables, its figures' numbers, its abstract, its own words."""

from __future__ import annotations

import importlib.util
import re
from itertools import takewhile
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ABSTRACT_LIMIT = 250            # Journal of Systems and Software (README.md)
SHARED_LIMIT = 0.03             # ICEEICT 2027: one source must hold less than this share of the conference paper
THEORY = REPO / "research" / "theory"
LEVEL_FIELD_TEXTS = [pytest.param(HERE / "sec-results.tex", id="journal"),
                     pytest.param(REPO / "thesis" / "report" / "chapters" / "06b-level-field.tex", id="thesis")]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def exploratory_section(number: int) -> str:
    record = (REPO / "research" / "analysis" / "EXPLORATORY_RERUNS.md").read_text(encoding="utf-8")
    return record.split(f"\n## {number}. ")[1].split("\n## ")[0]


@pytest.fixture(scope="module")
def assets():
    return load("journal_assets", HERE / "journal_assets.py")


@pytest.fixture(scope="module")
def make_tables():
    return load("journal_make_tables", HERE / "make_tables.py")


def test_every_arm_row_adds_up_to_its_score(assets):
    rows = assets.arm_rows()

    assert len(rows) == 12
    for row in rows:
        printed = assets.composite(round(row["cost"], 3), round(row["violation"], 4), round(row["jain"], 4))
        assert printed == pytest.approx(row["J"], abs=3e-4), row["arm"]


def test_an_arm_whose_score_does_not_add_up_is_refused(assets):
    with pytest.raises(ValueError, match="does not add up"):
        assets.check_score({"arm": "x", "J": 0.5, "cost": 2.0, "violation": 0.05, "jain": 0.97})


def test_percentages_of_the_comparison_table_match_the_figure_sheet(assets):
    sheet = assets.sheet_percentages()
    checked = [r for r in assets.comparison_rows() if r["test"] in sheet]

    assert {"JN-C1", "JN-B1", "JN-B4", "AC-H3", "HO-B1", "HO-B4", "HO-C1"} <= {r["test"] for r in checked}
    for row in checked:
        assert row["percent"] == pytest.approx(sheet[row["test"]], abs=0.06), row["test"]


def test_points_won_and_lost_are_counted_from_the_runs(assets):
    rows = {r["test"]: r for r in assets.comparison_rows()}

    # joint and decoupled search tie wherever only the replica knob acts: 24 of 60 points, 12 of 24
    assert (rows["JN-C1"]["won"], rows["JN-C1"]["lost"]) == (26, 10)
    assert (rows["HO-C1"]["won"], rows["HO-C1"]["lost"]) == (2, 10)
    for row in rows.values():
        if row["label"] != "Decoupled search":
            assert row["won"] + row["lost"] == row["points"], row["test"]


def test_a_percentage_comes_from_the_unrounded_scores(assets):
    rows = {r["test"]: r["percent"] for r in assets.comparison_rows()}

    assert rows["JN-B3"] == pytest.approx(-5.5497, abs=1e-3)     # from rounded numbers it would print as -5.6


def test_the_registered_count_of_refusals_is_the_comparison_table(assets):
    registered = {r["label"].replace(", uncapped", ""): r["counts"][0] for r in assets.refusal_rows()}
    compared = [r for r in assets.comparison_rows() if r["test"].startswith("JN-")]

    assert len(compared) == 5
    for row in compared:
        mean, percent, low, high = registered[row["label"]]
        assert (mean, (low, high)) == (row["dJ"], tuple(row["ci"])), row["test"]
        assert percent == pytest.approx(row["percent"], abs=0.051), row["test"]


def test_the_text_says_what_the_refusal_table_shows(assets):
    counts = {r["label"]: r["counts"] for r in assets.refusal_rows()}
    text = " ".join((HERE / "sec-results.tex").read_text(encoding="utf-8").split())
    per_layer = [c for label, c in counts.items() if label != "Decoupled search"]

    assert all(high < 0 for *_, high in counts["Decoupled search"])
    assert [round(-share, 1) for _, share, _, _ in counts["Decoupled search"]] == [1.6, 2.0, 1.6, 2.1]
    assert [round(c[0][1], 1) for c in (counts["Capped HPA"][k:] for k in range(4))] == [-2.5, 7.2, -5.0, 4.8]
    assert not any(high < 0 for c in per_layer for *_, high in (c[1], c[3]))     # billed: it beats none
    for quoted in ("7.2\\%", "5.0\\%", "3.8--8.0\\%", "1.6--2.1\\%"):
        assert quoted in text, quoted


@pytest.mark.parametrize("path", LEVEL_FIELD_TEXTS)
def test_the_level_field_with_light_refusals_is_told_as_the_record_counts_it(path):
    section, text = exploratory_section(15), flat(path)
    counted = re.findall(r"rule holds for (\d+) of (\d+) tests as registered and for (\d+) with light", section)

    assert counted == [("1", "11", "1"), ("4", "5", "5"), ("3", "19", "8")]
    assert "| `layered_small_level_capped` | 6 | 0 | 0 |" in section
    assert re.search(r"pass eight of (LEVEL2's )?nineteen tests instead of three", text)
    assert re.search(r"still pass(es)? one of (LEVEL's )?eleven", text)
    assert "loses none of its six tests under either count" in text


@pytest.mark.parametrize("path", LEVEL_FIELD_TEXTS)
def test_the_worth_of_joint_search_with_light_refusals_is_its_tables(assets, path):
    rows, text = assets.search_rows(), flat(path)
    level = {r["label"]: -r["LEVEL"]["light"] for r in rows if "LEVEL" in r}
    ratchet = [-r["LEVEL2"]["light"] for r in rows if "LEVEL2" in r]
    synthetic = [level[runs] for runs in ("Main matrix", "Replicas one interval late", "Held-out workloads")]

    assert f"{min(synthetic):.1f}--{max(synthetic):.1f}\\% on synthetic demand" in text
    assert f"{level['Monotone agent row']:.1f}\\% with the monotone agent row" in text
    assert f"{min(ratchet):.1f}--{max(ratchet):.1f}\\% of $J_L$" in text


def test_the_table_of_searches_prints_every_row_of_the_record_with_both_intervals(assets):
    record, lines = assets.IEEE.md_table(*assets.SEARCH), assets.search_table().splitlines()

    assert len(record) == 11 == sum("[" in line for line in lines)
    for r in record:
        cells = " & ".join(f"${percent(r[f'%, {count}']):+.1f}$ & ${r[f'95% CI, {count}'].replace(' ', '')}$"
                           for count in ("registered", "light refusals"))
        assert f"{assets.SEARCH_RUNS[r['runs']]} & {cells} \\\\" in lines, r


def table_rows(section: str, header: str) -> list[dict[str, str]]:
    """The rows of the table in `section` whose header line starts with `header`."""
    lines = iter(section.splitlines())
    names = next(line for line in lines if line.startswith(header)).strip("| ").split(" | ")
    next(lines)                                                     # the rule under the header
    body = takewhile(lambda line: line.startswith("|"), lines)
    return [dict(zip(names, line.strip("| ").split(" | "), strict=True)) for line in body]


LEVEL_SETS = ["main matrix", "replicas late", "held-out", "monotone agent row"]     # its runs on synthetic demand


def of_level(rows: list[dict[str, str]], **wanted: str) -> list[dict[str, str]]:
    """The rows of LEVEL's controller with light refusals, one for each of its four sets of runs."""
    found = [r for r in rows if r.get("campaign", "LEVEL") == "LEVEL" and r["plant"] == "light refusals"
             and all(r[name] == value for name, value in wanted.items())]
    assert sorted(r["runs"] for r in found) == sorted(LEVEL_SETS)
    return found


def spoken(shares: list[float], digits: int) -> str:
    """The lowest and the highest of the shares, as the texts print a range of percentages."""
    return f"{min(shares):.{digits}f}--{max(shares):.{digits}f}\\%"


def percent(cell: str) -> float:
    return float(cell.rstrip("%"))


@pytest.mark.parametrize("path", LEVEL_FIELD_TEXTS)
def test_the_refusal_trap_is_told_as_the_record_counts_it(path):
    text, section = flat(path), exploratory_section(19)
    refusals = table_rows(section, "| campaign | runs | search |")
    separate, joint = (spoken([percent(r["tenant-steps refused"]) for r in of_level(refusals, search=search)], 1)
                       for search in ("separate", "joint"))
    assert f"refused {separate} of the tenant-steps" in text and f"its joint search {joint}" in text
    causes = of_level(table_rows(section, "| campaign | runs | plant | refused tenant-steps |"))
    served = spoken([100 - percent(r["refuses too"]) for r in causes], 0)
    assert f"a joint search would have served {served} of the tenant-steps" in text


@pytest.mark.parametrize("path", LEVEL_FIELD_TEXTS)
def test_what_each_way_of_deciding_recovers_is_the_records_column(path):
    ways = table_rows(exploratory_section(19), "| runs | plant | how the knobs are decided |")
    text = flat(path)
    for name, words in (("once round, replicas first", "One round in which the replicas go first recovers"),
                        ("round and round until no knob moves", "going round until no knob moves"),
                        ("once round, tier first", "one round in which the tier goes first")):
        shares = [percent(r["recovers of joint search's gain"])
                  for r in of_level(ways, **{"how the knobs are decided": name})]
        assert f"{words} {spoken(shares, 0)}" in text, (name, shares)


def test_the_table_of_ways_has_the_four_sets_of_the_record(assets):
    ways = table_rows(exploratory_section(19), "| runs | plant | how the knobs are decided |")
    rows = assets.way_rows()

    assert len(rows) == 6 and all(sorted(k for k in r if k != "label") == sorted(LEVEL_SETS) for r in rows)
    for row, name in zip(rows, assets.WAY_LABELS, strict=True):
        for r in of_level(ways, **{"how the knobs are decided": name}):
            assert row[r["runs"]]["refused"] == percent(r["tenant-steps refused"])
            told = r["% of separate search"]
            assert row[r["runs"]]["percent"] == (None if told == "—" else percent(told))
    assert all(line.count("&") == 8 for line in assets.ways_table().splitlines() if line.startswith("At once"))


def refusal_record(heading: str, header: str) -> list[dict[str, str]]:
    """A table of the registered campaign's record, without the marks around names and verdicts."""
    record = (REPO / "research" / "analysis" / "RESULTS_REFUSAL.md").read_text(encoding="utf-8")
    rows = table_rows(record.split(f"\n## {heading}")[1].split("\n## ")[0], header)
    return [{name: cell.strip("*`") for name, cell in row.items()} for row in rows]


def test_the_registered_test_of_the_trap_is_printed_as_its_record_scores_it(assets):
    tests, tex = refusal_record("Confirmatory", "| id | runs | claim |"), assets.trap_table()

    assert len(tests) == 20 and {r["verdict"] for r in tests} == {"PASS"}
    for r in tests:
        mean, low, high = (f"{100 * float(v):+.2f}" for v in (r["mean ΔJ_L"], *r["95% CI"].strip("[]").split(",")))
        assert f"${mean}$" in tex and f"$[{low},{high}]$" in tex, r["id"]
    assert "in hundredths of $J_L$" in tex
    for key, name in assets.TRAP_SETS.items():
        arms = {r["arm"]: r for r in refusal_record(f"{key}: ", "| plant | arm |") if r["plant"] == "light"}
        assert name in tex
        for arm, label in assets.TRAP_WAYS.items():
            line = next(line for line in tex.splitlines() if line.startswith(label))
            assert arms[arm]["tenant-steps refused"].rstrip("%") in line, (key, arm)


@pytest.mark.parametrize("path", LEVEL_FIELD_TEXTS)
def test_the_registered_test_of_the_trap_is_told_as_its_record_scores_it(path):
    text = flat(path)
    said = {r["runs"]: r for r in refusal_record("Readings", "| runs | LEVEL's controller, light |")}
    gain = {runs: abs(percent(r["LEVEL's controller, light"])) for runs, r in said.items()}
    main, late, unseen, monotone = (gain[runs] for runs in ("main matrix", "replicas one interval late",
                                                            "held-out workload", "monotone agent row"))
    assert "All twenty tests passed" in text
    assert (f"{main:.1f}\\% on the main matrix, {late:.1f}\\% with late replicas, {unseen:.1f}\\% on the held-out workload "
            f"and {monotone:.1f}\\% with the monotone agent row") in text
    for column, words in (("full", "leaves all of its work ({})"), ("LEVEL2's, light", "variant ({})")):
        assert words.format(spoken([abs(percent(r[column])) for r in said.values()], 1)) in text, column
    first, tier = (spoken([percent(r[c]) for r in said.values()], 0) for c in ("replicas first gives back", "tier first"))
    assert f"the replicas first gave back {first} of the gain, one with the tier first {tier}" in text


@pytest.mark.parametrize("path", LEVEL_FIELD_TEXTS)
def test_the_gain_at_every_weight_of_a_refusal_is_the_records(path):
    rows = table_rows(exploratory_section(19), "| share of its work a refused request leaves |")
    gains = [r["%"].lstrip("-").rstrip("%") for r in rows]
    assert [r["share of its work a refused request leaves"] for r in rows] == [
        "1.00", "0.75", "0.50", "0.25", "0.10", "0.05"]
    text = flat(path)
    assert all(f"{gain}\\% if" in text for gain in gains), gains


@pytest.mark.parametrize("path", LEVEL_FIELD_TEXTS)
def test_the_trap_closes_where_a_change_costs_more_than_the_two_replicas_a_step_may_drop(path):
    penalty = "switching penalty, in replicas for one interval"
    gain = {float(r[penalty]): abs(percent(r["%"])) for r in table_rows(exploratory_section(19), f"| {penalty} |")}
    text = flat(path)

    assert list(gain) == [0.5, 1.0, 1.5, 2.5, 3.75]
    assert f"{gain[0.5]:.1f}\\% of $J_L$ at" in text
    assert (f"{gain[1.0]:.1f}\\% at one and {gain[1.5]:.1f}\\% at one and a half, but {gain[2.5]:.1f}\\% at two and "
            f"a half and {gain[3.75]:.1f}\\% at the published 3.75") in text
    assert min(gain[0.5], gain[1.0], gain[1.5]) > 3 * max(gain[2.5], gain[3.75])


def staying_rows() -> list[list[str]]:
    """The record's table on staying put, cell by cell: three of its columns share the header %."""
    rows = exploratory_section(19).split("### Staying put")[1].split("\n### ")[0].splitlines()
    return [row.strip("| ").split(" | ") for row in rows if re.match(r"\| (JOINTNESS|LEVEL2?) \|", row)]


def test_the_rule_of_staying_put_is_told_as_the_record_measures_it():
    rows = staying_rows()
    registered = {(r[0], r[1]): r[3:] for r in rows if r[2] == "registered"}
    assert len(rows) == 2 * len(registered) == 14
    _, share_with, without, share_without, _, _ = registered["JOINTNESS", "main matrix"]
    mean, low, high = re.findall(r"[-+]\d\.\d{4}", without)
    share_with, share_without = (f"{abs(percent(share)):.1f}\\%" for share in (share_with, share_without))

    journal, thesis = (flat(p.values[0]) for p in LEVEL_FIELD_TEXTS)
    assert share_with == share_without
    assert f"the gain is {share_with} with the rule and without it (without: ${mean}$ $[{low},{high}]$," in journal
    assert f"the gain on the design points with AI traffic is {share_with}" in thesis
    assert "in none of six sets of runs of LEVEL and LEVEL2" in journal and "more than a quarter of a point" in journal
    assert max(abs(percent(r[1]) - percent(r[3])) for r in registered.values()) < 0.25


@pytest.mark.parametrize("path", LEVEL_FIELD_TEXTS)
def test_what_going_round_leaves_and_the_order_on_the_registered_plant_are_the_records(path):
    ways = table_rows(exploratory_section(19).split("### Staying put")[0], "| runs | plant | how the knobs are decided |")
    text, how = flat(path), "how the knobs are decided"
    left = {r["runs"]: abs(percent(r["% of this"])) for r in ways
            if r["plant"] == "light refusals" and r[how] == "round and round until no knob moves"}
    others = [share for runs, share in left.items() if runs != "held-out"]
    assert (f"{spoken(others, 1)} of $J_L$ on the main matrix's workloads and {left['held-out']:.1f}\\% on the "
            "held-out ones") in text
    first, tier, rounds = ([percent(r["recovers of joint search's gain"]) for r in ways
                            if r["plant"] == "registered" and r[how] == name]
                           for name in ("once round, replicas first", "once round, tier first",
                                        "round and round until no knob moves"))
    assert (f"one round recovers {spoken(first, 0)} with the replicas first and {spoken(tier, 0)} with the tier first, "
            f"and going round {spoken(rounds, 0)}") in text
    assert {a > b for a, b in zip(first, tier, strict=True)} == {True, False}


def test_the_width_rerun_is_quoted_from_its_record(assets):
    gain = {(r["plant"], r["quantity"]): float(r["light refusals"])
            for r in assets.IEEE.md_table("EXPLORATORY_RERUNS.md", "## 17. ")}
    text = flat(HERE / "sec-results.tex")
    predictions = re.findall(r"^\| (WD-H\S+) \| (\w+) \| (\w+) \|$", exploratory_section(17), flags=re.M)

    assert len(predictions) == 9 and all(row[1:] == ("holds", "holds") for row in predictions)
    for plant, printed in (("published", "from ${}$ to ${}$ on the published plant"),
                           ("coupled", "from ${}$ to ${}$ on the coupled one")):
        narrow, wide = (f"{gain[plant, f'gain, {steps} steps']:.4f}" for steps in ("rate-limited", "wide"))
        assert printed.format(narrow, wide) in text, plant


def test_the_distance_to_the_best_plan_is_the_pilots():
    """The paragraph that asks whether the planner is to blame, against programme 2's record and its worlds."""
    record = (THEORY / "HEADROOM_PILOT.md").read_text(encoding="utf-8").split("## The joint controller's distance")[1]
    joint, apart, per_layer = (float(re.search(rf"^\| {name}[^|]*\| (0\.\d{{4}}) \|", record, flags=re.M)[1])
                               for name in ("joint search", "decoupled search", "best per-layer arm"))
    worlds = pd.read_csv(THEORY / "data" / "headroom_worlds.csv.gz")
    plan, fixed, curve = worlds[["ub", "static", "ub_curve"]].mean()
    text = (HERE / "sec-results.tex").read_text(encoding="utf-8")
    paragraph = " ".join(text.split("\\emph{Is it the problem or our planner?}")[1].split("\n\n")[0].split())

    assert f"{len(worlds)} demand histories" in paragraph
    for value in (joint, apart, per_layer, plan, fixed, curve):
        assert f"{value:.3f}" in paragraph, value
    assert f"{(apart - joint) / (apart - plan):.0%}".replace("%", "\\%") in paragraph
    assert "without the tenants' budgets" in paragraph and "exploratory" in paragraph


def test_a_count_that_contradicts_its_record_is_refused(assets):
    with pytest.raises(ValueError, match="record says"):
        assets.check_won("JN-C1", won=30, points=60, printed="43%")


def test_the_text_splits_the_tie_with_capped_hpa_as_the_table_does(assets):
    arm = {r["arm"]: r for r in assets.arm_rows()}
    parts = assets.score_parts(arm["jcac_converged"], arm["hpa_fair_capped"])
    text = " ".join((HERE / "sec-results.tex").read_text(encoding="utf-8").split())

    assert [round(p, 3) for p in parts] == [-0.043, 0.030, 0.003]
    assert "lowers $J$ by 0.043" in text
    assert "takes back 0.030" in text and "another 0.003" in text


def test_tier_table_puts_the_measured_ladder_beside_the_assumed_one(assets):
    measured = assets.measured_tiers()

    assert [round(measured[t]["ratio"], 3) for t in ("small", "mid", "large")] == [1.0, 1.475, 1.518]
    assert [round(measured[t]["seconds"], 1) for t in ("small", "mid", "large")] == [2.1, 3.1, 3.2]


def test_campaign_totals_hold_and_every_protocol_came_before_its_runs(assets):
    rows = assets.campaign_rows()

    assert sum(r["runs"] for r in rows) == 33_612
    assert (sum(r["passed"] for r in rows), sum(r["tests"] for r in rows)) == (27, 69)
    # minutes from the protocol's commit to the first run, the shortest of the campaign's experiments
    assert {r["tag"]: round(r["lead"], 1) for r in rows} == {
        "FJ": 0.2, "RT": 83.1, "JN": 2.9, "AC": 20.7, "QL": 11.5, "HO": 2.8, "WD": 2.4,
        "RV": 0.2, "TA": 2.2, "CS": 0.1, "BM": 1.0, "LV": 1.0}


def test_level_rows_of_the_chain_are_shares_of_the_comparators_score(assets):
    rows = {r["test"]: r for r in assets.level_rows()}

    assert rows["LV-T1"]["pct"] == pytest.approx(-2.7, abs=0.05)
    assert rows["LV-T1"]["hi"] < 0 < rows["LV-B4"]["lo"]
    assert rows["LV-B1"]["lo"] < 0 < rows["LV-B1"]["hi"]


def test_committed_tables_are_what_the_generator_writes(assets):
    for name, tex in assets.tables().items():
        assert (HERE / "tables" / f"{name}.tex").read_text(encoding="utf-8") == tex, name


def test_the_appendix_lists_every_test_of_the_campaigns_the_two_re_tests_and_the_refusals(make_tables):
    tex, counts = make_tables.all_tests_table()

    assert counts == {"campaigns": (27, 69), "re-tests": (7, 24), "refusals": (20, 20)}
    assert tex.count(" & -- & -- & ") == 0                 # every row has its effect and its interval
    for test in ("JN-C1", "LV-T1", "LL-H3", "L2-R1", "L2-G2", "RO-M1", "RO-O4"):
        assert tex.count(f"\\texttt{{{test}}}") == 1, test
    assert (HERE / "tables" / "tab_alltests.tex").read_text(encoding="utf-8") == tex


def test_abstract_is_within_the_journal_limit():
    tex = (HERE / "main.tex").read_text(encoding="utf-8")
    abstract = tex.split("\\begin{abstract}")[1].split("\\end{abstract}")[0]
    words = re.sub(r"\\[a-zA-Z]+", " ", abstract).split()

    assert len(words) <= ABSTRACT_LIMIT


def manuscript_files() -> list[Path]:
    """Every LaTeX file the manuscript is built from: its own sections and the tables they read."""
    own = sorted(HERE.glob("*.tex"))
    text = "".join(path.read_text(encoding="utf-8") for path in own)
    tables = sorted(set(re.findall(r"\\input\{(tables/\w+\.tex)\}", text)))
    return [*own, *(HERE / name for name in tables)]


def whole(path: Path) -> str:
    """A TeX file without its comments, every file it inputs in place."""
    text = re.sub(r"(?<!\\)%.*", "", path.read_text(encoding="utf-8"))
    return re.sub(r"\\input\{([^}]+)\}", lambda m: whole((HERE / m[1]).with_suffix(".tex")), text)


def test_references_are_listed_in_the_order_of_their_first_citation():
    body, listed = whole(HERE / "main.tex").split(r"\begin{thebibliography}")
    cited = [key.strip() for keys in re.findall(r"\\cite\{([^}]+)\}", body) for key in keys.split(",")]

    assert re.findall(r"\\bibitem\{([^}]+)\}", listed) == list(dict.fromkeys(cited))


def test_the_author_copy_is_one_build_switch_away():
    """The journal reviews the copy with the names; nobody should have to edit main.tex to get it."""
    text = (HERE / "main.tex").read_text(encoding="utf-8")
    review, author = text.index("\\blindtrue\n"), text.index("\\ifdefined\\authorcopy\\blindfalse\\fi")
    assert review < author < text.index("\n\\ifblind\n")
    build = (HERE / "build.ps1").read_text(encoding="utf-8")
    assert "[switch]$Author" in build and "\\def\\authorcopy{}\\input{main.tex}" in build


def test_the_manuscript_is_not_a_copy_of_the_conference_paper():
    overlap = load("text_overlap", REPO / "scripts" / "text_overlap.py")
    conference = overlap.file_words(REPO / "research" / "paper-ieee" / "main.tex")

    sources = manuscript_files()

    assert HERE / "tables" / "tab_campaigns.tex" in sources
    assert overlap.union_share(conference, overlap.compare(conference, sources, workers=1)) < SHARED_LIMIT
