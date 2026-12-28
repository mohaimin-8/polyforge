# Who counts the requests that wait (second literature record)

State of the literature on 28 December 2026. The project's newer experiments (WP11c, H10,
H11, the GPU test) ask one question: may a simulator or a planner forget the requests that
are still waiting when an interval ends? This page records what was known before, what others
do in practice, and what is left to show. It was made after WP11c and H10 were scored, while
H11 ran, and before the GPU test. It follows the rules of the [first record](LITERATURE.md):
fixed search questions, a mark for how much of each paper was read, and the papers' own words.

## Verdict

1. **That planning each period by itself goes wrong when work is carried over is old
   knowledge.** Operations research showed it for staffing in 2001 and had a remedy by 2008
   (section 2). In computing, Incerto et al. named it as a limit of earlier planners in 2017.
   This project must not claim to have found it.
2. **Not found: a test that changes one planner in this point alone**, in a simulator or
   live, or one that holds a simulator of LLM serving that forgets the waiting requests
   against a live server. H10 (simulated) and H11 (live) are of the first kind, H11j and the
   GPU test's question "memory matters" of the second. A search cannot prove that none exists.
   H10 and H11 do not change the same thing, though (end of section 3).
3. **The nearest results point the other way** (section 1). They have to be named wherever
   ours are.
4. **Practice is split** (section 3). Of 30 planners that plan an interval ahead with a model,
   20 size for what arrives and 10 count what waits. The LLM planners of 2026 are on both
   sides. The authors of one of them write "No request queue is modeled"; those of another
   leave a queueing term "to future work".
5. **Among the simulators used to compare controllers, forgetting is rare** (section 4): one
   published case in this sample, and programme 1 of this project.

## How to read the tables

*Read*: **T**, the full text was at hand and its passages on models, queues and ablations
were read, not every page; **A**, only the abstract; **R**, only the bibliographic record.
Cite a paper marked A or R for no more than its row says. Results are the papers' own numbers
on their own systems. Every quotation was compared with the paper's text by a program.

## 1. The nearest results, and which way they point

| Paper | What is compared | Result | Why it does not settle the question | Read |
|---|---|---|---|---|
| Liu, Hu, *Decomposing predictive Kubernetes autoscaling*, CloudCom 2026, arXiv 2609.20874 | A forecasting autoscaler for LLM serving without and with queue length and KV-cache pressure in its state, in an event-driven simulator | **Points the other way.** Violations 0.54% without and 0.47% with, at 9.5 and 11.1 replicas: watching the queue "helps only marginally" | The two also differ in the estimator (a moving average with a margin, a Kalman filter). The authors find the queue model inside the filter poor: a one-step error of 7.40, against 0.04 for a fitted model. Our reading: at 0.5% violations hardly anything is left waiting that a planner could count | T |
| Ramani, Tantawi, *Approximate queueing model*, arXiv 2609.20957 | Live on H100 GPUs: replicas from a steady-state model without the backlog, against llm-d's throughput analyzer, which "accounts for an existing backlog" | **Points the other way, if anywhere.** The first missed a latency target in 7 of 127 control cycles, the second in 27 of 128, with fewer replicas | The second is given no latency target, so the two differ in much more than the backlog. One run per scenario | T |
| Garlapati, *Which signal should LLM inference scale on?*, 10.20944/preprints202612.1312 | Reactive scaling on arriving requests, on running requests and on KV-cache use; an emulator on a real control plane, and a simulator | **Mixed.** In short bursts the best rules follow running requests or a calibrated KV-cache target. Over a day's trace, scaling on arriving requests met the target for at least 99.8% of requests at 0.84 to 0.94 times the cost of the smallest sufficient static size, while the other two signals oscillate | Rules that react, not planners; the signals differ in more than the backlog | A |
| Incerto, Tribastone, Trubiani, *Software performance self-adaptation through efficient MPC*, ASE 2017, 10.1109/ASE.2017.8115660 | A planner that follows the queue lengths over time, against one built on probabilistic model checking | The first "compares very favourably" on a load balancer | The other planner differs in method and speed as well. The "focus on long-run performance metrics only" of earlier planners is named as a limit, not tested by itself | T |
| Tadakamalla, Menascé, *Autonomic elasticity control for multi-server queues*, IEEE TCC, 10.1109/TCC.2020.2992949 | A controller built on a model of a queue that a surge makes unstable for a while, against an oracle that knows the surge | see the paper | The abstract names no version without the backlog | A |
| Hwang et al., *SIRIS*, arXiv 2611.10329 | Simulators of LLM serving with small errors put in on purpose | A simulator's gaps "can distort predictions yet leave the recommended design correct, or change which design should be selected" | Asks whether language models can tell the two cases apart; no live server | T |
| Huang, Liu, *Bursts that outlast themselves*, arXiv 2611.13412; Chung et al., *KV capacity driven metastability*, arXiv 2612.38927; Ramesh et al., *FluidPD*, arXiv 2610.06917 | LLM servers after a burst | "The extra load is long gone; the backlog stays" (the first). The time to the first token "stays high after demand falls because new requests wait behind the backlog" (the third) | They show that the backlog decides latency, not what a planner loses that forgets it | T |

