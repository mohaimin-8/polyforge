# WP11c: a queue model of the testbed, registered before its test cells exist

Date: 2026-12-27. This file is fixed by two public time stamps on its SHA-256
(`stamps_v3/`, checked by `research/registration/timestamps.py`). It is never changed after them, not
even by a note at its end. The test cells are drawn afterwards, from a public random number that does
not exist yet.

## 1. Why

The simulator's step model missed its validation target on the testbed twice: the median absolute
error of attainment was 65.4% in WP11 and 29.8% in WP11b, against a target of at most 25%
(`VALIDATION.md`, `VALIDATION_V2.md`). The breakdowns of the error (`DIAGNOSE.md`, `DIAGNOSE_V2.md`,
`COUPLING.md`) point to two things the testbed has and the step model leaves out:

- **memory**: what a busy spell leaves waiting is served after it, while the step model forgets it at
  the end of each 10 s step;
- **a shared processor**: every busy pod slows the others.

WP11c asks whether a model with both predicts cells that nobody has seen.

## 2. The model

The code is at commit `688efd3`: `batch_sim.py` and `batch_fit.py` for the primary form, `queue_sim.py`
and `queue_fit.py` for the secondary, `predict_queue.py` for both.

**What both forms share.** A pod serves up to 4 requests at once, first come, first served; the rest
wait. The logarithm of a pod's speed changes by a constant, `gamma`, with every core that other pods keep
busy. A request leaves after 120 s, the client's time-out. The proxy takes the better of two random
picks, as Envoy's source does. The gateway's cache is replayed on the cell's own prompts.

**What is known of a request before a run:** its time, its tier and its prompt, whose tokens the model
server's own tokenizer counts (`prompt_tokens.py`). How long its answer will be is not known.

**Forms.**

- `batches` (primary). The model server, llama.cpp, works batch after batch. A batch holds one token of
  every answer under way and the whole prompt of every request that has just got a place. With `k`
  requests in service it takes

      step(k) + over its new prompts: per_prompt + per_token x tokens

  `step(k)` is measured for every `k` from 1 to 4. Every request of a cell is simulated, 60 times, with
  answers as long as any of the calibration's. A metric is predicted by its mean over the 60.
- `steps` (secondary). The number of requests in each tier, from the counts per 10 s step, without
  chance. `k` requests in service run together at `k^theta` times the speed one has alone; alone, a
  request takes the mean over the cell's own prompts. A request waits until fewer than all places are
  ahead of it, and is then served at the speed of the crowd it finds, itself included. This is the form
  that a campaign of whole days can use.

**The host.** The testbed runs on one laptop. Its processor slows down when it is hot, and the model
servers slow down when Windows computes beside them. So for the calibration and for every cell the
clock is held at 1,200 MHz, nobody uses the laptop, and both are recorded every 5 s (`host_clock.py`).
At that clock the processor stays below the power its firmware allows when hot, with every model server
busy. The testbed is slower than in November: the same single requests take 2.696 times as long.

**Parameters.** Fitted once, by `queue_fit.py`, to `calibration_v3/`: single requests and closed loops.
No cell takes part in the fit. The loops were measured on 27 December 2026 in two sittings, from 06:17
to 07:46 and from 09:18 to 09:58 UTC: a break of the mains power stopped the laptop after 16 of the 20
loops, and the second sitting ran the missing ones, with two of the first sitting's again. Those two
ran within 0.7% of their first speed.

The fit (`calibration_v3/CALIBRATION.md` has every loop beside it), with the host to itself, in
milliseconds:

| tier | step(1) | step(2) (se) | step(3) (se) | step(4) (se) | per prompt token | per prompt |
|---|---:|---:|---:|---:|---:|---:|
| small | 113.2 | 166.3 (10.1) | 208.2 (11.4) | 224.6 (7.7) | 35.2 | −272.1 |
| mid | 124.7 | 222.8 (12.5) | 324.0 (18.5) | 299.8 (9.5) | 41.4 | −68.5 |

`gamma` is −0.113 (0.005), and the residuals of log speed have a standard deviation of 0.030. For `steps`,
`theta` is 0.264 (0.015) and 0.172 (0.014), `gamma` −0.112 (0.008), and a lone request takes 7.435 s and
8.509 s.

SHA-256 of `calibration_v3/parameters.json`: `1066029186691c71a5c2df8b9af15eec8684b40dcc2d26e8c129a89429d54f0b`.

