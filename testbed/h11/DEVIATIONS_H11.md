# Notes on H11's campaign

`PROTOCOL_H11.md` is fixed by its time stamps and never changes. What has to be said later stands here. The verdicts
are in `main/H11.md`; nothing here changes one.

## How it ran

| UTC | step |
|---|---|
| 2026-12-28 09:02:41 | the campaign started on GitHub's machines at commit c7b52be (run 52262074039) |
| until 2026-12-29 04:18:55 | all 72 schedules ended with their seven runs, 504 runs in all |
| 2027-01-01 15:38 | the 72 records collected and scored once with `h11_score.py`, on the author's laptop |
| 2027-01-01 15:40 | counted a second time by `testbed/h11_recount/recount.py`: every ratio, p-value and verdict is the same |

There is no deviation from the protocol. Fourteen schedules got a machine with the other processor first
(Neoverse-V3); section 6's check gave it back within a minute, before any run, and the second machine had the right
one. No run was refused, none was made again, no schedule is missing. Nobody had looked at a result before all 72 were
there.

## What a reader could take from it wrongly

- **H11d is not supported, and that is no proof that the sight of the queue is worth nothing.** The difference is
  +0.5%, with a 95% interval from -2.3% to +3.3%. H11h says what can be said: here it is worth less than a tenth of the
  cost. The pilot had seen no effect either, and the protocol gave H11d a power of 8% in that case. Both planners had a
  headroom chosen for the demand's volatility, and the one without memory got more of it under the most volatile
  demand (1.5 against 1.25). H10's planners had none. Whether that is why H10's gain is so much larger is H12's question.
  The records say one thing already (`testbed/h11_recount/SIGHT.md`, made after the score): the sight of the queue
  would have changed 0.5% of these planners' live decisions. There is seldom a line, and it is mostly gone before the
  next decision.
- **H11g is about one knob whose settings are all well chosen.** KEDA's cores per pod, target and window were chosen
  in the twin for every volatility, on 48 made-up demands. It does not say that a KEDA with somebody's first settings does as well.
- **H11a is about two controllers with the same good model that do not know of each other.** The pair of autoscalers
  that can be installed today is H11e's, and it loses 12.0%.
- **The gain hangs on the demand.** By volatility, without a test: under the calmest demand two knobs apart cost 74.9%
  more than one decision, under the most volatile one 12.6%. There KEDA cost 10.8% less than the joint planner.
- **For the choice of an arm the twin is worth no more than a table.** It is right about the cost of a run (H11i), but
  the arm that it holds for the best on a schedule costs 4.5% more than the best one there. So does the arm that the
  averages of the other live schedules name.
- **The twin expects too much cost.** The live runs cost 5.1% less than it had said on average, and its contrasts for
  H11c and H11d came out smaller live (4.4% for 13.0%, 0.5% for 7.2%).
- **One service, one node.** Four cores, one kind of request that only needs the processor, 40 minutes a run.
