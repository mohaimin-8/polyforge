# H9: searching the knobs apart where the replicas have work

Written by `research/registration/load_score.py` from `load/runs.csv.gz`. The protocol is `research/registration/PROTOCOL_LOAD.md`; this file only applies it.

Seeds: drand round 35,129,260, due 2026-12-25T09:32:24Z, the first at least half an hour after the protocol was public (2026-12-25T09:02:24Z, commit `695725d`). 3,000 runs, 0 failed.

## Tests

One-sided t tests over the workloads, Holm's correction over the 7, alpha 0.05. The claims are the protocol's.

| # | setting | claim | tested, per workload | workloads | left out | mean | 95% CI | p | Holm p | supported |
|---|---|---|---|---:|---:|---:|---|---:|---:|---|
| **H9a** | `B load` | per-knob search is more than 2% worse than joint search | J(per-knob) − 1.02 J(joint) | 300 | 0 | +0.0880 | [+0.0770, +0.0991] | 4.7e-41 | 2.3e-40 | yes |
| **H9b** | `B load` | one knob at a time gives back more than half of what per-knob search loses | J(per-knob) + J(joint) − 2 J(one knob at a time) | 300 | 0 | +0.0978 | [+0.0854, +0.1101] | 8.6e-41 | 3.4e-40 | yes |
| **H9c** | `B load` | one knob at a time is within 2% of joint search | 1.02 J(joint) − J(one knob at a time) | 300 | 0 | +0.0121 | [+0.0079, +0.0164] | 2.5e-08 | 2.5e-08 | yes |
| **H9d** | `B load` | per-knob search refuses tenants for longer than joint search | refused(per-knob) − refused(joint) | 300 | 0 | +0.0946 | [+0.0837, +0.1054] | 1.3e-46 | 9.2e-46 | yes |
| **H9e** | both | a price on lost answer quality takes away more than half of what per-knob search loses | `B load`: J(per-knob) − J(joint); `B load and quality`: −2 J(per-knob) + 2 J(joint) | 300 | 0 | +0.0562 | [+0.0402, +0.0723] | 1.5e-11 | 2.9e-11 | yes |
| **H9f** | `B load and quality` | with that price, per-knob search is still worse than joint search | J(per-knob) − J(joint) | 300 | 0 | +0.0231 | [+0.0177, +0.0286] | 1.6e-15 | 4.8e-15 | yes |
| **H9g** | `B load` | independent layers lose less than per-knob search | J(per-knob) − J(independent layers) | 300 | 0 | +0.1011 | [+0.0891, +0.1130] | 8.4e-45 | 5e-44 | yes |

## Readings (no test)

Over the 300 workloads in which no run failed. Every arm against joint control, by WP9's reading: its bootstrap intervals over the workloads.

| setting | arm | J(joint) | J(arm) − J(joint) | 95% CI | % of J(joint) | workloads: joint better / worse | cost | violations | unfairness | lost quality |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| B load | per-knob | 0.7237 | +0.1025 | [+0.0916, +0.1135] | +14.2% | 288 / 12 | -0.1077 | +0.1779 | +0.0323 | +0.0000 |
| B load | one knob at a time | 0.7237 | +0.0024 | [-0.0018, +0.0065] | +0.3% | 161 / 139 | -0.0065 | +0.0080 | +0.0008 | +0.0000 |
| B load | independent layers | 0.7237 | +0.0014 | [-0.0051, +0.0080] | +0.2% | 180 / 120 | +0.1271 | -0.1065 | -0.0192 | +0.0000 |
| B load | rules | 0.7237 | +0.0254 | [+0.0163, +0.0341] | +3.5% | 206 / 94 | +0.1377 | -0.0947 | -0.0176 | +0.0000 |
| B load and quality | per-knob | 1.1349 | +0.0231 | [+0.0178, +0.0287] | +2.0% | 205 / 95 | +0.0439 | -0.0422 | -0.0045 | +0.0260 |
| B load and quality | one knob at a time | 1.1349 | +0.0241 | [+0.0144, +0.0340] | +2.1% | 144 / 156 | +0.0150 | -0.0808 | -0.0067 | +0.0966 |
| B load and quality | independent layers | 1.1349 | +0.0115 | [+0.0053, +0.0177] | +1.0% | 166 / 134 | +0.0734 | -0.0994 | -0.0107 | +0.0481 |
| B load and quality | rules | 1.1349 | +0.0116 | [+0.0025, +0.0206] | +1.0% | 143 / 157 | +0.1237 | -0.1822 | -0.0236 | +0.0937 |

What the arms did with their knobs, in % of tenant-steps and of the intervals after a tenant's first:

| setting | arm | replicas | mid or large tier | refused | replicas move | cache moves | tier moves | two knobs move |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| B load | joint | 2.56 | 0.0% | 8.9% | 9.6% | 0.0% | 0.7% | 0.4% |
| B load | per-knob | 1.83 | 0.1% | 18.4% | 5.8% | 0.0% | 1.0% | 0.4% |
| B load | one knob at a time | 2.52 | 0.4% | 9.2% | 12.5% | 0.3% | 0.5% | 0.3% |
| B load | independent layers | 3.43 | 0.0% | 0.0% | 29.4% | 21.2% | 0.0% | 7.5% |
| B load | rules | 3.51 | 0.0% | 0.0% | 0.9% | 5.8% | 0.0% | 0.1% |
| B load and quality | joint | 2.66 | 29.9% | 0.0% | 10.1% | 0.0% | 5.5% | 1.6% |
| B load and quality | per-knob | 2.96 | 21.6% | 0.0% | 6.2% | 0.0% | 8.0% | 0.8% |
| B load and quality | one knob at a time | 2.76 | 11.2% | 7.7% | 14.2% | 0.0% | 3.4% | 0.5% |
| B load and quality | independent layers | 3.16 | 14.2% | 0.0% | 23.8% | 4.4% | 8.4% | 6.0% |
| B load and quality | rules | 3.51 | 0.0% | 0.0% | 0.9% | 5.8% | 0.0% | 0.1% |

The gain, apart for the workloads in which the other search refused tenants for longer than joint search did, and for the rest:

| setting | arm | workloads it refused for longer | J(arm) − J(joint) there | other workloads | J(arm) − J(joint) there |
|---|---|---:|---:|---:|---:|
| B load | per-knob | 243 | +0.1206 | 57 | +0.0253 |
| B load | one knob at a time | 103 | +0.0266 | 197 | -0.0103 |
| B load and quality | per-knob | 0 | — | 300 | +0.0231 |
| B load and quality | one knob at a time | 219 | +0.0484 | 81 | -0.0418 |

The interaction index of the joint planner's decisions, in % of the objective:

| setting | decisions | inside Theorem 1 | violations | index | one-step loss | decisions that lose |
|---|---:|---:|---:|---:|---:|---:|
| B load | 290,400 | 99.8% | 0 | 37.48% | 0.223% | 0.91% |
| B load and quality | 290,400 | 99.8% | 0 | 11.95% | 0.155% | 2.92% |