## 2. The older field: staffing period by period

| Paper | What it says | Read |
|---|---|---|
| Green, Kolesar, *The pointwise stationary approximation for queues with nonstationary arrivals*, Management Science 1991, 10.1287/mnsc.37.1.84 | Tests an approximation that applies the steady-state formula at each moment, with that moment's arrival rate | A |
| Green, Kolesar, Soares, *Improving the SIPP approach*, Operations Research 2001, 10.1287/opre.49.4.549.11228 | Staffing each period by a steady-state model of its own ("stationary independent period by period") "is inaccurate for parameter values corresponding to many real situations"; proposes two changes | A |
| Ingolfsson, Haque, Umnikov, *Accounting for time-varying queueing effects in workforce scheduling*, EJOR 2002, 10.1016/S0377-2217(01)00169-2 | see the paper | R |
| Green, Kolesar, Whitt, *Coping with time-varying demand*, POMS 2007, 10.1111/j.1937-5956.2007.tb00164.x | Review. "Relatively little modification of straightforward stationary analysis applies in systems where service times are short and the targeted quality of service is high"; fluid models "are useful when the system is overloaded for an extensive period of time" | A |
| Stolletz, *The stationary backlog-carryover approach*, EJOR 2008, 10.1016/j.ejor.2007.06.036 | The remedy by name: stationary models period by period, with the backlog carried over | R |
| Bouterse, Perros, *Scheduling cloud capacity for time-varying customer demand*, CloudNet 2012, 10.1109/CloudNet.2012.6483668 | Compares methods to predict the cloud capacity that is needed when demand varies, on the history of a university's computing service | A |

The review of 2007 also says where forgetting should cost little: short service times and a
high target. This project's own runs agree. At low load the simulator that forgets misses the
live attainment by no more than the one that remembers (3.9% against 4.6%), at high load by
far more (12.6% against 3.4%; `testbed/validation/MOVING_RUNS.md`, a test after the fact).

## 3. What planners count

**The sample.** (a) Every system of the first record whose text was at hand and that decides
for an interval ahead, with a model of latency or throughput, how much capacity runs, where,
or which share of the load goes where. (b) The systems of the same kind that the searches of
section 6 returned, if their text could be fetched. (c) Earlier planners on which (a) or (b)
build or with which they compare. Routers and schedulers that decide request by request are
left out: they see the queue by nature. It is a sample by rule, not a random one, so its
counts describe the sample and estimate nothing. The class is our reading of the passages.

### Sizes for what arrives (20)

Requests left over from the last interval are no input to the plan.

| System | In its own words | Read |
|---|---|---|
| Gandhi et al., ICAC 2014 | A stationary network of queues: "Assuming we have Poisson arrivals and a processor-sharing policy at each server, the stationary distribution of the queueing network" is known; a filter corrects its parameters from measurements | T |
| Gujarati et al., *Swayam*, Middleware 2017 | Its front ends "predict the global request rate and estimate the total number of backends required to meet SLAs" | T |
| Zhang et al., *MArk*, ATC 2019 | Each type of instance is "modeled as an M/D/c queue with deterministic processing time and the predicted request arrival rate"; solved by a heuristic | T |
| Romero et al., *INFaaS*, ATC 2021 | Headroom from the "saturation throughput, and the current load they are serving" | T |
| Gunasekaran et al., *Cocktail*, NSDI 2022 | New instances are the predicted load less the load that the running ones can handle | T |
| Razavi et al., *FA2*, RTAS 2022 | "worst-case queuing delay" from batch size and arrival rate: the wait for the batch to fill | T |
| Ghafouri et al., *IPA*, JSys 2024 | The same formula: "the worst-case queuing delay based on the arrival rate and the batch size" | T |
| Razavi et al., *Themis*, arXiv 2407.14843 | The same formula. "We consider request dropping to avoid pending requests in the queues" | T |
| Ahmad et al., *Proteus*, ASPLOS 2024 | A throughput "high enough to serve the incoming queries" | T |
| Nie et al., *Aladdin*, arXiv 2405.06856 | Workers "based on the historical input-output length distributions and the request arriving rate"; the placement of each request sees the running ones | T |
| Stojkovic et al., *DynamoLLM*, HPCA 2025 | "predicts the peak load for the next scheduling epoch". A rule outside the plan acts when an instance "detects that its queue is building up" | T |
| Seo, Nguyen, Elmroth, *LA-IMR*, arXiv 2505.07417 | "an analytically derived M/M/c queuing delay" | T |
| Jeon et al., *Faro*, EuroSys 2025 | "the M/D/c queuing model"; requests are dropped when a queue is full | T |
| Jaiswal et al., *SageServe*, POMACS 2025 | An integer program on "the forecasted TPS from clients"; a queue manager holds back only the requests that are not interactive | T |
| Lai et al., *TokenScale*, SoCC 2026 | "based on the ratio between the token arrival rate and the corresponding stage velocity" | T |
| Cui et al., *OpScale*, arXiv 2608.13499 | Each operator is an M/M/c queue in steady state (Erlang C) | T |
| Ramani, Tantawi, arXiv 2609.20957 (llm-inferno) | "Observations from saturated cycles are excluded because the steady-state queueing model is undefined" at full load | T |
| Cheng, Nguyen, arXiv 2604.07472 | A plan for one period. "Refining the planning-layer model with a loaddependent queueing term is left to future work" | T |
| Cheng, Nguyen, arXiv 2612.19725 | Periods of 900 s. "No request queue is modeled" | T |
| Ozbas, Bastopcu, arXiv 2612.25546 | "Each server is modeled as an M/G/1 queue", under a fixed split of the load | T |

