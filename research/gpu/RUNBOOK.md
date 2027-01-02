# WP19 runbook: GPU serving at a larger scale

The plan's WP19 has three steps. Step 1 ran on the free T4 pool
(`SERVING_CURVES.md`), and step 2 has an edition for that pool, whose
machines hold two T4s (`testbed/gpu/`). Step 2 behind the gateway and
step 3 need a GPU cluster, which this programme does not have (plan routes
1-4: a department machine, research credits, a grant, or a co-author with a
cluster). This file says what they need, what exists, and what must be
built first, so that no GPU hour is spent on setup.

| step | what | GPU-hours (plan) | status |
|---|---|---:|---|
| 1 | serving curves per tier with vLLM (throughput, latency against concurrency) | about 6 | ran on the free T4 pool, 2026-12-21: `SERVING_CURVES.md` |
| 2 | ten validation cells on GPU pools, as WP11 did on CPU | about 15 | at the size of one machine, on the free T4 pool: twenty cells, ran 2027-01-02, `testbed/gpu/GPU_VALIDATION.md`. At a cluster's size: not run |
| 3 | the high-index regime of H4 on GPU pools, pairs from the power analysis | about 30-60 | not run: needs a GPU cluster |

GPU results are reported beside the CPU ones and never pooled with them.

## What exists (CPU testbed, `testbed/`)

- The cluster, the gateway, the load generator and the measurement chain
  (`testbed/README.md`; `python scripts/bringup.py`).
- Step 2's pipeline: cell schedules, predictions committed before the runs,
  runs and scoring (`testbed/validation/`: `cell_schedules.py`, `predict.py`,
  `run_cells.py`, `score.py`), as WP11 and WP11b used them.
- Step 3's pipeline: regimes, tuning, plans and paired runs
  (`testbed/wp12/`: `tb_planner.py`, `plans.py`, `pairs.py`), and the
  sample-size rule (`pairs.py` prints the pairs a predicted effect needs).

## What must be built before a GPU hour

1. **Model servers on GPUs.** The testbed's tiers are llama.cpp CPU servers
   (`testbed/images.lock`, `testbed/k8s/mode-b/`). GPU pools need a vLLM
   deployment per tier with a GPU resource request, an image pinned by digest
   in `images.lock`, and the same OpenAI-compatible endpoint the gateway calls.
   On an sm_80 or newer GPU, vLLM can use FlashAttention 2 and full CUDA
   graphs. On the T4 it falls back to FlexAttention and piecewise graphs, two
   tiers' engines died at 256 requests in flight and the small tier's at two
   (`SERVING_CURVES.md`), so step 1 must be repeated on the target GPU.
2. **A capacity calibration per tier on the target GPU**, as WP11b refitted
   replica scaling on CPU, written before any prediction (plan rule).
3. **The predictions for step 2's cells**, committed before the cells run.

## Preflight, before each sitting

- Every image of `images.lock` present on every node, digests matching.
- Every model loaded: `GET /v1/models` on each tier's service lists it.
- A throughput probe passes: one tier at a fixed concurrency reaches at least
  90% of its calibrated rate.
- The load generator and Prometheus scrape the gateway (as
  `run_cells.py` already checks on CPU).
- The host stays on mains and awake for the sitting (the WP14 soak's failure
  mode on the laptop).

## Rehearsal

Run step 2's pipeline end to end on the CPU testbed with one cell and one
repetition before booking GPU time: `testbed/validation/run_cells.py` with
that cell's schedule, then `score.py`. Any failure there costs nothing; the
same failure on a rented GPU costs the hour.
