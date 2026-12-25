# Who has measured what joint control is worth, and how (WP0, gate G0)

State of the literature on 24 December 2026. The plan asks for one table before the
work rests on its main idea: the paper, its knobs, whether they are decided together,
how the value of deciding them together was isolated, and the result. Gate G0 is the
question behind it: does any paper already have an interaction index, with a bound, for
controllers that set several knobs of a serving system?

## Verdict

**G0 passes: the searches at the end of this page found no such paper.** A search cannot
prove that none exists.

What is new is narrower than "nobody has separated coordination from the rest":

- Five papers below come close to isolating it. RouteBalance, Cheng and Nguyen, and
  Farokhi et al. compare their design with one that decides the same knobs separately;
  PARK and NexusSched change one part while the other stays fixed. Each reports the
  difference it measured on one system.
- For one pair of network decisions, a case in which separate optimisers reach the joint
  optimum, and how far they can miss it otherwise, was worked out in 2009 (Jiang et al.).
- None of them gives a number that a running planner can compute at each decision and
  that bounds what the split costs. That is what the interaction index adds, together
  with a test of it by prediction and a record of where it fails.

## How to read the table

*Read* says how much of the paper stands behind the row. **T**: the full text was at hand
and its passages on baselines and ablations were read, not every page. **A**: only the
abstract. **R**: only the bibliographic record. Cite a paper marked A or R for no more
than its row says, and read it in full before relying on it further. Results are the
papers' own numbers on their own systems.

## 1. Systems that decide several LLM-serving knobs together

| Paper | Knobs | How the value of deciding together was isolated | Result | Read |
|---|---|---|---|---|
| Da, Kalyvianaki, *RouteBalance*, arXiv 2606.17949v2 | model, instance (per request) | **Split version of itself.** RB-decoupled uses the same estimator and objective to choose the model first (as if an instance were idle, normalised per request); least-outstanding-requests then places the request. The split changes the balancer's rule and the normalisation as well as the coupling | Fused is faster in 43 and cheaper in 42 of 48 preset-by-rate pairs, by up to 43% and 26%; the mean over the 48 is 9.7% and 13.2% (our average of their released runs, `external/routebalance/RESULTS.md`). The 23–60% and 26–37% in the abstract are medians against other routers and dispatchers, not against the split version. | T |
| Miao et al., *Routing and cache retention* (PARK), arXiv 2611.34584v2 | admission and routing, KV-cache retention | **Each part with the other held fixed**: sticky routing with PARK's retention against all of PARK; LRU against PARK's retention under round-robin routing on one replica | Both parts raise throughput; all of PARK is up to 51.9% above the strongest baseline on one workload | T |
| Zhang et al., *NexusSched* (two-layer scheduling), arXiv 2509.23384v3 | cluster router, engine batching | **All four combinations**: neither layer, each one alone, both | SLO attainment 2.5 times the baseline's with the engine scheduler alone and 1.4 times with the router alone, on average; highest with both | T |
| Cheng, Nguyen, *Scalable joint resource allocation*, arXiv 2604.07472 | models, GPUs, parallelism, routing | **A decoupled heuristic** (choose machines, then route) under the same constraints; also LP rounding and a uniform fleet. Their ablation removes feasibility steps, not the coupling | Expected cost 5 to 11 times below LP rounding and the decoupled heuristic under tight budgets | T |
| Lai et al., *TokenScale*, SoCC 2026, 10.1145/3828161.3857885 | prefill pool, decode pool | Components added to a baseline one at a time. No version keeps the signals and drops the coordination | SLO attainment 78% for the baseline, 90% with both scalers | T |
| Jiang et al., *Cascadia*, ICLR 2026 | deployment, cascade thresholds | Uniform parallelism and uniform allocation, one at a time | Up to 1.6 and 2.1 times worse without them | T |
| Hosseini Kasnavieh et al., *RouterWise*, arXiv 2604.10907v2 | deployment configuration, routing | Three rules for the deployment (equal, by model size, isolated) on the same configurations | The best reachable score varies by up to 87% between configurations; the rules fall short in every setting | T |
| Zhang et al., *Cross-model autoscaling*, arXiv 2609.29160 | replicas of several models on shared GPUs | Against an autoscaler that scales each model on its own cache use; the signal and the coordination change together | P95 latency 11.9–79.0% lower | T |
| Li et al., *HeteroScale*, arXiv 2508.19559 | prefill pool, decode pool, placement | A production deployment; one metric scales both pools. No split version in the passages read | GPU utilisation up 26.6 points | T |
| Lu, Zhang, Shao, *Unified AI gateway*, arXiv 2609.06940 | model, site, KV-cache path | None: an analytical latency model with given switching rates; the authors say they do not evaluate an optimised joint policy | none on this question | T |
| Cheng, Nguyen, *Dynamic model placement for edge inference*, arXiv 2612.19725 | placement over time, with routing free | Static, periodic and dynamic placement; conditions under which dynamic placement pays | Median saving against static placement from below 6% to above 26% as demand varies more | T |
| Ozbas, Bastopcu, *Joint routing and reasoning budget*, arXiv 2612.25546 | routing shares, reasoning tokens per task type | Against random, shortest-queue and accuracy-greedy routing | The optimised policy wins | T |
| Jaiswal et al., *SageServe*, POMACS 2025 | routing, instance scaling | Against the reactive scaler in use and against Chiron | Up to 25% fewer GPU-hours | T |
| Patke et al., *Chiron*, arXiv 2501.08090 | batch size per instance, number of instances | Ablates its local and its global autoscaler; baseline Llumnix | Up to 90% higher SLO attainment | T |
| Nie et al., *Aladdin*, arXiv 2405.06856 | placement, scaling | Against vLLM by default and with its best worker configuration | Up to 71% fewer GPUs | T |
| Li et al., *ContinuumBench*, arXiv 2609.08946 | placement of an application's stages, replicas | **One workload, calibration and metric for nine controllers** (placement only, scaling only, both), simulated on the cloud–edge continuum. The joint ones follow scaling rules of their own, so the joint decision is not isolated | Elastic capacity, not elaborate placement, decides how much work completes | T |
| Huangfu et al., *CoordRoute*, arXiv 2611.34161 | the model of each request, under one compute budget for all | Coordinates requests with one another, not one knob with another; against routers that decide each request alone | 18.72% more total satisfaction than the strongest router it is compared with | A |
| Chen et al., *Workload–router–pool*, arXiv 2603.21354 | workload, router, pool | Vision paper: the three problems "are not independent"; it cites one co-design that is 3.1–6.4% cheaper than a retrofit | none of its own | T |
| *From inference engine to inference control plane*, arXiv 2609.23130 | routing, autoscaling | Survey: lists their co-design as an open question and warns that independent loops can oscillate | none | T |

