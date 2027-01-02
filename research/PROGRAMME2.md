# Programme 2: where everything is

Programme 1 ends at tag `programme-1-final`. Programme 2 follows the plan
`PolyForge_Q1_Research_Plan_v2_detailed_2026-11-12.md` (outside the repository). Everything below is
**exploratory** until a registration says otherwise; proofs are drafts until a second person reads them.
Every registered claim with what came out of it, the failed ones too, is on one page: `EVIDENCE.md`
(`python research/evidence.py` reads it from the score files). "Committed before the runs" below means the
author's clock; GitHub received the predictions of WP11, WP11b, WP12 and WP17's pilot only after their first
runs (`docs/PUSH_ANCHORS.md`).

| work package | directory | run | result |
|---|---|---|---|
| WP1 reference points (clairvoyant bounds, best static) | `research/theory/` | `python headroom_pilot.py` | `HEADROOM_PILOT.md` |
| WP2 plant 2 (measured constants, modes A and B) | `research/plant2/` | `python fits.py`, `python plant.py`, `python measure_load_curve.py` | `FITS.md`, `CONSTANTS.md` |
| WP3, WP18 index theory and property checks | `research/theory/` | `python property_check.py ...`, `python t4_check.py ...` | `INDEX_THEORY.md`, `PROPERTY_CHECKS.md` |
| WP3 index on the planner's decisions | `research/theory/` | `python index_pilot.py` | `INDEX_PILOT.md` |
| WP4 dose-response (step width x coupling) | `research/theory/`, `research/control2/` | `python dose_response_pilot.py` | `DOSE_RESPONSE_PILOT.md` |
| WP5 Morris screen of plant 2 | `research/sensitivity/` | `python morris_pilot.py` (`--crn` for common random numbers) | `MORRIS_PILOT.md` (10 trajectories); `MORRIS_r20_crn.md` (the plan's screen: 20 trajectories, common random numbers) |
| WP5 Sobol indices of the gain | `research/sensitivity/` | `python sobol.py` (after a Morris screen) | `SOBOL.md` (the r20 screen's six leading factors, N = 128) |
| WP5 specification curve | `research/speccurve/` | `python pilot_curve.py`; the plan's curve: `python full_curve.py run`, then `curve` | `SPEC_CURVE_PILOT.md`; `FULL_SPEC_CURVE.md`, `full_spec_curve.png` (every arm re-selected per specification) |
| WP6 cache replay of real prompts (Go-verified) | `research/cachereplay/` | `python run_all.py --preset full --workers 6` | `out/full/` |
| WP7 tier price and quality (RouterBench, mode A; own ARC measurement, mode B) | `research/tierquality/` | `python tiers.py`, `python selfhosted.py run` | `TIERS.md`, `SELFHOSTED.md` |
| WP8 workload population, native replay | `research/population/` | `python features.py`, `python native.py`, `python population.py` | `FEATURES.md`, `POPULATION.md` |
| WP9 comparators and tuning | `research/comparators/` | `python tune.py --plant A\|B --mix own\|native --budget enforced\|plant --references` | `full/*/report.md` (six campaigns), `pilot/*/report.md`, `SAMPLE_SIZE.md` |
| WP9's controllers counted, and compared where the replicas have work (exploratory) | `research/analysis/` | `python exploratory_knobs.py` (about 15 h) | `EXPLORATORY_RERUNS.md`, section 20 |
| H9, the registered load test | `research/registration/` | `python load_campaign.py` (once, from `LOAD_DRAW.json`), `python load_score.py` | `PROTOCOL_LOAD.md` (public before the draw), `load/runs.csv.gz`, `load/SCORE.md`; `LOAD_NOTES.md` says how it ran |
| what a refused request costs on the testbed, which REFUSAL's protocol left open | `testbed/measure/` | `python refusal_cost.py --out refusal_cost --report-only` (the measurement itself: about 15 min on the running testbed) | `refusal_cost/REFUSAL_COST.md` (0.07% of a served request's processor time); `research/analysis/REFUSAL_NOTES.md` says what it means for REFUSAL and how that campaign ran |
| H10, the registered memory campaign (a simulation) | `research/registration/`, `research/plant2/` | `python memory_campaign.py` (once, from `MEMORY_DRAW.json`), `python memory_score.py` | `PROTOCOL_MEMORY.md` (time-stamped before the draw), `memory/runs.csv.gz`, `memory/SCORE.md`; `MEMORY_NOTES.md` says how it ran and what WP11c found about its plant |
| H10's runs again, every request followed by itself | `research/registration/`, `research/plant2/` | `python request_check.py run`, `join`, `score` | `CHECK_REQUESTS.md` (time-stamped before the runs), `requests/` |
| H12, what a planner loses that does not see the waiting requests (a simulation) | `research/registration/`, `research/plant2/` | `python queue_campaign.py` (once, from `QUEUE_DRAW.json`; in CI with `--part` and `--join`), `python queue_score.py`; before the protocol: `queue_tuning.py`, `queue_refine.py`, `queue_zoom.py`, `queue_settle.py` and `queue_effort.py` | `PROTOCOL_QUEUE.md` (time-stamped before the draw), `queue/TUNING.md`, `queue/explored/EXPLORED.md`, `queue/runs.csv.gz`, `queue/SCORE.md`; `QUEUE_NOTES.md` says how it ran |
| WP10 testbed | `testbed/` | runbook in `testbed/README.md`; `python scripts/bringup.py` | built and up on kind (2026-11-14) |
| WP11 simulator against the testbed | `testbed/validation/` | `cell_schedules.py`, `predict.py`, `run_cells.py`, `score.py`, `diagnose.py`, `coupling.py` | `predictions.json` (committed before the runs), `VALIDATION.md`, `DIAGNOSE.md`, `COUPLING.md` (exploratory: the two tiers share one host); WP11b by the rule in `testbed/hvpa/after_wp11.py`: `predictions_v2.json`, `VALIDATION_V2.md`, `DIAGNOSE_V2.md` |
| WP11c a queue model of the testbed against the testbed | `testbed/validation/` | `wp11c.py`, `calibrate_queue.py`, `predict_queue.py`, `run_cells.py`, `score_queue.py`, `rejected_runs.py`, `moving_runs.py` | `PROTOCOL_V3.md` and `predictions_v3.json` (both time-stamped before the first run), `VALIDATION_V3.md`, `REJECTED_V3.md`; its result counted a second time from the raw requests: `testbed/validation_recount/WP11C.md`; exploratory, on WP12's runs: `MOVING_RUNS.md`; `DEVIATIONS_V3.md` says how it ran |
| WP19 step 2: the same queue model on two T4 cards | `testbed/gpu/` | `gpu_session.py` on the rented machine, `gpu_score.py`; before the protocol: `gpu_rehearsal.py`, `probe_table.py` | `PROTOCOL_GPU.md` and `cells.json` (time-stamped), `rehearsal/REHEARSAL.md`, `probe/PROBE.md`; the two sessions' records in `runs/`, `GPU_VALIDATION.md`; counted a second time from the raw requests: `testbed/validation_recount/GPU.md`; `DEVIATIONS_GPU.md` says how it ran; after the score, H10's and H12's plants on the same cells: `testbed/validation_recount/PLANTS.md` (`plants_on_cards.py`) |
| WP12 live pilot of the main contrast | `testbed/wp12/` | `tb_planner.py`, `plans.py`, `pairs.py`, `after_wp11b.py` | `regimes.json`, `design.json`, `tuning/`, `plans.json` (all committed before any live run), then `PILOT.md` with gate G3 and `pilot.json`; started by `testbed/hvpa/after_wp11.py` after WP11b |
| WP13 verifiable seeds (drand quicknet round at or after T0 + 24 h, two agreeing relays, no re-roll) | `research/registration/` | `python seeds.py digest`, `round --t0 ...`, `draw --protocol ... --round N --t0 T0 --out ...` (refuses a round T0 does not name), `run-seed`; `python facts.py --tag wp14-c` (what the registration records: C, D, T0, the round) | `draw.json`, written once after the named round |
| WP13 step 5 the confirmatory campaign in CI, the round its only input | `research/registration/`, `.github/workflows/confirmatory.yml` | `python confirm.py draw\|shards\|run\|score\|seal` (run by the workflow, started by pushing the tag `wp14-round-<N>` at C); what runs: `wp14_campaign.py` (H1-H4: new WP4 regimes, WP9's selected arms on freshly drawn workloads), scored by `wp14_score.py` (and counted a second time by `wp14_recount.py`), both as `design.json` fixes them (marked draft until the protocol fixes every value; a draft runs only as `--rehearsal`) | `campaign.json` (the manifest; it names `PROTOCOL.md`, which the protocol supplies); the workflow's `confirmatory` artifact (every shard's `rows.csv` and `population.json`, then `score.json` and `SCORE.md`) and `SHA256SUMS` in the run summary |
| WP15 external check (RouteBalance) | `research/external/routebalance/` | `python -I analyse.py report` | `REPORT.md`, `RESULTS.md` |
| WP16 benchmark: any controller scored by regret | `research/benchmark/` | `python bench.py --controller module:Class --plant B --load 16` (`--controller file.py:Class` for a controller in a file of its own; `--load` multiplies a request's work on the replicas: at 1, the constants' own, one replica serves almost every tenant and there is little to control) | per-workload CSV (J, the references, regret, and the shares of steps that left the caps, the move limits or the budget: plant 2 enforces none), summary JSON (means with bootstrap intervals, and WP9's normalised regret against LB2 and LB0) |
| WP17 horizontal with vertical autoscaling | `research/hvpa/`, `testbed/hvpa/` | `python twin_pilot.py`; cluster: `install.py`, `calibrate_service.py`, `twin_predict.py`; live: `run_pilot.py` (the pilot, 54 one-hour runs), then `main_runs.py plan|run` (the main runs, H8: not run; H11 in `testbed/h11/` is run in their place; `testbed/h11_recount/` counts its result a second time with code of its own; `testbed/h11_foresight/` says in a simulation what a forecast would be worth there, and how much more every arm costs than the best plans that a search found) | `VPA_MODEL.md`, `TWIN_PILOT.md`, `calibration.json`, `predictions.json` (committed before any live run); `PILOT_LIVE.md` (the pilot's 54 runs, records in `testbed/hvpa/pilot_runs/`); `python main_runs.py sizes --pilot pilot_runs` prints the main runs' sizes |
| WP22 controls, adversarial search, blind predictions | `research/controls/` | `python negative_control.py`, `adversarial_search.py`, `blind_predictions.py` | `NEGATIVE_CONTROL.md`, `ADVERSARIAL_SEARCH.md`, `DIAGNOSE_158.md`, `RANDOM_SAMPLE_CHECK.md`, `GATE_REACH.md` |
| WP23 the index as a tool | `tools/index-probe/` | `python index_probe.py log|box ...` | `README.md` |

Reproduce every report built from committed data and check it against the committed text: `pip install -r research/requirements-campaigns.txt` (Python 3.13, as GitHub's Linux runs of it), then `python scripts/reproduce_programme2.py` (73 steps; WP9's eight campaign reports, the WP1, WP3 and WP4 pilot reports, WP22's adversarial search and the WP17 live pilot's report are rebuilt from their committed records among them; those needing downloaded inputs or not-yet-committed run data are skipped without them). Not rebuilt: reports only a re-run makes (WP22's diagnosis of regime 158 and the positive control, a 10 s run; WP17's live smoke, a check before the pilot, not a measurement) and `research/population/FEATURES.md` (the local traces).

The deposit (WP16: one DOI with code, protocols, run data and the audit scripts):
`python scripts/bundle_programme2.py --audit research/out/PolyForge_Audit_2026-11-11_scripts` (`--confirmatory <dir>` adds
WP14's workflow artifact a second time, `--drafts` says that the texts in the tree are older than the results) writes
the zip of a short guide, one commit's tracked tree and the audit scripts, its `MANIFEST.sha256`
and `deposit.json` to `research/out/zenodo/` (or `--out <dir>`); a folder holds one deposit, so the bundler refuses one that
holds another commit's zip, and never replaces a built one. Publishing it on Zenodo is the author's step.

The CODECHECK manifest (WP20, level 1): `codecheck.yml` at the repository's root lists the files the
reproduction rebuilds, each with its step and command; `python scripts/codecheck_manifest.py` rewrites the
manifest from the steps (`--check` says whether it is current) and keeps the author's `paper` fields.

The long CPU campaigns (WP9's full protocol, WP5's Morris and Sobol stages) run one after another once the
testbed is free, resumable: `python research/run_queue.py --list`. From 2026-11-17 they can also run on
GitHub Actions, split into shards (`research/offload.py`, `.github/workflows/campaign.yml`, started by
pushing a branch `offload/<campaign>`), while the laptop keeps the live campaigns
(`run_queue.py --only ...`); `python research/offload.py collect` commits the outputs as the queue does,
with the CI run named.

Tests: `python -m pytest research/theory research/control2 research/plant2 research/population
research/speccurve research/comparators research/controls research/cachereplay research/hvpa research/benchmark research/sensitivity research/gpu research/paper-p2 tools/index-probe research/registration research/test_run_queue.py research/test_offload.py research/test_evidence.py scripts/test_reproduce_programme2.py scripts/test_bundle_programme2.py scripts/test_codecheck_manifest.py -q`
(CI runs the same line), and `python -m pytest testbed -q` in a process of its own (CI runs it too
since 2026-11-20).

What the pilots say so far, in one line each (details in the files above):

- Coordination pays only when step width and coupling are both large (WP4); at Kubernetes-like steps
  the measured plant leaves little to coordinate whatever its constants (WP5 Morris), and tuned
  per-layer control matches joint control within about 2% of J (WP9 pilot). All of this is at a load
  that one replica can serve; under more load it does not hold (H9, below).
- The verdict on joint against per-layer control is set by evaluation choices (WP5 curve).
- Theorems 1 and 2 hold on every check; the run-level conjecture T4 is false as planned (WP18).
- The index predicts the gain only weakly; an adversarially found regime with a small index and a
  large gain draws most of its gain from decisions that start infeasible, outside Theorem 1 (WP22).
  Blind, on 40 fresh regimes, a rule fixed beforehand (one-step loss and index) ranks the gains at
  Spearman +0.39 (one-sided p = 0.006).
- On RouteBalance's decision the per-knob loss is 0.19% to 3.95% of the objective, against 0.00% to
  0.89% on our slow knobs. The index overlaps between the two and tracks their measured gains only
  weakly (Spearman +0.36 and +0.32), and in our model a sequential design with shared information
  recovers most of the fused design's gain (WP15).
- The simulator misses the testbed's attainment (WP11: median error 65% against the 25% target,
  optimistic in most cells): capacity grows sub-linearly with pods, and on the one-host testbed each
  busy core of the other tier slows a request by about 23% (COUPLING.md, exploratory).
- The semantic cache was replayed on 1,000,000 real first turns through the gateway's own logic
  (WP6). The saturating curve fitted to it, which plant 2 uses, has a ceiling of 0.21 at tau 0.85 and
  reaches half of it at about 300 entries (1.19 MiB of heap), so the cache knob is close to on/off at
  the simulator's sizes. The curve flattens too early: at those sizes the replay measured 0.29 to 0.31.
- WP17's live pilot (54 one-hour runs, none invalid; six schedules per regime): joint control's J was
  below per-knob control's in all three regimes, by 20 % to 60 % of per-knob's J (the twin predicted 13 %
  to 28 %), but no 95 % interval excludes zero (paired t, p = 0.13, 0.25 and 0.06), and below the
  HPA-plus-VPA pair's in two of three (26 % and 47 %; 10 % above it at width 4,
  sigma 0.2; the twin predicted 52 % to 67 %). Six pairs only size the main runs: every contrast at 90 %
  power needs 66, 36 and 42 schedules, 433 laptop-hours in all, by WP12's formula per contrast (72, 42
  and 48, 488 hours, if the drafted scorer's Holm over the six contrasts stays: `main_runs.py sizes`); not run.

What the full campaigns say (2026-11-17; exploratory, except H9 of 2026-12-25):

- WP9, six campaigns (plants A and B; own and native mixes; enforced and plant-only budgets): the
  joint, per-knob and one-knob planners tie in five of six; with only the plant's budget on plant B the
  joint planner beats per-knob by 0.0011 J [0.0002, 0.0023]. Tuned per workload class, per-knob control
  loses both campaigns on plant B's own mix, by 0.0004 [0.0001, 0.0009] and 0.0016 [0.0006, 0.0030], the
  larger being 0.8 % of J. Layers and rules lose on average. In plant A
  no tenant reaches its budget, so its two budget modes give identical runs.
- What that tie was made of (audit of December 2026, `research/analysis/EXPLORATORY_RERUNS.md`,
  section 20): one replica could serve nearly every tenant. The joint planner held a single replica on
  96.7% to 100% of the tenant-steps of each campaign, and in 62% to 90% of its runs no knob moved.
- **H9, registered, the same comparison at 16 times the load on 300 new workloads: 7 of 7 claims
  supported** (`research/registration/load/SCORE.md`). Per-knob search lost 14.2% [12.7, 15.7] of J against
  joint search and refused tenants for longer (18.4% of the tenant-steps against 8.9%): its knobs each
  answer the state before the interval and keep tenants out. One knob at a time lost 0.3% [-0.2, 0.9],
  independent layers 0.2% [-0.7, 1.1], rules 3.5% [2.3, 4.7]. With a price on lost answer quality per-knob search
  lost 2.0% [1.6, 2.5] and refused nobody, and one knob at a time lost 2.1% [1.3, 3.0]: deciding in turn adds
  nothing to the price. It is not a blind test: only the workloads and their demand were new.
- WP5 specification curve, 4,608 specifications: median effect 0; the joint planner is better in 37%
  of them and worse in 25%; whole-curve sign-flip test p = 0.32.
- WP5 Morris (r = 20) and Sobol: replica capacity drives the gain (first-order 0.72, total 0.75);
  congestion acts mostly through interactions (first-order 0.08 of its total 0.29), the cache ceiling
  and the tail slope partly (0.09 of 0.20 and 0.13 of 0.20; each first-order index is uncertain by
  about +-0.12 at N = 128). The gain is positive in 1,023 of the 1,024 plants.

Status on 2027-01-02, one line per work package of the plan (its deadline was 2026-11-20 14:00):

| WP | state | where it stands |
|---|---|---|
| WP0 | partly | tag `programme-1-final`; `research/plant2/`, `control2/`, `theory/` (programme 2's campaigns live under `research/`, not `eval/campaign2/`); the chart installs the corrected planner and counts demand by default (31f93f0); gate G0's literature table is `LITERATURE.md` (2026-12-24: no paper with an interaction index and a bound for such controllers was found); a second one, `LITERATURE_QUEUE.md` (2026-12-28), says which planners and simulators count the requests that wait; publishing programme 1's bundle and the choice of the index that defines Q1 are the author's |
| WP1 | done | `HEADROOM_PILOT.md` |
| WP2 | done | `FITS.md`, `CONSTANTS.md` |
| WP3, WP18 | done | Theorems 1 and 2 hold on every check, T4 false as planned; the proofs are drafts until a second person reads them |
| WP4 | done | `DOSE_RESPONSE_PILOT.md` |
| WP5 | done | Morris r = 20 with common random numbers, Sobol N = 128, the specification curve of 4,608 specifications |
| WP6 | done | `out/full/` |
| WP7 | done | `TIERS.md`, `SELFHOSTED.md` |
| WP8 | done | `FEATURES.md`, `POPULATION.md` |
| WP9 | done | six full campaigns |
| WP10 | done | the testbed, built and up on kind (2026-11-14) |
| WP11 | done, target missed | attainment error 65 % (WP11) and 29.8 % (WP11b) against 25 %; rank correlation 0.89 met in WP11b |
| WP11c | done, both targets met | outside the plan: `PROTOCOL_V3.md` time-stamped 2026-12-27T17:04:46Z, 20 new cells from drand round 35196508, 60 valid runs on the laptop by 2026-12-28, scored once: a model that remembers the waiting requests misses attainment by a median 2.5 % (target 25 %), rank correlation 1.00; its form on counts per 10 s step misses it by 33.8 % and is not validated. Afterwards, exploratory: the same model on WP12's 32 live runs, whose planners moved the pods (`MOVING_RUNS.md`), misses attainment by a median 3.4 % on high load, where WP12's own simulator, which forgets the waiting requests, missed it by 12.6 %, and by 4.6 % on low load (3.9 %) |
| WP12 | done, gate G3 not met | `PILOT.md` |
| WP13 | done, registration late | seeds and the CI campaign built, tested and rehearsed; `PROTOCOL.md` frozen at C = 23b718e (tag `wp14-c`, pushed 2026-11-21, with the choices `PROTOCOL_NOTES.md` recommends); T0 2026-11-21T13:30:20Z names drand round 34183619, due 2026-11-22T13:30:21Z, before any OSF registration; the author registers it late with the same C, D, T0 and round, as section 7 allows no other round (`research/registration/DEVIATIONS.md`, 2026-12-20) |
| WP14 | done | registered late (https://osf.io/vmyus), public before the tag `wp14-round-34183619` was pushed at `wp14-c` on 2027-01-01; 2,416 runs in 16 shards on GitHub, none failed, scored once by the frozen scorer: H1, H2 and H3 supported, H4 not (`research/registration/confirmatory/score/SCORE.md`); a second count by other code gives the same (`CONFIRMATORY_RECOUNT.md`); log in `DEVIATIONS.md` |
| H9 | done | outside the plan, from the audit of December 2026: `PROTOCOL_LOAD.md` public at 695725d (T0 2026-12-25T09:02:24Z), seeds from drand round 35129260 (due 09:32:24Z), 3,000 runs on the laptop the same day, scored once: 7 of 7 claims supported; counted again from the protocol's text by `test_load_record.py` |
| H10 | done | outside the plan, a simulation: `PROTOCOL_MEMORY.md` time-stamped 2026-12-27T17:04:58Z, seeds from drand round 35196512, 11,200 runs on GitHub's machines the same day, scored once: 10 of 10 claims supported on a plant that remembers the waiting requests. The law by which that plant serves then missed WP11c's target (33.8 %; `MEMORY_NOTES.md`), so its runs were made again with every request followed by itself (`CHECK_REQUESTS.md`, 8,000 runs, scored once on 2027-01-01): 9 of the 10 claims stand, H10c does not (`requests/SCORE.md`) |
| H11 | done | live, in place of H8: `testbed/h11/PROTOCOL_H11.md` time-stamped 2026-12-28T08:29:44Z, 72 schedules of seven arms from drand round 35215007, 504 runs on GitHub's hosted machines on 28 and 29 December 2026, none missing; scored once: 9 of 10 claims supported, H11d not (`testbed/h11/main/H11.md`); a second count by other code gives the same (`testbed/h11_recount/RECOUNT.md`); notes in `testbed/h11/DEVIATIONS_H11.md` |
| H12 | done | outside the plan, a simulation that asks why H10 and H11 differ: `PROTOCOL_QUEUE.md` time-stamped 2027-01-02T01:56:49Z, seeds from drand round 35351149 (due 02:26:51Z), 12,000 runs on GitHub's machines the same day, scored once: 7 of 7 claims supported (`research/registration/queue/SCORE.md`). A planner that is not told the waiting requests costs 0.2 % more than the same one that is at WP9's own demand, 8.1 % more at 4 times and 17.5 % more at 16 times as many requests. H10's planner that forgets, once it has a headroom to tune, costs 3.7 % more there, not 41 %; counted again from the protocol's text by `test_queue_record.py`; notes in `QUEUE_NOTES.md` |
| WP15 | done | `REPORT.md`, `RESULTS.md` |
| WP16 | done but the DOI | the benchmark harness, one-command reproduction (73 steps, 40 of them by 25 December; on GitHub's Linux machines, from a clean clone with `research/requirements-campaigns.txt` (2027-01-02), 57 rebuild their reports identically, 7 agree but for the last digits, within 1e-6, and the 9 that need unshipped inputs skip; those come out identical on the laptop, which has them), `DATA_LICENCES.md`, the deposit builder; publishing is the author's |
| WP17 | pilot done | 54 live runs, none invalid (`PILOT_LIVE.md`); the main runs (H8): frozen, registration late; protocol `research/registration/PROTOCOL_H8.md` and `testbed/hvpa/main_design.json` frozen in C8 = 925337b (tag `wp17-c`, pushed 2026-11-21 18:16 UTC, with the recommendations of `PROTOCOL_H8_NOTES.md`: run orders that cross the demand shapes, sizes 72/42/48 for power 0.9 after Holm, about 488 laptop-hours); T0 2026-11-21T18:16:01Z names drand round 34189333, due 2026-11-22T18:16:03Z, before any OSF registration; registered late with the same C8, D8, T0 and round (https://osf.io/mzetn, 2026-12-26). Not run: the author decided on 2026-12-28 to run H11 in its place (`testbed/h11/PROTOCOL_H11.md`: seven arms, 72 schedules, GitHub's hosted machines), for the reasons in `testbed/hvpa/DEVIATIONS.md` |
| WP19 | step 1 on the free T4 pool, and a test of the queue model on two T4 cards | serving curves per tier under vLLM 0.11.0 on Kaggle's two T4s (`research/calibration/kernels/polyforge-serving-curves/`, data in `research/gpu/data/`, report `research/gpu/SERVING_CURVES.md`): the mid and large tiers saturate at 7.9 and 7.3 requests/s, the small tier's engine dies at two in flight in both engine modes; beside the CPU results and never pooled with them; plant 2 is not refitted (WP14's design pins it); steps 2 and 3 (GPU pools, the high-index regime) need a GPU cluster (plan routes 1-4): `research/gpu/RUNBOOK.md` says what must be built first (vLLM pools per tier, a calibration on the target GPU, predictions before the cells), the preflight and the CPU rehearsal; the test of WP11c's queue model on two T4 cards (`testbed/gpu/PROTOCOL_GPU.md`, time-stamped 2026-12-28T03:06:17Z, 20 new cells from drand round 35208538) ran in two sessions on Kaggle on 2027-01-02, 40 runs that count, and was scored once (`testbed/gpu/GPU_VALIDATION.md`): the form that follows every request misses attainment by a median 2.1 %, rank correlation +0.99 (both targets met); the form on counts per 10 s step by 16.9 %, +0.99 (both targets met); the same without its memory by 52.9 %, +0.94 (not validated). That memory matters on these cards is supported. A second count by other code gives the same (`testbed/validation_recount/GPU.md`). The plants of H10 and H12, which know only a lone request's time and a full replica's rate, miss the same cells by 6.1 % and 17.1 % (`testbed/validation_recount/PLANTS.md`, worked out after the score, no test) |
| WP20 | both levels prepared | level 1: `codecheck.yml`, the manifest a codechecker works from (its `paper` fields are the author's); level 2: `testbed/REPLICATION.md`, drafted for site B (WP11b's cells and WP12's pilot, expected values, tolerances proposed from our bootstrap and prediction intervals: the author declares them); requesting the check after the DOI and finding site B are the author's |
| WP21 | decided: conventional route | the registered-report route needs Stage 1 acceptance before the confirmatory data exist; the author chose on 2026-12-20 to register WP14 and H8 late on OSF and run them, which closes it. Route: the OSF-registered study submitted conventionally down the plan's Q1 ladder, Journal of Systems and Software, then FGCS, then JPDC (Elsevier; `research/paper-p2/` is in their class); which index defines Q1 is the supervisor's check (plan B6) |
| WP22 | done | `NEGATIVE_CONTROL.md`, `ADVERSARIAL_SEARCH.md`, blind predictions, `RANDOM_SAMPLE_CHECK.md`, `GATE_REACH.md` |
| WP23 | done | `tools/index-probe/` |
| WP24 | prepared | the preprint: `research/paper-p2/` (elsarticle, every number from a named record, results not yet in shown as red `[pending: ...]`); `python research/paper-p2/make_arxiv.py` builds the arXiv archive into `research/out/arxiv/` and refuses while any result is pending (`--draft` for a review copy); drafts of the letters to outside readers are kept with the author, outside the repository; posting, writing to them and the group-meeting talk are the author's |

What is left is the author's, in this order (each step names the file that prepares it):

1. WP14, H11, H12 and the GPU test are done (rows above). `PROTOCOL_V3.md`, `PROTOCOL_MEMORY.md` with its
   check `CHECK_REQUESTS.md`, `PROTOCOL_QUEUE.md`, `PROTOCOL_GPU.md` and `PROTOCOL_H11.md` have time stamps
   and no entry on OSF; registering them there, marked as late, is the author's.
2. The deposit: rebuild it from the latest pushed commit into a folder of its own
   (`python scripts/bundle_programme2.py --audit research/out/PolyForge_Audit_2026-11-11_scripts --out research/out/zenodo-<commit>`;
   `research/out/` is not tracked, and every deposit holds the audit's scripts under `audit_scripts/`;
   the bundler refuses a folder holding another deposit), check it against its manifest and the commit's tree,
   then publish that zip on Zenodo (its `deposit.json` holds the metadata, licence MIT as the author chose).
   Only the folder named after the latest pushed commit is to be published. All older ones are superseded, above all
   `research/out/zenodo/` (built from e172c25, whose reproduction predates its fix of 2026-11-20, which read a run
   outside a git checkout as identical) and `research/out/zenodo-23b718e/` (built from C, cc-by-4.0). After WP14, a
   new version with `--confirmatory`, into a folder of its own again.
3. WP20: fill `codecheck.yml`'s `paper` fields and request a CODECHECK; declare the tolerances in
   `testbed/REPLICATION.md` and send it to a site B. Part A's proposal is our own 95% interval, which a
   site whose true values equal ours misses about one time in six per metric;
   `testbed/validation/replication_tolerances.py` also prints a second estimate's interval (error
   [10.2%, 88.8%], rank correlation [+0.639, +0.979]), as Part B's prediction interval is for a second mean.
4. WP0: read the literature table, `research/LITERATURE.md` (each row says how deeply the paper was read;
   the closest ones deserve a person's full reading), and decide with the supervisor which index defines
   Q1 for the venue ladder WP21 names.
5. WP17's main runs (H8): registered late (https://osf.io/mzetn) and not run. The author decided on 2026-12-28 to run
   H11 in their place (`testbed/h11/PROTOCOL_H11.md`), for the reasons in `testbed/hvpa/DEVIATIONS.md`. WP19's
   step 2 behind the gateway and its step 3 need a GPU cluster.
6. WP14, H11, H12 and the GPU test are scored: fill the paper's `[pending: ...]` results
   (`research/paper-p2/`, which chapter 9 of the thesis includes), build the arXiv archive (`make_arxiv.py`),
   post it, and write to the outside readers. Merging `research-v2` into `main` was done on 2026-12-21
   (724dc42); the thesis (`thesis/report/`, drift 0/0/0) and the JSS manuscript were brought to the records
   the same day.
