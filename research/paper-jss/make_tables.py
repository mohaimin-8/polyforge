"""Generate the journal-only tables from the committed records.

    python make_tables.py        (from research/paper-jss/)

Writes tables/tab_alltests.tex: every p-valued registered test of the twelve
campaigns the paper reports, of the two re-tests that followed and of the
campaign on refusals, with the effect and interval its record prints and the
programme-wide multiplicity reading from HYPOTHESIS_LEDGER.md; and LEVEL's two
tables from its record. The other tables and figures come from journal_assets.py.
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANALYSIS = HERE.parent / "analysis"

# (record, campaign label) in the paper's order.
RECORDS = [
    ("RESULTS_FAIR_J.md", "FAIR\\_J"),
    ("RESULTS_RETUNED.md", "RETUNED"),
    ("RESULTS_JOINTNESS.md", "JOINTNESS"),
    ("RESULTS_ACTUATION.md", "ACTUATION"),
    ("RESULTS_QUALITY.md", "QUALITY"),
    ("RESULTS_HELDOUT.md", "HELDOUT"),
    ("RESULTS_WIDTH.md", "WIDTH"),
    ("RESULTS_REVIEWER_FOLLOWUP.md", "RV"),
    ("RESULTS_TRACE_AUDITED.md", "TA"),
    ("RESULTS_CACHE_SENSITIVITY.md", "CS"),
    ("RESULTS_BUDGET_MATCHED.md", "BM"),
    ("RESULTS_LEVEL.md", "LEVEL"),
]
# The registered re-tests that followed the twelve campaigns.
RETESTS = [
    ("RESULTS_LEVEL_LAG.md", "LEVEL\\_LAG"),
    ("RESULTS_LEVEL2.md", "LEVEL2"),
]

# The registered test of the exception that the last audit found.
REFUSALS = [("RESULTS_REFUSAL.md", "REFUSAL")]

LEVEL_ARMS = [
    ("jcac_level", "JC, level (treatment)"),
    ("jcac_level_decoupled", "JC, level, decoupled search"),
    ("jcac_converged", "JC, published"),
    ("layered_small_level_gated", "Cheapest-tier stack, budget-gated"),
    ("layered_small_level_capped", "Cheapest-tier stack, capped"),
    ("hpa_level_capped", "HPA, capped"),
    ("keda_level_capped", "KEDA, capped"),
    ("static_share", "Static equal share"),
]
LEVEL_KEYS = {"LV": "main", "MO": "mono", "LG": "lag", "HO": "held-out", "TR": "BurstGPT"}

EFFECT_HEADERS = ("ΔJ", "mean ΔJ_L", "mean DiD", "J narrow - J wide", "mean diff")
NUM = re.compile(r"[-+−]?\d+(?:\.\d+)?(?:e[-+]?\d+)?")


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def ledger() -> dict[str, list[dict]]:
    """Full-ledger rows per record: test, verdict, p, Holm, BY."""
    out: dict[str, list[dict]] = {}
    text = (ANALYSIS / "HYPOTHESIS_LEDGER.md").read_text(encoding="utf-8")
    body = text.split("## Full ledger", 1)[1].split("\n## ", 1)[0]
    for line in body.splitlines():
        if not line.startswith("| `RESULTS_"):
            continue
        c = cells(line)
        if len(c) < 7 or c[3] not in ("PASS", "FAIL"):
            continue
        out.setdefault(c[0].strip("`"), []).append(
            {"test": c[2], "verdict": c[3], "p": c[4], "holm": c[5], "by": c[6]})
    return out


def effects(record: str) -> dict[str, tuple[str, str]]:
    """Test id -> (effect, CI) from every table of the record whose rows start
    with a bold test id; the effect and CI columns are found by header."""
    out: dict[str, tuple[str, str]] = {}
    header: list[str] | None = None
    for line in (ANALYSIS / record).read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            header = None
            continue
        c = cells(line)
        if header is None:
            header = c
            continue
        if set(line.replace("|", "").strip()) <= set("-: "):
            continue
        m = re.fullmatch(r"\*\*(.+?)\*\*", c[0])
        if not m:
            continue
        eff = next((i for i, h in enumerate(header)
                    if any(h.startswith(k) or h == k for k in EFFECT_HEADERS)), None)
        ci = next((i for i, h in enumerate(header) if "CI" in h), None)
        if eff is None or ci is None or eff >= len(c) or ci >= len(c):
            continue
        out[m.group(1)] = (c[eff], c[ci])
    return out


def fmt_num(s: str) -> str:
    s = s.replace("−", "-")
    m = NUM.search(s)
    if not m:
        return s
    x = float(m.group(0))
    return f"${x:+.4f}$"


def fmt_ci(s: str) -> str:
    xs = [float(v.replace("−", "-")) for v in NUM.findall(s.replace("−", "-"))]
    if len(xs) != 2:
        return s
    return f"$[{xs[0]:+.4f},{xs[1]:+.4f}]$"


def fmt_p(s: str) -> str:
    try:
        x = float(s)
    except ValueError:
        return s
    if x < 1e-3:
        mant, exp = f"{x:.1e}".split("e")
        return f"${mant}\\times10^{{{int(exp)}}}$"
    return f"{x:.3g}"


def multiplicity(row: dict) -> str:
    if row["verdict"] != "PASS":
        return "--"
    if row["holm"] == "reject":
        return "Holm"
    if row["by"] == "reject":
        return "BY"
    return "family"


def level_tables() -> None:
    """tab_level_tests.tex and tab_level_arms.tex (journal_assets.py writes tab_campaigns.tex)."""
    text = (ANALYSIS / "RESULTS_LEVEL.md").read_text(encoding="utf-8")
    label = dict(LEVEL_ARMS)
    tests, coord = [], []
    for line in text.splitlines():
        c = cells(line) if line.startswith("|") else []
        if c and re.fullmatch(r"\*\*LV-[A-Z]\d\*\*", c[0]):
            comp = c[2].strip("`")
            tests.append(f"\\texttt{{{c[0].strip('*')}}} & {LEVEL_KEYS[c[1]]} & {label.get(comp, comp)} & "
                         f"{fmt_num(c[4])} & {fmt_ci(c[6])} & {c[10]} \\\\")
        if c and c[0].startswith("LV-C["):
            coord.append(f"\\texttt{{{c[0]}}} & {LEVEL_KEYS[c[1]]} & decoupled search & {fmt_num(c[2])} & "
                         f"{fmt_ci(c[3])} & {'EQ' if c[5] == 'EQUIVALENT' else 'not EQ'} at $\\pm0.01$ \\\\")
    body = ["% generated by make_tables.py -- do not edit",
            "\\begin{tabular}{@{}l l l r c l@{}}", "\\toprule",
            "Test & Substrate & Comparator & $\\Delta J_L$ & 95\\% CI & Verdict \\\\", "\\midrule"]
    body += tests + ["\\midrule"] + coord + ["\\bottomrule", "\\end{tabular}"]
    (HERE / "tables" / "tab_level_tests.tex").write_text("\n".join(body) + "\n", encoding="utf-8", newline="\n")

    section = text.split("## LV:", 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in section.splitlines():
        if not line.startswith("| `"):
            continue
        c = cells(line)
        arm = c[0].strip("`")
        rows.append(f"{label[arm]} & {float(c[1]):.4f} & {float(c[2]):.4f} & {float(c[4]):.2f} & "
                    f"{float(c[5]):.3f} & {c[9].rstrip('%')} & {c[10].rstrip('%')} \\\\")
        if arm == "jcac_converged":
            rows.append("\\midrule")
    arms = ["% generated by make_tables.py -- do not edit", "\\begin{tabular}{@{}l r r r r r r@{}}", "\\toprule",
            "Arm & $J_L$ & $J$ & Cost & Viol. & Shed & Over. \\\\",
            " & & & (\\$) & & (\\%) & (\\%) \\\\", "\\midrule"] + rows + ["\\bottomrule", "\\end{tabular}"]
    (HERE / "tables" / "tab_level_arms.tex").write_text("\n".join(arms) + "\n", encoding="utf-8", newline="\n")

    print("wrote tab_level_tests.tex, tab_level_arms.tex")


def record_lines(record: str, label: str, tests: list[dict]) -> list[str]:
    """One line per registered test of a record, its label on the first."""
    found = effects(record)
    lines = []
    for k, test in enumerate(tests):
        effect, ci = found.get(test["test"], ("", ""))
        lines.append(
            f"{label if k == 0 else ''} & \\texttt{{{test['test']}}} & "
            f"{fmt_num(effect) if effect else '--'} & {fmt_ci(ci) if ci else '--'} & "
            f"{fmt_p(test['p'])} & {test['verdict']} & {multiplicity(test)} \\\\")
    return lines


def all_tests_table() -> tuple[str, dict[str, tuple[int, int]]]:
    """The appendix table, and how many tests passed of how many: campaigns, re-tests, refusals."""
    led = ledger()
    heading = ["\\toprule", "Campaign & Test & Effect & 95\\% CI & $p$ & Verdict & Survives \\\\", "\\midrule"]
    blocks: list[str] = []
    counts: dict[str, tuple[int, int]] = {}
    for name, records in (("campaigns", RECORDS), ("re-tests", RETESTS), ("refusals", REFUSALS)):
        tests = [test for record, _ in records for test in led[record]]
        counts[name] = (sum(test["verdict"] == "PASS" for test in tests), len(tests))
        blocks += ["\n".join(record_lines(record, label, led[record])) for record, label in records]
    lines = ["% generated by make_tables.py -- do not edit", "\\begin{longtable}{@{}l l r c l l l@{}}",
             *heading, "\\endfirsthead", *heading, "\\endhead", "\\bottomrule", "\\endfoot",
             "\n\\midrule\n".join(blocks), "\\end{longtable}"]
    return "\n".join(lines) + "\n", counts


def main() -> int:
    level_tables()
    table, counts = all_tests_table()
    (HERE / "tables" / "tab_alltests.tex").write_text(table, encoding="utf-8", newline="\n")
    print("tab_alltests.tex:", ", ".join(f"{name} {passed}/{total}" for name, (passed, total) in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