## 2. Inference serving before LLMs

| Paper | Knobs | How the value of deciding together was isolated | Result | Read |
|---|---|---|---|---|
| Crankshaw et al., *Clipper*, NSDI 2017 | prediction cache, model selection (separate layers) | Against TensorFlow Serving | Comparable latency and throughput | T |
| Romero et al., *INFaaS*, ATC 2021 | model variant, VM and model autoscaling | Against systems whose variants and instance counts a developer fixes | 1.23 times cheaper and 1.6 times fewer violations than Clipper; 21.6 times cheaper at low load | T |
| Ghafouri et al., *IPA*, JSys 2024 | variant, replicas, batch size | Against FA2 and RIM, each of which lacks one of the knobs | Accuracy up to 21% higher at little extra cost | T |
| Ahmad et al., *Proteus*, ASPLOS 2024 | variant, placement, batching, query assignment | Each component removed in turn | Without variant selection, the most SLO violations (ratio 0.18) | T |
| Zhu et al., *Optimal caching and model selection*, NeurIPS 2023 | cache, model choice | Against LFU with one fixed model | Up to 50 times cheaper in simulation, 4.3 times in FLOPs on real data | T |
| Razavi et al., *A tale of two scales* (Themis), arXiv 2407.14843 | replicas, cores per replica | Against one horizontal and one vertical system (FA2, Sponge) | Violations about 0.1% against 2.4% and 39.3% | T |

## 3. Horizontal with vertical scaling, and coordinated resource controllers

These bear on H8, where the per-knob arm (A3) and the joint arm (A4) plan replicas and CPU
per pod on one objective, so that only the search differs.