**What came before this calibration.** Three others were made on the same day and are not used:

1. One stopped after 14 of 20 loops, when a third small pod found no free core.
2. One ran to its end while the processor slowed down: single requests to the small tier took 27% longer
   at its end than at its start (`calibration_v3_unsteady/`). It is why the clock is held.
3. One held the clock, but the laptop was used beside it. Two of its loops, sent again when it was not,
   ran 12% and 25% faster (`calibration_v3_disturbed/`, `calibration_v3_disturbed_again/`). It is why
   Windows' programs are watched, why a disturbed loop is measured again at once, and why the loops now
   last 240 s and 300 s instead of 120 s and 150 s.

Two more were stopped within a quarter of an hour, while the limit for a quiet laptop was being set: the
counter looked at first also holds the cost of running the testbed's virtual machine.

**Two rehearsals changed the model.** Before this registration the whole procedure was run on cells of
made-up draws (`rehearsal_v3/`). Those cells take no part in the test.

1. *Two cells, with the model as first planned:* requests of drawn sizes, `k` in service at `k^theta`.
   Predicted attainment 0.607 and 0.370, measured 0.485 and 0.202: both too high. Two causes were found
   (`rehearsal_v3/README.md`). Both cells replayed the same block of prompts, as all cells of WP11 and of
   WP11b did, and by chance these were 15% longer than the calibration's. And a long prompt holds up its
   whole pod, which `k^theta` does not know. So each cell now has prompts of its own, their lengths are
   counted beforehand, and the batch law was written down and fitted to the same loops.
2. *Four new cells, one of each pool shape,* chosen because the two laws differed there by 0.13 to 0.23 in
   attainment. The rule was fixed before a result was read: the law with the smaller mean absolute error
   of attainment becomes the primary (`rehearsal_v3/RULE.txt`).

The two laws there, attainment at the target of section 4 (`rehearsal_v3/REHEARSAL.md`):

| cell (small + mid pods) | measured | `batches` | `k^theta` |
|---|---:|---:|---:|
| 0 (1 + 2) | 0.563 | 0.550 | 0.701 |
| 3 (1 + 1) | 0.200 | 0.435 | 0.673 |
| 4 (2 + 1) | 0.600 | 0.731 | 0.868 |
| 5 (3 + 1) | 0.367 | 0.391 | 0.542 |
| mean absolute error | | 0.101 | 0.264 |

So `batches` became the primary. `steps` promised 0.860, 0.705, 0.931 and 0.715 there: it leaves chance
out, which matters when a step brings one to four requests for the whole testbed. It may well miss its
targets.

**Two details were settled after the rule had been applied.**

- `step(k)` was a straight line in `k` until then. The calibration's own loops with two and three
  requests in service ran 3% to 11% slower than that line, on a quiet laptop. The likely cause is that
  the server's kernels take rows four at a time, so that two or three cost nearly as much as four. Now
  every `k` has its measured time. No cell was used for this.
- During cells 3 and 4 Windows kept 1.88 and 1.83 threads busy, the running of the virtual machine
  included, against 1.28 to 1.65 in the calibration's loops. By their own logs, the pods of cell 3 ran 5%
  below the law. So a quiet laptop has a second limit, 1.7 threads (section 5), and both cells were run
  again to be judged by it.

Cell 3, run again with 1.50 threads busy, gave 0.475. Cell 4's second run was not a measurement by either
limit (0.61 and 1.84 threads) and gave 0.626; it was not run a third time. With the measured `step(k)` the
model gives 0.550, 0.464, 0.726 and 0.378 for cells 0, 3, 4 and 5. In the three runs that meet both limits
0.563, 0.475 and 0.367 were measured. These numbers shaped the model and its rules, so they cannot count
for it.

**What was known when this model was chosen.** The 40 cells of WP11 and WP11b had been run, and the
model's form was chosen with them in view. They can therefore not validate it. With the parameters of
November's own loops (`november.py`), and nothing fitted to a cell, it gives on them:

