# Notes on H12's campaign

`PROTOCOL_QUEUE.md` never changes, because the campaign's seeds are made from its bytes. What has to be said later
about the campaign stands here. The verdicts are in `queue/SCORE.md`; nothing here changes one.

## 2027-01-02: how it ran

| UTC | step |
|---|---|
| 1 January, 16:01 to 23:11 | the first three tuning rounds on GitHub's machines (runs 53162753953, 53196577164, 53203516934, 53211153997) |
| 21:40 to 22:18 | beside them a rehearsal of the registered way through, on two workloads of a made-up seed (run 53203708614); it gives no result |
| 23:12 to 2 January, 01:12 | the fourth and the fifth round (runs 53214570399, 53221365320) |
| 01:14 to 01:32 | the tuned planners on WP9's held-out workloads (run 53228052643, commit e6b651c), 3,600 runs, none failed |
| 01:39 | the protocol public on GitHub, on the branch `wip/checks`, where the repository's checks ran on it; its bytes have not changed since |
| 01:56:49 | T0: the later of the protocol's two time stamps (`queue_stamps/`) |
| 02:07:36 | the protocol, committed as 1920baf, on the public branch `research-v2`, after the checks had passed |
| 02:26:51 | drand round 35,351,149 due, the first at least half an hour after T0 |
| 02:27:06 | the round fetched from two relays, which agreed; `QUEUE_DRAW.json` written, once |
| 02:27:30 | the campaign started on GitHub's machines at commit f5d3b3b (run 53235801094), in forty parts |
| 03:29 | the parts put together: 12,000 runs, none failed |
| 03:30:27 | the runs committed as b15a988, not yet scored, and public on `wip/checks` at 03:30:33 |
| 03:30:38 | `queue_score.py` started on the author's laptop, once; it ended at 03:35:50 |

The protocol says that it is on `research-v2` from its commit on. It was public from 01:39 on the other branch, and on
`research-v2` from 02:07:36, 19 minutes before the round was due.

The slowest part of the first tuning round was also started in eight pieces (run 53195581818), in case GitHub would stop
it. It came in by itself, and the pieces were stopped and not used.

## Beside the trial round

The trial round ran on WP9's 120 held-out workloads, which earlier experiments had used (`queue/explored/`). H12 has 400
new ones. Each cell is what the first planner costs more than the second, in %, with the bootstrap interval of 95%. No
difference moved by more than 2.8 points. One move brought a claim nearer to its limit: at 4 times the demand the sight
is worth 8.1% and not 5.8%, where H12c allows 10%.

| J of | over | what differs | round | load 1 | load 2 | load 4 | load 8 | load 16 |
|---|---|---|---|---:|---:|---:|---:|---:|
| ahead | sees | not told the queue, the plant's law | trial | +0.3 [+0.1, +0.7] | +1.1 [+0.5, +1.9] | +5.8 [+4.5, +7.3] | +13.2 [+11.0, +15.6] | +16.7 [+14.5, +19.1] |
|  |  |  | **H12** | +0.2 [+0.0, +0.3] | +1.6 [+1.0, +2.5] | +8.1 [+6.9, +9.3] | +13.9 [+12.8, +15.2] | +17.5 [+16.3, +18.6] |
| unseen | told | not told the queue, the registered law | trial | +0.7 [+0.2, +1.4] | +0.5 [-0.1, +1.2] | +4.7 [+3.7, +5.8] | +10.2 [+8.4, +12.2] | +19.9 [+16.5, +23.5] |
|  |  |  | **H12** | +0.5 [+0.1, +1.1] | +1.2 [+0.5, +2.0] | +5.9 [+4.9, +6.9] | +9.6 [+8.7, +10.5] | +22.7 [+20.6, +24.7] |
| told | sees | the registered law, told the queue | trial | -0.1 [-0.4, +0.1] | -0.0 [-0.6, +0.6] | +0.3 [-0.4, +0.9] | +1.5 [-0.1, +3.0] | +3.0 [+2.1, +3.9] |
|  |  |  | **H12** | +0.1 [-0.1, +0.2] | -0.2 [-0.6, +0.1] | +0.5 [+0.1, +0.9] | +2.9 [+2.1, +3.8] | +3.7 [+3.1, +4.2] |
| unseen | ahead | the registered law, not told the queue | trial | +0.3 [+0.0, +0.6] | -0.6 [-1.3, -0.1] | -0.8 [-2.2, +0.5] | -1.2 [-3.0, +0.5] | +5.8 [+3.0, +8.7] |
|  |  |  | **H12** | +0.5 [+0.1, +0.9] | -0.7 [-1.0, -0.4] | -1.5 [-2.5, -0.5] | -1.0 [-1.9, -0.1] | +8.3 [+6.7, +9.8] |
| ahead | told | the plant's law without the queue, over the queue with the registered law | trial | +0.4 [+0.0, +1.0] | +1.2 [+0.4, +2.1] | +5.5 [+4.2, +7.0] | +11.6 [+9.2, +14.1] | +13.3 [+11.3, +15.5] |
|  |  |  | **H12** | +0.1 [-0.1, +0.3] | +1.9 [+1.1, +2.8] | +7.5 [+6.5, +8.6] | +10.7 [+9.6, +11.8] | +13.3 [+12.2, +14.4] |
| fresh | ahead | not carrying on what a step leaves to the next | trial | +0.1 [-0.0, +0.2] | +1.8 [+0.9, +2.9] | +19.9 [+12.8, +27.4] | +30.6 [+25.6, +36.2] | +29.3 [+26.6, +32.0] |
|  |  |  | **H12** | +0.2 [+0.1, +0.4] | +2.9 [+2.0, +4.0] | +19.4 [+15.8, +23.3] | +27.9 [+25.3, +30.5] | +28.5 [+27.0, +30.1] |
| best fixed plan | sees | never moving | trial | -0.7 [-1.4, -0.2] | -0.0 [-1.2, +1.0] | +3.3 [+1.3, +5.1] | +5.7 [+3.6, +7.8] | +7.4 [+5.5, +9.4] |
|  |  |  | **H12** | -0.6 [-1.0, -0.2] | -1.2 [-2.4, -0.3] | +1.8 [+0.8, +2.8] | +6.3 [+5.3, +7.4] | +8.0 [+7.0, +8.9] |

