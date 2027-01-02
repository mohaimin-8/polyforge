# H12: what a planner loses that does not see the waiting requests

Written by `research/registration/queue_score.py` from `queue/runs.csv.gz`. The protocol is `research/registration/PROTOCOL_QUEUE.md`; this file only applies it.

Seeds: drand round 35,351,149, due 2027-01-02T02:26:51Z, the first at least half an hour after the protocol was public (2027-01-02T01:56:49Z, commit `1920baf`). 12,000 runs, 0 failed.

## Tests

One-sided t tests over the workloads, Holm's correction over the 7, alpha 0.05. The claims are the protocol's.

| # | setting | claim | tested, per workload | workloads | left out | mean | 95% CI | p | Holm p | supported |
|---|---|---|---|---:|---:|---:|---|---:|---:|---|
| **H12a** | `load 16` | a planner that is not told the queue costs more than the one with the same law that is, by more than 10%, whichever of the two laws that is | J(unseen) − 1.1 J(told) | 400 | 0 | +0.0549 | [+0.0467, +0.0631] | 1.5e-33 | 6.1e-33 | yes |
| **H12b** | `load 1` | where one replica is mostly enough, none of the other four planners differs from the one that sees by more than 2% | 1.02 J(sees) − J(unseen) | 400 | 0 | +0.0027 | [+0.0018, +0.0035] | 7.4e-10 | 2.2e-09 | yes |
| **H12c** | `load 4` | in between the sight is worth less: with the plant's law, more than 2% and less than 10% | 1.1 J(sees) − J(ahead) | 400 | 0 | +0.0044 | [+0.0019, +0.0068] | 0.00026 | 0.00026 | yes |
| **H12d** | `load 4`, `load 8`, `load 16` | told the queue and with a tuned headroom, the planner with the registered law costs less than 5% more than the one with the plant's law | 1.05 J(sees) − J(told) | 400 | 0 | +0.0059 | [+0.0034, +0.0083] | 1.8e-06 | 3.6e-06 | yes |
| **H12e** | `load 4`, `load 8`, `load 16` | the sight is worth more than the law: a planner that is told the queue and has the registered law costs less than one that has the plant's law and is not told | J(ahead) − J(told) | 400 | 0 | +0.0170 | [+0.0147, +0.0194] | 2.8e-37 | 1.7e-36 | yes |
| **H12f** | `load 16` | not carrying on what one step ahead leaves to the next costs more than not being told the queue | J(fresh) − 2 J(ahead) + J(sees) | 400 | 0 | +0.0672 | [+0.0583, +0.0760] | 9e-41 | 6.3e-40 | yes |
| **H12g** | `load 16` | the planner that sees costs less than the best fixed plan in hindsight, and the one that is not told costs more | J(ahead) − J(best fixed plan) | 400 | 0 | +0.0397 | [+0.0341, +0.0453] | 1.7e-36 | 8.7e-36 | yes |

## Readings (no test)

Over the 400 workloads in which no run failed. The planners differ in the law by which they work out how late a candidate's requests would be, and in what they are told of the requests that wait:

| planner | law | a candidate is judged by |
|---|---|---|
| unseen | the registered model's | the forecast demand, every step by itself |
| told | the registered model's | demand and queue, as if the queue came again, every step by itself |
| fresh | the plant's | the forecast demand, every step by itself and from an empty line |
| ahead | the plant's | the steps ahead in one go, from an empty line |
| sees | the plant's | the steps ahead in one go, from the line as it stands |

| mean J | unseen | told | fresh | ahead | sees | best fixed plan |
|---|---:|---:|---:|---:|---:|---:|
| load 1 | 0.1919 | 0.1909 | 0.1914 | 0.1910 | 0.1907 | 0.1896 |
| load 2 | 0.2019 | 0.1996 | 0.2092 | 0.2033 | 0.2001 | 0.1976 |
| load 4 | 0.2403 | 0.2270 | 0.2914 | 0.2440 | 0.2258 | 0.2299 |
| load 8 | 0.3226 | 0.2943 | 0.4165 | 0.3258 | 0.2859 | 0.3040 |
| load 16 | 0.5321 | 0.4339 | 0.6317 | 0.4915 | 0.4185 | 0.4518 |

What each difference costs, in % of the second's J, with WP9's bootstrap intervals over the workloads:

| J of | over | what differs | load 1 | load 2 | load 4 | load 8 | load 16 |
|---|---|---|---:|---:|---:|---:|---:|
| ahead | sees | not being told the queue, with the plant's law | +0.2% [+0.0, +0.3] | +1.6% [+1.0, +2.5] | +8.1% [+6.9, +9.3] | +13.9% [+12.8, +15.2] | +17.5% [+16.3, +18.6] |
| unseen | told | not being told the queue, with the registered law | +0.5% [+0.1, +1.1] | +1.2% [+0.5, +2.0] | +5.9% [+4.9, +6.9] | +9.6% [+8.7, +10.5] | +22.7% [+20.6, +24.7] |
| told | sees | the registered law instead of the plant's, told the queue (H10's two planners) | +0.1% [-0.1, +0.2] | -0.2% [-0.6, +0.1] | +0.5% [+0.1, +0.9] | +2.9% [+2.1, +3.8] | +3.7% [+3.1, +4.2] |
| unseen | ahead | the registered law instead of the plant's, not told the queue | +0.5% [+0.1, +0.9] | -0.7% [-1.0, -0.4] | -1.5% [-2.5, -0.5] | -1.0% [-1.9, -0.1] | +8.3% [+6.7, +9.8] |
| ahead | told | the plant's law without the queue, instead of the queue with the registered law | +0.1% [-0.1, +0.3] | +1.9% [+1.1, +2.8] | +7.5% [+6.5, +8.6] | +10.7% [+9.6, +11.8] | +13.3% [+12.2, +14.4] |
| fresh | ahead | not carrying on what one step ahead leaves to the next | +0.2% [+0.1, +0.4] | +2.9% [+2.0, +4.0] | +19.4% [+15.8, +23.3] | +27.9% [+25.3, +30.5] | +28.5% [+27.0, +30.1] |
| best fixed plan | sees | never moving | -0.6% [-1.0, -0.2] | -1.2% [-2.4, -0.3] | +1.8% [+0.8, +2.8] | +6.3% [+5.3, +7.4] | +8.0% [+7.0, +8.9] |

The headroom that the tuning chose: the times the expected demand for which a planner works out the lateness.

| tuned headroom | unseen | told | fresh | ahead | sees |
|---|---:|---:|---:|---:|---:|
| load 1 | 0.37 | 0.50 | 1.44 | 1.24 | 1.20 |
| load 2 | 0.79 | 0.56 | 2.28 | 1.12 | 1.12 |
| load 4 | 0.94 | 0.52 | 1.65 | 1.19 | 0.96 |
| load 8 | 0.83 | 0.59 | 1.63 | 1.20 | 0.96 |
| load 16 | 0.81 | 0.52 | 4.44 | 1.18 | 1.00 |

What waited, and what the planners did, in % of the tenant-steps. The last column asks `sees` what it would have planned without the sight of the queue, and `ahead` what it would have planned with it:

| load | planner | steps after which something waits | waiting, over a step's arrivals | steps refused | steps with several replicas | plans that the other sight would change |
|---|---|---:|---:|---:|---:|---:|
| load 1 | unseen | 0.4% | 6.0% | 0.0% | 0.0% | — |
| load 1 | told | 0.3% | 1.2% | 0.1% | 0.0% | — |
| load 1 | fresh | 0.4% | 7.0% | 0.0% | 0.2% | — |
| load 1 | ahead | 0.3% | 3.7% | 0.0% | 0.2% | 0.0% |
| load 1 | sees | 0.3% | 1.6% | 0.1% | 0.1% | 0.0% |
| load 2 | unseen | 1.3% | 6.8% | 0.2% | 1.0% | — |
| load 2 | told | 1.5% | 3.2% | 0.3% | 0.7% | — |
| load 2 | fresh | 1.7% | 14.7% | 0.0% | 2.9% | — |
| load 2 | ahead | 1.5% | 12.5% | 0.0% | 1.3% | 0.4% |
| load 2 | sees | 1.4% | 4.9% | 0.1% | 1.0% | 0.3% |
| load 4 | unseen | 3.4% | 7.1% | 0.9% | 15.6% | — |
| load 4 | told | 9.3% | 9.2% | 0.5% | 10.1% | — |
| load 4 | fresh | 8.9% | 73.8% | 0.1% | 11.8% | — |
| load 4 | ahead | 6.1% | 17.4% | 0.3% | 14.4% | 1.2% |
| load 4 | sees | 7.7% | 12.6% | 0.3% | 10.6% | 1.3% |
| load 8 | unseen | 7.4% | 14.7% | 1.0% | 36.2% | — |
| load 8 | told | 20.7% | 14.3% | 1.7% | 25.5% | — |
| load 8 | fresh | 7.9% | 76.4% | 0.0% | 67.0% | — |
| load 8 | ahead | 9.5% | 26.5% | 0.1% | 40.2% | 2.9% |
| load 8 | sees | 17.4% | 20.1% | 0.5% | 27.8% | 3.4% |
| load 16 | unseen | 13.9% | 23.9% | 8.0% | 46.4% | — |
| load 16 | told | 34.1% | 23.7% | 2.9% | 45.6% | — |
| load 16 | fresh | 13.1% | 31.8% | 2.3% | 59.7% | — |
| load 16 | ahead | 15.6% | 32.4% | 0.9% | 55.9% | 4.7% |
| load 16 | sees | 32.0% | 33.6% | 1.2% | 45.8% | 15.1% |

Spearman's correlation over the workloads of what `ahead` loses to `sees`, in % of J(sees), with two things that happened to `sees`:

| load | with the plans turned | with the steps after which something waits |
|---|---:|---:|
| load 1 | +0.26 | +0.19 |
| load 2 | +0.45 | +0.32 |
| load 4 | +0.55 | +0.55 |
| load 8 | +0.33 | +0.26 |
| load 16 | +0.13 | +0.13 |