| form | WP11: median error | WP11: Spearman | WP11b: median error | WP11b: Spearman | sets of 20 that meet both targets |
|---|---:|---:|---:|---:|---:|
| `batches` | 17.4% | +0.90 | 6.0% | +0.98 | 100.0% |
| `steps` | 22.9% | +0.93 | 12.2% | +0.98 | 99.5% |
| `apart` | 115.9% | +0.63 | 70.1% | +0.73 | 0.1% |
| `requests_drawn` | 16.5% | +0.91 | 8.6% | +0.99 | 100.0% |
| the step model as registered then | 65.4% | +0.62 | 29.8% | +0.89 | 2.4% |

(`KNOWN_CELLS_V3.md`. The last column takes 10,000 sets of 20 out of the 40 cells.)

Other choices were tried on the same 40 cells before, by the scripts in `explored_v3/`, which also hold
what they printed. There a cell was simulated a few times only, with the cache's hits as they had been
measured in it; the finished model replays the cache itself and simulates 60 times. The median absolute
error of attainment on WP11's and WP11b's cells:

| how a request's work and a pod's speed are described | WP11 | WP11b |
|---|---|---|
| **its own prompt, answers drawn; batches (taken as the primary)** | 18.6% | 4.9% |
| prompt and answer drawn; batches | 20.6% | 23.3% |
| its own prompt, answers drawn; `k^theta` | 9.8% | 8.8% |
| size drawn from the calibration's; `k^theta` (the primary as first planned) | 14.9% | 9.6% |

| other choices for the primary as first planned | WP11 | WP11b |
|---|---|---|
| **the proxy picks two pods at random, which can be the same one, as Envoy does (taken)** | 13.6% | 6.9% |
| the proxy picks two different pods | 13.6% | 7.2% |
| `gamma` −0.17 instead of the fitted −0.229 | 35.4% | 25.9% |
| `gamma` −0.20 | 17.7% | 11.2% |
| `gamma` −0.26 | 13.5% | 7.8% |
| four requests together 5% faster than fitted | 21.0% | 9.2% |
| four requests together 5% slower than fitted | 14.1% | 5.3% |

| form of the secondary | WP11 | WP11b |
|---|---|---|
| **a tier's own mean lone time in each cell, from its prompts (taken)** | 22.9% | 12.2% |
| the calibration's mean lone time for every cell (as first planned) | 14.3% | 8.1% |
| the cell's own, at the batch law's speeds | 19.7% | 9.8% |

| other forms of the secondary, with the calibration's mean | WP11 | WP11b |
|---|---|---|
| **a request served at the speed of the crowd it finds, itself included (taken)** | 14.3% | 8.1% |
| the same, itself not included | 22.8% | 19.7% |
| service time from the pool's cumulative curves | 20.8% | 17.7% |
| a tagged request followed through the pool's later speeds | 18.1% | 13.4% |
| a mean flow, the spread of sizes on the service alone | 17.9% | 15.9% |
| a mean flow, the spread of sizes on the whole stay | 28.8% | 21.0% |
| that flow with arrivals in lumps of requests | 37.4% | 15.2% |
| that flow with arrivals in lumps of work, `gamma` −0.229, −0.21 and −0.19 | 34.0%, 39.4%, 32.1% | 25.2%, 20.6%, 14.1% |
| the registered step model with a backlog carried over | 53.5% | 35.5% |
| the registered step model with the shared processor | 29.8% | 38.8% |
| the registered step model with both | 49.9% | 48.4% |

A cell's own prompts are used because they are what the servers will read. On the old cells they make
the batch law and `k^theta` better, and the form of the secondary worse.

## 3. The cells

Twenty cells by `cells.py`, the Latin hypercube of WP11 and WP11b over the same ranges: demand, tier mix,
burstiness, pools, cache. Demand is relative to the small tier's capacity, which is taken from this
calibration (`cell_schedules.py`), so the cells load the slower testbed as the earlier ones loaded
the faster one, with fewer requests: about 90 scored requests in a run at the median. Prompts are
the trace's turns in their order: those of cell `c` begin at turn 50,000 + 1,000 `c`. No earlier cell, loop
or rehearsal read from there, and no cell needs 1,000.

**Seeds.** D is the SHA-256 of this file. T0 is the later of the two time stamps on it. The randomness is
drand quicknet's first round due at or after T0 plus 30 minutes, fetched and checked by
`research/registration/small_draw.py`. The master seed is SHA-256(D || randomness). The seed of the cells
is that tool's seed of the name `WP11c cells`, the seed of the schedules that of `WP11c schedules`.
There is one draw. `wp11c.py prepare` does all of this and nothing else.

