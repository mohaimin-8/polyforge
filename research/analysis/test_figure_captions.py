"""Every caption is held to the data its figure draws.

The gate compares captions with the committed inventory, so it finds a caption that changed and never one
that was wrong from the start. An audit on 2026-12-25 found eight of those, among them a self-calibration
"gain" that raises violation. These tests read the committed runs and check names, signs and numbers."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest

import figure_captions as captions
import stats

REPO = Path(__file__).resolve().parents[2]
INVENTORY = REPO / "eval" / "results" / "figures" / "FIGURES.md"
CHAPTER = REPO / "thesis" / "report" / "chapters" / "06-evaluation.tex"


@pytest.fixture(scope="module")
def matrix() -> pd.DataFrame:
    return stats.load_runs(stats.FULL_DB)


@pytest.fixture(scope="module")
def summary(matrix: pd.DataFrame) -> pd.DataFrame:
    return stats.system_summary(matrix)


@pytest.fixture(scope="module")
def realism() -> pd.DataFrame:
    return stats.load_runs(stats.REALISM_DB)


@pytest.fixture(scope="module")
def built(matrix: pd.DataFrame, summary: pd.DataFrame, realism: pd.DataFrame) -> dict[str, str]:
    """Caption per figure stem, rebuilt from the committed runs."""
    trace = {"workload": "agentic", "tenant_mix": "uniform", "cluster_size": "medium", "rep": 0}
    ours, hpa = (stats.load_timeseries(stats.FULL_DB, system=s, **trace) for s in ("jcac", "hpa"))
    return {
        "fig01_cost_by_system": captions.cost(summary),
        "fig02_violation_by_system": captions.violation(summary),
        "fig03_pareto_cost_violation": captions.plane(summary),
        "fig04_jain_by_tenant_mix": captions.jain_by_mix(matrix),
        "fig05_cache_hit_by_workload": captions.hit_rate(matrix),
        "fig06_cost_by_cluster_size": captions.cost_by_cluster(matrix),
        "fig07_violation_by_workload": captions.violation_by_workload(matrix),
        "fig09_adaptation_trace": captions.adaptation(ours, hpa),
        "fig10_latency_p95": captions.latency(summary),
        "fig11_violation_step_share": captions.incidence(summary),
        "fig12_composite_objective": captions.objective(),
        "fig14_realism_pareto": captions.realism(realism, matrix),
        "fig15_adaptive_under_realism": captions.self_calibration(realism),
    }


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d[\d,]*(?:\.\d+)?", text))


def test_the_front_of_the_cost_violation_plane_has_three_members(summary):
    assert captions.front(summary) == ["jcac", "keda", "static"]


def test_the_plane_caption_names_the_front_and_every_dominated_system(summary):
    text = captions.plane(summary)
    assert "PolyForge, KEDA and Static" in text
    assert "HPA, FIRM and GPTCache" in text


def test_the_hardest_mix_is_premium_heavy_and_no_mechanism_is_credited(matrix):
    jain = matrix.pivot_table(index="system", columns="tenant_mix", values="mean_jain")
    assert {s for s in jain.index if jain.loc[s].idxmin() != "premium_heavy"} == {"static"}
    text = captions.jain_by_mix(matrix)
    assert "premium-heavy" in text and "every system but Static" in text and "credits no mechanism" in text


def test_self_calibration_raises_violation_and_the_caption_says_so(realism):
    means = realism.groupby("system").mean_violation.mean()
    assert means["jcac_adaptive"] > means["jcac"]
    text = captions.self_calibration(realism)
    assert "raises" in text and "lowers" not in text and "agentic" in text


def test_the_cache_is_bought_for_uncacheable_traffic_too(matrix):
    hit = matrix[matrix.workload == "ai_uncacheable"].groupby("system").cache_hit_rate.mean()
    assert hit["jcac"] > 1.5 * hit["hpa"]
    assert "uncacheable" in captions.hit_rate(matrix)


def test_a_caption_refuses_data_that_contradict_it(summary):
    dearer = summary.assign(total_cost_usd=summary.total_cost_usd.where(summary.index != "jcac", 1000.0))
    with pytest.raises(ValueError, match="no longer holds"):
        captions.cost(dearer)


def test_the_inventory_carries_the_captions_the_data_give(built):
    import figures

    committed = figures.read_inventory(INVENTORY)
    assert {stem: committed[stem] for stem in built} == built


def test_a_thesis_caption_quotes_no_number_its_figure_does_not_give(built):
    """The thesis words its captions itself; every number in one must be a number of the rebuilt caption."""
    chapter = CHAPTER.read_text(encoding="utf-8")
    for stem, caption in built.items():
        block = re.search(r"\\includegraphics\[[^]]*\]\{" + stem + r"\.pdf\}(.*?)\\end\{figure\}", chapter, re.S)
        assert block, f"{stem} is not in chapter 6"
        text = block.group(1).split(r"\caption", 1)[1].split(r"\label", 1)[0]
        text = re.sub(r"\\ref\{[^}]*\}|\\(?:evfile|dz)\{[^}]*\}|\{,\}", "", text)
        strange = _numbers(text) - _numbers(caption)
        assert not strange, f"{stem}: {sorted(strange)} not in the computed caption"
