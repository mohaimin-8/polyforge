# H10: programme 2's comparison on a plant that remembers

Written by `research/registration/memory_score.py` from `memory/runs.csv.gz`. The protocol is `research/registration/PROTOCOL_MEMORY.md`; this file only applies it.

Seeds: drand round 35,196,512, due 2026-12-27T17:35:00Z, the first at least half an hour after the protocol was public (2026-12-27T17:04:58Z, commit `cbf267a`). 11,200 runs, 0 failed.

## Tests

One-sided t tests over the workloads, Holm's correction over the 10, alpha 0.05. The claims are the protocol's.

| # | setting | claim | tested, per workload | workloads | left out | mean | 95% CI | p | Holm p | supported |
|---|---|---|---|---:|---:|---:|---|---:|---:|---|
| **H10a** | `B load` | with work for the replicas, each of the three searches costs more with the model that forgets than with the one that remembers | J(one knob at a time) − 1.02 J(one knob at a time, remembering) | 400 | 0 | +0.1256 | [+0.1168, +0.1344] | 5.2e-97 | 5.2e-96 | yes |
| **H10b** | `B load` | there, with the model that forgets, per-knob search is more than 2% worse than joint search | J(per-knob) − 1.02 J(joint) | 400 | 0 | +0.1083 | [+0.0971, +0.1195] | 3e-58 | 2.1e-57 | yes |
| **H10c** | `B load` | there, with the model that remembers, per-knob search is within 2% of joint search | 1.02 J(joint, remembering) − J(per-knob, remembering) | 400 | 0 | +0.0054 | [+0.0035, +0.0072] | 1.8e-08 | 3.6e-08 | yes |
| **H10d** | `B load` | there, with the model that remembers, one knob at a time is within 2% of joint search | J(one knob at a time, remembering) − 0.98 J(joint, remembering) | 400 | 0 | +0.0075 | [+0.0066, +0.0083] | 1.3e-49 | 7.7e-49 | yes |
| **H10e** | `B load` | there, the layers and the rules are more than 2% worse than joint search with the model that remembers | J(independent layers) − 1.02 J(joint, remembering) | 400 | 0 | +0.0254 | [+0.0223, +0.0285] | 4e-45 | 2e-44 | yes |
| **H10f** | `B load` | there, joint search with the model that remembers costs less than the best fixed plan in hindsight | J(best fixed plan) − J(joint, remembering) | 400 | 0 | +0.0304 | [+0.0259, +0.0348] | 4.9e-34 | 2e-33 | yes |
| **H10g** | `B own` | at WP9's own demand, every other controller is within 2% of joint search | J(per-knob, remembering) − 0.98 J(joint) | 400 | 0 | +0.0030 | [+0.0024, +0.0035] | 2.3e-21 | 7e-21 | yes |
| **H10h** | `B own` | at WP9's own demand, every controller is worse than the best fixed plan in hindsight | J(per-knob, remembering) − J(best fixed plan) | 400 | 0 | +0.0007 | [-0.0001, +0.0016] | 0.036 | 0.036 | yes |
| **H10i** | `B load` | with work for the replicas, joint search with a model that remembers and takes the servers for 25% slower than they are still costs less than with the model that forgets, by more than 2% | J(joint) − 1.02 J(joint, remembering, servers believed 0.75x as fast) | 400 | 0 | +0.1245 | [+0.1155, +0.1335] | 3.5e-93 | 2.8e-92 | yes |
| **H10j** | `B load` | there, when it takes them for 25% faster, it costs more than the best fixed plan in hindsight | J(joint, remembering, servers believed 1.25x as fast) − J(best fixed plan) | 400 | 0 | +0.1849 | [+0.1716, +0.1983] | 1.1e-93 | 1e-92 | yes |

## Readings (no test)

Over the 400 workloads in which no run failed. Every arm against joint control, by WP9's reading: its bootstrap intervals over the workloads.