### Counts what waits (10)

| System | In its own words | Read |
|---|---|---|
| Incerto et al., ASE 2017 | The model "gives an estimate of the average queue length at each station" over time | T |
| Crankshaw et al., *InferLine*, SoCC 2020 | A "discrete-event simulator [5], simulating the entire pipeline, including queueing delays", on a sample of past traffic | T |
| Tadakamalla, Menascé, IEEE TCC | A queue "subject to workload surges that cause the system to become unstable during finite time intervals" | A |
| Jiang et al., *Cascadia*, ICLR 2026 | Latency "computed using the simulator", which follows requests through first-come-first-served queues; one plan for a workload | T |
| Patke et al., *Chiron*, arXiv 2501.08090 | "uses request waiting time estimation" for the batch requests in its queue; the interactive ones get spare capacity | T |
| Nguyen, Bhuyan, Elmroth, *Taming cold starts*, arXiv 2508.07640 | The plan updates the "queue length" at each step: what waited, plus what arrived, less what was served | T |
| llm-d's throughput analyzer, as Ramani and Tantawi describe it | "The demand estimate has an arrival term and a queued-work term" | T |
| Liu, Hu (the variant KF-6state) | "extends the state with queue" length and KV-cache pressure | T |
| Ramesh et al., *FluidPD*, arXiv 2610.06917 | Demand "counts the prefill work arriving per second and the backlog that must be cleared within one TTFT SLO" | T |
| Bharadwaj et al., *GAUSS*, arXiv 2610.37989 | "a Lindley-recurrence model of queueing under stochastic arrivals", at a given mean rate | T |

### Where this project's own planners stand

- **H11's planner without memory sizes for what arrives**: it sees the request rate and nothing
  else. The planners it is compared with count what waits.
- **H10's planners that forget count what waits.** They are told the queue as demand that comes
  again, and then judge every step by itself, much like the analyzer of llm-d above. Those that
  remember carry the queue through the steps ahead. So H10a says how the queue has to enter a
  planner's model. It does not say what a planner loses that leaves the queue out, and must not
  be quoted for the 20 planners of the first table.

### Follow a signal instead of a model (not counted)

Zhang et al. (cross-model autoscaling, arXiv 2609.29160) move GPUs by a ratio that covers
"active and waiting requests". HeteroScale (arXiv 2508.19559) follows the decode throughput.
InferScale (arXiv 2610.34006) corrects a rate-based target by the measured latency state.
SLO-Scaler (arXiv 2608.18390) learns latency from its history.

### Left out, because only the abstract or nothing could be read

ATOM (ICDCS 2019, 10.1109/ICDCS.2019.00197) solves a layered queueing network at run time.
Quattrocchi et al. (IEEE TSC 2024, 10.1109/TSC.2024.3354062) compare cloud providers'
autoscalers with a control-theoretic and a queueing-theoretic one, in a simulator and live.
Incerto et al. (Euro-Par 2018, 10.1007/978-3-319-96983-1_11) plan resource shares and load
balancing together with the kind of model of their 2017 paper: read it in full before the
joint planners of H10 and H11 are described.

## 4. Simulators used to compare controllers

