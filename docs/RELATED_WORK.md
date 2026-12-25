# Related work — capability & performance comparison (Phase 9)

Drafted 2026-07-12 (session 15) from a fresh literature sweep. Reading rules
(V2_README ground rule 4): **numbers from other papers are their numbers on their
substrate** (real GPU fleets, their traces, their baselines); PolyForge's numbers are
sim-backend decision quality on its own matrix/traces. No table here is a
head-to-head cell; the comparison is *shape against shape*. Where a published system
is directly reproducible at simulator scale, PolyForge carries it as a tuned in-matrix
baseline instead (HPA, KEDA, FIRM-replica, GPTCache-LRU, static, iso-cost variants).

**Corrected 2026-12-23.** This page predates the 2026-09-26 audit. The comparators it
quoted had carried an LRU inference charge and a pinned cache that the joint arm did not,
so its comparative cost claims and its claim to win J against every baseline are withdrawn
(`RESULTS_EVICTION_PARITY.md`, `RESULTS_TRACE_PARITY.md`, `RESULTS_BUDGET_PARITY.md`,
`RESULTS_FAIR_J.md`), and the text below says what stands. The literature has moved too:
recent systems that decide two or more serving knobs together are compared one by one,
with what each measured its gain against, in `research/LITERATURE.md` (2026-12-24), and
discussed in `research/paper-p2/sec-related.tex`.

## 1. Capability matrix