| setting | arm | J(joint) | J(arm) − J(joint) | 95% CI | % of J(joint) | workloads: joint better / worse | cost | violations | unfairness | lost quality |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| B own | per-knob | 0.1906 | +0.0002 | [-0.0002, +0.0007] | +0.1% | 46 / 44 | -0.0000 | +0.0001 | +0.0001 | +0.0000 |
| B own | one knob at a time | 0.1906 | -0.0000 | [-0.0002, +0.0002] | -0.0% | 21 / 36 | -0.0001 | +0.0001 | +0.0000 | +0.0000 |
| B own | independent layers | 0.1906 | -0.0002 | [-0.0008, +0.0004] | -0.1% | 361 / 39 | +0.0002 | -0.0003 | -0.0000 | +0.0000 |
| B own | rules | 0.1906 | +0.0002 | [-0.0004, +0.0009] | +0.1% | 268 / 132 | +0.0006 | -0.0004 | -0.0001 | +0.0000 |
| B own | joint, remembering | 0.1906 | -0.0008 | [-0.0014, -0.0003] | -0.4% | 16 / 73 | -0.0002 | -0.0005 | -0.0001 | +0.0000 |
| B own | per-knob, remembering | 0.1906 | -0.0009 | [-0.0014, -0.0003] | -0.4% | 12 / 77 | -0.0002 | -0.0006 | -0.0001 | +0.0000 |
| B own | one knob at a time, remembering | 0.1906 | -0.0008 | [-0.0014, -0.0003] | -0.4% | 20 / 353 | -0.0001 | -0.0007 | -0.0001 | +0.0000 |
| B load | per-knob | 0.5700 | +0.1197 | [+0.1084, +0.1311] | +21.0% | 339 / 61 | -0.0564 | +0.1475 | +0.0286 | +0.0000 |
| B load | one knob at a time | 0.5700 | -0.0326 | [-0.0390, -0.0263] | -5.7% | 83 / 316 | +0.0050 | -0.0313 | -0.0063 | +0.0000 |
| B load | independent layers | 0.5700 | -0.1322 | [-0.1426, -0.1220] | -23.2% | 23 / 377 | +0.0156 | -0.1216 | -0.0262 | +0.0000 |
| B load | rules | 0.5700 | -0.0720 | [-0.0824, -0.0615] | -12.6% | 87 / 313 | +0.1161 | -0.1568 | -0.0313 | +0.0000 |
| B load | joint, remembering | 0.5700 | -0.1657 | [-0.1758, -0.1559] | -29.1% | 3 / 397 | -0.0042 | -0.1337 | -0.0279 | +0.0000 |
| B load | per-knob, remembering | 0.5700 | -0.1630 | [-0.1728, -0.1534] | -28.6% | 2 / 398 | -0.0093 | -0.1272 | -0.0265 | +0.0000 |
| B load | one knob at a time, remembering | 0.5700 | -0.1663 | [-0.1764, -0.1564] | -29.2% | 2 / 398 | -0.0046 | -0.1339 | -0.0278 | +0.0000 |
| B load | joint, remembering, servers believed 0.5x as fast | 0.5700 | -0.0261 | [-0.0329, -0.0191] | -4.6% | 176 / 224 | +0.1473 | -0.1447 | -0.0287 | +0.0000 |
| B load | joint, remembering, servers believed 0.75x as fast | 0.5700 | -0.1332 | [-0.1422, -0.1244] | -23.4% | 3 / 397 | +0.0385 | -0.1431 | -0.0287 | +0.0000 |
| B load | joint, remembering, servers believed 1.25x as fast | 0.5700 | +0.0496 | [+0.0402, +0.0592] | +8.7% | 274 / 126 | -0.0189 | +0.0684 | +0.0002 | +0.0000 |
| B load | joint, remembering, servers believed 1.5x as fast | 0.5700 | +0.3819 | [+0.3641, +0.4007] | +67.0% | 398 / 2 | -0.0253 | +0.3518 | +0.0554 | +0.0000 |
| B load | joint, remembering, servers believed 2x as fast | 0.5700 | +0.6002 | [+0.5769, +0.6242] | +105.3% | 400 / 0 | -0.0273 | +0.5333 | +0.0941 | +0.0000 |
| B load | per-knob, remembering, servers believed 0.5x as fast | 0.5700 | -0.0145 | [-0.0210, -0.0080] | -2.5% | 200 / 200 | +0.1387 | -0.1278 | -0.0254 | +0.0000 |
| B load | per-knob, remembering, servers believed 0.75x as fast | 0.5700 | -0.1279 | [-0.1367, -0.1193] | -22.4% | 3 / 397 | +0.0340 | -0.1349 | -0.0271 | +0.0000 |
| B load | per-knob, remembering, servers believed 1.25x as fast | 0.5700 | +0.0370 | [+0.0282, +0.0458] | +6.5% | 251 / 149 | -0.0242 | +0.0621 | -0.0009 | +0.0000 |
| B load | per-knob, remembering, servers believed 1.5x as fast | 0.5700 | +0.3691 | [+0.3517, +0.3879] | +64.8% | 397 / 3 | -0.0306 | +0.3458 | +0.0539 | +0.0000 |
| B load | per-knob, remembering, servers believed 2x as fast | 0.5700 | +0.5920 | [+0.5689, +0.6164] | +103.9% | 400 / 0 | -0.0320 | +0.5307 | +0.0933 | +0.0000 |

