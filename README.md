# PolyForge

PolyForge is a thesis-grade platform engineering research project for adaptive multi-tenant backend infrastructure that hosts hybrid CRUD and AI workloads.

Its controller observes tenant traffic, classifies workload behavior, and decides replicas, cache budget and model tier together. The research question is whether, and when, that beats controlling each layer on its own.

**Start here**: [docs/INDEX.md](docs/INDEX.md) (documentation map) · [ARCHITECTURE.md](ARCHITECTURE.md) (system tour) · [research/analysis/RECORDS_INDEX.md](research/analysis/RECORDS_INDEX.md) (every record, generated) · [research/analysis/RESULTS_MASTER.md](research/analysis/RESULTS_MASTER.md) (reconciled summary of the contested results) · [eval/README.md](eval/README.md) (evaluation + results) · [CONTRIBUTING.md](CONTRIBUTING.md) · [docs/adr/](docs/adr/) (design decisions)

## Where the research stands (2027-01-02)

**In short.** The project set out to show that deciding replicas, semantic cache and
model tier together beats controlling each layer on its own. Its registered campaigns do
not show that. When one step may move a knob only a little, per-layer optima very nearly
compose: joint planning improved the objective by at most 4.5% in every campaign on the
plant as first registered, and at a level field the joint controller passed no test
against the capped stack that always uses the cheapest model (six registered tests). One
exception is confirmed by two registered campaigns, on two different simulated plants: loops that may
refuse requests can keep each other refusing. Where refusals leave the replicas idle,
joint planning gains 5.5 to 20.3%; on the second study's plant under heavy load, separate
control loses 14.2%. Letting the loops decide in turn, the replicas first, gives most of that
back without a joint planner. On real servers (H11, 504 live runs) two knobs that do not know of each
other cost 42.5% more than one decision about both, and 4.4% more when they are moved in turn. The thesis (`thesis/report/`) states this and names the old claim as withdrawn.

- **The level field (November 2026).** Three campaigns removed the audited leaks on both
  sides: refused requests are charged, every arm is held to the cluster caps, and a
  per-layer stack with a budget-aware gateway is the comparator for keeping a budget. The
  corrected controller passed one of eleven registered tests: on the BurstGPT windows it
  beat the budget-gated stack by 2.7% (`RESULTS_LEVEL.md`). Its best variant, found by
  `RESULTS_LEVEL_LAG.md`, passed three of nineteen: against the budget-gated stack on the
  main matrix, and against the cost-aware gated stack and capped HPA under measured GPU
  prices (`RESULTS_LEVEL2.md`). On the held-out workloads every comparator tested was
  better.
- **What a refused request costs (December 2026).** The simulated replicas do a refused
  request's full work, a choice nobody had examined. With a twentieth of it, the best
  variant would pass eight of the nineteen tests, though still none against the capped
  stack on the cheapest model (exploratory, `EXPLORATORY_RERUNS.md`, sections 14 to 19).
  And a trap opens for a controller that lets its replicas go as soon as the load falls:
  the gateway refuses because replicas are short, and the autoscaler drops replicas
  because nothing arrives. A registered campaign tested that finding on demand drawn from a
  public random round after its protocol was public, and all twenty tests passed
  (`RESULTS_REFUSAL.md`): joint search gained 5.5 to 20.3%, and when the replicas are
  decided first, and the gateway then decides on what has just been ordered, 64 to 92% of
  that gain comes back without a joint search. Measured since on the testbed, a refused
  request takes 0.07% of a served one's processor time (`testbed/measure/refusal_cost/REFUSAL_COST.md`).
- **Programme 2** ([research/PROGRAMME2.md](research/PROGRAMME2.md); every registered claim with its
  verdict: [research/EVIDENCE.md](research/EVIDENCE.md)) asks when joint
  control can matter at all. An interaction index (the range of what is left of a
  decision's objective after each knob's own effect is removed) bounds what per-knob
  search can lose on that decision; the bound applied to 96.5% of 1,436,736 logged
  decisions and held on each. The index ranks the gains of fresh settings only modestly, and the simulator
  did not validate against the testbed; a later model that holds the waiting requests did, there
  (`testbed/validation/VALIDATION_V3.md`) and on two T4 cards behind vLLM, where it missed the measured
  share of answers on time by a median 2.1% (`testbed/gpu/GPU_VALIDATION.md`). Tuned per-knob
  control tied joint control in five of
  six campaigns, but one replica could serve nearly every tenant there. In a campaign
  registered afterwards, with 16 times the load on 300 new workloads (H9,
  `research/registration/load/SCORE.md`), it lost 14.2% [12.7, 15.7], because its loops kept
  refusing tenants; knobs decided in turn lost 0.3%. WP14, the
  confirmatory simulation, supported three of its four claims (`research/registration/confirmatory/score/SCORE.md`):
  the bound held on all 365,708 decisions, the index ranked the gains of 20 new regimes at 0.91, and per-knob and
  joint control were equal on plant A; joint control was not better on plant B, at a demand that one replica can
  serve. H11, the live campaign in place of H8, supported nine of ten (`testbed/h11/main/H11.md`); that a planner
  gains from seeing the waiting requests is the one it did not. In simulation it does under heavy load (H10 and its
  check, `research/registration/requests/SCORE.md`). H12 says when (`research/registration/queue/SCORE.md`, seven of
  seven claims): a planner that is not told what waits costs 0.2% more at the demand of the six campaigns, 8.1% more at 4
  times and 17.5% more at 16 times that demand, and most of what H10's planner had lost came from a wrong law that it
  could not correct. The manuscript (`research/paper-p2/`) is a draft that does not have these results yet.