- **Forgets.** Zhang et al., *When does deep RL beat calibrated baselines?*
  (arXiv 2605.26418), rank six learned scalers and a rule in a simulator whose latency is a
  formula of the present load per replica: "p95 = 50 + (QPS/replicas)" to the power of 1.5
  times 0.08 ms, "with exponential degradation under overload". Nothing is left waiting.
  Programme 1 of this project did the same (`docs/SIMULATION_SPEC.md`: "no backlog of
  unserved requests").
- **Remembers.** Liu and Hu (event-driven), SageServe (reports latency "per request"),
  InferLine and Cascadia simulate each request; ContinuumBench (arXiv 2609.08946) keeps the
  "per-stage queue depth".
- Faro and Proteus compare their own simulators with their clusters. The passages read do not
  say how requests are carried from one decision to the next.

So a finding about simulators that forget concerns our own earlier programme, that benchmark
and evaluations by formula, not the simulators that are common in LLM serving. The finding
about planners that forget concerns the larger group of section 3.

## 5. What follows for our texts, once they are written

- Name Green, Kolesar and Soares (2001), Stolletz (2008) and Incerto et al. (2017) as the
  origin of the idea; read the first two in full before citing more than the rows above say.
- Name Liu and Hu, and Ramani and Tantawi, as results that point the other way, with the
  differences of set-up in section 1.
- Do not write that LLM autoscalers ignore the backlog. Write what section 3 shows: the
  planners of this sample are split, and the authors of the ones that leave the queue out
  sometimes say so themselves.
- Claim only the comparison that changes this one point, with its results wherever they fall,
  and say which point it is: H11's planner does not see the queue, H10's do and forget it.
- Systems that drop late requests (Themis, Faro) carry less over. A result on systems that let
  requests wait does not pass to them by itself.

## 6. Search log (28 December 2026)

| Index | Query | Outcome |
|---|---|---|
| alphaXiv | "Do autoscaling or resource-control planners for inference serving that use a per-interval steady-state latency model go wrong because they ignore the backlog of requests still waiting from earlier intervals, and which planners carry the queue over?" | no such test; rows of sections 1 and 3 |
| alphaXiv | "Which papers validate a simulator of LLM serving against a real system, and test whether simplified simulators change the ranking of autoscalers or schedulers?" | a dozen simulators, judged by title and first lines; SIRIS |
| alphaXiv | "Studies showing that the comparison of autoscalers, schedulers or resource managers comes out differently in a simplified simulator (interval-based, fluid, steady-state, no queue carried over) than in a request-level simulator or on the real system" | none |
| alphaXiv, newest first | "Autoscaling or capacity planning for LLM or ML inference serving that explicitly models the backlog: replicas needed to drain queued requests on top of the arriving load, compared with a planner that uses the arrival rate only" | no such comparison; FluidPD |
| alphaXiv | "Model predictive control of cloud, serverless or microservice resources where the queue length is a state of the model, and the loss when a static or steady-state model is used instead" | one planner with the queue as state; no loss measured |
| OpenAlex, keyword | (autoscaling OR autoscaler OR "auto-scaling" OR "resource provisioning" OR "elastic scaling") AND (backlog OR "transient" OR "queue length" OR "non-stationary") AND ("steady-state" OR "stationary" OR "M/M/c") AND (cloud OR serving OR microservices OR server) | 48 records, first 15 read; none on the question |
| OpenAlex, keyword | ("stationary independent period by period" OR "backlog-carryover" OR "backlog carryover" OR "pointwise stationary approximation" OR "SIPP approach") AND (queue OR queueing OR queues OR staffing) | 41 records; section 2 |
| OpenAlex, keyword | (autoscaling OR autoscaler OR "auto-scaling" OR "elasticity controller" OR "elasticity control" OR "capacity provisioning" OR "server provisioning") AND (backlog OR "transient analysis" OR "transient behavior" OR "time-dependent" OR "queue build-up" OR "carried over") AND ("queueing model" OR "queuing model" OR "queueing theory" OR "fluid model") | 1 record, unrelated |
| OpenAlex, semantic | "autoscaling controller for cloud or inference serving whose performance model carries over the queue of unfinished requests between control intervals, compared with a steady-state queueing model that ignores the backlog" | none in the first 15; led to ATOM and Tadakamalla and Menascé |
| Lacuna, papers since January 2023 | "autoscaling planner for inference serving that ignores queued backlog between decision intervals, steady-state latency model versus transient queue state" | 2 records, neither on the question |
| Web search | autoscaling inference serving steady-state queueing model ignores backlog carried over between intervals "backlog" transient M/M/c autoscaler evaluation | none; led to LA-IMR and Garlapati |
| Web search | "stationary backlog-carryover" OR "SIPP" staffing approach applied to cloud server autoscaling capacity planning time-varying demand | none on autoscalers; led to Bouterse and Perros |
| Web search | Incerto Tribastone Trubiani "Combined Vertical and Horizontal Autoscaling Through Model Predictive Control" queuing network transient abstract | the record of the 2018 paper and the text of the 2017 one |

Repeat the searches shortly before submission: most of the LLM planners above are of 2026,
and four of the papers in section 1 appeared in November and December.