## How H11 fits in

On real servers (H11) the sight of the queue would have changed 0.5% of the decisions (`testbed/h11_recount/SIGHT.md`),
and the planner without it cost 0.5% more [-2.3, +3.3]. The load here that comes nearest to this is 2 times WP9's own
demand. There the sight would change 0.3 to 0.4% of the plans, and the planner without it costs 1.6% more [+1.0, +2.5].
That lies inside H11's interval. So the two do not contradict each other, and a loss of this size could not have been
seen in H11. H11's twin, a simulation of this plant's kind, had 1.0% of the decisions and a loss of 7.2%. At 4 times the
demand the plant here has 1.2 to 1.3% and 8.1%.

## Beside the claims (no test)

- **A planner that is not told the queue never beats the best plan that never moves.** `unseen`, `fresh` and `ahead`
  have a higher mean J than the best fixed plan in hindsight at all five loads. The two planners that are told have a
  lower one from 4 times the demand on. Only the two sums of H12g, at 16 times, are tested.
- **Under load the loss is not a matter of a few workloads.** From WP9's own demand to 16 times it, `ahead` has a higher
  J than `sees` on 35, 139, 377, 391 and 398 of the 400 workloads.
- **A few plans make a large loss.** At 4 times the demand the sight would change 1.2% of the plans of `ahead`, and
  `ahead` loses 8.1%. So a small share of changed decisions does not by itself show that the sight is worth nothing.
- **Within a load that share says little.** At 16 times the demand the workloads in which more plans would change are
  hardly those that lose more (rank correlation +0.13).

## What a reader could take from it wrongly

- **These are not a live service's numbers.** At which load the loss begins is this plant's. H11's twin expected 7.2%
  where the live service showed 0.5%.
- **The 41% that H10 found is not the price of forgetting.** H10's planner that forgets had no headroom to tune. With
  one, the same planner (`told`) costs 3.7% more than the one that sees, and it is told the queue all the same. Quote
  H10a only with this beside it.
- **H12b does not say that the planners are equal where there is little to do.** It says that none is 2% away from the
  one that sees. At that load the best fixed plan costs less than each of them.
- **The law is not worthless.** With the queue in sight, the registered law costs 2.9% more at 8 times the demand and
  3.7% more at 16 times. Without it, the registered law is no worse than the plant's at 2, 4 and 8 times the demand, and
  8.3% worse at 16 times.
- **The planners are told the line exactly and at once.** A count that is late or wrong was not tested.
- **Every planner was tuned for the load that it then met.** The factor that makes up for a wrong law was chosen load by
  load (`queue_design.json`). A planner that meets another load than it was tuned for was not tested.
- **The test is not blind.** The claims were written down before the trial round, but H12d's limit was made stricter
  after it, and the planners, the loads and the line of reference were chosen after H10 and its check. Only the
  workloads and their demand were new.
- **Nothing here is a measurement.** The plant serves by the form that met WP11c's target on the laptop's testbed. On 2
  January this form also met the GPU test's targets on two T4 cards: it missed the measured attainment by a median 2.1%,
  with a rank correlation of +0.99 (`testbed/gpu/GPU_VALIDATION.md`).
- **A replica of this plant is slower than such a card while it is partly full.** In the GPU test the form had the speed
  measured at every number of requests in service. This plant has a power law between a lone request and a full replica.
  With it the plant's own program misses the same cells by a median 17.1%, and it never promises too much
  (`testbed/validation_recount/PLANTS.md`, made after that test's score, no test itself). So more requests are late here
  than on such cards at the same load.

## The score computed a second time

`test_queue_record.py`, written before the draw from the protocol's text, works out the draw, the coverage, the seven
claims and Holm's correction again and compares them with `queue/SCORE.md`. It runs with the other tests on every push,
as does `test_queue_notes.py`, which holds the numbers on this page against the runs and the two reports.
