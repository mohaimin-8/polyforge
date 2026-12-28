# H10 before its protocol: the same tests on workloads that have been looked at

Written by `research/registration/memory_score.py --explored`. The runs are those of the design's arms on WP9's 120 held-out workloads with WP9's own demand, on the plant with memory. They can suggest, not confirm. 3,360 runs, 0 failed.

| # | setting | claim | tested, per workload | workloads | left out | mean | 95% CI | p | Holm p | supported |
|---|---|---|---|---:|---:|---:|---|---:|---:|---|
| **H10a** | `B load` | with work for the replicas, each of the three searches costs more with the model that forgets than with the one that remembers | J(one knob at a time) − 1.02 J(one knob at a time, remembering) | 120 | 0 | +0.1191 | [+0.1032, +0.1350] | 4.2e-29 | 3.3e-28 | yes |
| **H10b** | `B load` | there, with the model that forgets, per-knob search is more than 2% worse than joint search | J(per-knob) − 1.02 J(joint) | 120 | 0 | +0.1008 | [+0.0787, +0.1228] | 1.7e-15 | 1e-14 | yes |
| **H10c** | `B load` | there, with the model that remembers, per-knob search is within 2% of joint search | 1.02 J(joint, remembering) − J(per-knob, remembering) | 120 | 0 | +0.0079 | [+0.0042, +0.0116] | 2.3e-05 | 4.6e-05 | yes |
| **H10d** | `B load` | there, with the model that remembers, one knob at a time is within 2% of joint search | J(one knob at a time, remembering) − 0.98 J(joint, remembering) | 120 | 0 | +0.0069 | [+0.0054, +0.0085] | 1.8e-15 | 1e-14 | yes |
| **H10e** | `B load` | there, the layers and the rules are more than 2% worse than joint search with the model that remembers | J(independent layers) − 1.02 J(joint, remembering) | 120 | 0 | +0.0244 | [+0.0200, +0.0288] | 4.6e-20 | 3.2e-19 | yes |
| **H10f** | `B load` | there, joint search with the model that remembers costs less than the best fixed plan in hindsight | J(best fixed plan) − J(joint, remembering) | 120 | 0 | +0.0269 | [+0.0197, +0.0341] | 1.1e-11 | 4.4e-11 | yes |
| **H10g** | `B own` | at WP9's own demand, every other controller is within 2% of joint search | J(joint, remembering) − 0.98 J(joint) | 120 | 0 | +0.0026 | [+0.0016, +0.0037] | 7.5e-07 | 2.2e-06 | yes |
| **H10h** | `B own` | at WP9's own demand, every controller is worse than the best fixed plan in hindsight | J(per-knob, remembering) − J(best fixed plan) | 120 | 0 | +0.0014 | [+0.0001, +0.0027] | 0.015 | 0.015 | yes |
| **H10i** | `B load` | with work for the replicas, joint search with a model that remembers and takes the servers for 25% slower than they are still costs less than with the model that forgets, by more than 2% | J(joint) − 1.02 J(joint, remembering, servers believed 0.75x as fast) | 120 | 0 | +0.1224 | [+0.1062, +0.1386] | 1.8e-29 | 1.6e-28 | yes |
| **H10j** | `B load` | there, when it takes them for 25% faster, it costs more than the best fixed plan in hindsight | J(joint, remembering, servers believed 1.25x as fast) − J(best fixed plan) | 120 | 0 | +0.1887 | [+0.1639, +0.2135] | 1.1e-29 | 1.1e-28 | yes |

The power on 400 workloads if mean and spread are those seen here, at Holm's strictest threshold (0.0050); for a claim with several sums the smallest:

| # | power |
|---|---:|
| H10a | 1.00 |
| H10b | 1.00 |
| H10c | 1.00 |
| H10d | 1.00 |
| H10e | 1.00 |
| H10f | 1.00 |
| H10g | 1.00 |
| H10h | 0.92 |
| H10i | 1.00 |
| H10j | 1.00 |

## Readings (no test)

Over the 120 workloads in which no run failed. Every arm against joint control, by WP9's reading: its bootstrap intervals over the workloads.

