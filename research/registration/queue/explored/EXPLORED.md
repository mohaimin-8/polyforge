# H12 before its protocol: the same tests on workloads that have been looked at

Written by `research/registration/queue_score.py --explored`. The runs are those of the design's arms on WP9's 120 held-out workloads with WP9's own demand, on the plant that follows every request. They can suggest, not confirm. 3,600 runs, 0 failed.

| # | setting | claim | tested, per workload | workloads | left out | mean | 95% CI | p | Holm p | supported |
|---|---|---|---|---:|---:|---:|---|---:|---:|---|
| **H12a** | `load 16` | a planner that is not told the queue costs more than the one with the same law that is, by more than 10%, whichever of the two laws that is | J(unseen) − 1.1 J(told) | 120 | 0 | +0.0406 | [+0.0269, +0.0543] | 2.1e-08 | 6.3e-08 | yes |
| **H12b** | `load 1` | where one replica is mostly enough, none of the other four planners differs from the one that sees by more than 2% | 1.02 J(sees) − J(unseen) | 120 | 0 | +0.0027 | [+0.0018, +0.0035] | 8.6e-09 | 3.4e-08 | yes |
| **H12c** | `load 4` | in between the sight is worth less: with the plant's law, more than 2% and less than 10% | J(ahead) − 1.02 J(sees) | 120 | 0 | +0.0083 | [+0.0053, +0.0113] | 1.3e-07 | 2.6e-07 | yes |
| **H12d** | `load 4`, `load 8`, `load 16` | told the queue and with a tuned headroom, the planner with the registered law costs less than 5% more than the one with the plant's law | 1.05 J(sees) − J(told) | 120 | 0 | +0.0080 | [+0.0043, +0.0118] | 2.2e-05 | 2.2e-05 | yes |
| **H12e** | `load 4`, `load 8`, `load 16` | the sight is worth more than the law: a planner that is told the queue and has the registered law costs less than one that has the plant's law and is not told | J(ahead) − J(told) | 120 | 0 | +0.0121 | [+0.0089, +0.0153] | 4.7e-12 | 2.8e-11 | yes |
| **H12f** | `load 16` | not carrying on what one step ahead leaves to the next costs more than not being told the queue | J(fresh) − 2 J(ahead) + J(sees) | 120 | 0 | +0.0696 | [+0.0545, +0.0846] | 9.2e-16 | 6.4e-15 | yes |
| **H12g** | `load 16` | the planner that sees costs less than the best fixed plan in hindsight, and the one that is not told costs more | J(ahead) − J(best fixed plan) | 120 | 0 | +0.0369 | [+0.0256, +0.0482] | 1.2e-09 | 6.1e-09 | yes |

The power on 400 workloads if mean and spread are those seen here, at Holm's strictest threshold (0.0071); for a claim with several sums the smallest:

| # | power |
|---|---:|
| H12a | 1.00 |
| H12b | 1.00 |
| H12c | 1.00 |
| H12d | 1.00 |
| H12e | 1.00 |
| H12f | 1.00 |
| H12g | 1.00 |

## Readings (no test)

Over the 120 workloads in which no run failed. The planners differ in the law by which they work out how late a candidate's requests would be, and in what they are told of the requests that wait:

| planner | law | a candidate is judged by |
|---|---|---|
| unseen | the registered model's | the forecast demand, every step by itself |
| told | the registered model's | demand and queue, as if the queue came again, every step by itself |
| fresh | the plant's | the forecast demand, every step by itself and from an empty line |
| ahead | the plant's | the steps ahead in one go, from an empty line |
| sees | the plant's | the steps ahead in one go, from the line as it stands |

| mean J | unseen | told | fresh | ahead | sees | best fixed plan |
|---|---:|---:|---:|---:|---:|---:|
| load 1 | 0.1902 | 0.1889 | 0.1898 | 0.1897 | 0.1891 | 0.1877 |
| load 2 | 0.1973 | 0.1962 | 0.2022 | 0.1985 | 0.1963 | 0.1962 |
| load 4 | 0.2294 | 0.2191 | 0.2772 | 0.2312 | 0.2186 | 0.2258 |
| load 8 | 0.3078 | 0.2793 | 0.4070 | 0.3116 | 0.2752 | 0.2909 |
| load 16 | 0.4910 | 0.4095 | 0.6002 | 0.4641 | 0.3976 | 0.4272 |

What each difference costs, in % of the second's J, with WP9's bootstrap intervals over the workloads:

| J of | over | what differs | load 1 | load 2 | load 4 | load 8 | load 16 |
|---|---|---|---:|---:|---:|---:|---:|
| ahead | sees | not being told the queue, with the plant's law | +0.3% [+0.1, +0.7] | +1.1% [+0.5, +1.9] | +5.8% [+4.5, +7.3] | +13.2% [+11.0, +15.6] | +16.7% [+14.5, +19.1] |
| unseen | told | not being told the queue, with the registered law | +0.7% [+0.2, +1.4] | +0.5% [-0.1, +1.2] | +4.7% [+3.7, +5.8] | +10.2% [+8.4, +12.2] | +19.9% [+16.5, +23.5] |
| told | sees | the registered law instead of the plant's, told the queue (H10's two planners) | -0.1% [-0.4, +0.1] | -0.0% [-0.6, +0.6] | +0.3% [-0.4, +0.9] | +1.5% [-0.1, +3.0] | +3.0% [+2.1, +3.9] |
| unseen | ahead | the registered law instead of the plant's, not told the queue | +0.3% [+0.0, +0.6] | -0.6% [-1.3, -0.1] | -0.8% [-2.2, +0.5] | -1.2% [-3.0, +0.5] | +5.8% [+3.0, +8.7] |
| ahead | told | the plant's law without the queue, instead of the queue with the registered law | +0.4% [+0.0, +1.0] | +1.2% [+0.4, +2.1] | +5.5% [+4.2, +7.0] | +11.6% [+9.2, +14.1] | +13.3% [+11.3, +15.5] |
| fresh | ahead | not carrying on what one step ahead leaves to the next | +0.1% [-0.0, +0.2] | +1.8% [+0.9, +2.9] | +19.9% [+12.8, +27.4] | +30.6% [+25.6, +36.2] | +29.3% [+26.6, +32.0] |
| best fixed plan | sees | never moving | -0.7% [-1.4, -0.2] | -0.0% [-1.2, +1.0] | +3.3% [+1.3, +5.1] | +5.7% [+3.6, +7.8] | +7.4% [+5.5, +9.4] |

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
| load 1 | unseen | 0.4% | 4.9% | 0.0% | 0.0% | — |
| load 1 | told | 0.4% | 1.3% | 0.0% | 0.0% | — |
| load 1 | fresh | 0.4% | 4.6% | 0.0% | 0.1% | — |
| load 1 | ahead | 0.4% | 4.5% | 0.0% | 0.1% | 0.1% |
| load 1 | sees | 0.4% | 1.9% | 0.0% | 0.1% | 0.0% |
| load 2 | unseen | 1.0% | 4.2% | 0.2% | 0.9% | — |
| load 2 | told | 1.2% | 2.8% | 0.2% | 0.5% | — |
| load 2 | fresh | 1.3% | 14.9% | 0.0% | 2.3% | — |
| load 2 | ahead | 1.1% | 8.6% | 0.1% | 1.1% | 0.2% |
| load 2 | sees | 1.0% | 3.7% | 0.1% | 0.8% | 0.2% |
| load 4 | unseen | 2.8% | 7.2% | 0.6% | 13.7% | — |
| load 4 | told | 8.2% | 8.1% | 0.5% | 8.4% | — |
| load 4 | fresh | 8.0% | 69.8% | 0.2% | 9.8% | — |
| load 4 | ahead | 4.9% | 12.8% | 0.5% | 12.4% | 0.8% |
| load 4 | sees | 6.5% | 9.2% | 0.3% | 9.2% | 1.0% |
| load 8 | unseen | 6.7% | 14.7% | 0.9% | 33.7% | — |
| load 8 | told | 19.1% | 12.7% | 1.5% | 22.7% | — |
| load 8 | fresh | 7.6% | 78.4% | 0.0% | 64.5% | — |
| load 8 | ahead | 8.6% | 26.7% | 0.1% | 36.8% | 2.5% |
| load 8 | sees | 15.9% | 19.7% | 0.6% | 24.9% | 3.0% |
| load 16 | unseen | 13.2% | 22.1% | 6.5% | 45.4% | — |
| load 16 | told | 32.5% | 22.2% | 2.6% | 43.6% | — |
| load 16 | fresh | 12.9% | 33.0% | 2.2% | 57.2% | — |
| load 16 | ahead | 15.2% | 35.0% | 0.9% | 52.9% | 4.5% |
| load 16 | sees | 30.5% | 32.4% | 1.2% | 43.4% | 14.4% |

Spearman's correlation over the workloads of what `ahead` loses to `sees`, in % of J(sees), with two things that happened to `sees`:

| load | with the plans turned | with the steps after which something waits |
|---|---:|---:|
| load 1 | +0.25 | +0.16 |
| load 2 | +0.47 | +0.37 |
| load 4 | +0.55 | +0.54 |
| load 8 | +0.33 | +0.34 |
| load 16 | +0.15 | +0.10 |