## 4. The predictions

Written and time-stamped before the first run:

- `predictions_v3.json`: both forms; `apart`, the primary with `gamma` = 0; and `requests_drawn`, the
  primary as it was first planned;
- `predictions_v3_wp11b.json`: the step model as WP11b tested it. Its shape is November's; its level (L0
  and the capacity of every pool) is that of this calibration (`predict_old.py`).

The latency target of all of them is that of WP11 and WP11b, 9,724.033 ms, times the 2.696 above:
26,215.523 ms. A request has the same room as before.

## 5. The runs

`run_cells.py` as in WP11b: every cell three times, in three rounds, each in its own seeded order; 600 s
per run, the first 120 s not scored; pools set and ready, a fresh gateway with an empty cache, the
knobs read back, no request left in a model server.

A run is a measurement only by the rules of WP11b: the load generator kept its schedule (99th percentile
of the lag at most 1,000 ms), the knobs read back, the load reached every pod, and the laptop was on
mains power at both ends. Three rules are new. At least 95% of the run's clock samples lie within 5% of
1,200 MHz. On the run's average, Windows' own programs keep at most 0.6 of the eight hardware threads
busy, and Windows as a whole, with the running of the virtual machine, at most 1.7. Any other run is
repeated, in up to three passes after the rounds; its first record is kept.
A cell's measured value is the mean over its valid runs. A cell without a valid run, or without a
request after the warm-up, is left out and named.

**The laptop has to be the calibrated one.** Its battery is dead and its power plug is loose, and it may be
repaired before or between the runs. So the calibration's single requests are sent once more before the
first cell, and again after any repair. If either tier serves them at a speed more than 5% off the
calibration's line, no cell is run, and the reason is found first. If that speed cannot be had again, the
test is not made, which is reported; a new calibration would need a new registration. After the runs the
single requests are sent a last time. Their speed is then reported and changes nothing.

The kind of cluster, its images and the pods' limits are those of WP11b.

## 6. The test

The targets are WP11's, unchanged, on the attainment of the cells:

- median absolute percentage error at most 25%, and
- Spearman's rank correlation at least 0.8.

A form that meets both is **validated on these cells**; a form that misses one is not. The primary is
`batches`. `steps` gets a verdict of its own by the same targets. Both are reported, whichever way they
go. `score_queue.py` computes them, with bootstrap intervals over the cells.

Described without a target: mean and 95th percentile latency, throughput, cache hits, `apart`,
`requests_drawn`, and the step model of WP11b on the same cells.

**What the numbers of the test can show.** 60 made-up cells were simulated with the primary and with twelve
sets of parameters drawn around the fitted ones, by the fit's own standard errors and 1% for the level of
each tier. If the law holds, the median error is 3.4% (worst set 4.6%), and 3.8% (7.1%) with errors twice
as large; both targets are then met every time. So a miss would speak against the law or for a disturbed
host, not for chance. Meeting the targets does not make the law exact: they leave room for errors several
times larger than these.

## 7. Meaning, fixed now

- **`batches` meets both:** a queue with memory on a shared processor, fitted to short loops alone,
  predicts the attainment of unseen cells within the target. The paper says so with the interval, and
  says that it is the third model tried on this testbed and that two rehearsals shaped it.
- **`steps` meets both:** a campaign of whole days may use it, and the paper may call that plant
  validated at the scale of this testbed.
- **A form misses:** it is reported as not validated, like the two before it, and nothing is built on it
  as if it were. The memory campaign (`research/registration/PROTOCOL_MEMORY.md`) uses the law of `steps`
  for servers with hundreds of requests in a step. Its results then carry this verdict beside them.
- **No earlier verdict changes.** WP11 and WP11b stay missed, and every campaign on the step model keeps
  that limit.
- **What this cannot show:** the behaviour of GPUs, of other models, of more than three pods in a tier or
  of a cluster of many hosts; or how the model does while pools change, since each cell keeps its pools.

## 8. Rules

- After the stamps no cell, parameter, law, prediction, target or scorer changes.
- Nobody scores or looks at the latencies of a run before all runs are done. Until then only the rules
  of validity are read.
- A stop of the laptop costs the run it cuts, which is repeated. Every such event goes into
  `DEVIATIONS_V3.md` with its time.
- A defect found after the score is answered by a new registration beside this one.