| setting | arm | J(joint) | J(arm) − J(joint) | 95% CI | % of J(joint) | workloads: joint better / worse | cost | violations | unfairness | lost quality |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| B own | per-knob | 0.1900 | -0.0001 | [-0.0009, +0.0005] | -0.1% | 14 / 12 | +0.0000 | -0.0002 | +0.0000 | +0.0000 |
| B own | one knob at a time | 0.1900 | -0.0001 | [-0.0006, +0.0002] | -0.1% | 5 / 8 | -0.0000 | -0.0001 | -0.0000 | +0.0000 |
| B own | independent layers | 0.1900 | -0.0002 | [-0.0014, +0.0008] | -0.1% | 107 / 13 | +0.0002 | -0.0003 | -0.0000 | +0.0000 |
| B own | rules | 0.1900 | +0.0000 | [-0.0014, +0.0012] | +0.0% | 80 / 40 | +0.0005 | -0.0004 | -0.0001 | +0.0000 |
| B own | joint, remembering | 0.1900 | -0.0012 | [-0.0024, -0.0002] | -0.6% | 6 / 20 | -0.0000 | -0.0009 | -0.0002 | +0.0000 |
| B own | per-knob, remembering | 0.1900 | -0.0009 | [-0.0020, -0.0000] | -0.5% | 7 / 18 | -0.0001 | -0.0007 | -0.0001 | +0.0000 |
| B own | one knob at a time, remembering | 0.1900 | -0.0011 | [-0.0023, -0.0002] | -0.6% | 10 / 99 | +0.0000 | -0.0010 | -0.0002 | +0.0000 |
| B load | per-knob | 0.5616 | +0.1120 | [+0.0905, +0.1338] | +19.9% | 91 / 29 | -0.0512 | +0.1368 | +0.0263 | +0.0000 |
| B load | one knob at a time | 0.5616 | -0.0338 | [-0.0476, -0.0204] | -6.0% | 18 / 102 | +0.0069 | -0.0339 | -0.0068 | +0.0000 |
| B load | independent layers | 0.5616 | -0.1274 | [-0.1456, -0.1096] | -22.7% | 6 / 114 | +0.0209 | -0.1222 | -0.0261 | +0.0000 |
| B load | rules | 0.5616 | -0.0689 | [-0.0870, -0.0503] | -12.3% | 29 / 91 | +0.1154 | -0.1537 | -0.0305 | +0.0000 |
| B load | joint, remembering | 0.5616 | -0.1598 | [-0.1773, -0.1433] | -28.5% | 1 / 119 | +0.0022 | -0.1342 | -0.0278 | +0.0000 |
| B load | per-knob, remembering | 0.5616 | -0.1597 | [-0.1771, -0.1429] | -28.4% | 1 / 119 | -0.0033 | -0.1295 | -0.0268 | +0.0000 |
| B load | one knob at a time, remembering | 0.5616 | -0.1609 | [-0.1784, -0.1445] | -28.7% | 1 / 119 | +0.0027 | -0.1356 | -0.0280 | +0.0000 |
| B load | joint, remembering, servers believed 0.5x as fast | 0.5616 | -0.0293 | [-0.0428, -0.0165] | -5.2% | 45 / 75 | +0.1446 | -0.1451 | -0.0288 | +0.0000 |
| B load | joint, remembering, servers believed 0.75x as fast | 0.5616 | -0.1310 | [-0.1474, -0.1155] | -23.3% | 2 / 118 | +0.0415 | -0.1438 | -0.0287 | +0.0000 |
| B load | joint, remembering, servers believed 1.25x as fast | 0.5616 | +0.0558 | [+0.0376, +0.0739] | +9.9% | 79 / 41 | -0.0128 | +0.0677 | +0.0009 | +0.0000 |
| B load | joint, remembering, servers believed 1.5x as fast | 0.5616 | +0.3643 | [+0.3330, +0.3956] | +64.9% | 118 / 2 | -0.0191 | +0.3315 | +0.0519 | +0.0000 |
| B load | joint, remembering, servers believed 2x as fast | 0.5616 | +0.5911 | [+0.5490, +0.6322] | +105.2% | 118 / 2 | -0.0210 | +0.5200 | +0.0921 | +0.0000 |
| B load | per-knob, remembering, servers believed 0.5x as fast | 0.5616 | -0.0203 | [-0.0333, -0.0081] | -3.6% | 54 / 66 | +0.1410 | -0.1346 | -0.0267 | +0.0000 |
| B load | per-knob, remembering, servers believed 0.75x as fast | 0.5616 | -0.1278 | [-0.1440, -0.1123] | -22.8% | 2 / 118 | +0.0360 | -0.1366 | -0.0273 | +0.0000 |
| B load | per-knob, remembering, servers believed 1.25x as fast | 0.5616 | +0.0411 | [+0.0234, +0.0586] | +7.3% | 72 / 48 | -0.0176 | +0.0594 | -0.0007 | +0.0000 |
| B load | per-knob, remembering, servers believed 1.5x as fast | 0.5616 | +0.3543 | [+0.3232, +0.3851] | +63.1% | 118 / 2 | -0.0234 | +0.3269 | +0.0509 | +0.0000 |
| B load | per-knob, remembering, servers believed 2x as fast | 0.5616 | +0.5839 | [+0.5422, +0.6253] | +104.0% | 118 / 2 | -0.0248 | +0.5175 | +0.0913 | +0.0000 |

