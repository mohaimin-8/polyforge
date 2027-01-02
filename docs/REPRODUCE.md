# Reproducing PolyForge's results

The project ran in two programmes, and each has one command. Both work from a
clone alone: they rebuild the reports from committed data and compare them with
the committed text. They need Python 3.13.

On Windows, clone into a short folder or with `git clone -c core.longpaths=true`:
the longest path in the repository has 148 characters, and Windows stops at 260.

## Programme 1: the records in `research/analysis/`

```
pip install -r eval/requirements-reproduce.txt
python scripts/reproduce.py
```

The gate rebuilds **94 records** and **23 figures** into `reproduce_out/`
(gitignored) and compares each one with its committed version. It never writes
to the committed files. CI runs it on every push, on a clean checkout with no
DuckDB file (the `reproduce` job in `.github/workflows/ci.yml`, about 11
minutes), and fails if one record differs.

**Use the pinned file for reproduction.** `eval/requirements.txt` is
deliberately loose so the system keeps working as its dependencies move;
byte-identity is a claim about exact output and needs exact versions. The
records were written under pandas 2.2.3, numpy 2.2.3 and scipy 1.18.0.
Installing the loose file resolves to a newer pandas, which is how this gate
came to be green on the author's machine and red in CI from 2026-08-31 until
session 43.

### What this gate does not rebuild

Another 18 documents are outside the gate. The script lists them in `UNGATED`,
each with its full reason:

| why | documents |
|---|---|
| written by hand, or not a measurement | `RESULTS_MASTER.md` (the reading guide), `RESULTS_STRUCTREAL.md` and `COORD_GAP.md` (their numbers were recomputed and agree), `FORECAST_MR.md`, `THEORY_V2.md`, `OSF_REGISTRATION.md` |
| timings of the machine that ran them | `PLANNER_CELLS.md`, `PLANNER_SCALING.md`, `PLANNER_TIMING_SOLVERS.md` |
| a live campaign | `RESULTS_WIRE_ATTACK.md` |
| a public or licence-gated data set, or a model, that git does not carry | `FORECAST_TRACE_REAL.md` (BurstGPT), `FORECAST_AZURE.md` (Azure LLM 2024), `PSEUDO_TENANT.md` (both), `CACHE_PRECISION.md` and `SEMANTIC_CACHE.md` (LMSYS-Chat-1M), `RESULTS_CACHE_CEILING.md` (a sentence encoder) |
| the run databases on Zenodo | `BREAKEVEN_TIER.md`, `BREAKEVEN_TIER_V2.md` |

On 2026-12-24 the three records that need only the public traces and the two
break-even records were rebuilt from those inputs, and all five came out
identical. For the traces, run `research/traces/fetch_burstgpt.py` and
`research/traces/etl_azure_llm.py` first, then the record's script with
`POLYFORGE_ANALYSIS_OUT` set to a scratch folder.

### Figures

Figures are held to their data three ways, each printed on its own line of
the report: **figure content** — the platform-independent dump of what each
figure plots (`eval/results/figures/content/*.json`: every line, bar, scatter
offset, scale, limit, tick label and legend entry), compared byte for byte;
**figure captions** — each rebuilt figure's caption against the committed
`FIGURES.md` inventory the site publishes, and every committed figure's
presence in it (captions are outcome-aware text computed from the data, and
`figures.save()` upserts each one as it draws); **figure files** — the PDF and
PNG bytes, exact on the renderer that drew them and reported as
not-comparable on any other. The first two decide the verdict everywhere;
the third only where the renderer matches.

### Tiers: what reproduces from what