What the arms did with their knobs, in % of tenant-steps and of the intervals after a tenant's first:

| setting | arm | replicas | mid or large tier | refused | replicas move | cache moves | tier moves | two knobs move |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| B own | joint | 1.00 | 0.2% | 0.2% | 0.2% | 0.0% | 0.1% | 0.0% |
| B own | per-knob | 1.00 | 0.0% | 0.2% | 0.1% | 0.0% | 0.1% | 0.0% |
| B own | one knob at a time | 1.00 | 0.2% | 0.2% | 0.1% | 0.0% | 0.1% | 0.0% |
| B own | independent layers | 1.00 | 0.0% | 0.0% | 0.2% | 21.5% | 0.0% | 0.2% |
| B own | rules | 1.01 | 0.0% | 0.0% | 0.0% | 13.4% | 0.0% | 0.0% |
| B own | joint, remembering | 1.00 | 0.0% | 0.0% | 0.1% | 0.0% | 0.0% | 0.0% |
| B own | per-knob, remembering | 1.00 | 0.0% | 0.0% | 0.1% | 0.0% | 0.0% | 0.0% |
| B own | one knob at a time, remembering | 1.00 | 0.0% | 0.0% | 0.1% | 0.0% | 0.0% | 0.0% |
| B load | joint | 2.11 | 0.0% | 11.5% | 15.9% | 0.2% | 1.3% | 0.9% |
| B load | per-knob | 1.73 | 0.1% | 21.0% | 5.6% | 0.0% | 1.5% | 0.7% |
| B load | one knob at a time | 2.15 | 0.1% | 9.5% | 15.8% | 0.1% | 1.0% | 0.5% |
| B load | independent layers | 2.22 | 0.0% | 0.0% | 23.3% | 9.8% | 0.0% | 0.8% |
| B load | rules | 2.91 | 0.0% | 0.0% | 0.8% | 6.0% | 0.0% | 0.2% |
| B load | joint, remembering | 2.08 | 0.1% | 0.9% | 22.8% | 0.5% | 0.4% | 0.5% |
| B load | per-knob, remembering | 2.05 | 0.2% | 1.8% | 22.7% | 1.2% | 1.2% | 2.1% |
| B load | one knob at a time, remembering | 2.08 | 0.1% | 1.1% | 18.0% | 0.5% | 0.3% | 0.3% |
| B load | joint, remembering, servers believed 0.5x as fast | 3.12 | 0.1% | 1.7% | 28.1% | 1.0% | 0.8% | 0.9% |
| B load | joint, remembering, servers believed 0.75x as fast | 2.38 | 0.0% | 1.2% | 24.6% | 0.5% | 0.5% | 0.6% |
| B load | joint, remembering, servers believed 1.25x as fast | 1.98 | 0.0% | 0.7% | 22.3% | 0.5% | 0.3% | 0.5% |
| B load | joint, remembering, servers believed 1.5x as fast | 1.94 | 0.0% | 0.5% | 24.2% | 0.4% | 0.3% | 0.4% |
| B load | joint, remembering, servers believed 2x as fast | 1.93 | 0.0% | 0.3% | 21.8% | 0.3% | 0.2% | 0.3% |
| B load | per-knob, remembering, servers believed 0.5x as fast | 3.06 | 0.3% | 2.9% | 28.3% | 1.6% | 1.9% | 2.6% |
| B load | per-knob, remembering, servers believed 0.75x as fast | 2.34 | 0.2% | 2.0% | 24.5% | 1.4% | 1.3% | 2.2% |
| B load | per-knob, remembering, servers believed 1.25x as fast | 1.94 | 0.2% | 1.4% | 22.3% | 1.2% | 1.0% | 1.9% |
| B load | per-knob, remembering, servers believed 1.5x as fast | 1.90 | 0.1% | 1.2% | 24.2% | 1.2% | 0.8% | 1.8% |
| B load | per-knob, remembering, servers believed 2x as fast | 1.89 | 0.1% | 0.9% | 21.8% | 1.1% | 0.5% | 1.4% |

The gain, apart for the workloads in which the other search refused tenants for longer than joint search did, and for the rest:

| setting | arm | workloads it refused for longer | J(arm) − J(joint) there | other workloads | J(arm) − J(joint) there |
|---|---|---:|---:|---:|---:|
| B own | per-knob | 26 | +0.0079 | 374 | -0.0003 |
| B own | one knob at a time | 14 | +0.0051 | 386 | -0.0002 |
| B load | per-knob | 357 | +0.1350 | 43 | -0.0074 |
| B load | one knob at a time | 168 | +0.0095 | 232 | -0.0631 |

The interaction index of the joint planner's decisions, in % of the objective:

| setting | decisions | inside Theorem 1 | violations | index | one-step loss | decisions that lose |
|---|---:|---:|---:|---:|---:|---:|
| B own | 387,200 | 99.5% | 0 | 4.36% | 0.007% | 0.03% |
| B load | 387,200 | 99.8% | 0 | 24.00% | 0.192% | 2.24% |

The same for the decisions of `joint, remembering`, in its own model:

| setting | decisions | inside Theorem 1 | violations | index | one-step loss | decisions that lose |
|---|---:|---:|---:|---:|---:|---:|
| B own | 387,200 | 99.5% | 0 | 1.94% | 0.001% | 0.01% |
| B load | 387,200 | 99.8% | 0 | 80.14% | 0.263% | 3.59% |

Every controller against `best fixed plan`:

| setting | arm | J(best fixed plan) | J(arm) − J(best fixed plan) | 95% CI | in % | arm worse |
|---|---|---:|---:|---|---:|---:|
| B own | joint | 0.1890 | +0.0016 | [+0.0009, +0.0024] | +0.8% | 381 of 400 |
| B own | per-knob | 0.1890 | +0.0018 | [+0.0011, +0.0026] | +0.9% | 390 of 400 |
| B own | one knob at a time | 0.1890 | +0.0016 | [+0.0008, +0.0024] | +0.8% | 382 of 400 |
| B own | independent layers | 0.1890 | +0.0014 | [+0.0005, +0.0024] | +0.7% | 383 of 400 |
| B own | rules | 0.1890 | +0.0018 | [+0.0010, +0.0029] | +1.0% | 392 of 400 |
| B own | joint, remembering | 0.1890 | +0.0008 | [+0.0001, +0.0016] | +0.4% | 381 of 400 |
| B own | per-knob, remembering | 0.1890 | +0.0007 | [+0.0000, +0.0016] | +0.4% | 379 of 400 |
| B own | one knob at a time, remembering | 0.1890 | +0.0007 | [+0.0000, +0.0016] | +0.4% | 379 of 400 |
| B load | joint | 0.4347 | +0.1353 | [+0.1251, +0.1455] | +31.1% | 379 of 400 |
| B load | per-knob | 0.4347 | +0.2550 | [+0.2401, +0.2702] | +58.7% | 394 of 400 |
| B load | one knob at a time | 0.4347 | +0.1027 | [+0.0941, +0.1118] | +23.6% | 381 of 400 |
| B load | independent layers | 0.4347 | +0.0031 | [-0.0014, +0.0079] | +0.7% | 186 of 400 |
| B load | rules | 0.4347 | +0.0633 | [+0.0581, +0.0687] | +14.6% | 394 of 400 |
| B load | joint, remembering | 0.4347 | -0.0304 | [-0.0347, -0.0258] | -7.0% | 52 of 400 |
| B load | per-knob, remembering | 0.4347 | -0.0276 | [-0.0323, -0.0228] | -6.4% | 60 of 400 |
| B load | one knob at a time, remembering | 0.4347 | -0.0310 | [-0.0350, -0.0267] | -7.1% | 49 of 400 |
| B load | joint, remembering, servers believed 0.5x as fast | 0.4347 | +0.1093 | [+0.1021, +0.1165] | +25.1% | 380 of 400 |
| B load | joint, remembering, servers believed 0.75x as fast | 0.4347 | +0.0021 | [-0.0024, +0.0067] | +0.5% | 217 of 400 |
| B load | joint, remembering, servers believed 1.25x as fast | 0.4347 | +0.1849 | [+0.1719, +0.1983] | +42.5% | 377 of 400 |
| B load | joint, remembering, servers believed 1.5x as fast | 0.4347 | +0.5173 | [+0.4960, +0.5391] | +119.0% | 399 of 400 |
| B load | joint, remembering, servers believed 2x as fast | 0.4347 | +0.7355 | [+0.7098, +0.7614] | +169.2% | 400 of 400 |
| B load | per-knob, remembering, servers believed 0.5x as fast | 0.4347 | +0.1208 | [+0.1135, +0.1283] | +27.8% | 385 of 400 |
| B load | per-knob, remembering, servers believed 0.75x as fast | 0.4347 | +0.0074 | [+0.0026, +0.0122] | +1.7% | 232 of 400 |
| B load | per-knob, remembering, servers believed 1.25x as fast | 0.4347 | +0.1723 | [+0.1597, +0.1851] | +39.6% | 374 of 400 |
| B load | per-knob, remembering, servers believed 1.5x as fast | 0.4347 | +0.5045 | [+0.4834, +0.5260] | +116.1% | 399 of 400 |
| B load | per-knob, remembering, servers believed 2x as fast | 0.4347 | +0.7274 | [+0.7017, +0.7534] | +167.3% | 400 of 400 |

