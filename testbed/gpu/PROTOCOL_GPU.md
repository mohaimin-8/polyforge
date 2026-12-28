# WP19 step 2: the queue model on real GPUs, registered before its test cells exist

Date: @@DATE@@. This file is fixed by two public time stamps on its SHA-256 (`stamps/`, checked by
`research/registration/timestamps.py`). It is never changed after them, not even by a note at its end. The
test cells are drawn afterwards, from a public random number that does not exist yet.

## 1. Why

WP11c tests a queue with memory on a laptop that serves small models on processor cores. A reader may
doubt that it says anything about graphics cards, which run dozens of requests in one batch. This test
asks whether the same law predicts the attainment of unseen cells on two T4 cards behind vLLM.

## 2. The system under test

One rented machine with two T4 cards (16 GB, 70 W each), vLLM 0.9.2 with its older engine and without
compiled graphs (`probe/PROBE.md` says why). A pool is one model on one or more replicas: `mid` is
Qwen2.5-3B-Instruct, one card per replica, one or two replicas; `large` is Qwen2.5-7B-Instruct, one replica
on both cards. A replica runs at most 64 requests at once; its prefix cache is off. The prompts are
databricks-dolly-15k's. An answer has as many tokens as the data set's own, 8 to 128, whatever the model would
have said, so the work of a request is known before it is sent. The client takes the better of two random
picks among the replicas and gives a request up after 120 s. Everything is in `gpu_load.py`.

## 3. The model

The code is at commit `@@CODE@@`: WP11c's `testbed/validation/batch_sim.py` and `queue_sim.py`, unchanged, with the
costs that `gpu_fit.py` gives them.

A replica works batch after batch. A batch holds one token of every answer under way and the whole prompt of every
request that has just come in. With `k` requests in service it takes

    step(k) + over its new prompts: per_prompt + per_token x tokens.

`step(k)` is measured at `k` = 1, 2, 4, 8, 16, 32 and 64, with straight lines in between. A pool of two replicas has a
law of its own, fitted to loops on both.

**Every session calibrates its own cards.** The cards lower their clock to stay within 70 W; they cannot be made to
hold it, and no two run alike: in the probe one was @@APART@@ faster than its neighbour in the same machine. A rented
machine is another one every time. So the law is not carried from one machine to another. A session, by
`gpu_session.py`, does for each model:

1. warm-up at full batches for 180 s, then every pool at every level twice, 60 s each, the first 15 s not used;
2. the fit;
3. the schedules of the model's cells, at the loads that were drawn, for the capacity just measured;
4. the predictions, whose SHA-256 goes into the notebook's log before the first cell;
5. the cells;
6. one request at a time and full batches once more, to see whether the cards drifted.

Steps 2 to 4 use nothing but the loops, the draw and the data set. Nobody is there to choose anything, and
`gpu_score.py` does them again from the record: it refuses a session whose predictions do not come out as they were
written.

**Forms.** `batches` (primary): every request of a cell, 20 runs where the client has a choice between two replicas,
one where it has none; a metric is predicted by its mean. `steps` (secondary): the same law on the counts per 10 s
step, without chance. `static` (described, no target): the simulator's registered step model, which forgets what is
waiting, with the pools' measured latency and capacity.

**What was known.** The form of the model was chosen on the laptop's cells. On the cards these had been run: the closed
loops of `research/gpu/SERVING_CURVES.md` and of `loops_first/`, a probe of the server's settings (`probe/`), and one
rehearsal, a session with @@REHEARSED@@ cells of a made-up draw (`rehearsal/`):

@@REHEARSAL@@

These cells take no part in the test.

## 4. The cells

Twenty cells by `gpu_cells.py`, 600 s each, the first 120 s not scored. A Latin hypercube over

- the load: requests offered over what the pool answers with full batches, @@LOAD@@;
- the pool: `mid` with one replica, `mid` with two, `large` with one;
- the stream: real 10 s counts of `azure2024/conv`, `azure2024/code` or `burstgpt/ChatGPT/api`, anchored in one
  window of the population's evaluation half, with further days of the stream on top until the number of
  requests is reached.

The prompts of a cell are those that the loops do not use, in a random order. A request is on time if its answer is
complete within @@SLO@@ s, three times the mean time that a request took alone at the `mid` tier in the rehearsal.

**Seeds.** D is the SHA-256 of this file. T0 is the later of the two time stamps on it. The randomness is drand
quicknet's first round due at or after T0 plus 30 minutes, fetched and checked by
`research/registration/small_draw.py`. The master seed is SHA-256(D || randomness). The seed of the cells is that
tool's seed of the name `GPU cells`, the seed of the schedules, of the order and of the picks that of
`GPU schedules`. There is one draw, written to `cells.json`, public before the first session starts.

## 5. The runs

Two sessions, each on a machine of its own, each with every cell once, in an order of its own; the second session
starts with the other model. A run counts if the client sent at least 99% of its requests within 0.1 s of their time.
A cell's measured value is the mean over its runs that count, its predicted value the mean over the same sessions'
predictions. A cell without a run that counts is left out and named.

A session that the service stops, or that ends with an error, is started again from its beginning on another machine.
What it had recorded is kept and reported, and takes no part in the score.

## 6. The test

The targets are WP11's, unchanged, on the attainment of the cells:

- median absolute percentage error at most 25%, and
- Spearman's rank correlation at least 0.8.

A form that meets both is **validated on these cells**; a form that misses one is not. The primary is
`batches`. `steps` gets a verdict of its own by the same targets. Both are reported, whichever way they go.
`gpu_score.py` computes them, with bootstrap intervals over the cells.

Described without a target: `static`, and every form on mean latency, 95th percentile and throughput.

@@POWER@@

## 7. Meaning, fixed now

- **`batches` meets both:** the queue with memory, calibrated for an hour on the machine itself, predicts the
  attainment of unseen cells on batched GPU serving within the target.
- **`steps` meets both:** a campaign of whole days on GPU pools of this size may use that form and call it
  validated at this scale.
- **A form misses:** it is reported as not validated on GPUs, whatever WP11c says about the laptop.
- **What this cannot show:** other cards, longer answers, answers whose length is not known beforehand, more than two
  replicas, several models on one machine at once, a network between the client and the pool, pools that change while
  they serve, or a law carried from one machine to another.

## 8. Rules

- After the stamps no cell, law, prediction, target, program or scorer changes.
- Nobody looks at a latency before both sessions are done. Until then the program prints only counts and failures.
- Every session that was started goes into `DEVIATIONS_GPU.md` with its time and how it ended.
- A defect found after the score is answered by a new registration beside this one.