| tier | inputs | what re-derives |
|---|---|---|
| **git** (clean clone) | committed `eval/results/metrics_*.csv.gz` run-level exports, `agg_*.csv.gz` timeseries aggregates, security JSON/CSVs, trace-replay CSVs, and `eval/harness/trace_cache/window0.json.gz` | **all 94 gated records and all 23 figures** |
| **archive** (Zenodo DuckDBs restored into `eval/results/`; deposit [10.5281/zenodo.22801195](https://doi.org/10.5281/zenodo.22801195)) | + `raw_sim*.duckdb`, `ablations.duckdb`, `forecasters.duckdb`, `realism.duckdb`, `fairness_v2.duckdb`, … | the same, the two break-even records, and the per-step data for any *new* analysis |
| **rerun** (hours of compute) | `eval/experiments/*.yaml` via `python -m harness.runner`; the trace campaigns replay the 96 BurstGPT windows committed as `eval/harness/trace_cache/burstgpt96_w*.json.gz` | the raw databases themselves, seed-deterministic per run_id |
| **live** (author-gated hosts) | `docs/WAVE3_LIVE_RUNBOOK.md`, `docs/WAVE4_RENTED_HOST_RUNBOOK.md`, `PREREG_WAVE4_LIVE_PLANE.md` | the live campaign CSVs |

Every campaign has a committed run-level export, so a reviewer can check the
run-level data behind any headline number by reading a gzipped CSV. The archive
exists for work that needs the raw per-step data rather than the published
statistics.

### Why the exports are read with `float_precision="round_trip"`

`pandas.read_csv` defaults to a fast float parser that is **not** exact in the
last bit. The committed exports carry each value's exact shortest repr — the
text `414.35701789047914` is byte-for-byte what DuckDB held — but the default
parser returns `414.3570178904792` for it. One ulp, and enough: a rank test
downstream turned it into a p-value of 1.26e-11 where the record says 1.17e-11,
so `RESULTS_LAYERED_FIX.md` failed to reproduce on any machine without the
DuckDB — which is every reviewer's machine.

Every two-path loader (DuckDB when present, committed export otherwise) now
passes `float_precision="round_trip"`, which makes the export path
**bit-identical** to the database path: measured max |db − csv| across the
campaign's columns goes from 1.5e-11 to exactly 0.

Loaders whose only input is a CSV are deliberately left alone. Their records
were generated through the default parser, so changing it there would alter
published numbers rather than reproduce them.

### The one record input that is not a CSV

`RESULTS_TRACE_LIVE.md` replays window 0 of the BurstGPT trace through the
simulator to compare against the live sitting. The raw trace is 56 MB of
downloaded public dataset and is **not** vendored, so the window's projection
is committed instead — `eval/harness/trace_cache/window0.json.gz`, 5 KB, built
by `python -m harness.trace_demand --build-cache 0`.

`trace_demand.trace_window()` uses the raw trace when it is present and the
cache when it is not, so a clean clone rebuilds the record byte-identically.
Where the raw trace *is* present, `eval/tests/test_trace_cache.py` re-derives
the projection and compares it byte for byte, so a stale cache fails rather
than replaying quietly — the same rule `separation_mt_v3_walk.json` follows.

### Mechanics

- `research/analysis/stats.py` loads run-level metrics from the DuckDB
  when present and falls back to the campaign's committed csv.gz export
  otherwise — `load_runs`/`CSV_EXPORTS` for the shared projection,
  `load_campaign_runs` for the per-campaign matrices.
- Raw timeseries (millions of rows) stay in the Zenodo archives. Where an
  analysis needs them, git carries a committed **aggregate of exactly the
  query that analysis runs** (`eval/scripts/export_timeseries_agg.py`
  writes them; each `agg_*.csv.gz` names its consumer). That covers the
  chaos violation traces, the per-(system, tier) posture counts, the
  fairness worst-tenant rollup, and the two runs fig09 plots. The honest
  scope: these reproduce those records exactly, but computing a *different*
  statistic over the same timeseries needs the archive — and asking for a
  slice outside the committed one raises rather than silently returning
  nothing.
- Row order is part of the contract. Several campaigns report bootstrap CIs,
  and resampling under a fixed seed reads rows positionally, so the exports
  are written in the DuckDB's own row order and neither load path re-sorts.
  `load_runs` is the exception: its SQL has an `ORDER BY`, so its CSV branch
  re-applies exactly that sort.
- The exports round-trip DuckDB float32 columns (latency percentiles) at
  float32 precision (~1e-11 absolute) — seven orders of magnitude below
  the 4-significant-figure reporting precision.
- `POLYFORGE_ANALYSIS_OUT` / `POLYFORGE_FIG_DIR` redirect record and
  figure output; `scripts/reproduce.py` sets them so the committed
  (pre-registration-frozen) records are never overwritten, then reports
  MATCH / drift per record.
- Per-campaign analysis scripts outside the `run_analysis.py` chain
  (`live_chaos_p99.py`, `trace_matrix*.py`, `analysis_concurrency.py`,
  `analysis_tenant_scale.py`, …) read their committed campaign CSVs
  directly; their records name their exact inputs in their headers.

## Programme 2: the reports in `research/` and `testbed/`

```
pip install -r research/requirements-campaigns.txt
python scripts/reproduce_programme2.py
```

It runs 73 steps. Each step rebuilds its reports in place and asks `git diff`
whether a report changed, so start from a clean checkout. In the Zenodo
deposit's `repository/`, commit the shipped files once first: `git init -q &&
git add -A && git -c user.name=deposit -c user.email=deposit@invalid commit -qm
deposit`.

On GitHub's Linux machines, from a clean clone, 57 of them come out identical, 7
agree except in the last digits of some numbers (within 1e-6; the script prints
`numeric` and passes them; which steps these are can change with the processor),
and 9 are skipped, because they need downloaded data sets or third-party code
that the repository may not carry (2027-01-02, 18 minutes). Those nine come out
identical on the Windows laptop that holds these inputs (the same day). The
deposit gave the same as a clone when it was last tried, on 2026-12-25, before
the later campaigns. `--strict` asks for identical numbers too, and `--list`
prints the steps.

`research/PROGRAMME2.md` maps every work package to its files, its commands and
its reports. `codecheck.yml` lists the files the reproduction rebuilds.

## Related

- `eval/README.md` — harness design, database schema, replaying a run_id
- `docs/COMMIT_MAP.md` — which map resolves a commit hash cited in a record
- `docs/RELEASE_CHECKLIST.md` — Zenodo deposit / OSF registration steps
- `research/paper-ieee/`, `research/paper-jss/`, `research/paper-p2/` and
  `thesis/` — the documents that quote these records
