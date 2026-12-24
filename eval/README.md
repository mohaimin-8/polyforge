# PolyForge evaluation (M9: W33–W36)

Everything programme 1's evaluation is built from: a YAML-driven
experiment harness, five tuned baselines, the run matrices, the raw
results, and the validation tooling. One command runs a full experiment
from a clean state; every experiment lands in one DuckDB file with the
same schema.

```
eval/
  harness/        experiment engine: config, workloads, systems, backends, DB
  experiments/    one YAML per campaign: smoke.yaml (50 runs) · full.yaml (1,800) · ablations.yaml (500) · …
  baselines/      tune.py grid search · tuned.yaml · grids/*.csv · TUNING.md
  scripts/        validate_results · spot_check · ks_check · archive_zenodo
  infra/terraform Hetzner 4-node k3s cluster for the cloud runs (W35a)
  results/        DuckDB databases + DAILY.md burn log (gitignored except logs)
  tests/          harness unit tests (pytest)
```

## Quickstart

```bash
cd eval
pip install -r requirements.txt
python -m pytest tests -q                     # harness self-test
python -m harness.runner experiments/smoke.yaml --dry-run
python -m harness.runner experiments/smoke.yaml --workers 4
python scripts/validate_results.py experiments/smoke.yaml
python scripts/spot_check.py experiments/smoke.yaml --n 10
```

## The experiment model

An experiment YAML names the factors; the harness expands the cross
product into runs:

    systems × workload classes × tenant mixes × cluster sizes × reps

- **Systems** — `jcac` (PolyForge) plus baselines `hpa`, `keda`, `firm`,
  `static`, `gptcache`, plus ablations `jcac_no{classifier,joint,eviction,fairness}`,
  plus the arms of the later campaigns (120 in all: layered and decoupled stacks,
  re-tuned and budget-capped autoscalers, forecasters). Definitions:
  `harness/systems.py`; each campaign's YAML names its arms.
- **Workload classes** — the five W26 taxonomy classes made executable
  (`harness/workloads.py`).
- **Tenant mixes** — who shares the cluster: `uniform`, `premium_heavy`,
  `besteffort_heavy`, `whale`.
- **Cluster sizes** — how much cluster there is to share: `small`,
  `medium`, `large`.
- **Reps** — independent Poisson-jittered draws of the same scenario.

Every run has a deterministic `run_id` (hash of all identity factors) and
a seed derived from it: replaying a run_id reproduces its metrics exactly,
resume skips already-valid runs, and no result can be silently mixed
across schema versions.

## Result schema (DuckDB)

One database per experiment, four tables, joined on `run_id`.

| table | one row per | columns |
|---|---|---|
| `runs` | run, with its latest outcome | `run_id`, `experiment`, `backend`, `system`, `workload`, `tenant_mix`, `cluster_size`, `rep`, `seed`, `steps`, `status` (valid, invalid or failed), `attempts`, `wall_s`, `tenants`, `error`, `harness_version`, `recorded_at` |
| `run_attempts` | execution attempt, never replaced (databases written from 2026-09-26 on) | `run_id`, `attempt`, `outcome`, `error`, `recorded_at` |
| `metrics` | **valid** run | `run_id` and the columns below |
| `timeseries` | step and tenant, for the first `timeseries_reps` repetitions of the YAML | `run_id`, `step`, `tenant`, `replicas`, `cache_mb`, `tier`, `cost_usd`, `violation`, `crud_p95_ms`, `ai_p95_ms`, `cache_hit_rate` |

Analysis must select `status = 'valid'` via the `metrics` table; failed or
invalid runs keep their error strings in `runs` and never reach analysis.

`recorded_at` is UTC in rows of harness 1.1.0. Rows of harness 1.0.0 hold the
local time of the machine that ran them (UTC+6 on the laptop, UTC on cloud
hosts).

Columns of `metrics`. A tenant-step is one tenant in one control interval.

| column | meaning |
|---|---|
| `total_cost_usd` | cost of the whole run: infrastructure plus model tier |
| `mean_violation` | how far p95 latency is over its target, as a fraction of the target (capped at 1 per request family, weighted by traffic), averaged over tenant-steps |
| `violation_step_share` | share of tenant-steps with any violation |
| `mean_jain` | Jain's index of the tenants' satisfaction (1 − violation), averaged over steps |
| `cache_hit_rate` | share of AI traffic answered from the cache |
| `crud_p95_ms`, `ai_p95_ms` | p95 latency over the tenant-steps that carry this traffic |
| `crud_p99_ms`, `ai_p99_ms` | p99 latency, live runs only |
| `steps` | control intervals scored |
| `mean_excess` | the violation without the cap at 1 |
| `tier_none_step_share` | share of tenant-steps with the AI service switched off (tier `none`) |
| `budget_overrun_step_share` | share of tenant-steps that cost more than the tenant's budget for one step |
| `clamp_violation_step_share` | share of tenant-steps that moved more than 2 replicas or one cache level |
| `plan_fallback_share` | share of tenant plans taken from the fallback because no candidate was feasible |
| `plan_repaired_share` | share of tenant plans that the decoupled controller's arbiter repaired |
| `capped_cycle_share` | share of planning cycles that hit the sweep cap |
| `coordination_disagreement_share` | share of joint best responses that the decoupled search would have chosen differently |
| `mean_quality_loss` | answer-quality loss per tenant-step |
| `ai_shed_request_share` | AI requests that no model answered, over AI requests offered |
| `shed_request_share` | the same requests, over all requests offered |
| `cost_per_served_request` | total cost over the requests served (offered minus shed) |