### What the 2026-09-26 audit changed

A full audit of the project on 2026-09-26 found that several headline comparisons
had been made against comparators that were handicapped: an LRU inference charge
and a pinned cache that no joint arm paid, a budget filter that only the joint
controller obeyed, and tuning grids whose optima all sat on the grid edge. It also
found a harness artifact in one live arm and a planner that read zero demand in the
first live check. Every defect was fixed as an opt-in change (published arms still
replay bit for bit), and the comparisons were re-run under new pre-registrations on
fresh, shared seeds. What the evidence now supports:

- **Composite objective J against fairly tuned reactive autoscaling: a tie.**
  Against a fair HPA (competently sized cache, no LRU charge) the joint controller
  ties (`RESULTS_FAIR_J.md`, FJ-H1 FAIL: ΔJ −0.0037, −0.9% of HPA's J, 95% CI
  [−0.0234, +0.0166] includes zero). With HPA and KEDA re-tuned per
  cluster size over grids whose optima are interior, it ties HPA exactly and no
  longer beats KEDA (`RESULTS_RETUNED.md`, RT-H1/RT-H2 FAIL). The re-tuned HPA
  has half the joint controller's SLO overshoot (`mean_excess` 0.1051 vs 0.2117)
  at 24% more cost; the re-tuned KEDA has 0.39× at 40% more cost; every RT SLO
  guard FAILS. These readings depend on J's lateness weight and its 1.0 cap
  (`SENSITIVITY_FAIR.md`, exploratory): with the cap as registered, the
  registered weight of 2 is the crossover against re-tuned HPA, re-tuned HPA
  is better at a weight of 4, and re-tuned KEDA is better too at 8 (its
  crossover is 3.05). Without the cap, both are better from a weight of 4.
- **Coordinating the knobs is worth about 2% of J.** The 53–60% win over the
  registered layered stack (FJ-H3, RT-H3) came from that stack's price-blind tier
  rule: a layered stack with no tier layer ties the joint controller
  (`RESULTS_JOINTNESS.md`, JN-B1 FAIL), also when it is held to the cluster caps
  that it had exceeded (`EXPLORATORY_RERUNS.md`, exploratory). With everything else
  held fixed, searching the three knobs jointly beats searching them independently
  by 1.6% of J and one at a time by 0.2%, both inside a pre-registered ±0.025 equivalence margin
  (JN-C1/C2); with answer quality priced into J, by nothing (`RESULTS_QUALITY.md`,
  QL-C1/C2). In these campaigns the controller had two edges: the large cluster, where
  it beat every baseline, and actuation lag, where with replicas one interval late it beat
  capped HPA and KEDA by 5–7% of J with its SLO guard passing
  (`RESULTS_ACTUATION.md`, AC-H3/H4). At the level field the first held for the best
  variant (a descriptive cut of `RESULTS_LEVEL2.md`) and the second did not: under lag the
  corrected controller lost to capped HPA and the best variant tied it (LV-L2, L2-L2). It
  sheds AI traffic on about 7% of
  tenant-steps; held to never shedding, it loses to capped HPA. On a plant fitted
  to the live evidence the layered stack is better (`RESULTS_STRUCTURAL_MISMATCH.md`).
  On two held-out workloads with random, non-periodic bursts that no campaign or
  tuning had seen, it beats no baseline, loses to the no-tier layered stack, and its
  coordination advantage reverses (`RESULTS_HELDOUT.md`): the wins above hold on the
  matrix's periodic workloads only. Why coordination buys so little
  (`RESULTS_WIDTH.md`, registered after disclosed probes, run on fresh seeds): with
  every arm stepping at most ±2 replicas and one cache level per interval, joint and
  per-knob search differ on at most 1.04% of decisions and their J is equivalent on
  all three plants tested (WD-H4). Coordination pays only when one interval may move
  ±8 replicas and the layers share capacity (WD-H1/H2 PASS; not on the plant fitted
  to the live system, WD-H3), and those wide steps raise the joint controller's own
  J on every plant (WD-H5).
