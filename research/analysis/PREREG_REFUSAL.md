# PREREG_REFUSAL — do separate loops lose to joint search where refusals leave the replicas idle?

**Status:** registered 2026-12-25, before any run of the four experiments below, by a push to
the public branch `research-v2`. When GitHub created the first workflow run of that push is
T0. The seeds of every run come from a public random round that is due half an hour after T0
(section 3), so nobody could know the demand of a single run when this text was public.
Frozen with it: the runner `research/analysis/refusal_campaign.py`, its tools in
`research/analysis/exploratory_refusals.py`, the scorer `research/analysis/analysis_refusal.py`,
the draw `research/registration/small_draw.py` and the four experiment files
`eval/experiments/matrix_refusal*.yaml`. **This file never changes again**, not even by a note
at its end, because the seeds are made from its bytes; anything to be said later goes into
`research/analysis/REFUSAL_NOTES.md`.

## 1. Why

In every campaign so far a request that a gateway refuses still makes the replicas do all of
its work, as if a model had answered it. No measurement supports that choice, and nobody had
examined it before the last audit of the project (December 2026). The audit ran the level field
again with a twentieth of that work, about a CRUD read's, on the registered seeds and with
nothing tuned anew (`EXPLORATORY_RERUNS.md`, sections 15 and 19). For most arms and for LEVEL2's
variant the worth of joint search hardly moved. For LEVEL's controller it rose from 2.0–4.5% of
J_L to 5.0–18.9% on synthetic demand. The proposed cause is a trap between two loops that decide
separately: the tier loop refuses because replicas are short, the replica loop adds some, and one
interval later each wants the opposite, which together scores worse than staying. Loops that take
turns, replicas first, gave most of the difference back.

Those runs used design points and seeds that had been looked at many times, and the cause was
found by looking. They can suggest, not confirm. This campaign repeats the comparison once, on
demand nobody has seen, with the tests and their meaning fixed here.

It is not a blind test: the controller, the sets of runs and the contrasts were chosen after
seeing the exploratory runs. Only the demand is new.

## 2. Design

**Controllers.** LEVEL's (`jcac_level`), which pays half a replica-step to change a knob and so
lets a replica go as soon as the load no longer needs it; and, as a control, LEVEL2's
(`jcac_level_ratchet`), the same with the published penalty, which keeps its replicas.

**Ways to decide**, all from the same forecast, objective, limits and budget: joint search;
separate search (each knob its own best answer to the state before the interval, the answers
carried out together unless staying put scores better); and, for LEVEL's controller with light
refusals, one round in which the knobs are decided one after another, each seeing the ones before
it, with the replicas first (replicas, cache, tier) or with the tier first (tier, cache, replicas).

**Plants.** *Light:* a refused request leaves a twentieth of its work on the replicas
(`wu_tier_none` 0.05). *Full:* all of it, as registered so far. The planners know which plant
they are on, as in every campaign.

| cell | plant | controller | way |
|---|---|---|---|
| light joint, light separate | light | LEVEL's | joint, separate |
| light replicas first, light tier first | light | LEVEL's | one round |
| light keeper joint, light keeper separate | light | LEVEL2's | joint, separate |
| full joint, full separate | full | LEVEL's | joint, separate |

**Runs.** Only design points with AI traffic: without it nothing is refused. Five repetitions,
and all eight cells see the same demand.

| key | experiment | set | design points | runs |
|---|---|---|---:|---:|
| M | `matrix_refusal` | main matrix | 36 | 1,440 |
| R | `matrix_refusal_mono` | main matrix, LEVEL's monotone agent row | 36 | 1,440 |
| L | `matrix_refusal_lag` | main matrix, replicas one interval late | 36 | 1,440 |
| O | `matrix_refusal_heldout` | the held-out workload with AI traffic | 12 | 480 |

**Objective** J_L, LEVEL's: cost, violation and unfairness as in J, and every refused request
charged $1e-4.

## 3. Seeds

D is the SHA-256 of this file's bytes in the commit that was pushed. The round is the first of
drand's quicknet chain due at or after T0 + 30 minutes, fetched from two relays that must agree,
its randomness checked against its signature. The master seed is SHA-256(D || randomness). A
run's seed is the first 8 bytes of SHA-256(master || name), modulo 2^31 - 1, where the name is
`experiment|workload|tenant mix|cluster size|rep` and the repetition's number: the same for all
eight cells. There is no other round and no second draw. The draw is written once, to
`research/analysis/REFUSAL_DRAW.json`; the runner and the scorer refuse a draw that does not
follow by these rules, and the record counts the runs whose seed does not follow from it.

## 4. Tests (one Holm family of 20, alpha 0.05; LEVEL's FAIR_J rule)

