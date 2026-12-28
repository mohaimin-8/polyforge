# Notes on H10's campaign

`PROTOCOL_MEMORY.md` never changes, because the campaign's seeds are made from its bytes. What has to be
said later about the campaign stands here. The verdicts are in `memory/SCORE.md`; nothing here changes one.

## 2026-12-27: how it ran

| UTC | step |
|---|---|
| 17:04:58 | T0: the later of the protocol's two time stamps (`memory_stamps/`), at commit cbf267a |
| 17:35:00 | drand round 35,196,512 due, the first at least half an hour after T0 |
| 17:35:15 | the round fetched from two relays, which agreed; `MEMORY_DRAW.json` written, once |
| 17:49:54 | the campaign started on GitHub's machines at commit 79741dd (run 52147738096), in twenty parts |
| 18:33:23 | the parts put together: 11,200 runs, none failed |
| 18:39:35 | the runs committed as d8179f4, not yet scored |
| 18:50:15 | `memory_score.py` started on the author's laptop, whose clock was held at 1.2 GHz for WP11c's runs |
| 19:06:56 | stopped there: it was still drawing the workloads again, and had printed and written nothing |
| 19:07:22 | `memory_score.py` started on a GitHub machine, on the files of d8179f4 (run 52157235351) |
| 19:10:33 | ended: `memory/SCORE.md` as it stands here |

## What a reader could take from it wrongly

- **H10h is a small effect.** At WP9's own demand the controllers cost 0.4% to 1.0% more than the best fixed
  plan. The weakest of the eight sums has a two-sided 95% interval that touches zero, [-0.0001, +0.0016]; the
  registered test is one-sided. Each controller was worse on 379 to 392 of the 400 workloads.
- **"Within 2%" is not "the same".** With the model that remembers, per-knob search still costs 0.7% more than
  joint search under load, [+0.2%, +1.1%] by the bootstrap. H10c says that this is less than 2%.
- **The planners with memory are told what they need.** They get the plant's own model, the step's demand and
  the line. H10i and H10j vary one of these, the servers' speed. A planner that learns its model while it runs
  was not tested.
- **The index says little about the loss.** Under load the decisions of joint search with memory had an
  interaction index of 80% of the objective and lost 0.26% by one step of separate search.
- **The test is not blind.** The arms, their configurations and the claims were chosen after a look at the
  exploratory runs (`memory/explored/`). Only the workloads and their demand were new.
- **Nothing here is a measurement.** The plant is a simulation. How close its way of serving comes to a real
  server is WP11c's question (`testbed/validation/PROTOCOL_V3.md`). Its answer is in the next section.

## 2026-12-28: WP11c's verdict on the plant's way of serving

Section 2 of the protocol says that this verdict goes with every sentence about the campaign. WP11c was scored on
28 December at 12:13 UTC (`testbed/validation/VALIDATION_V3.md`):

- **The law that this plant uses, `steps`, is not validated there.** It missed the measured attainment by a median
  33.8%, where 25% was allowed. It promised too much: 0.15 more on average. It ranked the cells well (+0.95).
- **The form that follows every request, `batches`, met both targets** (2.5%, +1.00). Both forms remember the
  waiting requests. `steps` leaves chance out, and a pod of that testbed gets about one request in a step. The
  protocol expected the miss for this reason.
- **What is still open:** whether `steps` holds for a server with hundreds of requests in a step, like a replica of
  this plant. In the rehearsal of the GPU test, which takes no part in that test, it missed by 13.8%. The test itself
  (`testbed/gpu/PROTOCOL_GPU.md`) gives it a verdict of its own. Until then H10's claims hold for a plant whose way of
  serving is not validated.

## The score computed a second time

`test_memory_record.py` computes the draw's rules, the demand seeds, the ten claims, their intervals and
p-values and Holm's correction from the protocol's text, without the runner, the scorer or the design file, and
compares them with `memory/SCORE.md`. It runs with the other tests on every push. Wilcoxon's signed-rank test on
the same sums supports the same ten claims.