Every controller against `joint, remembering`:

| setting | arm | J(joint, remembering) | J(arm) − J(joint, remembering) | 95% CI | in % | arm worse |
|---|---|---:|---:|---|---:|---:|
| B own | joint | 0.1897 | +0.0008 | [+0.0003, +0.0014] | +0.4% | 73 of 400 |
| B own | per-knob | 0.1897 | +0.0010 | [+0.0005, +0.0017] | +0.5% | 63 of 400 |
| B own | one knob at a time | 0.1897 | +0.0008 | [+0.0002, +0.0014] | +0.4% | 57 of 400 |
| B own | independent layers | 0.1897 | +0.0006 | [+0.0003, +0.0009] | +0.3% | 384 of 400 |
| B own | rules | 0.1897 | +0.0011 | [+0.0007, +0.0014] | +0.6% | 286 of 400 |
| B own | per-knob, remembering | 0.1897 | -0.0000 | [-0.0001, +0.0001] | -0.0% | 21 of 400 |
| B own | one knob at a time, remembering | 0.1897 | -0.0000 | [-0.0001, +0.0001] | -0.0% | 40 of 400 |
| B load | joint | 0.4043 | +0.1657 | [+0.1559, +0.1758] | +41.0% | 397 of 400 |
| B load | per-knob | 0.4043 | +0.2854 | [+0.2699, +0.3007] | +70.6% | 398 of 400 |
| B load | one knob at a time | 0.4043 | +0.1331 | [+0.1246, +0.1421] | +32.9% | 397 of 400 |
| B load | independent layers | 0.4043 | +0.0335 | [+0.0304, +0.0367] | +8.3% | 386 of 400 |
| B load | rules | 0.4043 | +0.0937 | [+0.0878, +0.0998] | +23.2% | 394 of 400 |
| B load | per-knob, remembering | 0.4043 | +0.0027 | [+0.0009, +0.0046] | +0.7% | 264 of 400 |
| B load | one knob at a time, remembering | 0.4043 | -0.0006 | [-0.0015, +0.0003] | -0.1% | 195 of 400 |
| B load | joint, remembering, servers believed 0.5x as fast | 0.4043 | +0.1396 | [+0.1330, +0.1466] | +34.5% | 398 of 400 |
| B load | joint, remembering, servers believed 0.75x as fast | 0.4043 | +0.0325 | [+0.0304, +0.0346] | +8.0% | 380 of 400 |
| B load | joint, remembering, servers believed 1.25x as fast | 0.4043 | +0.2153 | [+0.2021, +0.2290] | +53.2% | 398 of 400 |
| B load | joint, remembering, servers believed 1.5x as fast | 0.4043 | +0.5476 | [+0.5254, +0.5702] | +135.4% | 400 of 400 |
| B load | joint, remembering, servers believed 2x as fast | 0.4043 | +0.7659 | [+0.7393, +0.7922] | +189.4% | 400 of 400 |
| B load | per-knob, remembering, servers believed 0.5x as fast | 0.4043 | +0.1512 | [+0.1440, +0.1585] | +37.4% | 398 of 400 |
| B load | per-knob, remembering, servers believed 0.75x as fast | 0.4043 | +0.0378 | [+0.0349, +0.0408] | +9.3% | 379 of 400 |
| B load | per-knob, remembering, servers believed 1.25x as fast | 0.4043 | +0.2027 | [+0.1900, +0.2157] | +50.1% | 395 of 400 |
| B load | per-knob, remembering, servers believed 1.5x as fast | 0.4043 | +0.5348 | [+0.5131, +0.5573] | +132.3% | 400 of 400 |
| B load | per-knob, remembering, servers believed 2x as fast | 0.4043 | +0.7577 | [+0.7313, +0.7840] | +187.4% | 400 of 400 |