What the arms did with their knobs, in % of tenant-steps and of the intervals after a tenant's first:

| setting | arm | replicas | mid or large tier | refused | replicas move | cache moves | tier moves | two knobs move |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| B own | joint | 1.00 | 0.3% | 0.2% | 0.1% | 0.0% | 0.2% | 0.0% |
| B own | per-knob | 1.00 | 0.0% | 0.2% | 0.1% | 0.0% | 0.1% | 0.0% |
| B own | one knob at a time | 1.00 | 0.2% | 0.2% | 0.1% | 0.0% | 0.2% | 0.0% |
| B own | independent layers | 1.00 | 0.0% | 0.0% | 0.1% | 21.3% | 0.0% | 0.1% |
| B own | rules | 1.00 | 0.0% | 0.0% | 0.0% | 13.2% | 0.0% | 0.0% |
| B own | joint, remembering | 1.00 | 0.0% | 0.0% | 0.1% | 0.0% | 0.1% | 0.0% |
| B own | per-knob, remembering | 1.00 | 0.0% | 0.0% | 0.0% | 0.0% | 0.1% | 0.0% |
| B own | one knob at a time, remembering | 1.00 | 0.0% | 0.0% | 0.1% | 0.0% | 0.0% | 0.0% |
| B load | joint | 2.05 | 0.0% | 11.7% | 15.5% | 0.2% | 1.1% | 0.7% |
| B load | per-knob | 1.70 | 0.1% | 20.5% | 5.6% | 0.0% | 1.4% | 0.6% |
| B load | one knob at a time | 2.10 | 0.0% | 9.4% | 15.7% | 0.1% | 1.0% | 0.4% |
| B load | independent layers | 2.20 | 0.0% | 0.0% | 22.0% | 10.3% | 0.0% | 0.8% |
| B load | rules | 2.84 | 0.0% | 0.0% | 0.8% | 5.9% | 0.0% | 0.2% |
| B load | joint, remembering | 2.07 | 0.0% | 0.8% | 22.2% | 0.4% | 0.3% | 0.4% |
| B load | per-knob, remembering | 2.03 | 0.1% | 1.6% | 22.2% | 1.2% | 1.0% | 1.9% |
| B load | one knob at a time, remembering | 2.07 | 0.1% | 0.9% | 17.6% | 0.5% | 0.2% | 0.3% |
| B load | joint, remembering, servers believed 0.5x as fast | 3.04 | 0.2% | 1.6% | 26.6% | 0.9% | 0.8% | 0.8% |
| B load | joint, remembering, servers believed 0.75x as fast | 2.33 | 0.0% | 1.1% | 23.8% | 0.5% | 0.5% | 0.5% |
| B load | joint, remembering, servers believed 1.25x as fast | 1.96 | 0.0% | 0.6% | 22.0% | 0.5% | 0.2% | 0.4% |
| B load | joint, remembering, servers believed 1.5x as fast | 1.92 | 0.0% | 0.6% | 23.4% | 0.4% | 0.2% | 0.3% |
| B load | joint, remembering, servers believed 2x as fast | 1.91 | 0.0% | 0.4% | 21.2% | 0.3% | 0.2% | 0.2% |
| B load | per-knob, remembering, servers believed 0.5x as fast | 3.01 | 0.2% | 2.6% | 26.8% | 1.6% | 1.7% | 2.4% |
| B load | per-knob, remembering, servers believed 0.75x as fast | 2.29 | 0.1% | 1.9% | 23.9% | 1.3% | 1.3% | 2.3% |
| B load | per-knob, remembering, servers believed 1.25x as fast | 1.93 | 0.2% | 1.4% | 22.0% | 1.2% | 0.9% | 1.8% |
| B load | per-knob, remembering, servers believed 1.5x as fast | 1.89 | 0.1% | 1.2% | 23.5% | 1.2% | 0.8% | 1.7% |
| B load | per-knob, remembering, servers believed 2x as fast | 1.88 | 0.0% | 0.9% | 21.3% | 1.1% | 0.5% | 1.4% |

The gain, apart for the workloads in which the other search refused tenants for longer than joint search did, and for the rest:

| setting | arm | workloads it refused for longer | J(arm) − J(joint) there | other workloads | J(arm) − J(joint) there |
|---|---|---:|---:|---:|---:|
| B own | per-knob | 10 | +0.0046 | 110 | -0.0005 |
| B own | one knob at a time | 3 | +0.0045 | 117 | -0.0003 |
| B load | per-knob | 104 | +0.1304 | 16 | -0.0077 |
| B load | one knob at a time | 48 | +0.0203 | 72 | -0.0698 |

The interaction index of the joint planner's decisions, in % of the objective:

| setting | decisions | inside Theorem 1 | violations | index | one-step loss | decisions that lose |
|---|---:|---:|---:|---:|---:|---:|
| B own | 116,160 | 99.5% | 0 | 3.89% | 0.005% | 0.04% |
| B load | 116,160 | 99.8% | 0 | 24.12% | 0.176% | 2.07% |

The same for the decisions of `joint, remembering`, in its own model:

| setting | decisions | inside Theorem 1 | violations | index | one-step loss | decisions that lose |
|---|---:|---:|---:|---:|---:|---:|
| B own | 116,160 | 99.5% | 0 | 1.68% | 0.000% | 0.00% |
| B load | 116,160 | 99.8% | 0 | 76.90% | 0.170% | 3.32% |

Every controller against `best fixed plan`:

| setting | arm | J(best fixed plan) | J(arm) − J(best fixed plan) | 95% CI | in % | arm worse |
|---|---|---:|---:|---|---:|---:|
| B own | joint | 0.1877 | +0.0023 | [+0.0009, +0.0041] | +1.2% | 116 of 120 |
| B own | per-knob | 0.1877 | +0.0022 | [+0.0009, +0.0039] | +1.2% | 118 of 120 |
| B own | one knob at a time | 0.1877 | +0.0022 | [+0.0007, +0.0040] | +1.2% | 115 of 120 |
| B own | independent layers | 0.1877 | +0.0021 | [+0.0008, +0.0037] | +1.1% | 118 of 120 |
| B own | rules | 0.1877 | +0.0023 | [+0.0010, +0.0039] | +1.2% | 118 of 120 |
| B own | joint, remembering | 0.1877 | +0.0012 | [+0.0003, +0.0023] | +0.6% | 118 of 120 |
| B own | per-knob, remembering | 0.1877 | +0.0014 | [+0.0003, +0.0029] | +0.8% | 118 of 120 |
| B own | one knob at a time, remembering | 0.1877 | +0.0012 | [+0.0003, +0.0023] | +0.6% | 118 of 120 |
| B load | joint | 0.4287 | +0.1329 | [+0.1158, +0.1509] | +31.0% | 118 of 120 |
| B load | per-knob | 0.4287 | +0.2449 | [+0.2187, +0.2714] | +57.1% | 120 of 120 |
| B load | one knob at a time | 0.4287 | +0.0991 | [+0.0827, +0.1162] | +23.1% | 114 of 120 |
| B load | independent layers | 0.4287 | +0.0055 | [-0.0026, +0.0148] | +1.3% | 58 of 120 |
| B load | rules | 0.4287 | +0.0640 | [+0.0548, +0.0742] | +14.9% | 118 of 120 |
| B load | joint, remembering | 0.4287 | -0.0269 | [-0.0339, -0.0200] | -6.3% | 23 of 120 |
| B load | per-knob, remembering | 0.4287 | -0.0268 | [-0.0339, -0.0193] | -6.2% | 22 of 120 |
| B load | one knob at a time, remembering | 0.4287 | -0.0280 | [-0.0347, -0.0213] | -6.5% | 20 of 120 |
| B load | joint, remembering, servers believed 0.5x as fast | 0.4287 | +0.1036 | [+0.0916, +0.1158] | +24.2% | 114 of 120 |
| B load | joint, remembering, servers believed 0.75x as fast | 0.4287 | +0.0019 | [-0.0053, +0.0090] | +0.4% | 59 of 120 |
| B load | joint, remembering, servers believed 1.25x as fast | 0.4287 | +0.1887 | [+0.1646, +0.2144] | +44.0% | 117 of 120 |
| B load | joint, remembering, servers believed 1.5x as fast | 0.4287 | +0.4972 | [+0.4594, +0.5349] | +116.0% | 119 of 120 |
| B load | joint, remembering, servers believed 2x as fast | 0.4287 | +0.7240 | [+0.6773, +0.7692] | +168.9% | 120 of 120 |
| B load | per-knob, remembering, servers believed 0.5x as fast | 0.4287 | +0.1126 | [+0.1003, +0.1253] | +26.3% | 113 of 120 |
| B load | per-knob, remembering, servers believed 0.75x as fast | 0.4287 | +0.0051 | [-0.0027, +0.0132] | +1.2% | 66 of 120 |
| B load | per-knob, remembering, servers believed 1.25x as fast | 0.4287 | +0.1740 | [+0.1505, +0.1989] | +40.6% | 114 of 120 |
| B load | per-knob, remembering, servers believed 1.5x as fast | 0.4287 | +0.4873 | [+0.4502, +0.5249] | +113.7% | 119 of 120 |
| B load | per-knob, remembering, servers believed 2x as fast | 0.4287 | +0.7169 | [+0.6701, +0.7621] | +167.2% | 120 of 120 |

