# WP19 step 2: the queue model on real GPUs, registered before its test cells exist

Date: @@DATE@@. This file is fixed by two public time stamps on its SHA-256 (`stamps/`, checked by
`research/registration/timestamps.py`). It is never changed after them, not even by a note at its end. The
test cells are drawn afterwards, from a public random number that does not exist yet.

## 1. Why

WP11c tests a queue with memory on a laptop that serves small models on processor cores. A reader may
doubt that it says anything about graphics cards, which run dozens of requests in one batch. This test
asks whether the same laws predict the attainment of unseen cells on two T4 cards behind vLLM.

## 2. The system under test

One rented machine with two T4 cards (16 GB each), vLLM 0.11.0. A pool is one model on one or more
replicas: `mid` is Qwen2.5-3B-Instruct, one card per replica, one or two replicas; `large` is
Qwen2.5-7B-Instruct, one replica on both cards. A replica runs at most 64 requests at once; its prefix cache is
off. Answers have at most 48 tokens, as on the testbed. The client takes the better of two random picks among
the replicas and gives a request up after 120 s. Everything is in `gpu_load.py`; the versions and the commit of
every run are in its `meta.json`.

## 3. The model

The code is `gpu_fit.py`, `gpu_predict.py` and `testbed/validation/queue_sim.py` at commit `@@CODE@@`: WP11c's
model with one change, made before any cell. On the laptop `k` requests in service run together at `k^theta`
times the speed of one. These cards do not follow a power (`research/gpu/SERVING_CURVES.md`), so the speed at
every `k` is the measured one.

**Forms.** `requests` (primary): every request of a cell, 20 runs, a metric is predicted by its mean. `steps`
(secondary): the same laws on the counts per 10 s step, without chance; a request waits until fewer than all slots
are ahead of it, and is then served at the speed of the crowd it finds, itself included. `static` (described, no
target): the simulator's registered step model with these pools' measured latency and capacity.

**Parameters.** Fitted once by `gpu_fit.py` to closed loops on the same kind of machine (`loops/`,
@@LOOPS@@). No cell takes part.

@@TABLE@@

SHA-256 of `loops/parameters.json`: `@@PARAMETERS@@`.

**What was known.** The model's form was chosen on the laptop's cells. On the cards only the loops above and
the closed loops of `research/gpu/SERVING_CURVES.md` had been run. No cell with an open schedule had been run on a
card. The cells of a made-up draw were predicted, not run, to see that the predicted attainment covers the whole
range: @@REHEARSAL@@.

## 4. The cells

Twenty cells by `gpu_cells.py`, 600 s each, the first 120 s not scored. A Latin hypercube over

- the load: requests offered over what the pool answers with full batches, @@LOAD@@;
- the pool: `mid` with one replica, `mid` with two, `large` with one;
- the stream: real 10 s counts of `azure2024/conv`, `azure2024/code` or `burstgpt/ChatGPT/api`, anchored in one
  window of the population's evaluation half, with further days of the stream on top until the number of
  requests is reached.

Prompts are from databricks-dolly-15k, those that the loops did not use, in a random order. A request is on time
if its answer is complete within three times the `mid` tier's mean lone latency: @@SLO@@ s.

**Seeds.** D is the SHA-256 of this file. T0 is the later of the two time stamps on it. The randomness is drand
quicknet's first round due at or after T0 plus 30 minutes, fetched and checked by
`research/registration/small_draw.py`. The master seed is SHA-256(D || randomness). The seed of the cells is that
tool's seed of the name `GPU cells`, the seed of the schedules, of the order and of the picks that of
`GPU schedules`. There is one draw.

## 5. The predictions

`cells/predictions.json` holds all three forms for all cells. It is committed, public and time-stamped before the
first run.

## 6. The runs

Every cell twice, in two rounds, each in an order of its own; within a round one model's cells follow each other,
since loading a model takes minutes. A run counts if the client sent at least 99% of its requests within 0.1 s
of their time. A run that does not count is repeated once, whatever it shows; its record is kept. A cell's
measured value is the mean over its valid runs. A round that the machine's owner stops is run again from the first
cell that has no file.

After the cells of a model its single requests are sent once more. Their speed is reported and changes nothing.

## 7. The test

The targets are WP11's, unchanged, on the attainment of the cells:

- median absolute percentage error at most 25%, and
- Spearman's rank correlation at least 0.8.

A form that meets both is **validated on these cells**; a form that misses one is not. The primary is
`requests`. `steps` gets a verdict of its own by the same targets. Both are reported, whichever way they go.
`gpu_score.py` computes them, with bootstrap intervals over the cells.

Described without a target: `static`, and every form on mean latency, 95th percentile and throughput.

## 8. Meaning, fixed now

- **`requests` meets both:** the queue with memory, fitted to short loops alone, predicts the attainment of
  unseen cells on batched GPU serving within the target.
- **`steps` meets both:** a campaign of whole days on GPU pools of this size may use that form and call it
  validated at this scale.
- **A form misses:** it is reported as not validated on GPUs, whatever WP11c says about the laptop.
- **What this cannot show:** other cards, longer answers, more than two replicas, several models on one
  machine at once, a network between the client and the pool, or pools that change while they serve.

## 9. Rules

- After the stamps no cell, parameter, law, prediction, target or scorer changes.
- Nobody looks at a latency before all runs are done. Until then the program prints only counts and failures.
- Every stop of the machine and every repeated run goes into `DEVIATIONS_GPU.md` with its time.
- A defect found after the score is answered by a new registration beside this one.
