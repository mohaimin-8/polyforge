# H10 with every request followed by itself

Written by `research/registration/request_check.py`. The protocol is `research/registration/CHECK_REQUESTS.md`; the runs are in `requests/runs.csv.gz`. 8,000 runs, 0 failed.

**9 of the 10 claims come out as in H10**, all but H10c.

## Tests

H10's tests as they are: one-sided t tests over the workloads, Holm's correction over the 10, alpha 0.05.

| # | setting | claim | tested, per workload | workloads | left out | mean | 95% CI | p | Holm p | supported |
|---|---|---|---|---:|---:|---:|---|---:|---:|---|
| **H10a** | `B load` | with work for the replicas, each of the three searches costs more with the model that forgets than with the one that remembers | J(one knob at a time) − 1.02 J(one knob at a time, remembering) | 400 | 0 | +0.1235 | [+0.1148, +0.1322] | 5.3e-96 | 4.3e-95 | yes |
| **H10b** | `B load` | there, with the model that forgets, per-knob search is more than 2% worse than joint search | J(per-knob) − 1.02 J(joint) | 400 | 0 | +0.1109 | [+0.0997, +0.1221] | 4.3e-60 | 3e-59 | yes |
| **H10c** | `B load` | there, with the model that remembers, per-knob search is within 2% of joint search | 1.02 J(joint, remembering) − J(per-knob, remembering) | 400 | 0 | -0.0046 | [-0.0073, -0.0019] | 1 | 1 | no |
| **H10d** | `B load` | there, with the model that remembers, one knob at a time is within 2% of joint search | 1.02 J(joint, remembering) − J(one knob at a time, remembering) | 400 | 0 | +0.0061 | [+0.0051, +0.0070] | 1.1e-31 | 4.5e-31 | yes |
| **H10e** | `B load` | there, the layers and the rules are more than 2% worse than joint search with the model that remembers | J(independent layers) − 1.02 J(joint, remembering) | 400 | 0 | +0.0192 | [+0.0164, +0.0220] | 1.7e-34 | 9.9e-34 | yes |
| **H10f** | `B load` | there, joint search with the model that remembers costs less than the best fixed plan in hindsight | J(best fixed plan) − J(joint, remembering) | 400 | 0 | +0.0285 | [+0.0242, +0.0329] | 1.8e-32 | 8.9e-32 | yes |
| **H10g** | `B own` | at WP9's own demand, every other controller is within 2% of joint search | J(one knob at a time, remembering) − 0.98 J(joint) | 400 | 0 | +0.0029 | [+0.0023, +0.0035] | 7e-21 | 2.1e-20 | yes |
| **H10h** | `B own` | at WP9's own demand, every controller is worse than the best fixed plan in hindsight | J(one knob at a time, remembering) − J(best fixed plan) | 400 | 0 | +0.0009 | [+0.0001, +0.0017] | 0.014 | 0.028 | yes |
| **H10i** | `B load` | with work for the replicas, joint search with a model that remembers and takes the servers for 25% slower than they are still costs less than with the model that forgets, by more than 2% | J(joint) − 1.02 J(joint, remembering, servers believed 0.75x as fast) | 400 | 0 | +0.1260 | [+0.1172, +0.1349] | 2.5e-96 | 2.3e-95 | yes |
| **H10j** | `B load` | there, when it takes them for 25% faster, it costs more than the best fixed plan in hindsight | J(joint, remembering, servers believed 1.25x as fast) − J(best fixed plan) | 400 | 0 | +0.1809 | [+0.1686, +0.1933] | 1.4e-99 | 1.4e-98 | yes |

## Both plants (no test)

| setting | arm | mean J, step law (H10) | mean J, every request | difference | rank correlation of J over the workloads |
|---|---|---:|---:|---:|---:|
| B own | joint | 0.1906 | 0.1911 | +0.3% | +0.973 |
| B own | per-knob | 0.1908 | 0.1913 | +0.3% | +0.975 |
| B own | one knob at a time | 0.1905 | 0.1911 | +0.3% | +0.973 |
| B own | independent layers | 0.1903 | 0.1907 | +0.2% | +0.974 |
| B own | rules | 0.1908 | 0.1912 | +0.2% | +0.975 |
| B own | joint, remembering | 0.1897 | 0.1902 | +0.2% | +0.973 |
| B own | per-knob, remembering | 0.1897 | 0.1902 | +0.3% | +0.974 |
| B own | one knob at a time, remembering | 0.1897 | 0.1901 | +0.2% | +0.974 |
| B own | best fixed plan | 0.1890 | 0.1892 | +0.1% | +0.971 |
| B load | joint | 0.5700 | 0.5702 | +0.0% | +0.999 |
| B load | per-knob | 0.6897 | 0.6925 | +0.4% | +0.993 |
| B load | one knob at a time | 0.5374 | 0.5380 | +0.1% | +0.999 |
| B load | independent layers | 0.4378 | 0.4317 | -1.4% | +0.995 |
| B load | rules | 0.4980 | 0.4984 | +0.1% | +0.999 |
| B load | joint, remembering | 0.4043 | 0.4044 | +0.0% | +0.994 |
| B load | per-knob, remembering | 0.4071 | 0.4171 | +2.5% | +0.988 |
| B load | one knob at a time, remembering | 0.4037 | 0.4064 | +0.7% | +0.996 |
| B load | joint, remembering, servers believed 0.75x as fast | 0.4368 | 0.4355 | -0.3% | +0.997 |
| B load | joint, remembering, servers believed 1.25x as fast | 0.6196 | 0.6139 | -0.9% | +0.972 |
| B load | best fixed plan | 0.4347 | 0.4329 | -0.4% | +0.999 |