| Paper | Knobs | How the value of deciding together was isolated | Result | Read |
|---|---|---|---|---|
| Farokhi et al., *Coordinating CPU and memory elasticity controllers*, ICCAC 2015, 10.1109/ICCAC.2015.20 | CPU, memory of a VM | **The same two controllers in parallel, uncoordinated**, against a fuzzy coordinator over them | Coordinated: the response-time target is met without over-provisioning. Uncoordinated: unpredictable, one resource over-provisioned or the application crashes | T |
| Kwan et al., *HyScale*, ICDCS 2019, 10.1109/ICDCS.2019.00017 | replicas, resources per replica | Benchmarked against Kubernetes' horizontal autoscaler | see the paper | A |
| Rossi et al., *Horizontal and vertical scaling of container-based applications*, CLOUD 2019, 10.1109/CLOUD.2019.00061 | replicas, CPU | Reinforcement learning with more or less knowledge of the system; notes that most policies treat the two as separate knobs | see the paper | A |
| Millnert, Eker, *HoloScale*, UCC 2020, 10.1109/UCC48980.2020.00038 | horizontal, vertical | Mid-range control with a stability guarantee | see the paper | A |
| Baarzi, Kesidis, *SHOWAR*, SoCC 2021, 10.1145/3472883.3486999 | replicas, CPU and memory | One rule for size and another for number, in one framework | see the paper | A |
| Vu et al., *Predictive hybrid autoscaling*, IEEE Access 2022, 10.1109/ACCESS.2022.3214985 | replicas, CPU | Notes that most earlier methods scale one way at a time | see the paper | A |
| Baresi et al., *KOSMOS*, ICSOC 2021, 10.1007/978-3-030-91431-8_59 | replicas, CPU | see the paper | see the paper | R |
| Zhang et al., *Slant*, arXiv 2610.38778 | request routing, shaped for a vertical autoscaler that is left as it is | Against round-robin routing | Up to 26% fewer cores; scale-up triggered 45% faster | A |
| *MAS-H²*, arXiv 2603.07607 | pods, nodes | Against Kubernetes' pod and node autoscalers | Over 50% less sustained CPU stress | A |

## 4. When separate optimisers are enough: other fields

| Paper | Decisions | What it shows | Read |
|---|---|---|---|
| Jiang, Zhang-Shen, Rexford, Chiang, SIGMETRICS 2009, 10.1145/1555349.1555377 | an ISP's routes, a content provider's servers | With one shared objective, no other traffic and demand between every pair, the two optimisers taking turns reach the joint optimum. In general they do not, and giving one of them more information can make its result worse without bound. In simulation, a bargaining design improves on current practice by 5–30% | T |
| Narayana, Jiang, Rexford, Chiang, Princeton TR-998-15, 2012 | data centre for a client, network route | Taking turns can stop at a poor equilibrium even with one objective and full information, when capacity couples the two. On a CDN trace, coarse shared information gave latency within 10 ms of the optimum, but cost 25% higher on average than full information | T |
| Raghavendra et al., *No "power" struggles*, ASPLOS 2008, 10.1145/1346281.1346289 | power managers at several levels | Uncoordinated managers can interfere; proposes and simulates a coordinated design | A |
| Mehrotra et al., UCC 2013, 10.1109/UCC.2013.54 | power and quality controls of a web service | Coordinates local controllers by the interaction balance principle: a way to coordinate, not a measure of whether coordination is needed | A |
| Bristol 1966; Grosdidier, Morari 1986 | loops of a continuous process | The relative gain array and later interaction measures say which loops may be closed separately, for a linear plant near an operating point. The nearest idea to the index | R |

Theorem 2 of `theory/INDEX_THEORY.md` is the counterpart of the first row for a planner on
a finite box: iterated one-knob search on one shared objective stops at a coordinate-wise
minimum, and the index bounds how far that is from the joint optimum. It says nothing
about controllers whose objectives differ, which that paper studies as well.

## 5. Evaluations that take a controller apart

| Paper | What it varies | Result | Read |
|---|---|---|---|
| Liu, Hu, *Decomposing predictive Kubernetes autoscaling*, CloudCom 2026, 10.1109/CloudCom71355.2026.00024 | Four parts of a predictive autoscaler, one at a time | SLO violations from 53% to 0.5%; looking ahead by the start-up delay is the largest single part | T |
| Hu et al., *RouteAudit*, arXiv 2610.02808v4 | Adaptive routing among verifiers against the best fixed subset | Certificates for the value of adapting; on GSM8K the best adaptive policy only matches the fixed one | T |
| Zhang et al., *When does deep RL beat calibrated baselines?*, arXiv 2605.26418 | Six learned scalers against one calibrated rule | On all six workloads the rule is cheapest among the scalers that keep violations low; a learned one that stays at a single replica costs less and violates more. The best learned scaler has fewer violations under bursts, at higher cost | T |
| Khilji et al., *Incentives and evidence*, SOSE 2026, 10.1109/SOSE71128.2026.00015 | Learned orchestrators, re-evaluated under nine pre-registered predictions | Seven of the nine fail; one advantage shrinks about 42 times against a fair horizontal scaler | T |
| Cassee, Feldt, *Garden of forking paths*, TOSEM 2026, 10.1145/3799711 | Nine analysis decisions, 3,072 pipelines | Six pipelines reproduce the published result | T |
| Straesser et al., *Autoscaler evaluation and configuration*, ICPE 2023, 10.1145/3578244.3583721 | Guideline for evaluating and configuring autoscalers | Custom methods and metrics are common; proposes a procedure | A |
| *ScaleBench*, arXiv 2611.24398 | A Kubernetes platform for comparing autoscalers | A case study | A |