| Capability | SageServe (POMACS '25) | Chiron '25 | Aladdin '24 | K8s SLO-autoscaler '25 | VTC (OSDI '24) + Equinox/D²LPM/Justitia '25 | GPTCache / SCALM / InstCache / MeanCache | **PolyForge** |
|---|---|---|---|---|---|---|---|
| Replica/GPU autoscaling | ✔ forecast-aware | ✔ hierarchical | ✔ joint placement+scaling | ✔ SLO-driven HPA | — | — | ✔ MPC, forecast-pluggable |
| Semantic cache control | — | — | — | — | — | ✔ (cache is the system) | ✔ size + cost-aware eviction, jointly |
| Model-tier selection | — | — | — | — | — | — | ✔ per-tenant, jointly |
| **Joint cross-layer optimization** | — | — | placement+scaling only | — | — | — | **✔ all three knobs, one objective** |
| Multi-tenant fairness in objective | — | — | — | — | ✔ (scheduler-level) | — | ✔ (γ·(1−Jain), γ honestly nulled) |
| Per-tenant dollar/budget accounting | GPU-hours | GPU count | GPU cost | infra cost | — | API-call savings | ✔ USD/tenant + Budget CRD |
| Cache side-channel security eval | — | — | — | — | — | — (audit lit. separate) | ✔ attack + defense frontier (fig. 17) |
| Real-trace demand evaluation | ✔ 10M req production | ✔ production traces | ✔ real workloads | ✔ testbed | ✔ real serving | ✔ LMSYS et al. | ✔ BurstGPT v2.0 replay (10.63M req) |
| Live GPU-cluster substrate | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | partly (the comparisons are simulated; three live sittings on a rented GPU host, `RESULTS_WAVE4_*.md`) |
| Pre-registered hypotheses, published nulls | — | — | — | — | — | — | **✔ 66 protocols; failures published beside passes** |
| Theory | — | — | queueing-based | — | ✔ 2× service bound | — | Props 1–2 (local optimum + calibration contraction; scope stated) |

The joint-control row says what was built, not that it wins: no system in this July 2026
survey co-optimizes replicas, semantic cache, and model tier against one multi-tenant
objective, and the registered campaigns found little to gain from doing so. The nearest
neighbors optimize *within* one layer (Aladdin: placement+scaling; "A Tale of Two
Scales": horizontal+vertical; INFaaS / joint-allocation heuristics: model variant +
provisioning — no cache, no per-tenant fairness).

## 2. Performance, shape against shape

**Cost / efficiency.** Published: Aladdin up to −71% serving cost; Chiron up to +70%
GPU efficiency; SageServe ~−25% GPU-hours on 10M production requests; the 2025
SLO-driven K8s autoscaler −18% infra cost vs tuned K8s baselines. PolyForge makes no
comparative cost claim: the ones this page first carried are withdrawn (see the note at
the top). What stands is a feasibility statement: only a controller that holds the tier
knob can meet a per-tenant budget under AI load.

**SLO.** Published: Chiron "up to +90% attainment"; OptScaler −36…70% violations;
the K8s framework −31% violation duration. PolyForge's pre-registered attempts to
*beat* tuned reactive scalers on raw violation failed twice and say so
(RESULTS_V2/V3): tuned-generous reactive scaling buys attainment at 3.2–3.4× spend.
Against HPA re-tuned per cluster size the reading is a trade and not a win: 19% less cost
at 60% higher violation, with the composite objective J tied (`RESULTS_RETUNED.md`,
RT-H1). Note the
published numbers are against *default or non-SLO-tuned* baselines; PolyForge's are
against baselines tuned on the paper's own objective — a deliberately higher bar
(TUNING.md).

**Cache.** Published: GPTCache 61.6–68.8% hit on its benchmark; InstCache 51.34% on
LMSYS; SCALM +63% hit vs GPTCache; MeanCache federated user-side caching. PolyForge,
**measured on the same LMSYS-Chat-1M dataset** (200k-turn seeded sample, MiniLM,
exact NN; `SEMANTIC_CACHE.md`): adaptive semantic hit rate **48.8% at cosine 0.70 /
29.6% at 0.85** — same order as InstCache's 51.34% under a different mechanism
(they pre-populate predicted instructions; we cache observed prompts) — with
**+93% over a fixed cache at 10% of the working set**, and a figure that needs the
tenant's tier and its price: **dollar-weighted savings per tenant tier**
($0.296/1k queries at mid-tier). Whether a hit is right has been measured before:
MeanCache reports a precision of 0.72 against GPTCache's 0.52 on labelled duplicate
queries, and vCache (ICLR 2026) keeps the error rate under a bound the user sets. In-matrix: +83% hit vs fixed sizing (0.106 vs
0.058). Plus the side-channel result that shared semantic caches leak membership at
AUC 0.88 and per-tenant partitioning restores chance for 24% of the cache's latency
benefit, while every cheaper defense tried leaves 0.84 or more. The attack is prior art (Early Bird, arXiv 2409.20002), and
so is partitioning by user, proposed for the key-value cache by Pang et al. (ICFTIC 2024,
doi 10.1109/ICFTIC64248.2024.10913329); the measured comparison of three defences on a
semantic cache is the contribution.

**Fairness.** Published: VTC establishes the service-fairness definition and a 2×
bound, Equinox cuts worst-case service gaps −42% vs VTC, D²LPM adds locality (2.87×
throughput vs VTC). PolyForge: Jain 0.969 vs FIRM's 0.929 (p=7e-44, d_z=0.95) on the
published matrix; the γ-ablation null under injected interference is published rather than
hidden. The VTC-style baseline is now in the evaluation (`VTC_FAIRNESS.md`: Jain 0.9705
for PolyForge, 0.9599 for VTC), with a caveat: inside its published tuning grid VTC's
fair-division rule never engaged (`TUNING_EXTENDED.md`). Neither lead extends to
corrected HPA, KEDA and layered stacks, which mostly score higher than PolyForge on
Jain (`RESULTS_JOINTNESS.md`, `RESULTS_LEVEL.md`).

**Forecasting.** No surveyed system publishes a forecaster decomposition; SageServe
uses forecasting but does not ablate it. PolyForge measures it twice: in-loop
(Holt −16.3% violation vs trend at equal cost) and on the real 10.63M-request trace
(Holt −26.9% one-step RMSE; the synthetic stand-in's seasonal advantage **did not
transfer** and is published as such — `FORECAST_TRACE_REAL.md`).

## 3. Gap analysis ("leakings") and status

| Gap vs literature | Severity | Status |
|---|---|---|
| Sim substrate vs their live GPU fleets | Medium (was High) | **Phase 6 DONE both halves** (`CALIBRATION.md`, `TIER_BENCH.md`): g(ρ)=1/(1−ρ) holds to first order (a=0.86), conservative against lean operation; real per-tier GPU latency table measured, ordering confirmed. **Phase 7 pipeline VERIFIED live (session 16d):** first cluster-backend run valid on a real kind cluster — real HPA, real load, eval-export metrics matching the load's construction exactly. Since then the three-knob loop has run live on a rented GPU host (`RESULTS_WAVE4_*.md`); Phase 7's ordinal check read zero demand, so it is a wiring check only (`ERRATUM_ZERO_DEMAND_PLANNER.md`) |
| No VTC-style empirical baseline | ~~Medium~~ | **CLOSED:** token-fair water-filling controller (`vtc_replica`), tuned per TUNING.md, pre-registered comparison under interference injection (`VTC_FAIRNESS.md`) |
| Real-LMSYS cache headline | ~~Medium~~ | **CLOSED (session 16c):** measured on the gated dataset — 29.6% @ 0.85 / 48.8% @ 0.70, +93% vs 10%-fixed, $-weighted savings attached; pre-run feasibility amendment committed before download (6f0c3d4) |
| p95 not p99 | Low | Deliberate deviation, documented. First measured distribution exists (session 16b): p95/mean 1.59–2.41 on a real CPU inference server vs the sim's flat 1.4 — a tail underestimate that is symmetric across systems (all share the estimator). Full p99 fix still awaits per-tier GPU distributions (`kaggle_tier_bench.py`) |
| Real-demand cost significance | Withdrawn | The n=96 sample passed against the published comparators and failed against fair ones (`RESULTS_TRACE_PARITY.md`, `RESULTS_BUDGET_PARITY.md`) |
| Production scale (SageServe's 10M served requests) | Conceded | Out of scope per V2_README; demand-side 10.63M replay is the honest analog at decision level |
| Proven scheduling bounds (VTC 2×) | Conceded | Props 1–2 with stated scope; no stronger claim made |
| Locality/prefix-cache scheduling (D²LPM) | Not claimed | Different layer (kernel/batch scheduling); noted as future work |
| Single real demand trace (BurstGPT) | Conceded (scoped) | **Explicit descope (session 16):** `etl_azure_functions.py` / `etl_alibaba_v2018.py` stay in the tree as tooling, but no thesis claim uses them — Azure Functions and Alibaba 2018 are FaaS/VM traces, not LLM-serving demand, so replaying them would test a regime the thesis does not claim. Any future use requires a new pre-registration. `etl_lmsys_chat1m.py` is NOT descoped — it is the committed Phase B protocol |
| Objective weights are self-chosen | Medium | Against fair comparators the registered violation weight of 2 is where the sign against re-tuned HPA changes (`SENSITIVITY_FAIR.md`). The earlier sweep used the published comparators: baselines tuned on the same J (TUNING.md); exploratory weight-sensitivity sweep (`SENSITIVITY_J.md`, declared before run): direction never flips in 425 perturbed cells across all 5 campaigns, 416/425 keep p<0.01; the 9 exceptions sit at w_v=4 (2× the pre-registered violation weight) and lose only significance, consistent with the disclosed violation trade |

**What PolyForge has and no system in the table above has:** joint three-knob
cross-layer control, planning under a per-tenant dollar budget, a security evaluation
of its own cache layer with a defense frontier, and a pre-registered evaluation whose
nulls are published next to its wins. None of the four is unknown elsewhere: systems of
2026 cross layers (`research/LITERATURE.md`), gateway products refuse calls over a
budget (LiteLLM), the cache channel was studied by Early Bird, and Khilji et al.
pre-registered a re-evaluation of learned orchestrators.

## 4. Substrate mapping — PolyForge's knobs on the 2026 serving stack

The production LLM-serving stack of 2025-26 (llm-d, AIBrix, NVIDIA Dynamo,
Kubernetes WG-Serving / Gateway API Inference Extension) actuates on
signals PolyForge's system model does not name: queue depth, in-flight
requests, KV-cache pressure, prefill/decode pool split, cache-aware
routing. That is an altitude difference, not a contradiction — PolyForge
is the *portfolio* controller above that actuation layer, and each of its
three knobs has a direct target in it:

| PolyForge knob | In the sim | 2026 actuation target |
|---|---|---|
| `replicas` | per-tenant capacity at 100 wu/s each | decode-pool size / vLLM pod count per tenant class (llm-d workload autoscaling, AIBrix pod autoscaler consume exactly such a target) |
| `cache_mb` | semantic-cache budget driving h(c) | gateway semantic-cache budget; sibling of the prefix/KV-cache budgets llm-d manages hierarchically |
| `tier` | model class at 1:10:100 call price | model routing (INFaaS-style model-less selection; AIBrix LoRA/model routing) |

Two design decisions keep the mapping honest rather than aspirational:

- **The demand signal is behind an interface.** The operator's
  `planner.DemandSource` consumes per-service request rates today; a
  token-level source (TTFT/TPOT, queue depth, KV pressure from an
  llm-d-class engine) replaces it without touching the planner or the
  Policy actuation path. The joint optimization is signal-agnostic.
- **Latency claims stay request-level.** The sim's p95 is a queueing
  estimate over request service times; it does not model
  continuous-batching token dynamics (TTFT vs TPOT, heavy-tailed decode
  lengths, head-of-line blocking). Claims are scoped accordingly
  (`DEFENSE_QA.md` §2, §11), and the live path measures wall-time latency
  that can report any percentile.

What the 2026 stack does *not* do — and where PolyForge sits — is decide
**jointly, across a tenant portfolio, in dollars**: llm-d and AIBrix
autoscale a deployment; none of the surveyed systems trades cost, SLO,
and cross-tenant fairness in one optimization with per-tenant budget
guardrails. The right composition is PolyForge planning the portfolio and
an llm-d-class data plane executing each tenant's share.

## Sources (verified 2026-07-12; substrate-mapping row 2026-07-13)

- SageServe (POMACS/SIGMETRICS '25): <https://dl.acm.org/doi/10.1145/3771576> · <https://arxiv.org/abs/2502.14617>
- Chiron: <https://arxiv.org/abs/2501.08090> — up to +90% SLO attainment, +70% GPU efficiency
- Aladdin: <https://arxiv.org/abs/2405.06856> — up to −71% serving cost
- SLO-driven cost-aware K8s autoscaling: <https://arxiv.org/abs/2512.23415> — −31% violation duration, −18% cost
- A Tale of Two Scales (joint H+V scaling IP): <https://arxiv.org/abs/2407.14843>
- Joint resource allocation for SLO-constrained LLM inference: <https://arxiv.org/abs/2604.07472>
- INFaaS (model-less serving): <https://arxiv.org/abs/1905.13348>
- VTC / Fairness in Serving LLMs (OSDI '24): <https://arxiv.org/abs/2401.00588> · <https://www.usenix.org/conference/osdi24/presentation/sheng>
- Equinox (holistic fair scheduling): <https://arxiv.org/abs/2508.16646> — −42% worst-case service gap vs VTC
- D²LPM / locality-aware fair scheduling: <https://arxiv.org/abs/2501.14312> — 2.87× throughput vs VTC
- Justitia: <https://arxiv.org/abs/2510.17015>
- GPTCache: <https://aclanthology.org/2023.nlposs-1.24/> — 61.6–68.8% hit
- SCALM: <https://arxiv.org/abs/2406.00025> — +63% hit vs GPTCache
- InstCache: <https://arxiv.org/abs/2411.13820> — 51.34% on LMSYS
- MeanCache: <https://arxiv.org/abs/2403.02694>
- Semantic caching, offline→online adaptation: <https://arxiv.org/abs/2508.07675>
- Faro (SLO-aware on-prem inference clusters): <https://arxiv.org/abs/2409.19488>
- BurstGPT: <https://arxiv.org/abs/2401.17644> · prompt-cache audit: <https://arxiv.org/abs/2502.07776>
- llm-d (K8s-native distributed inference; workload autoscaling, hierarchical KV offload): <https://github.com/llm-d/llm-d> · <https://llm-d.ai/docs/guide/Installation/workload-autoscaling>
- AIBrix (ByteDance; LoRA management, SLO-aware pod autoscaling): <https://github.com/vllm-project/aibrix>
- NVIDIA Dynamo (disaggregated prefill/decode serving): <https://github.com/ai-dynamo/dynamo>
- Kubernetes Gateway API Inference Extension (WG-Serving): <https://github.com/kubernetes-sigs/gateway-api-inference-extension>
