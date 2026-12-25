#!/usr/bin/env python3
"""What the thesis, the slides and the paper draft say that the records no
longer do -- listed mechanically, so the writing that will close the gap
starts from a checklist instead of a re-read.

The documents under thesis/ and research/paper/ were last written in July
2026 (session 23) and copy numbers from the records of that time. Since
then the adjudications withdrew the comparative cost claims
(RESULTS_EVICTION_PARITY, RESULTS_TRACE_PARITY, RESULTS_BUDGET_PARITY),
re-scored the -joint-control ablation against a competent comparator
(RESULTS_LAYERED_FIX), and thirty-odd records landed that no document cites
(the 24 h soak, the multi-node sitting, the live plane B1/B1'/B1'', the wire
attack, the S3 floor ...). The records are gated byte-for-byte by
scripts/reproduce.py; the prose that copies from them is not, so nothing
said which sentences had gone stale. This does. It changes no document.

Three checks:

  1. CONTRADICTED -- a curated table of the claims the adjudications
     withdrew or bounded: the regex that finds the claim in the tex, and
     what the record says now. A hit is a sentence the author must change.
  2. UNCITED -- every record the gate knows (RECORDS + CAMPAIGN_RECORDS +
     UNGATED in reproduce.py) that no document names by file or by
     hypothesis tag, newest first. Not all must be cited; each is a
     decision the author has not yet made.
  3. UNUSED FIGURES -- committed figures no document includes.

The output is docs/THESIS_DRIFT.md. `scripts/test_thesis_drift.py` fails
when the committed copy is behind a fresh build, so the list cannot go
quietly stale the way the documents did.

    python scripts/thesis_drift.py            # -> docs/THESIS_DRIFT.md
    python scripts/thesis_drift.py --out FILE
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = REPO_ROOT / "research" / "analysis"
FIGURES = REPO_ROOT / "eval" / "results" / "figures"
OUT = REPO_ROOT / "docs" / "THESIS_DRIFT.md"

DOCUMENTS = (
    # The thesis's abstract lives in main.tex, not in a chapter; until
    # 2026-12-21 it was outside this scan and still stated withdrawn claims bare.
    [REPO_ROOT / "thesis" / "report" / "main.tex"]
    + sorted((REPO_ROOT / "thesis" / "report" / "chapters").glob("*.tex"))
    + [REPO_ROOT / "thesis" / "slides" / "slides.tex"]
    + sorted((REPO_ROOT / "research" / "paper").glob("*.tex"))
    # The defence Q&A is prose that quotes the records too, and is rehearsed from.
    + [REPO_ROOT / "docs" / "DEFENSE_QA.md"]
)

# The public pages: read for withdrawn claims (check 1) only. They are not where a
# record gets cited, so checks 2 and 3 do not count them. Added 2026-12-23, when the
# README, the architecture page and the demo script still made claims the thesis had
# already withdrawn.
PUBLIC_PAGES = (
    REPO_ROOT / "README.md",
    REPO_ROOT / "ARCHITECTURE.md",
    REPO_ROOT / "docs" / "DEMO.md",
    REPO_ROOT / "docs" / "INDEX.md",
    REPO_ROOT / "docs" / "RELATED_WORK.md",
    REPO_ROOT / "docs" / "RELEASE_CHECKLIST.md",
    # Hand-written, and the page INDEX.md sends a reader to for "which number to cite".
    ANALYSIS / "RESULTS_MASTER.md",
)

# The claims the adjudications withdrew or bounded, as the tex spells them.
# Each regex runs over the raw tex of every document. "now" quotes the
# record's own reading (RESULTS_MASTER.md's scoreboard reconciles them).
CONTRADICTED = [
    ("BurstGPT cost -70% vs tuned HPA/KEDA/FIRM",
     r"[-−–]\s*70\s*\\?%",
     "withdrawn as a comparative claim. Every comparator carried a 1.4581× LRU "
     "inference charge and a pinned 128 MB cache; against `hpa_fair` the win "
     "shrinks to −52.2% and FAILS its pre-registered Wilcoxon (TP-H1a p=0.0133 "
     "vs Holm 0.01250, jcac dearer in 57.3% of windows); against comparators "
     "carrying jcac's own per-tenant budget rule BP-H1a/b FAIL (p=0.112/0.191). "
     "Citable now: the per-tenant budget is satisfiable only by a controller "
     "holding the tier knob — a feasibility statement, not a performance one.",
     "RESULTS_TRACE_PARITY.md, RESULTS_BUDGET_PARITY.md"),
    ("Azure LLM 2024 cost -42% per window",
     r"Azure.*[-−–]\s*42(\.5)?\s*\\?%|[-−–]\s*42(\.5)?\s*\\?%.*Azure",
     "withdrawn as a comparative claim: −7.1% at eviction parity (TP-H1a/b "
     "PASS), then −3.3%/−1.3% at budget parity (BP-H1a/b FAIL, p=0.379/0.91).",
     "RESULTS_TRACE_PARITY.md, RESULTS_BUDGET_PARITY.md"),
    ("BurstGPT cost p-value 4.3e-06",
     r"4\.3\s*(\{\\times\}|\\times|e-0?6)",
     "the p-value of a comparison that is withdrawn (see the −70% row).",
     "RESULTS_TRACE_PARITY.md"),
    ("1,800-run matrix: beats every tuned baseline on cost, d_z 0.66-1.12",
     r"0\.66\s*(--|–|-)\s*1\.12",
     "at eviction parity the matrix is cost-neutral against `hpa_fair` (+0.8%, "
     "EP-H1a FAIL); only −14.1% against `keda_fair` survives (p=3.8e-16).",
     "RESULTS_EVICTION_PARITY.md"),
    ("-joint-control ablation +2884% cost",
     r"2884",
     "rests on the `layered`/`gptcache` comparator's absorbing-tier defect "
     "(tiers ranked by name, de-escalation only below 0.3× target, so agentic "
     "traffic sticks at the dearest tier). Against a competent layer-local tier "
     "rule the ablation delta shrinks by −86.4% cost (LF-H1 PASS); the "
     "GPTCache composite-J comparison survives at the smaller margin (LF-H2 "
     "PASS). Do not cite +2884% without the caveat.",
     "RESULTS_LAYERED_FIX.md"),
    ("composite J p <= 5.5e-5 quoted for 'wins in every campaign'",
     r"5\.5\s*(\{\\times\}|\\times|e-0?5)",
     "the p-value stands for the comparison it scored, but that comparison used "
     "the published comparators; the 'wins J in every campaign' reading it was "
     "quoted for is withdrawn (see the 'beats every tuned baseline' row).",
     "RESULTS_FAIR_J.md"),
    # --- audit 2026-09-26 and the 2026-10-12 status -------------------------
    ("only Pareto-undominated system",
     r"only\s+Pareto[- ]undominated",
     "false: on mean cost and violation KEDA and static are also on the front "
     "(RESULTS.md computes the front since the 2026-09-26 audit).",
     "RESULTS.md"),
    ("composite J: beats every tuned baseline, in every campaign",
     r"beats every tuned|vs\.?\\?\s*every tuned baseline|\$J\$ in every campaign|"
     # 2026-12-23: how the older Q&A answers said it
     r"(?i:hpa/keda/(?:firm|concurrency)) on (?:paired )?J\b|\*J\* ranking and|"
     r"beats a (?:\*|\\emph\{)healthy|the rankings survived",
     "withdrawn: those campaigns scored the published comparators (LRU charge, "
     "pinned 128 MB cache, edge-of-grid tuning). Against fair comparators on "
     "fresh shared seeds J ties HPA (FJ-H1 FAIL, ΔJ −0.0037 = −0.9%) and beats "
     "KEDA by 7% (FJ-H2); with both re-tuned per cluster size it ties HPA and "
     "does not beat KEDA (RT-H1/H2 FAIL). The 53–60% win over the layered stack "
     "(FJ-H3, RT-H3 PASS) measured that stack's price-blind tier rule: with the "
     "tier pinned to the cheapest model the stack ties (JN-B1 FAIL) and on "
     "unseen demand it is better (HO-B1). Do not cite it as a joint-control win "
     "(until 2026-10-22 this row recommended citing it).",
     "RESULTS_FAIR_J.md, RESULTS_RETUNED.md, RESULTS_JOINTNESS.md, RESULTS_HELDOUT.md"),
    ("B1': the corrected controller beats all four live arms",
     r"beats (every one of the|all) four (comparators|arms)|controller beats every (?:one|arm)\b|"
     r"every arm at (?:equal|iso)|replica-only, cache-only|Won against .*replica-only|"
     r"^replica-only\s*&.*\byes\b",
     "three valid arms, not four: the replica-only arm ran with one tenant "
     "pinned to the large tier, so that comparison is void. The corrected "
     "controller beat tier-only (−17.7%), the published controller (−20.5%) and "
     "cache-only (−82.5%) on one host × two reps, in-sample; the five-seed "
     "replication was registered but not run (unfunded).",
     "ERRATUM_WAVE4_REPLICA_ONLY.md, RESULTS_WAVE4_CALIBRATED.md, PREREG_WAVE4_REPLICATION.md"),
    ("Phase 7 live ordinal check read as a ranking (DISAGREE)",
     r"DISAGREE",
     "that sitting's planner read zero demand for every tenant (RPSWindow was "
     "never populated before 2026-08-08), so its jcac arm held its initial "
     "configuration, and 10 of 12 runs were valid: a wiring check, not a ranking.",
     "ERRATUM_ZERO_DEMAND_PLANNER.md"),
    # --- final check-up 2026-10-14 ------------------------------------------
    ("Security: uncontested novelty",
     r"uncontested",
     "not novel: the timing side channel on a shared semantic cache is prior "
     "art (Early Bird, arXiv 2409.20002). The contribution is the measured "
     "defence frontier, and the wire execution ran over loopback on one host.",
     "RESULTS_MASTER.md, RESULTS_WIRE_ATTACK.md"),
    ("joint control dominates tuned per-layer baselines",
     r"dominates\s+tuned",
     "not shown: J ties fair and re-tuned HPA (FJ-H1, RT-H1 FAIL) and does not "
     "beat re-tuned KEDA (RT-H2 FAIL). Its 53–60% win over the layered stack "
     "(FJ-H3, RT-H3) measured that stack's price-blind tier rule (JN-B1 tie; "
     "HO-B1, the stack better on unseen demand), RETUNED's SLO guard fails, and "
     "every reading moves with J's lateness weight and cap (against re-tuned "
     "HPA the registered weight 2 is the crossover).",
     "RESULTS_FAIR_J.md, RESULTS_RETUNED.md, SENSITIVITY_FAIR.md, RESULTS_JOINTNESS.md, "
     "RESULTS_HELDOUT.md"),
    # --- final review 2026-10-16 and WIDTH 2026-10-22 -------------------------
    ("per-layer optima do not compose",
     r"do\s+(?:\\\w+\{)?not\}?\s+compose",       # the slides set "not" in \alert{}
     "not supported; under the published actuation the opposite holds. With "
     "every knob rate-limited (±2 replicas, one cache level per interval), joint "
     "and per-knob search are equivalent on all three plants tested (WD-H4) and "
     "differ on at most 1.04% of decisions. Coordination is worth ~1.6% of J on "
     "the matrix (JN-C1, equivalent), nothing with quality priced (QL-C1), and "
     "reverses on unseen demand (HO-C1). It pays only with ±8-replica steps on "
     "plants where AI work loads the replicas (WD-H1/H2 PASS; not on the "
     "live-fitted plant, WD-H3), and those steps raise J (WD-H5). The 53–60% "
     "layered-stack win measured a price-blind tier rule (JN-B1).",
     "RESULTS_JOINTNESS.md, RESULTS_QUALITY.md, RESULTS_HELDOUT.md, RESULTS_WIDTH.md"),
    # --- 2026-12-25: REFUSAL and H9 found where separate search does lose --------
    ("at most 4.5% in every registered setting",
     r"every registered setting|at most 4\.5\\?% in every$",
     "true for narrow steps on the plant as first registered. Where refused requests leave the "
     "replicas idle, joint search gained 5.5 to 20.3% (REFUSAL, 20 of 20 tests), and on programme "
     "2's plant at 16 times the load per-knob search lost 14.2% (H9, 7 of 7 claims).",
     "RESULTS_LEVEL.md, RESULTS_REFUSAL.md"),
    # --- 2026-12-23: the demo script's reading of the layered-stack result ------
    ("the layered-stack win read as the value of coordination",
     r"clearly beats controlling|uncoordinated control does not|fair test of jointness|"
     r"(?:same|three) knobs without\s+coordination",
     "not what it measured: the 53–60% (FJ-H3, RT-H3) came from that stack's "
     "price-blind tier rule. With the tier pinned to the cheapest model the stack "
     "ties (JN-B1), and with everything but the search held fixed joint control "
     "gains under 2% of J (JN-C1).",
     "RESULTS_JOINTNESS.md, RESULTS_LEVEL2.md"),
    # --- 2026-12-23: the fairness result, read against the corrected arms -------
    ("fairness lead stated without its scope",
     r"own turf|[Ff]airness wins|fairness above FIRM|Won\} on Jain|Jain itself|"
     r"two dedicated baselines|emergent\}? property of joint",
     "holds only against FIRM and the VTC-style arm as published (eviction charge, "
     "pinned 128 MB cache). Corrected per-layer arms mostly score higher on Jain: "
     "the cheapest-tier stack by 0.0123 [0.0040, 0.0223] and capped KEDA by 0.0066 "
     "[0.0003, 0.0130] on the JOINTNESS matrix, and all four per-layer arms on all "
     "five LEVEL substrates; LEVEL2's best variant led them on two of six. "
     "Descriptive: none of these campaigns registered a test on Jain.",
     "VTC_FAIRNESS.md, RESULTS_JOINTNESS.md, RESULTS_LEVEL.md, RESULTS_LEVEL2.md"),
    ("the first live sitting read as a running planner",
     r"12/12 valid|12 of 12 valid|loop runs live|control loop runs|plan hold carried|"
     r"live chaos still deferred|p99 live restatement|live\s+restatement is listed",
     "its planner read zero demand and never made a plan, and 10 of its 12 runs were "
     "valid: it shows the operator applying every policy on a cluster, not the loop. "
     "The live chaos sitting ran on the same defect, so LC-H1 could not have failed; "
     "live p99 was recorded there. Live runs after 2026-08-08 are unaffected.",
     "ERRATUM_ZERO_DEMAND_PLANNER.md, RESULTS_LIVE_CHAOS_P99.md"),
    # --- 2026-12-23: found by re-reading the Discussion chapter, which this gate
    # had passed while its "single load-bearing claim" was the withdrawn thesis ---
    ("SLO: parity with tuned HPA/KEDA at -43..-48% cost",
     r"43\D{1,14}48\}?\s*\\?%|parity on violation at roughly|violation parity at\b(?!.*published)",
     "holds only against the comparators as published. Against HPA re-tuned per "
     "cluster size the reading is a trade, 19.3% lower cost for 60.1% higher "
     "violation, and every SLO guard of that campaign failed (RT-H1).",
     "RESULTS_RETUNED.md"),
    ("joint control strictly better than any single-knob baseline",
     r"strictly\s+better\s+cost-at-fixed-fairness|wins for cost-sensitive|\bwin survives",
     "not shown: with corrected comparators J ties fair and re-tuned HPA (FJ-H1, "
     "RT-H1), and at a level field the joint controller passed no test against the "
     "capped stack that always uses the cheapest model (LEVEL, LEVEL2). The "
     "tier-price reruns kept the published comparators.",
     "RESULTS_FAIR_J.md, RESULTS_RETUNED.md, RESULTS_LEVEL.md, RESULTS_LEVEL2.md"),
    ("Proposition 1 stated for the two-sweep solver",
     r"two-sweep solver (?:returns|and bounded)|solver's two fixed sweeps|"
     r"by construction of the deployed solver",
     "false: two sweeps can leave a tenant a strictly better move (23 of 1,830 "
     "control cycles, audit 2026-09-26). It holds for the convergent solver "
     "(converge_sweeps), which every campaign from FAIR_J on uses.",
     "THEORY_V2.md"),
    ("GPU tier latency ratio 1:1.5:16.6",
     r"1\s*:\s*1\.5(?:16)?\s*:\s*16\.6",
     "superseded: the 7B row had spilled layers to the CPU. With every layer on "
     "two T4s the ratio is 1:1.475:1.518.",
     "RESULTS_TIER_RATIO_V2.md"),
]

# A registered hypothesis tag, as records_index.py reads it.
TAG = re.compile(r"\b([A-Z]{2,4}[0-9]?-H[0-9][a-z]?)\b")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True,
                          text=True, check=False).stdout.strip()


def last_commit_date(path: Path) -> str:
    return git("log", "-1", "--format=%cs", "--", str(path.relative_to(REPO_ROOT))) or "uncommitted"


def first_commit_date(path: Path) -> str:
    dates = git("log", "--diff-filter=A", "--format=%cs", "--follow", "--",
                str(path.relative_to(REPO_ROOT))).splitlines()
    return dates[-1] if dates else "uncommitted"


def gate_records() -> list[Path]:
    """Every record reproduce.py knows: gated or excused. The list is read
    out of the gate, never re-declared here."""
    spec = importlib.util.spec_from_file_location("reproduce", REPO_ROOT / "scripts" / "reproduce.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    names = ({r for r, _ in mod.RECORDS} | {r for _, _, r in mod.CAMPAIGN_RECORDS} | set(mod.UNGATED))
    found = []
    for name in sorted(names):
        hits = [ANALYSIS / name] if (ANALYSIS / name).exists() else list((REPO_ROOT / "eval" / "results").rglob(name))
        found.extend(hits)
    return found


def headline(record: Path) -> str:
    for line in record.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def rel(path: Path) -> str:
    """Repo-relative POSIX path; the path itself when it lies outside the repo (tests)."""
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def detex(text: str) -> str:
    """Enough of the tex to match a file name: `RESULTS\\_V2.md` -> `RESULTS_V2.md`."""
    return text.replace("\\_", "_")


# A withdrawn number may still appear in the text -- as history, beside its
# withdrawal. A mention is BARE (drift) only when no qualifier sits within
# two lines of it; qualified mentions are counted, not flagged.
QUALIFIED = re.compile(
    r"withdrawn|as tuned|caveat|published comparator|layered comparator|adjudicat|"
    r"not the (thesis's )?claim|history of the claim|no longer|superseded|WITHDRAWN|"
    r"smaller (number|margin)|percentage.*withdrawn|\(Not\)|never the|as published|"
    # "concurrency arm" and "learned (RL)" used to qualify the J claim, when
    # naming more campaigns meant "the list has grown"; the audit withdrew the
    # claim itself, so naming campaigns qualifies nothing any more.
    r"shrinks to|rank test|eviction parity|budget parity|withdrew|shrinks from",
    re.IGNORECASE)
QUALIFIER_WINDOW = 3


def contradicted(docs: dict[Path, str]) -> list[tuple[str, str, str, list[str], int]]:
    rows = []
    for label, pattern, now, record in CONTRADICTED:
        rx = re.compile(pattern)
        bare, qualified = [], 0
        for path, text in docs.items():
            lines = text.splitlines()
            for i, line in enumerate(lines, 1):
                if not rx.search(line):
                    continue
                window = "\n".join(lines[max(0, i - 1 - QUALIFIER_WINDOW):i + QUALIFIER_WINDOW])
                if QUALIFIED.search(window):
                    qualified += 1
                else:
                    bare.append(f"{rel(path)}:{i}")
        rows.append((label, now, record, bare, qualified))
    return rows


def uncited(docs: dict[Path, str], records: list[Path]) -> list[tuple[str, str, str]]:
    corpus = "\n".join(detex(t) for t in docs.values())
    rows = []
    for record in records:
        if record.name in corpus:
            continue
        tags = sorted(set(TAG.findall(record.read_text(encoding="utf-8", errors="replace"))))
        if any(tag in corpus for tag in tags):
            continue
        rows.append((first_commit_date(record), record.name, headline(record)))
    return sorted(rows, reverse=True)


def unused_figures(docs: dict[Path, str]) -> list[str]:
    included = set()
    for text in docs.values():
        for m in re.finditer(r"\\includegraphics(\[[^\]]*\])?\{([^}]*)\}", text):
            included.add(Path(m.group(2)).stem)
    return sorted(p.stem for p in FIGURES.glob("fig*.png") if p.stem not in included)


def build() -> str:
    docs = {p: p.read_text(encoding="utf-8", errors="replace") for p in DOCUMENTS if p.exists()}
    pages = {p: p.read_text(encoding="utf-8", errors="replace") for p in PUBLIC_PAGES if p.exists()}
    records = gate_records()
    newest = max((first_commit_date(r) for r in records), default="?")
    rows_c = contradicted({**docs, **pages})
    rows_u = uncited(docs, records)
    figs = unused_figures(docs)
    hit_c = [r for r in rows_c if r[3]]

    L = ["# Thesis drift — what the documents say that the records no longer do", "",
         "Generated by `scripts/thesis_drift.py`; changes no document. The records are "
         "gated byte-for-byte by `scripts/reproduce.py`; the documents that copy from them "
         "are prose, and this is the only check that reads it. Three lists: the claims the "
         "adjudications withdrew or bounded and where the tex still makes them; the records "
         "no document cites; the committed figures no document includes.", "",
         # No per-document commit dates: they would change on every commit that
         # touches a chapter and make this report stale without any drift.
         "## Documents", ""]
    L += [f"- `{rel(p)}`" for p in docs]
    L += ["", "Public pages, read for contradicted claims (section 1) only:", ""]
    L += [f"- `{rel(p)}`" for p in pages]
    L += ["", f"Newest record in the gate: **{newest}**. Records known to the gate: **{len(records)}**; "
          f"cited by at least one document: **{len(records) - len(rows_u)}**.", "",
          f"## 1. Contradicted claims — {len(hit_c)} of {len(rows_c)} still made bare in the text", "",
          "A mention counts as bare when no qualifier (withdrawn, as tuned, caveat, adjudicated, ...) "
          "sits within three lines of it; mentions that carry their withdrawal are counted in the last "
          "column and are not drift.", "",
          "| claim as written | bare, where | what the record says now | record | qualified mentions |",
          "|---|---|---|---|---|"]
    for label, now, record, where, qualified in rows_c:
        loc = "<br>".join(f"`{w}`" for w in where) if where else "— (none)"
        L.append(f"| {label} | {loc} | {now} | `{record}` | {qualified} |")
    L += ["", f"## 2. Records no document cites — {len(rows_u)}", "",
          "By file name or by any hypothesis tag the record names; newest first. Not every one "
          "belongs in the thesis; every one is a decision the author has not yet made.", "",
          "| first committed | record | headline |", "|---|---|---|"]
    for date, name, head in rows_u:
        L.append(f"| {date} | `{name}` | {head} |")
    L += ["", f"## 3. Committed figures no document includes — {len(figs)}", ""]
    L += [f"- `{f}`" for f in figs] or ["- none"]
    L.append("")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    args.out.write_text(build(), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
