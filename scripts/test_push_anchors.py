"""When GitHub received each protocol: the matching on a small made-up history, and the committed table and page."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import push_anchors as anchors  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


def push(time: str, after: str, branch: str = "main", kind: str = "push") -> anchors.Push:
    return anchors.Push(time, kind, branch, after)


def test_a_commit_counts_from_the_first_push_that_held_it():
    parents = {"c": ["b"], "b": ["a"], "a": [], "d": ["b"]}
    log = [push("T3", "c"), push("T1", "a"), push("T2", "d", "side")]
    got = anchors.received(log, parents, [])
    assert {c: r.time for c, r in got.items()} == {"a": "T1", "b": "T2", "d": "T2", "c": "T3"}
    assert got["b"].branch == "side" and got["b"].after == "d"


def test_a_rewritten_commit_is_found_through_the_maps():
    maps = [{"old": "middle"}, {"middle": "new"}]
    got = anchors.received([push("T1", "old")], {"new": []}, maps)
    assert got["new"].time == "T1" and got["new"].after == "old"


def test_a_deleted_branch_and_an_unknown_commit_bring_nothing():
    log = [push("T1", "a", kind="branch_deletion"), push("T2", "gone")]
    assert anchors.received(log, {"a": []}, []) == {}


def row(name: str, github: str, runs: str) -> anchors.Row:
    return anchors.Row(f"x/{name}.md", "blob", "2026-01-01T00:00:00Z", github, "main", "abc", runs, "a database")


def test_late_means_that_the_run_began_before_github_had_the_text():
    late = row("LATE", "2026-01-02T00:00:00Z", "2026-01-01T12:00:00Z")
    early = row("EARLY", "2026-01-01T00:00:03Z", "2026-01-01T00:00:12Z")
    unknown = row("UNKNOWN", "2026-01-01T00:00:03Z", "")
    assert [r.name for r in (late, early, unknown) if r.is_late] == ["LATE"]


def test_a_late_protocol_that_nobody_disclosed_is_a_failure():
    late = row("LATE", "2026-01-02T00:00:00Z", "2026-01-01T12:00:00Z")
    assert anchors.problems([late], {}) == ["LATE reached GitHub after its first run and is not disclosed"]
    assert anchors.problems([late], {"LATE": "said"}) == []
    unknown = row("A", "2026-01-01T00:00:03Z", "")
    assert anchors.problems([unknown], {"A": "said"}) == ["A is disclosed as late, and is not"]


# --- the committed table

ROWS = anchors.read_table()


def test_the_page_is_what_the_table_gives():
    assert anchors.PAGE.read_text(encoding="utf-8") == anchors.page(ROWS)


def test_every_protocol_is_in_the_table_and_every_late_one_is_disclosed():
    assert [r.path for r in ROWS if r.is_protocol] == anchors.protocols()
    assert anchors.problems(ROWS, anchors.LATE) == []


def test_the_table_is_what_githubs_log_says():
    if anchors.git("rev-parse", "--is-shallow-repository") == "true":
        pytest.skip("the history is not here")
    parents, maps, paths = anchors.history(), anchors.read_maps(), [r.path for r in ROWS]
    got = anchors.received(anchors.read_log(), parents, maps)
    here, everywhere = anchors.versions(paths), anchors.versions(paths, *anchors.EVERYWHERE)
    for r in ROWS:
        if anchors.today(r.pushed, maps) not in parents:
            continue  # it was pushed on a branch that this clone does not have
        text, _ = anchors.registered(r.path, here[r.path])
        found = anchors.anchor(text, everywhere[r.path], got)
        assert (r.text, r.github, r.pushed) == (text, found.time, found.after), r.path


def test_the_live_tests_whose_predictions_came_late_are_named():
    rows = [r for r in ROWS if not r.is_protocol]
    assert [r.path for r in rows] == list(anchors.PREDICTIONS)
    assert [anchors.PREDICTIONS[r.path][0] for r in rows if r.is_late] == ["WP11", "WP11b", "WP12", "WP17's pilot"]
    assert all(r.committed < r.runs == anchors.first_live_run(anchors.PREDICTIONS[r.path][1]) for r in rows)


def test_no_record_calls_a_late_protocol_pushed_before_its_run():
    late = [r.name for r in ROWS if r.is_late and r.is_protocol]
    wrong = [f"{p.name}: {line[:90]}" for p in anchors.ANALYSIS.glob("*.md") if not p.name.startswith("PREREG_")
             for line in p.read_text(encoding="utf-8").splitlines()
             if re.search(r"pushed\W+before", line, re.I) and any(re.search(rf"`?{n}(\.md)?`", line) for n in late)]
    assert wrong == []


NUMBER = {2: "two", 7: "seven", 9: "nine"}


def test_the_documents_give_the_tables_numbers():
    late = [r for r in ROWS if r.is_late and r.is_protocol]
    after = [r for r in late if r.runs < r.committed]
    assert (len(after), len(late) - len(after)) == (2, 7)
    for name in ("README.md", "docs/INDEX.md", "docs/DEFENSE_QA.md"):
        text = " ".join((REPO / name).read_text(encoding="utf-8").split())
        assert "PUSH_ANCHORS.md" in text, name
        assert re.search(rf"\b{NUMBER[len(after)]}\b[^.]*\b{NUMBER[len(late) - len(after)]}\b", text, re.I), name