The columns from `crud_p99_ms` down (except `steps`) were added as the
campaigns needed them. A database older than a column does not have it, and a
run that does not measure it holds NULL. They are for reporting; only the
answer-quality campaign puts one of them (`mean_quality_loss`) into its score.

## Backends

- **`sim`** (verified) — replays through `research/jcac_sim`, the shared
  system model every controller is scored against. Runs anywhere; this is
  what produced the archived result databases.
- **`cluster`** (**verified live**: the `hpa` arm in session 16d, `jcac` and the
  one-knob arms in B1, 2026-09-15) — provisions a kind
  cluster per run, deploys the Helm chart variant, replays demand with a
  generated k6 script, and collects metrics from the control plane.
  Requires Docker/kind/kubectl/helm/k6 (`harness.cluster_backend.preflight()`
  tells you what is missing). A Docker-capable environment is one click away:
  `.devcontainer/` gives GitHub Codespaces every preflight tool, and
  `scripts/phase7_kind_run.sh` is the whole runbook (build image → side-load
  into kind → run `experiments/phase7_live.yaml`). Integration-point status
  for the first live run:
  1. `control-plane eval-export` — **DONE** (session 16b, unit-tested):
     dumps the pod's observed metrics in the schema above. The infra-cost
     component is injected via `--infra-cost-usd` because replica-hours are
     not visible in-pod; wiring that flag from the harness lands with the
     first live run.
  2. Helm values used by `HELM_VALUES_BY_SYSTEM` wired into the chart —
     **hpa + jcac wired (sessions 16d, 17)**: `autoscaling.hpa.*` is a real
     autoscaling/v2 HPA (metrics-server installed per run), the eval base
     values run the pod self-contained (SQLite on emptyDir, no ingress,
     limiter opened), and the hpa arm is verified end-to-end
     (`experiments/phase7_smoke.yaml`). The `jcac` arm (**verified live, B1
     executed and scored 2026-09-15**): `operator_install_plan()` installs
     the operator chart with the planner, creates per-tenant Tenant/Policy/Budget
     CRs mirroring the sim world, and ends with `kubectl wait
     --for=condition=Applied` on every Policy — the honesty gate is
     executable, so a run in which the operator never scaled the target
     fails before any load. Capacity parity is a cell property: every arm
     starts at the sim's initial world (2 replicas x tenants) under the
     cell's cluster-size replica ceiling. KEDA, FIRM, GPTCache and the
     ablations have no live wiring; the harness refuses every arm outside
     `LIVE_WIRED_SYSTEMS` (`harness/cluster_backend.py`).
     **Scope disclosure for the ordinal figure**: the replay data plane
     burns fixed CPU per request kind, so the cache-size and model-tier
     knobs are inert live — the live jcac-vs-hpa comparison validates the
     replica-control projection of the joint controller, and its figure
     caption must say so (docs/DEFENSE_QA.md §2).
  3. `/v1/tenants/{tenant_id}/workloads/replay` data-plane endpoint —
     **DONE (session 16d)**: burns CPU per the sim's work-unit table so
     real autoscalers see genuine load, records telemetry for eval-export;
     `execute()` provisions tenants + API keys via the chart's admin
     Secret, exports `TOKEN_<tenant>` to k6 over a port-forward, meters
     replica-seconds during the load window, and injects the infra cost
     into eval-export (closing point 1's flag wiring).

## Latency metric note (deliberate deviation)

The roadmap says "p99 latency"; the model's latency estimator produces
p95 (`P95_FACTOR` in `research/jcac_sim/model.py`), so the sim-backend
metric is **p95** and is reported as such everywhere. The cluster backend
measures real percentiles and can report both; do not silently relabel.

Latency is also **request-level**, not token-level: the model does not
represent continuous-batching dynamics (TTFT vs TPOT, heavy-tailed decode
lengths, head-of-line blocking inside an engine). PolyForge's claims are
scoped to portfolio-level capacity decisions; token-level latency belongs
to the llm-d-class actuation layer underneath (docs/RELATED_WORK.md §4,
docs/DEFENSE_QA.md §9/§11).

## Reproducing the committed results

```bash
python -m harness.runner experiments/full.yaml --workers 4       # ~1 h wall
python -m harness.runner experiments/ablations.yaml --workers 4  # ~25 min
python scripts/validate_results.py experiments/full.yaml
python scripts/spot_check.py experiments/full.yaml --n 10
python scripts/ks_check.py
python scripts/archive_zenodo.py    # ready-to-upload Zenodo bundle
#   creators come from eval/zenodo_creators.json ([{"name": "Family, Given", ...}]);
#   without it the deposit carries a placeholder and the build says so
```

Statistical analysis and figures: `research/analysis/` (W36).

One-command reproduction of every generated record and figure from the
committed data (never touching the frozen originals): `python
scripts/reproduce.py` from the repo root — tiers and mechanics in
`docs/REPRODUCE.md`.