- **On live hardware the controller must calibrate its model online.** The
  published controller lost to its own tier-only ablation live (B1, WL-H1 FAIL);
  its plant model predicted 3,500 ms CRUD p95 at the cell's peak, which the
  cluster served at 1 ms (`PREREG_WAVE4_CALIBRATED.md`), and the calibrated runs
  put a replica's capacity at 1,123 work units or more against the 100 assumed
  (`LIVE_PLANT_FIT.md`; a lower bound, no run reached congestion). With online
  calibration it won its cell
  (B1′, WL-H1′ PASS), but on one host × one seed, in-sample, and with a
  replica-only comparator later shown to be a harness artifact
  (`ERRATUM_WAVE4_REPLICA_ONLY.md`). A five-seed replication with a held-out cell
  and a tuned live HPA was pre-registered (`PREREG_WAVE4_REPLICATION.md`) but not
  run: the author could not fund it (status 2026-10-12).
- **Withdrawn:** every comparative cost claim (−70% on BurstGPT, −42% and −7.1% on
  Azure, the matrix cost wins), the claim that joint control "wins J in every
  campaign", and the claim that it is the only Pareto-undominated system. The cost
  result that stands is a feasibility statement: only a controller holding the
  tier knob can meet a per-tenant budget under AI load.
- **Unaffected:** the cache timing side channel and its per-tenant defence, the
  real-trace forecasting results, the semantic-cache measurements, and the
  planning-cell scaling result.

Programme 1's result tables score 201 registered tests with a p-value; 109 passed as
registered. Of those, 83 survive a programme-wide Holm correction and 102 the milder
Benjamini–Yekutieli one. JN-C1, the directional test behind "about 2% of J",
survives only the milder one; that coordination is worth little rests on its interval
(`research/analysis/HYPOTHESIS_LEDGER.md`, which also lists 72 tests scored outside
those tables). The audit report is outside the repository; the fixes and re-runs are
commits `8a697b8` onward.

## Install the operator (Helm)

```bash
helm install polyforge-operator deploy/helm/polyforge-operator \
  --namespace polyforge-system --create-namespace
kubectl apply -f deploy/operator/samples/tenant-acme.yaml
```

Chart details: [deploy/helm/polyforge-operator/README.md](deploy/helm/polyforge-operator/README.md).
Install v1.0.3: the v1.0.2 images carry ten advisories that came out after them
([docs/SECURITY.md](docs/SECURITY.md)).

## Current Phase

The current implementation provides a persistent control-plane backend:

- tenant registration API
- complete project CRUD with keyset pagination
- SQLite local persistence and PostgreSQL production persistence behind repository interfaces
- admin and tenant API-key authentication with read/full scopes enforced per route
- API-key listing, revocation, and atomic scope-preserving rotation
- request IDs, W3C `traceparent` propagation, structured JSON errors, and structured request logs
- Prometheus-compatible `/metrics` endpoint for HTTP and accepted telemetry metrics
- in-process token-bucket rate limiting for authenticated and anonymous API traffic
- PostgreSQL row-level security with transaction-local tenant context
- workload telemetry ingestion
- classifier feature-query API over a bounded time window
- deterministic workload classifier
- adaptive policy recommendation endpoint
- AI gateway: multi-backend chat routing by tenant plan / prompt length / daily budget (`deploy/routing.json`), native Ollama + OpenAI-compatible adapters, semantic cache, vector search, agent loop
- tenant isolation ladder (pool → bridge → silo) with an admin promotion API, audited via the outbox (ADR 0008)
- canary releases at two layers: Linkerd TrafficSplit manifests and an in-process weighted split with automatic error-spike rollback (ADR 0009)
- secrets via a Vault Agent file → Vault KV (K8s auth) → env chain; an OIDC code+PKCE client for human login, as a tested library that no service mounts yet (ADR 0010)
- security hardening: default-deny NetworkPolicies (plain manifests and, since the audit, the application Helm chart), OWASP API Top 10 compliance doc (`docs/SECURITY.md`), gitleaks + SBOM in CI, cosign-signed release images; audit fixes (2026-09-26): redirect-refusing egress for every outbound client (SSRF), two-stage gateway admission (per-source failed-auth budget before authentication, per-tenant budget after), idempotency keys scoped to every credential, digest-pinned base images, seccomp and dropped capabilities in the chart
- inference benchmark harness (`cmd/llmbench`, `docs/INFERENCE_BENCH.md`) for TTFT, throughput and cost, tested against a scripted provider; no live measurement is committed
- analytical telemetry pipeline: ClickHouse schema + OTel collector config (`deploy/clickhouse/`), best-effort in-process mirror behind `POLYFORGE_CLICKHOUSE_URL` (ADR 0011, `docs/CLICKHOUSE_DESIGN.md`)
- trace research infrastructure: Azure/Alibaba/LMSYS ETL to a normalized schema (`research/traces/`), deterministic replay driver (`cmd/replay`) with cross-language stream-hash proof
- workload classifier: 12-feature pipeline, trained softmax model with drift-guarded JSON artifact (`cmd/classifier-train`, ADR 0012), formal 5-class taxonomy (`research/TAXONOMY.md`)
- online classification: per-tenant labels every 10s with PSI drift detection, label-change events to NATS, admin dashboard at `/admin/workloads` (W27)
- cost-aware semantic-cache eviction: per-tenant bounded cache, 6-policy benchmark (`cmd/evictionbench`, `research/results/eviction_comparison.csv`), paper section in `research/paper/sec-design.tex` (W28)
- Kubernetes operator (`cmd/operator`): Tenant/WorkloadProfile/Policy/Budget CRDs with status subresources, ordered finalizer teardown, replica-bound guardrails, OTel-traced reconciles (ADR 0013, W29)
- JCAC joint controller: MPC formulation + offline simulator with Pareto sweep (`research/jcac_sim`, paper formulation in `research/paper/sec-design.tex`, W30); live planner service (`services/planner`) called by the operator every 10s with last-good-plan fallback and NATS action audit (ADR 0014, W31)
- multi-tenant fairness: peer-relative noisy-neighbor detector on eBPF-shaped signals feeding an interference penalty into the planner, Jain's index exported per plan cycle (ADR 0015, W32)
- evaluation harness (`eval/`): YAML-driven experiment matrix with deterministic run IDs, resume, retry-on-flake, and a standardized DuckDB result schema; sim backend verified, cluster backend (kind + Helm + k6) used for the live sittings (W33)
- five tuned baselines — HPA, KEDA, FIRM-replica (OSDI '20 re-implementation), static over-provisioned, GPTCache+LRU — each grid-searched with committed sweep evidence (`eval/baselines/TUNING.md`, W34); the audit found every published optimum on a grid edge, and the extended sweeps and per-size re-tuning are in `research/analysis/TUNING_EXTENDED.md` and `eval/baselines/tuned_arms.yaml`
- 1,800-run full matrix + 500-run ablation matrix executed and validated: exact row counts, zero duplicate/NULL rows, 10/10 bit-identical spot-check replays, Holm-corrected KS reproducibility gate (`eval/SMOKE_BUGS.md`, W35)
- statistical analysis: two-way ANOVA, Cohen's d vs every baseline, 95% CIs, per-component ablation significance, 12 publication figures (600-DPI PNG + vector PDF, color-blind-safe) — `research/analysis/RESULTS.md` (W36)
- open-source packaging: `polyforge-operator` Helm chart (`deploy/helm/polyforge-operator`), architecture guide, contributor guide + templates, Zenodo artifact bundler, release checklist (`docs/RELEASE_CHECKLIST.md`, W39)
- advanced controller work: pluggable demand forecasters (persistence / trend / damped Holt / online-seasonal) with a forecast ablation in which Holt (−16%) and persistence (−19%) both beat the W30 trend default on SLO violation at equal cost; self-calibrating JCAC that learns effective capacity from realized-vs-projected feedback; a reconfiguration-realism scoring mode (replica startup lag + cache warm-up), in which self-calibration raised violation instead of lowering it (`research/analysis/ADVANCED.md`, figs 13–15)
- **security measurement — cross-tenant cache timing side channel** (the channel and partitioning as a defence are prior art: Early Bird, Pang et al. 2024)**:** a shared semantic cache leaks tenant prompt membership at AUC 0.88 from response time alone; PolyForge's per-tenant bounded cache (W28) returns the attacker to chance, and demand-proportional sizing recovers 18% of a naive equal split's hit-rate penalty, so isolation still costs 24% of the hit rate (`research/security/`, `TestCacheGivesNoCrossTenantHit`, fig 16)
- **v2/v3 pre-registered evaluation campaign** (every hypothesis pushed to GitHub before its data existed; nulls published): iso-cost gate quantifying that static/cache-max postures buy their metric wins with 12–36× spend (`RESULTS_V2.md`); overload matrix in which the forecast mechanism passed its test (seasonal < trend on violation, p=6e-4; programme-wide it holds only under the milder correction) and the honest boundary — tuned reactive scalers buy attainment at 3.2–3.4× spend (`RESULTS_V3.md`); security defense frontier in which per-tenant partitioning reaches chance and every cheaper defense leaves an AUC of 0.84 or more (fig 17, `ADVANCED.md`); fairness γ-term honestly nulled under injected interference (`FAIRNESS_V2.md`)
- **real-trace evaluation (BurstGPT v2.0, 10,632,194 real Azure OpenAI/ChatGPT requests):** reproducible fetch+ETL (`research/traces/fetch_burstgpt.py`); forecast ablation on real periodicity — damped Holt −26.9% one-step RMSE vs the trend default, and the synthetic stand-in's seasonal prediction published as *not transferring* (`FORECAST_TRACE_REAL.md`); pre-registered headline replay on real demand shape — first sample (n=16) underpowered but directionally consistent (`RESULTS_TRACE.md`); powered second sample (n=96): PolyForge beat the published HPA/KEDA/FIRM on the composite objective at p ≤ 5.5e-05 with cost −70% (`RESULTS_TRACE2.md`) — **against comparators later found handicapped; after fair accounting and budget parity the comparative cost claim was withdrawn** (`RESULTS_TRACE_PARITY.md`, `RESULTS_BUDGET_PARITY.md`)
- **VTC-style replica baseline (a replica-level transplant of the OSDI '24 fair scheduler):** as published, tuned least-weighted-service-first pool division loses the joint objective to PolyForge (d_z=−1.12, p=3e-19) and scores lower on Jain's fairness index (0.9599 vs 0.9705, p=1.5e-6) (`VTC_FAIRNESS.md`, pre-registered). Caveats from the audit: the VTC arm carried the eviction charge and the pinned 128 MB cache, so its 55% higher cost is not like-for-like, and its fair-division rule never engaged on the tuning slice, so its tuned setting is HPA's (`TUNING_EXTENDED.md`). The lead does not extend to corrected HPA, KEDA and layered stacks, which mostly score higher than PolyForge on Jain (`RESULTS_JOINTNESS.md`, `RESULTS_LEVEL.md`)
- **related-work position:** capability + performance matrix vs SageServe (POMACS '25), Chiron, Aladdin, VTC/Equinox/D²LPM, GPTCache/SCALM/InstCache/MeanCache — no surveyed system co-optimizes replicas, semantic cache, and model tier against one multi-tenant objective, and none publishes pre-registered nulls (`docs/RELATED_WORK.md`)
- **Wave 5 structural-form program (session 24):** the sensitivity axis the economy reruns never touched — the simulator's *functional forms*. Three pre-registered full-matrix reruns (measured latency model, mixture-percentile p95, tier-scaled work units) all PASS with narrowed margins and SLO non-inferiority held; a solver audit measured the coordination gap **zero on every scored instance** (83 of 120; the 37 where coordinate descent fell back were not scored — the anchored rerun is exact on 120/120) and en route caught the second CD sweep exceeding the per-interval actuation clamps — adjudicated by a pre-registered clamp-fixed rerun that wins slightly *more* (MC 5/5, 5/5, 2/2), making `anchor_moves` the quotable controller; plus churn-safe/thread-safe planner state, deployment-selectable forecasters, and a multi-resolution seasonal forecaster that lets the *live* planner see daily cycles (`FORECAST_MR.md`, DEFENSE_QA #24–25)

Some parts have code or manifests, but no measured run used them, and the project makes no claim about them: the ClickHouse mirror, the OIDC login client and the Vault chain (all three unit-tested), the Linkerd manifests, and the default-deny network policies.

SQLite remains the zero-infrastructure development path. PostgreSQL is the production path and requires separate admin and application roles so row-level security is testable rather than bypassed accidentally.

## Run

To see the whole system working in one command (services, controller comparison,
a Kubernetes control loop checked link by link, and the evidence), run
`python scripts/demo_all.py` (about 14 minutes; `--no-cluster` skips Kubernetes). What
each part shows and means is in [docs/DEMO.md](docs/DEMO.md).

To run the control plane on its own:

```powershell
.\scripts\run-control-plane.ps1
```

The run script uses the local admin key `pf_admin_local`. Create a tenant:

```powershell
$headers = @{ "X-PolyForge-Admin-Key" = "pf_admin_local" }
Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8080/v1/tenants `
  -Headers $headers `
  -ContentType "application/json" `
  -Body '{"id":"acme","name":"Acme Research"}'
```

The response contains a one-time `bootstrap_api_key.secret`. Use it as `X-PolyForge-API-Key` for tenant-scoped endpoints.

## Test

```powershell
.\scripts\test.ps1
.\scripts\smoke.ps1
```

The API contracts are `api/openapi.yaml` (control plane) and `api/ai-gateway.openapi.yaml` (AI gateway, including the admin knob surface); a test holds each equal to the routes its service registers.

## Observability

Scrape local metrics:

```powershell
Invoke-WebRequest http://localhost:8080/metrics
```

The endpoint exposes request counters, request-latency histograms, accepted telemetry-event counters, telemetry-latency histograms, and payload-size histograms. It intentionally does not expose tenant IDs as Prometheus labels; tenant-level analysis uses the telemetry repository.

Every HTTP response includes `X-Request-ID` and `traceparent`. If a valid incoming `traceparent` header is provided, the trace ID is preserved and PolyForge creates a new server span ID. If it is absent or invalid, PolyForge starts a new trace context.

With Docker installed, start the local Prometheus and Grafana stack:

```powershell
.\scripts\run-observability.ps1
```

Prometheus opens at `http://localhost:9090`. Grafana opens at `http://localhost:3000` with `admin` / `polyforge-local` and provisions the `PolyForge Control Plane` dashboard. Keep the control plane running on port `8080`; Prometheus scrapes it through `host.docker.internal:8080`.

## Classifier Features

Aggregate a tenant's telemetry into per-service classifier features:

```powershell
$headers = @{ "X-PolyForge-API-Key" = $tenantKey }
$uri = "http://localhost:8080/v1/tenants/acme/telemetry/features?since=2026-01-01T00:00:00Z"
Invoke-RestMethod -Uri $uri -Headers $headers
```

The window is `[since, until)`. Both bounds are optional RFC 3339 timestamps; `until`
defaults to now and `since` defaults to 15 minutes earlier. An inverted or unparsable
window returns `400` rather than being silently corrected. Add `service=<name>` to
restrict the aggregation to one service.

## Local CRUD Baseline

Generate a repeatable local SQLite CRUD profile:

```powershell
.\scripts\bench-crud.ps1
```

The default run creates 4 tenants and performs 25 project create/read/update/list/delete cycles per tenant. The latest artifact is `artifacts/m1-crud-baseline.json`.

## HTTP Throughput Baseline

Measure raw handler-path throughput with the Go load generator:

```powershell
.\scripts\bench-http.ps1
```

This builds the server and `cmd/loadgen`, drives `/healthz` for 15 seconds with
a worker pool (2 goroutines per CPU by default), and writes
`artifacts/m1-http-baseline.json`. The run sets `POLYFORGE_LOG_LEVEL=warn` and
disables the rate limiter so the number reflects the handler path rather than
the logger. Latest measurement: **71,893 RPS, p99 1 ms, 0 errors** over 1.07M
requests on a Windows laptop with 8 logical CPUs (roadmap gate: ≥ 30,000 RPS). Windows'
~0.5 ms timer granularity makes sub-millisecond percentiles such as p50
unreliable; throughput is measured over the full run and unaffected.

## API-Key Scopes

Tenant API keys carry an immutable scope: `read` (read-only endpoints) or
`full` (read + mutate; the default). Rotation preserves scope, so widening
access always requires issuing a new key. A valid key used beyond its scope
receives `403` with error code `forbidden`; a bad credential receives `401`.

```powershell
$headers = @{ "X-PolyForge-API-Key" = $fullKey }
Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8080/v1/tenants/acme/api-keys `
  -Headers $headers `
  -ContentType "application/json" `
  -Body '{"name":"observer","scope":"read"}'
```

## Rate Limiting

The control plane enables a local token-bucket limiter by default:

```text
POLYFORGE_RATE_LIMIT_RPM=600
POLYFORGE_RATE_LIMIT_BURST=60
```

Limits are keyed by remote address for tenant-management routes, tenant API-key fingerprint for tenant-scoped routes, or remote address when no credential is present. Set either value to `0` only for isolated local debugging.

Structured JSON logs default to `info`, which emits one access-log line per
request; set `POLYFORGE_LOG_LEVEL` to `warn`, `error`, or `debug` to change
the threshold.

## PostgreSQL

With Docker installed, run the RLS integration suite:

```powershell
.\scripts\test-postgres.ps1
```

To run the service against the local PostgreSQL fixture:

```powershell
docker compose up -d --wait postgres
$env:POLYFORGE_POSTGRES_ADMIN_URL = "postgres://polyforge_admin@localhost:5432/polyforge?sslmode=disable"
$env:POLYFORGE_POSTGRES_APP_URL = "postgres://polyforge_app@localhost:5432/polyforge?sslmode=disable"
$env:POLYFORGE_ADMIN_KEY = "replace-for-local-use"
go run ./cmd/control-plane
```

The Compose database uses trust authentication and binds only to `127.0.0.1`; it is a test fixture, not a deployment configuration.

## Reproducing the research results

Every measured claim traces to a committed script and a results file
(single reading entry point: `research/analysis/RESULTS_MASTER.md`).

**One command per programme** rebuilds the reports from the committed data and
compares them with the committed text (Python 3.13; details, and the documents that
cannot be rebuilt this way, in [docs/REPRODUCE.md](docs/REPRODUCE.md)):

```bash
# Programme 1: 94 records and 23 figures, into a scratch folder
pip install -r eval/requirements-reproduce.txt
python scripts/reproduce.py    # or --check to verify, --out <dir> to set output

# Programme 2: its reports, in place, compared by git (use a clean checkout)
pip install -r research/requirements-campaigns.txt
python scripts/reproduce_programme2.py
```

**Manual reproduction by phase.** Running a generator directly rewrites its committed
record; set `POLYFORGE_ANALYSIS_OUT` and `POLYFORGE_FIG_DIR` to a scratch directory
first unless that is what you want.

```bash
# Harness matrices (sim backend, runs anywhere)
cd eval && pip install -r requirements.txt
python -m harness.runner experiments/full.yaml --workers 4   # v1 headline
python scripts/validate_results.py experiments/full.yaml

# Statistical analysis, figures, exploratory weight sensitivity
cd ../research/analysis
python run_analysis.py && python sensitivity_j.py && python sensitivity_fair.py
python effect_sizes.py        # d_z + bootstrap CIs (the citable unit)
python planner_scaling.py     # joint-planner latency vs tenant count
python cache_hit_precision.py --conversations '<lmsys glob>'  # hit quality (gated data)
python forecast_azure.py      # second real trace (run research/traces/etl_azure_llm.py first)

# Calibration (Phase 6): CPU congestion + GPU tier table
cd ../calibration && python measure_congestion.py            # ~35 min
# GPU half: push kaggle_tier_bench.py as a Kaggle GPU kernel (see file docstring)

# Live cluster smoke (Phase 7, needs Docker — a Codespace works out of the box)
cd ../.. && bash scripts/phase7_kind_run.sh
```

Real datasets (BurstGPT v2.0, gated LMSYS-Chat-1M, Azure LLM inference
2024) are downloaded, never committed; the ETLs under `research/traces/`
are the committed artifacts.

**Evidence site:** every pre-registration, record and figure, with the gate
status of each, is published at https://mohaimin-8.github.io/polyforge/
(rebuilt from `main` whenever a record, a figure or the site's builder changes).

**Archived evaluation artifact (DOI):** the raw run databases, every
pre-registration and record, the live-campaign evidence and the IaC are
deposited at [https://doi.org/10.5281/zenodo.22801195](https://doi.org/10.5281/zenodo.22801195)
(Islam, 2026, CC BY 4.0; SHA-256 manifest). Version 3
([10.5281/zenodo.23542675](https://doi.org/10.5281/zenodo.23542675), 2026-10-21, 1,082 files)
carries every campaign through QUALITY; those that ran after it (HELDOUT, WIDTH, the
follow-ups and the LEVEL series) are in this repository as run-level exports
(`eval/results/metrics_*.csv.gz`). Restoring its
DuckDB files into `eval/results/` enables the archive tier of
`docs/REPRODUCE.md`. Cite the dataset as:

> Islam, M. M. (2026). *PolyForge evaluation artifact: pre-registered
> controller-comparison campaigns (harness, baselines, raw results,
> live-run data, IaC)* [Dataset]. Zenodo. https://doi.org/10.5281/zenodo.22801195

**Pre-registrations on OSF:** the first 48 protocols are mirrored, frozen and
public at [https://doi.org/10.17605/OSF.IO/DYZKV](https://doi.org/10.17605/OSF.IO/DYZKV) (registered after the
campaigns ran; the git push timestamps remain the pre-run anchor, and
`scripts/check_preregs.py` proves no protocol changed after its result). The nine
protocols written after that mirror (`PREREG_FAIR_J`, `PREREG_STRUCTURAL_MISMATCH`,
`PREREG_RETUNED`, `PREREG_WAVE4_REPLICATION`, `PREREG_JOINTNESS`,
`PREREG_ACTUATION`, `PREREG_QUALITY`, `PREREG_HELDOUT`, `PREREG_WIDTH`) are
git-anchored, each push timed server-side by the GitHub Actions run it triggered;
JOINTNESS and ACTUATION also have a Software Heritage snapshot taken before their
first run (QUALITY's was taken after its campaign started, and the HELDOUT and WIDTH
save requests were accepted but their archival visits failed). Nine more followed.
LEVEL, LEVEL_LAG and LEVEL2 were pushed before their first runs, and REFUSAL half an hour
before the public random round its seeds are made from was due. REVIEWER_FOLLOWUP,
TRACE_AUDITED, CACHE_SENSITIVITY, BUDGET_MATCHED and SHED_ACCOUNTING were committed
before their runs but published only afterwards, so their order rests on commit times
the author controls. GitHub's own log of every push, read on 2027-01-02, shows the same for
two older ones, V2 and TIER_RATIO_V2. That makes 66 protocols: two were committed after
their first run, and seven before it but reached GitHub only afterwards. All nine are
named in [`docs/PUSH_ANCHORS.md`](docs/PUSH_ANCHORS.md), with GitHub's time for every
protocol; `scripts/check_prereg_timing.py` compares each campaign with its commit.

## Limitations (honest boundaries)

- **Substrate.** All headline numbers are simulator-backend decision
  quality under the stated system model (`research/jcac_sim/model.py`),
  driven by real traces where claimed. The congestion form and tier
  ordering are calibrated against real inference servers
  (`research/calibration/`), and the model's *functional forms* — not
  just its parameters — were stress-tested by three pre-registered
  reruns of the full matrix (Wave 5): the measured latency model
  (a=0.86 + ρ-dependent p95/mean tail), a true mixture-percentile
  `ai_p95`, and tier-scaled work units. All rankings survived with
  narrowed margins and the SLO-parity claim held under a frozen
  non-inferiority margin (`RESULTS_LM_ADOPTION.md`,
  `RESULTS_MIXTURE_P95.md`, `RESULTS_TIER_WU.md`, DEFENSE_QA #24).
  Still unvaried: intra-interval demand is deterministic, and p95 is
  the finest latency statistic the sim reports. The planner plans with the
  simulator's own model; `RESULTS_STRUCTURAL_MISMATCH.md` measures what a wrong
  belief costs (about nothing on the measured forms, a lot on the live-fitted plant).
- **Actuation clamps.** The project's own coordination-gap audit caught
  the published controller exceeding its declared per-interval move
  clamps through its second coordination sweep (±4 replicas / two cache
  levels where every baseline gets ±2 / one). The pre-registered
  adjudication rerun shows the advantage carried nothing — the
  clamp-fixed controller (`anchor_moves`) wins slightly *more* and is
  the quotable configuration; the published matrices remain the
  bit-reproducible record (`COORD_GAP.md`, `RESULTS_MOVE_CLAMP.md`,
  DEFENSE_QA #25).
- **SLO and cost.** Two pre-registered attempts to beat tuned reactive scalers on
  raw violation failed and are published (v2 H1, v3 H1'). The earlier "violation
  parity at −43…−48% cost" rested on the handicapped comparators and is
  withdrawn with the other comparative cost claims. Against re-tuned HPA and KEDA
  the joint controller's SLO overshoot is about twice theirs (`RESULTS_RETUNED.md`);
  the forecast mechanism result (v3 H2′) compares two forecasters inside one
  controller and does not depend on those comparators.
- **Latency percentile.** p95, not p99 — deliberate, documented deviation
  (`eval/README.md`); measured live percentiles can report both.
- **Cache.** The live control plane exercises per-tenant partitioning
  (the security result), not the semantic cache itself; semantic hit-rate
  numbers come from the committed protocol on real LMSYS-Chat-1M. Hit
  *quality* is measured too (`research/analysis/CACHE_PRECISION.md`,
  protocol frozen pre-run): at τ=0.85, response-agreement precision is
  0.313 overall (0.443 same-model, 0.353 first-turn) with 165.5
  incorrect hits per 1k queries — read against the proxy's own ceiling
  (near-duplicate prompts agree only 33.8%, so response stochasticity
  dominates the absolute level; the relative readings are the claim).
  Staleness/TTL is out of scope.
- **Live cluster.** The full three-knob loop has run live on a rented L40S host:
  B1 (WL-H1 FAIL), B1′ with online calibration (WL-H1′ PASS, but one seed,
  in-sample, and a replica-only arm the audit found to be a harness artifact) and
  B1″ (WL-H6/H7 FAIL). The cache and tier knobs are shown to actuate live
  (WL-H2 PASS in every run). A 24 h CRUD-plane soak completed with 25,806,353
  requests, zero dropped and zero restarts. The first live check (Phase 7) ran
  with a planner that read zero demand (`ERRATUM_ZERO_DEMAND_PLANNER.md`). In the
  runs after it, the planner read each tenant's web traffic divided by the number
  of control-plane pods, 17–22 times low on 16 pods; the effect on the verdicts is
  not measured (`RESULTS_MASTER.md`, finding of 2026-09-28), and the shipped chart
  now counts requests in the shared store. A
  five-seed live replication was pre-registered but not run (unfunded).
- **Latency granularity.** Request-level p95, not token-level TTFT/TPOT:
  continuous-batching dynamics belong to the llm-d/AIBrix-class actuation
  layer beneath PolyForge's portfolio decisions (`docs/RELATED_WORK.md`
  §4 maps each knob onto that layer).
- **Fairness altitude.** Jain over per-tenant SLO satisfaction measures
  capacity-allocation fairness at the control plane, not token-level
  service fairness à la VTC/OSDI '24; `vtc_replica` is a replica-level
  transplant, and the claims are scoped accordingly.
- **Cost model.** Two economies, deliberately separable: replica-hours as
  infrastructure ($0.048/replica-hr; metered live) and tier calls at
  market API ratios (1:10:100). Spot/MIG/fractional-GPU levers and
  multi-minute model pulls are out of scope; replica startup lag and cold
  caches are modeled in the realism ablation.
- **Fairness γ-term.** Published null: the joint controller absorbs
  interference without it; the term stays configurable, claims dropped.

The hard-question companion — construct validity of the overload cells,
p-value inflation, goalpost accusations, baseline strength, and the rest —
is `docs/DEFENSE_QA.md`, with evidence pointers per question.

## Long-Term Target

The production/research target includes:

- Go data-plane services
- PostgreSQL tenant isolation
- Redis semantic cache
- AI gateway with local/provider routing
- online workload classifier
- Kubernetes operator and CRDs
- controller/planner
- reproducible benchmark harness
- 1,800-run evaluation matrix
- thesis report, figures, slides, and defense material

See `docs/EXECUTION_PLAN.md` for the full program.