The unit is the design point: J_L averaged over its five repetitions, combined as below. PASS =
one-sided Wilcoxon p at its Holm threshold AND the 95% bootstrap CI of the mean (10,000
resamples, seed 20260926) below 0. Each of the five claims is tested on each of the four sets, as
`RO-M1` ... `RO-O5`.

| no. | claim | contrast, negative = as claimed |
|---|---|---|
| 1 | joint search beats separate search where refusals are light | light joint − light separate |
| 2 | ... by more than where a refused request leaves all of its work | (light joint − light separate) − (full joint − full separate) |
| 3 | ... by more than for the controller that keeps its replicas | (light joint − light separate) − (light keeper joint − light keeper separate) |
| 4 | one round, replicas first, gives back more than half of it | light replicas first − (light joint + light separate) / 2 |
| 5 | one round is better with the replicas first than with the tier first | light replicas first − light tier first |

**What the same tests say on the exploratory runs**, and the prediction for each. Those runs give
LEVEL2's controller other demand than LEVEL's, so there claim 3 is not paired on demand; here it is.

| claim | main matrix | monotone row | late replicas | held-out |
|---|---|---|---|---|
| 1 | -0.0563 [-0.0750, -0.0392], p 5e-10 | -0.1275 [-0.1700, -0.0875], p 1e-10 | -0.0409 [-0.0532, -0.0290], p 5e-09 | -0.0686 [-0.0817, -0.0559], p 0.0002 |
| 2 | -0.0364 [-0.0511, -0.0226], p 4e-05 | -0.1076 [-0.1452, -0.0725], p 2e-06 | -0.0251 [-0.0373, -0.0136], p 0.0007 | -0.0261 [-0.0413, -0.0107], p 0.008 |
| 3 | -0.0524 [-0.0700, -0.0359], p 1e-07 | -0.1228 [-0.1652, -0.0830], p 2e-08 | -0.0367 [-0.0492, -0.0249], p 7e-07 | -0.0561 [-0.0682, -0.0442], p 0.0002 |
| 4 | -0.0144 [-0.0222, -0.0069], p 7e-06 | -0.0516 [-0.0723, -0.0323], p 6e-07 | -0.0100 [-0.0167, -0.0035], p 0.0008 | -0.0102 [-0.0188, -0.0026], p 0.02 |
| 5 | -0.0347 [-0.0523, -0.0180], p 2e-06 | -0.1081 [-0.1522, -0.0671], p 7e-07 | -0.0260 [-0.0426, -0.0107], p 9e-05 | -0.0351 [-0.0491, -0.0226], p 0.0002 |

By the rule above all twenty would pass there, and we predict that all twenty pass. The least
certain are claim 4 on the late-replica and the held-out sets and claim 2 on the held-out set:
they have the largest p-values here, and the held-out set has only 12 design points.

**Readings without a test:** what joint search is worth in percent for each controller and plant;
the share of its gain that each one-round way gives back; how many tenant-steps each cell refuses
and how long a refusal lasts; and, for every tenant-step that separate search refuses, what the
loops and joint search would have answered from the same state.

## 5. Meaning, fixed now

- **Claims 1 to 3 pass on the main matrix:** the exception is confirmed there. Where refusals
  leave the replicas idle, separate loops cost a controller that lets its replicas go quickly,
  and both the load of a refusal and that habit are part of the cause. Each further set on which
  they pass widens the statement to that set; a set on which claim 1 fails is named as one on
  which it was not shown.
- **Claim 1 fails on the main matrix:** the exploratory finding did not replicate. The papers and
  the thesis then say so where they state it now, and the statement that coordination is worth at
  most 4.5% stands without the exception.
- **Claims 4 and 5 pass:** most of what joint search gains there comes back when the replicas are
  decided before the refusal. If they fail, the advice to decide the replicas first is withdrawn
  as unconfirmed on that set.
- **No earlier verdict changes**, whatever comes out: JN-C1, LEVEL, LEVEL_LAG, LEVEL2 and WIDTH
  were scored on the plant they registered.
- **What this cannot show:** how much work a refused request leaves on a real gateway and its
  replicas. Both plants are assumptions, and only a live measurement can choose between them.

## 6. Rules

- No arm, plant, objective, contrast or scorer changes after the draw.
- An experiment's file is written only when all of its runs are done, and an experiment that has
  its file is not run again. If the machine stops before that, no result exists yet and the
  experiment is started again unchanged; its runs are the same, because their seeds are.
- A run that fails is reported, and its design point drops out for every cell.
- Every verdict is reported as scored, PASS or FAIL. Nothing is run again, widened or scored under
  another rule; a defect found later is answered by a new registration beside this record.
