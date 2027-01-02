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
  serving is not validated. (The verdict came on 2 January 2027 and is given below.)

## 2027-01-01: every request followed by itself

`CHECK_REQUESTS.md` announced it: H10's 400 workloads, demands, arms and tests once more, on a plant that serves by the
form which met WP11c's target. The verdicts are in `requests/SCORE.md`.

| UTC | step |
|---|---|
| 2026-12-28 15:01 to 18:18 | parts 0 to 11 of the 50 on the author's laptop, which then lost its power again and again |
| 2027-01-01 15:36:55 to 15:54:08 | the other 38 parts on GitHub's machines (run 53159833737, commit d60d46b), by the same program |
| the same run | parts 0 and 11 a second time: all 320 runs are the laptop's to the last digit |
| 2027-01-01 15:56 | put together, 8,000 runs, none failed, and scored once |

- **Nine of the ten claims come out as in H10.** What a planner that remembers gains is the same: under load joint
  search costs 0.4044 with memory and 0.5702 without (H10: 0.4043 and 0.5700). So it does not come from the law that
  missed WP11c's target.
- **H10c does not stand.** With memory, per-knob search costs 3.1% more than joint search (0.4171 against 0.4044), and
  2% was the limit. The protocol had named this claim as the one to watch. So with memory the knobs may be decided one
  after the other (H10d, +0.5%), but not all at once by searches that do not know of each other. Every sentence about
  H10c goes with this one.

## What the planners that forget are told

Two things differ between H10's planners, and not one. The planners that forget do not ignore the queue: they are told
it, as demand that comes again. And they work out lateness by the registered model, while those that remember have the
plant's own law. So H10a does not say how much of the gain is the memory's, nor what a planner loses that never sees
the queue, as 20 of the 30 published ones in `research/LITERATURE_QUEUE.md`. None of H10's planners could keep a
headroom either. H11, live, found no gain for the sight of the queue between two planners that could
(`testbed/h11/main/H11.md`, H11d and H11h). H12 takes these apart (`research/plant2/queue_sight.py`).

**What H12 found (2027-01-02, `queue/SCORE.md`, all seven claims supported).** Its planners are H10's with a headroom
that was tuned with the rest. At 16 times the demand the planner that H10 calls the one that forgets then costs 3.7%
more than the one that remembers [+3.1, +4.2], and not 41%. So most of H10a's 41% came from a law that nothing could
correct. Not being told the queue at all is what costs: 17.5% between two planners with the plant's law, 22.7% between
two with the registered one. At WP9's own demand no planner is 2% away from the one that remembers. Every sentence about
H10a goes with this (`QUEUE_NOTES.md`).

## 2027-01-02: the GPU test's verdict on the plant's way of serving

By section 2 of the protocol this verdict, too, goes with every sentence about the campaign. The GPU test was scored on
2 January at 04:36 UTC (`testbed/gpu/GPU_VALIDATION.md`):

- **On two T4 cards the law that this plant uses, `steps`, met both targets.** It missed the measured attainment of 20
  cells by a median 16.9%, with a rank correlation of +0.99. A replica got 40 to 112 requests in a step there, a mean
  over each run, and served up to 64 at once. The law promised too much: 0.07 more on average.
- **Without its memory the same law failed** (52.9%). So on such cards a plant that forgets what waits is no evidence
  near a pool's capacity.
- **The test does not reach this plant's speeds.** The test's forms had the speed measured at every number of requests
  in service. The plant joins a lone request and a full replica by a power law, which makes a replica with 4 to 16
  requests in service 55% to 77% as fast as it was measured. With it H10's plant misses the same cells by a median 6.1%,
  and the plant of the check by 17.1%. Both stay inside the limits (`testbed/validation_recount/PLANTS.md`, made after
  the score, no test). In H10's plant the slow replicas and the missing chance work against each other.
- **So it depends on the server.** On the laptop's testbed, with about one request in a step, `steps` is not validated.
  On cards of the kind on which the plant's constants were measured, it is. The plant's small model was not on them.

## The score computed a second time

`test_memory_record.py` computes the draw's rules, the demand seeds, the ten claims, their intervals and
p-values and Holm's correction from the protocol's text, without the runner, the scorer or the design file, and
compares them with `memory/SCORE.md`. It runs with the other tests on every push. Wilcoxon's signed-rank test on
the same sums supports the same ten claims.