## 6. What changed in our texts because of this reading

- `paper-p2/` had called 23–60% and 26–37% RouteBalance's gains over the decoupled design.
  They are gains over other routers. The text now gives the comparison with its own split
  version.
- `paper-p2/sec-related.tex` now says, paper by paper, what each comparison isolates, and
  has paragraphs on separate optimisers in networks and on horizontal with vertical
  scaling, which H8 studies.
- `paper-jss/` now names RouteBalance where it says that few evaluations separate
  coordination from the rest.

## 7. Search log (24 December 2026)

| Index | Query | Outcome for G0 |
|---|---|---|
| alphaXiv | "Which papers measure or bound how much is lost when autoscaling, caching or routing knobs of a serving system are controlled separately instead of jointly, for example with an interaction index or interaction measure?" | none |
| alphaXiv | "Latest work on joint or coordinated decisions across autoscaling, model routing and caching in LLM serving, with an ablation against independent per-layer controllers" | none; several rows of section 1 |
| alphaXiv | "Papers that combine horizontal and vertical pod autoscaling on Kubernetes, or study the conflict between the two autoscalers" | none; rows of section 3 |
| alphaXiv | "Relative gain array or other control-theoretic interaction measures used to decide whether computing system controllers (autoscalers, power managers, cache and routing controllers) can be decentralised" | none: control theory without computing systems, or autoscalers without interaction measures |
| OpenAlex, keyword | (autoscaling OR "resource management" OR "LLM serving" OR "self-adaptive") AND ("interaction index" OR "interaction measure" OR "relative gain array" OR "value of coordination" OR "price of decentralization" OR "loss of decoupling" OR "interaction effects between") AND (cloud OR serving OR Kubernetes OR microservices OR datacenter) | 2 records, neither related |
| OpenAlex, keyword | ("interaction balance" OR "interaction prediction principle" OR "relative gain array" OR "block relative gain") AND (cloud OR "web service" OR "computing systems" OR "data center" OR "performance management" OR "server") | 11 records; four by Mehrotra et al. (section 4), the rest unrelated |
| OpenAlex, keyword | (autoscaling OR autoscaler OR "auto-scaling") AND ("horizontal and vertical" OR "vertical and horizontal" OR "multidimensional pod" OR "hybrid scaling") AND (Kubernetes OR container OR containers OR microservices) | rows of section 3 |
| OpenAlex, semantic | "bound on the performance loss when a multi-resource controller for cloud or datacenter services optimises each knob separately instead of jointly, using a measure of interaction between knobs" | none in the first 25; led to section 4 |
| Lacuna, papers since June 2025 | "when does joint optimization of serving decisions beat decoupled optimization, bound on the loss of separate optimization" | none |
| alphaXiv, newest first | "When does jointly controlling autoscaling, caching and model routing for LLM serving beat independent per-layer controllers, and how much is coordination worth?" | none; ContinuumBench and CoordRoute (section 1) |
| alphaXiv | "Studies that measure how much is lost when several resource-control knobs (replicas, CPU, cache, model tier) are optimised separately instead of jointly, with everything else held equal" | none new |
| Web search | relative gain array or interaction measure, decentralised against centralised control, cloud autoscaling, loss bound | none; led to Farokhi et al. and HoloScale |
| Web search | when joint autoscaling and routing beats separate controllers for LLM serving, bound, 2026 | none; led to RouterWise, HeteroScale, NexusSched and the control-plane survey |

The first check of this kind was the plan's fact register (11–12 November 2026), which read
abstracts and search summaries. Repeat the searches shortly before submission: three of
section 1's papers appeared in November and December 2026.
