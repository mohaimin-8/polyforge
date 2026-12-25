"""docs/THESIS_DRIFT.md must be the list a fresh build produces, and the
claim patterns must find the sentences they exist to find.

Needs the full git history (record and document dates come from it), so the
currency check skips on a shallow clone rather than passing on wrong dates.

Run: python -m pytest scripts/test_thesis_drift.py -q
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _mod():
    spec = importlib.util.spec_from_file_location("thesis_drift", REPO_ROOT / "scripts" / "thesis_drift.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _shallow() -> bool:
    out = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=REPO_ROOT,
                         capture_output=True, text=True, check=False).stdout.strip()
    return out == "true"


def test_the_committed_report_is_what_a_fresh_build_produces():
    if _shallow():
        pytest.skip("shallow clone: the dates in the report come from git history")
    mod = _mod()
    committed = mod.OUT.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert committed == mod.build(), (
        "docs/THESIS_DRIFT.md is behind the documents or the records; "
        "run `python scripts/thesis_drift.py` and commit the result")


@pytest.mark.parametrize("label,sample", [
    ("BurstGPT cost -70% vs tuned HPA/KEDA/FIRM", r"on real BurstGPT demand: $-70\%$ cost vs.\ tuned"),
    ("Azure LLM 2024 cost -42% per window", "(-70% BurstGPT / -42% Azure cost at violation parity,"),
    ("BurstGPT cost p-value 4.3e-06", r"HPA/KEDA/FIRM ($p \le 4.3{\times}10^{-6}$, $n{=}96$)"),
    ("1,800-run matrix: beats every tuned baseline on cost, d_z 0.66-1.12", r"($\dz$ 0.66--1.12); on real"),
    ("-joint-control ablation +2884% cost", r"$-$joint $+2884\%$ cost"),
    ("composite J p <= 5.5e-5 quoted for 'wins in every campaign'",
     r"($p \le 5.5{\times}10^{-5}$) --- and is the only Pareto-undominated system"),
    # Audit 2026-09-26 and the 2026-10-12 status: each sample is a line the
    # thesis, slides or paper carried when the rows were added.
    ("only Pareto-undominated system", r"and is the only Pareto-undominated system --- non-dominated in 48 of"),
    ("composite J: beats every tuned baseline, in every campaign",
     r"together beats every tuned per-layer baseline on the composite objective in"),
    ("composite J: beats every tuned baseline, in every campaign",
     r"\small Wins composite $J$ vs.\ every tuned baseline"),
    ("composite J: beats every tuned baseline, in every campaign",
     r"$J$ in every campaign, incl.\ vs.\ a learned (RL) controller; the"),
    ("B1': the corrected controller beats all four live arms",
     r"the corrected controller beats every one of the four comparators on cost at"),
    ("B1': the corrected controller beats all four live arms",
     r"FAIL); the corrected controller beats all four arms at"),
    ("Phase 7 live ordinal check read as a ranking (DISAGREE)",
     r"Live ordinal check: DISAGREE; 24\,h soak (SK-H4 PASS, SK-H1/H3 FAIL);"),
    # WIDTH 2026-10-22: the paper's title and conclusion as they stood.
    ("per-layer optima do not compose",
     r"\title{Per-layer optima do not compose: joint replica, semantic-cache and"),
    ("per-layer optima do not compose", r"campaign. They do not compose. Returning to the contributions of"),
    ("per-layer optima do not compose", r"    Per-layer local optima do \alert{not} compose. A controller that plans"),
    # 2026-12-23: the Discussion chapter, the design chapter and the slides as they stood.
    ("SLO: parity with tuned HPA/KEDA at -43..-48% cost",
     r"final SLO claim --- parity at $-43\ldots{-48\%}$ cost --- is what survived,"),
    ("SLO: parity with tuned HPA/KEDA at -43..-48% cost",
     r"violation \emph{parity} with tuned reactive scalers at 43--48\% lower cost."),
    ("joint control strictly better than any single-knob baseline",
     r"strictly better cost-at-fixed-fairness decision quality than any single-knob"),
    ("joint control strictly better than any single-knob baseline",
     r"  \item \textbf{Tier-price sensitivity: measured, and the win survives.}"),
    ("Proposition 1 stated for the two-sweep solver",
     r"    \item \textbf{Prop.\ 1}: the two-sweep solver returns a"),
    ("Proposition 1 stated for the two-sweep solver",
     r"Both propositions hold \emph{by construction of the deployed solver}".replace(r"\emph{", "").replace("}", "")),
    ("GPU tier latency ratio 1:1.5:16.6", r"GPU-time costs --- the tier bench measured 1:1.5:16.6 latency ratios on real"),
    ("GPU tier latency ratio 1:1.5:16.6", r"bench measured 1:1.516:16.64 (same ordering, compressed scale). The"),
    # 2026-12-25: the central claim before the two campaigns that found its exception.
    ("at most 4.5% in every registered setting",
     "improved the composite objective by at most 4.5% in every registered setting."),
    ("at most 4.5% in every registered setting",
     r"planning them separately in every registered setting, and at a level field the"),
    ("at most 4.5% in every registered setting",
     "> all of it: joint planning improved the objective by at most 4.5% in every"),
    # 2026-12-23: what docs/DEMO.md told the author to say at the defence.
    ("the layered-stack win read as the value of coordination",
     "> The honest answer: joint control clearly beats controlling the three"),
    ("the layered-stack win read as the value of coordination",
     "disappears; the win over uncoordinated control does not. I report the tie."),
    ("the layered-stack win read as the value of coordination",
     "  one per knob. This is the fair test of jointness: same knobs, no coordination."),
    ("the layered-stack win read as the value of coordination",
     "Against the layered stack, which has the same knobs without coordination,"),
    ("the layered-stack win read as the value of coordination",
     "  That is the price of three knobs without coordination."),
    # 2026-12-23: the fairness result as the abstract, chapter 6, the slides, the
    # Q&A and the README stated it, with no word on the corrected comparators.
    ("fairness lead stated without its scope",
     "LMSYS-Chat-1M prompts with measured hit precision; fairness above FIRM- and"),
    ("fairness lead stated without its scope",
     r"Fairness & \textbf{Won} on Jain (two dedicated baselines) &"),
    ("fairness lead stated without its scope",
     r"measured fairness wins are an \emph{emergent} property of joint capacity"),
    ("fairness lead stated without its scope",
     r"        \item vs.\ tuned VTC-replica: higher \emph{Jain itself} (0.9705 /"),
    ("fairness lead stated without its scope",
     r"    \item Fairness wins at stated altitude; own term nulled in public."),
    ("fairness lead stated without its scope",
     "The composite-J wins, the fairness wins, the forecasting boundary and the"),
    ("fairness lead stated without its scope",
     "- **VTC-replica baseline (OSDI '24 re-implementation) beaten on its own turf:** tuned"),
    # 2026-12-23: older Q&A answers (12, 13, 19, 24, 27) that nothing had marked.
    ("composite J: beats every tuned baseline, in every campaign",
     "tuned HPA/KEDA/FIRM on paired J at p ≤ 5.3e-22 with d_z −1.64…−1.85 and"),
    ("composite J: beats every tuned baseline, in every campaign",
     "jcac_anchored beats tuned hpa/keda/concurrency on J, |d_z| 1.02–1.22,"),
    ("composite J: beats every tuned baseline, in every campaign",
     "both fail (BP-H1a/b). The *J* ranking and the forecasting boundary in this answer stand;"),
    ("composite J: beats every tuned baseline, in every campaign",
     "controllers blind. A dead planner for one minute still beats a *healthy* HPA"),
    ("composite J: beats every tuned baseline, in every campaign",
     r"        dead planner for one minute still beats a \emph{healthy}"),
    ("composite J: beats every tuned baseline, in every campaign",
     "The honest summary: the forms were varied, the rankings survived, and"),
    ("SLO: parity with tuned HPA/KEDA at -43..-48% cost",
     "standing claim is unchanged: **parity on violation at roughly a third the"),
    # 2026-12-23: chapters 6 and 8 and the Q&A, against ERRATUM_ZERO_DEMAND_PLANNER.md.
    ("the first live sitting read as a running planner",
     r"full mirrored slice completed with \textbf{12/12 valid runs} (\{jcac, hpa\}"),
    ("the first live sitting read as a running planner",
     r"What the live campaign establishes: the full \jcac{} loop runs live"),
    ("the first live sitting read as a running planner",
     "does establish: the full jcac loop runs live under a mechanical actuation"),
    ("the first live sitting read as a running planner",
     'inert there. "The loop runs live" is proven; "the joint optimisation\'s benefit'),
    ("the first live sitting read as a running planner",
     r"  \item \textbf{Chaos measured in simulation; live chaos still deferred.}"),
    ("the first live sitting read as a running planner",
     r"        percentile; p99 live restatement is future work, not silently"),
    # 2026-12-23: the same void comparison in a figure caption, a table row and
    # sentences the first pattern missed because they wrap or reword it.
    ("B1': the corrected controller beats all four live arms",
     r"  \polyforge{} (published), replica-only, cache-only, tier-only.}"),
    ("B1': the corrected controller beats all four live arms",
     r"Figure~\ref{fig:calibrated-plane}): the corrected controller beats every one"),
    ("B1': the corrected controller beats all four live arms",
     r"replica-only             & 26.7047 & $-26.4397$ & $-99.0\%$ & $[-1.0781, -0.6507]$ & yes \\"),
    ("B1': the corrected controller beats all four live arms",
     r"  zero is a win. Won against the published controller, replica-only,"),
    ("B1': the corrected controller beats all four live arms",
     "controller then beat every arm at iso-fairness with intervals that survive"),
    ("B1': the corrected controller beats all four live arms",
     "   the corrected controller beats every arm in joint_stress with paired-bootstrap"),
    ("SLO: parity with tuned HPA/KEDA at -43..-48% cost",
     "  −0.0028 p=0.38). The standing result is unchanged: **violation parity at"),
])
def test_each_claim_pattern_finds_the_sentence_it_exists_for(label, sample):
    mod = _mod()
    pattern = next(p for lbl, p, _, _ in mod.CONTRADICTED if lbl == label)
    assert re.search(pattern, sample), f"{label!r}: pattern misses {sample!r}"


def test_the_compose_pattern_ignores_the_open_question():
    # The abstract asks whether the optima compose; only the answer "they do
    # not" is the contradicted claim.
    mod = _mod()
    pattern = next(p for lbl, p, _, _ in mod.CONTRADICTED if lbl == "per-layer optima do not compose")
    assert not re.search(pattern, "sound alone; whether their local optima compose had not been tested. We")
    assert not re.search(pattern, r"  \textbf{Question: do per-layer local optima compose?}")


@pytest.mark.parametrize("sample", [
    # What the chapters say now: the same subjects, none of the withdrawn claims.
    r"\begin{proposition}[Block-coordinate optimality of the convergent solver]",
    r"T4s (\evfile{RESULTS\_TIER\_RATIO\_V2.md}): 1:1.475:1.518 with every layer on two",
    r"SLO & against re-tuned HPA, $-19\%$ cost at $+60\%$ violation (RT-H1); parity",
])
def test_the_2026_12_23_patterns_ignore_the_corrected_sentences(sample):
    mod = _mod()
    added = mod.CONTRADICTED[-4:]
    assert added[0][0].startswith("SLO: parity") and added[-1][0].startswith("GPU tier")
    assert not [label for label, pattern, _, _ in added if re.search(pattern, sample)]


def test_the_fairness_pattern_ignores_the_bounded_statement():
    # The lead over the two published baselines stands; what the gate hunts is
    # that lead told as if it were a lead over well-tuned per-layer control.
    mod = _mod()
    pattern = next(p for lbl, p, _, _ in mod.CONTRADICTED
                   if lbl == "fairness lead stated without its scope")
    for sample in ("LMSYS-Chat-1M prompts with measured hit precision; a higher Jain's index than",
                   "- **\"Is your controller fairer?\"** Than FIRM and a VTC-style divider as",
                   r"\emph{Fairness.} The lead on Jain's index over FIRM and a VTC-style divider, both"):
        assert not re.search(pattern, sample), sample


def test_the_live_arms_pattern_ignores_the_three_valid_arms():
    mod = _mod()
    pattern = next(p for lbl, p, _, _ in mod.CONTRADICTED
                   if lbl == "B1': the corrected controller beats all four live arms")
    for sample in ("FAIL); the corrected controller beats the three valid arms at",
                   r"  \polyforge{} (published), cache-only and tier-only. The replica-only row is",
                   r"replica-only (void)      & 26.7047 & --- & --- & --- & void \\"):
        assert not re.search(pattern, sample), sample


def test_the_live_sitting_pattern_ignores_the_later_live_runs():
    # The three-knob plane and the soak ran after the fix; saying so is no drift.
    mod = _mod()
    pattern = next(p for lbl, p, _, _ in mod.CONTRADICTED
                   if lbl == "the first live sitting read as a running planner")
    for sample in ("- **Live cluster.** The full three-knob loop has run live on a rented L40S host:",
                   r"  \item \textbf{All three knobs have run live on one host only.} On the kind",
                   "The demand window was fixed first, and the loop has run live since (B1, B1')."):
        assert not re.search(pattern, sample), sample


def test_the_public_pages_make_no_withdrawn_claim():
    # The front door (README, architecture, demo script, ...) went stale for two
    # months while the thesis was corrected, because nothing read it.
    mod = _mod()
    pages = {p: p.read_text(encoding="utf-8") for p in mod.PUBLIC_PAGES}
    assert {p.name for p in pages} >= {"README.md", "ARCHITECTURE.md", "DEMO.md"}
    assert not [(label, where) for label, _, _, where, _ in mod.contradicted(pages) if where]


def test_a_public_page_is_read_for_claims_but_is_no_citation(tmp_path, monkeypatch):
    mod = _mod()
    page = tmp_path / "page.md"
    page.write_text("RESULTS_ONLY_HERE.md shows per-layer optima do not compose.", encoding="utf-8")
    record = tmp_path / "RESULTS_ONLY_HERE.md"
    record.write_text("# a record only the page names", encoding="utf-8")
    monkeypatch.setattr(mod, "DOCUMENTS", ())
    monkeypatch.setattr(mod, "PUBLIC_PAGES", (page,))
    monkeypatch.setattr(mod, "gate_records", lambda: [record])
    monkeypatch.setattr(mod, "first_commit_date", lambda _: "2026-12-23")
    report = mod.build()
    assert f"`{page.as_posix()}:1`" in report          # the claim is found
    assert "## 2. Records no document cites — 1" in report  # and cites nothing


def test_no_row_still_recommends_the_layered_stack_win():
    # JOINTNESS (2026-10-16) showed FJ-H3/RT-H3 measured a price-blind tier
    # rule; a row telling the author to cite them would re-introduce the claim.
    mod = _mod()
    for label, _, now, _ in mod.CONTRADICTED:
        assert "cite that instead" not in now, label


def test_a_withdrawn_number_beside_its_withdrawal_is_not_drift(tmp_path):
    mod = _mod()
    bare = tmp_path / "bare.tex"
    bare.write_text(r"on real BurstGPT demand: $-70\%$ cost vs.\ tuned HPA/KEDA/FIRM.", encoding="utf-8")
    qualified = tmp_path / "qualified.tex"
    qualified.write_text("cost $-70\\%$ against the baselines as tuned\n"
                         "--- withdrawn as a like-for-like comparison.", encoding="utf-8")
    rows = {r[0]: r for r in mod.contradicted({p: p.read_text(encoding="utf-8") for p in (bare, qualified)})}
    label, _, _, where, n_qualified = rows["BurstGPT cost -70% vs tuned HPA/KEDA/FIRM"]
    assert where == [f"{bare.as_posix()}:1"]
    assert n_qualified == 1


def test_naming_the_rl_or_concurrency_campaign_no_longer_qualifies_a_j_claim(tmp_path):
    # Before the audit those names marked the 'list has grown' reading; after
    # it the whole claim is withdrawn, so listing more campaigns qualifies
    # nothing (slides.tex carried exactly this line).
    mod = _mod()
    doc = tmp_path / "slides.tex"
    doc.write_text(r"$J$ in every campaign, incl.\ vs.\ a learned (RL) controller; the", encoding="utf-8")
    rows = {r[0]: r for r in mod.contradicted({doc: doc.read_text(encoding="utf-8")})}
    _, _, _, where, n_qualified = rows["composite J: beats every tuned baseline, in every campaign"]
    assert where == [f"{doc.as_posix()}:1"] and n_qualified == 0


def test_the_azure_pattern_ignores_another_papers_minus_42():
    mod = _mod()
    pattern = next(p for lbl, p, _, _ in mod.CONTRADICTED if lbl.startswith("Azure"))
    assert not re.search(pattern, r"service gaps $-42\%$ vs.\ VTC; locality; efficiency)")


def test_uncited_means_named_by_neither_file_nor_hypothesis_tag(tmp_path):
    """Independent of what the thesis cites today: a document naming a
    record by its tex-escaped file name excludes it, one naming a hypothesis
    tag the record carries excludes it, and an empty corpus excludes none."""
    mod = _mod()
    records = mod.gate_records()
    everything = {name for _, name, _ in mod.uncited({}, records)}
    assert everything == {r.name for r in records}
    by_file = {tmp_path / "a.tex": r"see \evfile{RESULTS\_V2.md} for the v2 matrix"}
    assert "RESULTS_V2.md" not in {n for _, n, _ in mod.uncited(by_file, records)}
    by_tag = {tmp_path / "b.tex": "the damped controller failed WL-H6 and WL-H7"}
    assert "RESULTS_WAVE4_DWELL.md" not in {n for _, n, _ in mod.uncited(by_tag, records)}


def test_the_thesis_cites_the_records_behind_every_figure_it_includes():
    mod = _mod()
    docs = {p: p.read_text(encoding="utf-8", errors="replace") for p in mod.DOCUMENTS if p.exists()}
    names = {name for _, name, _ in mod.uncited(docs, mod.gate_records())}
    for record in ("RESULTS.md", "ADVANCED.md", "RESULTS_RISK.md", "RESULTS_RISK_BUDGET.md",
                   "RESULTS_WAVE4_CALIBRATED.md", "RESULTS_WAVE4_DWELL.md"):
        assert record not in names, f"a figure from {record} is in the thesis but the record is never cited"


def test_the_thesis_abstract_has_the_length_the_department_asks_for():
    """350 to 500 words. The text that stands for a pending result counts, because the result will take its place."""
    tex = (REPO_ROOT / "thesis" / "report" / "main.tex").read_text(encoding="utf-8")
    body = tex.split(r"\addcontentsline{toc}{chapter}{Abstract}")[1].split(r"\clearpage")[0]
    body = re.sub(r"\\pending\{([^}]*)\}", r"\1", body)
    words = [w for w in re.split(r"[\s~]+", re.sub(r"\\[a-zA-Z]+|[{}$]", " ", body)) if re.search(r"\w", w)]
    assert 350 <= len(words) <= 500, len(words)