Every controller against `joint, remembering`:

| setting | arm | J(joint, remembering) | J(arm) − J(joint, remembering) | 95% CI | in % | arm worse |
|---|---|---:|---:|---|---:|---:|
| B own | joint | 0.1888 | +0.0012 | [+0.0002, +0.0024] | +0.6% | 20 of 120 |
| B own | per-knob | 0.1888 | +0.0011 | [+0.0004, +0.0019] | +0.6% | 22 of 120 |
| B own | one knob at a time | 0.1888 | +0.0010 | [+0.0000, +0.0024] | +0.5% | 15 of 120 |
| B own | independent layers | 0.1888 | +0.0010 | [+0.0004, +0.0017] | +0.5% | 114 of 120 |
| B own | rules | 0.1888 | +0.0012 | [+0.0003, +0.0022] | +0.6% | 86 of 120 |
| B own | per-knob, remembering | 0.1888 | +0.0003 | [-0.0000, +0.0008] | +0.1% | 5 of 120 |
| B own | one knob at a time, remembering | 0.1888 | +0.0000 | [-0.0000, +0.0002] | +0.0% | 16 of 120 |
| B load | joint | 0.4018 | +0.1598 | [+0.1433, +0.1773] | +39.8% | 119 of 120 |
| B load | per-knob | 0.4018 | +0.2718 | [+0.2447, +0.2991] | +67.7% | 120 of 120 |
| B load | one knob at a time | 0.4018 | +0.1260 | [+0.1102, +0.1424] | +31.4% | 120 of 120 |
| B load | independent layers | 0.4018 | +0.0324 | [+0.0283, +0.0371] | +8.1% | 118 of 120 |
| B load | rules | 0.4018 | +0.0909 | [+0.0821, +0.1005] | +22.6% | 120 of 120 |
| B load | per-knob, remembering | 0.4018 | +0.0001 | [-0.0034, +0.0036] | +0.0% | 70 of 120 |
| B load | one knob at a time, remembering | 0.4018 | -0.0011 | [-0.0027, +0.0003] | -0.3% | 63 of 120 |
| B load | joint, remembering, servers believed 0.5x as fast | 0.4018 | +0.1305 | [+0.1187, +0.1425] | +32.5% | 117 of 120 |
| B load | joint, remembering, servers believed 0.75x as fast | 0.4018 | +0.0288 | [+0.0242, +0.0330] | +7.2% | 115 of 120 |
| B load | joint, remembering, servers believed 1.25x as fast | 0.4018 | +0.2156 | [+0.1912, +0.2407] | +53.7% | 119 of 120 |
| B load | joint, remembering, servers believed 1.5x as fast | 0.4018 | +0.5241 | [+0.4855, +0.5629] | +130.5% | 119 of 120 |
| B load | joint, remembering, servers believed 2x as fast | 0.4018 | +0.7509 | [+0.7033, +0.7971] | +186.9% | 119 of 120 |
| B load | per-knob, remembering, servers believed 0.5x as fast | 0.4018 | +0.1395 | [+0.1270, +0.1519] | +34.7% | 118 of 120 |
| B load | per-knob, remembering, servers believed 0.75x as fast | 0.4018 | +0.0320 | [+0.0269, +0.0370] | +8.0% | 110 of 120 |
| B load | per-knob, remembering, servers believed 1.25x as fast | 0.4018 | +0.2009 | [+0.1775, +0.2252] | +50.0% | 117 of 120 |
| B load | per-knob, remembering, servers believed 1.5x as fast | 0.4018 | +0.5142 | [+0.4763, +0.5527] | +128.0% | 119 of 120 |
| B load | per-knob, remembering, servers believed 2x as fast | 0.4018 | +0.7438 | [+0.6963, +0.7904] | +185.1% | 119 of 120 |
