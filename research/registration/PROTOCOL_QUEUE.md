# PROTOCOL_QUEUE: what a planner loses that does not see the waiting requests (H12)

**Status:** registered on 2 January 2027, before any run of this campaign, by two public time stamps on this file's
SHA-256 (`queue_stamps/`, checked by `timestamps.py`). T0 is the later of the two. The file is on the public
branch `research-v2` from its commit on. The workloads and their demand come from a public random round that is
due half an hour after T0 (section 3), so nobody could know a single workload when this text was public. Frozen
with it: the runner `queue_campaign.py`, the scorer `queue_score.py`, the design `queue_design.json` and the draw
`small_draw.py`, all beside this file; in `research/plant2/`, the planners `queue_sight.py`, the plant
`request_plant.py` and the fixed plans `request_fixed.py`; and what they take from `memory_campaign.py`,
`memory_score.py`, `load_campaign.py`, `load_score.py`, `wp14_campaign.py`, `wp14_score.py`, `research/plant2/`,
`research/comparators/`, `research/theory/clairvoyant.py` and `research/analysis/`. **This file never changes
again**, not even by a note at its end, because the seeds are made from its bytes; anything to be said later goes
into `QUEUE_NOTES.md`.

## 1. Why

Two results of this programme seem to contradict each other.

- **H10, simulated** (`PROTOCOL_MEMORY.md`): under load a planner that remembers what is waiting costs 29% less than
  one that forgets. Its check (`CHECK_REQUESTS.md`) found the same with every request followed by itself.
- **H11, live** (`testbed/h11/PROTOCOL_H11.md`): a planner that does not see the waiting requests cost 0.5% more than
  one that does, with a 95% interval from 2.3% less to 3.3% more. The claim that it costs more was not supported.

They did not ask the same question. H10's planners differ in two things. Those that forget are told the queue, as if
it were demand that came again, and they work out lateness by another law than the plant's. And none of H10's
planners could plan for more or less than the demand it expects, as H11's could. So H10 does not say what a planner
loses that is only not told the queue. That is the common case: of 30 published planners in
`research/LITERATURE_QUEUE.md`, 20 size for what arrives and do not count what waits.

H11's records say why nothing was lost there: the sight of the queue would have changed 0.5% of the decisions
(`testbed/h11_recount/SIGHT.md`), because there was seldom a line, and it was mostly gone before the next decision.
So the answer may depend on how much work the replicas have. This campaign asks for it at five loads, with planners
that differ in one thing at a time and that all have such a factor to tune.

## 2. Design

**Plant.** The one of H10's check (`request_plant.py`, described in `CHECK_REQUESTS.md`, section 2): plant B, its
self-hosted pools, prices, budgets, quality and the objective J, with every request followed by itself. The form by
which it serves met WP11c's target on the laptop's testbed (a median error of 2.5%); whether it holds on graphics
cards is the question of `testbed/gpu/PROTOCOL_GPU.md`. What that test says goes with every sentence about this
campaign.

**Loads.** WP9's own demand, for which one replica per tenant is mostly enough, and 2, 4, 8 and 16 times as many
requests. H10 had the first and the last.

**Arms.** Five planners (`research/plant2/queue_sight.py`) and a line of reference, at every load. The five are WP9's
joint search, with its objective, forecast, moves, search and budget. They differ in the law by which they work out how
late a candidate's requests would be, and in what they are told of the requests that wait:

| arm | law | is told | a candidate is judged by |
|---|---|---|---|
| `unseen` | the registered model's | nothing | the forecast of the demand, every step by itself |
| `told` | the registered model's | the queue | a forecast made of demand and queue, as if the queue came again, every step by itself |
| `fresh` | the plant's | nothing | the forecast of the demand, every step by itself and from an empty line |
| `ahead` | the plant's | nothing | the steps ahead in one go, from an empty line: what one leaves, the next has |
| `sees` | the plant's | the queue | the steps ahead in one go, from the line as it stands |

`ahead` and `sees` differ in the sight of the queue alone. "The plant's law" is H10's step form, which leaves chance
out; the plant here does not. So no planner has the plant's own model to the letter.

Every planner has a **headroom**: the times the expected demand for which it works out the lateness. Above 1 it is a
margin, below 1 a discount, which a planner needs whose law makes things out to be worse than they are. Its money is
that of the expected demand itself. It is tuned with the rest. With a headroom of 1, `told` is H10's joint search and
`sees` H10's joint search that remembers, bit for bit.

`unseen`, `told`, `ahead` and `sees` are the four ways to pair a law with the sight of the queue. So what the sight is
worth can be read with either law, and what the law is worth with and without the sight.

The line of reference is the best fixed plan in hindsight of H10's check (`request_fixed.py`). No controller has its
knowledge.

**Tuning.** Every planner was tuned at every load with the same effort, in five rounds on 60 of WP9's tuning workloads.
The lowest mean J is chosen, and what stood before a round is kept if the round finds none lower. All 183,000 runs are
in `queue/`, and `test_queue_choices.py` derives the choices from them. `queue/TUNING.md` says what each round gained.

1. WP9's rule: 64 configurations, the same ones for all five, with a headroom between 0.7 and 4 (`queue_tuning.py`).
2. Two planners chose a headroom near the lower end of that range, and one near the upper. So every choice ran again
   with twelve headrooms from 0.25 to 8 (`queue_refine.py`). No best one lies at an end of these.
3. The rest of a configuration had been chosen for the headroom it then had. So 64 new ones were drawn for every planner
   at every load, with a headroom within a factor of 1.5 of the better one. Each ran on 15 of the workloads, the best
   eight on the other 45 as well (`queue_zoom.py`).
4. Some of the better headrooms lay near an end of that factor. So every choice ran again with twelve headrooms from
   half its own to twice its own (`queue_settle.py`). This took 5.5% from `fresh` at 16 times the demand, which then
   stood at the end of what it had tried, and less than 0.7% from every other.
5. So the same round was made once more for everybody. It found no better headroom for any planner at any load.

`queue/settled-5.json` holds the choices, and `queue_design.json` the arms made of them.

**Workloads.** 400 new ones from WP8's population process, eight tenants and 120 steps each, named pop4000 to
pop4399. Every arm meets the same requests of a workload at the same load: 5 loads, 6 arms, 12,000 runs.

## 3. Seeds

D is the SHA-256 of this file's bytes. The round is the first of drand's quicknet chain due at or after T0 + 30
minutes, fetched from two relays that must agree, its randomness checked against its signature. The master seed is
SHA-256(D || randomness). From it the workloads and their demand follow as in H9 (`PROTOCOL_LOAD.md`, section 3).
There is no other round and no second draw. The draw is written once, to `QUEUE_DRAW.json`; the runner and the scorer
refuse a draw that does not follow by these rules, and the scorer refuses runs that are not exactly the ones the draw
and the design ask for.

## 4. Tests

J is WP9's objective; lower is better. Every sum below is computed per workload, and its mean over the workloads has to
be above zero: a one-sided t test. A claim with several sums needs all of them, and its p is the largest of theirs.
Holm's correction goes over the seven claims, at 0.05 for all together.

| # | load | claim | sums that have to be above zero |
|---|---|---|---|
| **H12a** | 16 | a planner that is not told the queue costs more than the one with the same law that is, by more than 10%, whichever of the two laws that is | J(ahead) − 1.1 J(sees); J(unseen) − 1.1 J(told) |
| **H12b** | 1 | where one replica is mostly enough, none of the other four planners differs from the one that sees by more than 2% | eight sums, two for each planner: 1.02 J(sees) − J(planner); J(planner) − 0.98 J(sees) |
| **H12c** | 4 | in between the sight is worth less: with the plant's law, more than 2% and less than 10% | J(ahead) − 1.02 J(sees); 1.1 J(sees) − J(ahead) |
| **H12d** | 4, 8, 16 | told the queue and with a tuned headroom, the planner with the registered law costs less than 5% more than the one with the plant's law | 1.05 J(sees) − J(told), at each of the three |
| **H12e** | 4, 8, 16 | the sight is worth more than the law: a planner that is told the queue and has the registered law costs less than one that has the plant's law and is not told | J(ahead) − J(told), at each of the three |
| **H12f** | 16 | not carrying on what one step ahead leaves to the next costs more than not being told the queue | J(fresh) − 2 J(ahead) + J(sees) |
| **H12g** | 16 | the planner that sees costs less than the best fixed plan in hindsight, and the one that is not told costs more | J(fixed) − J(sees); J(ahead) − J(fixed) |

**What the same tests say on runs seen before.** After the last tuning round, the tuned planners and the fixed plans ran
on WP9's 120 held-out workloads, with WP9's own demand (`queue/explored/`). Nothing was tuned on these workloads, but
earlier experiments have used them, so these runs can suggest, not confirm. The seven claims were written down before
them (`queue_design.json` at commit e6b651c), with one difference: H12d's limit was 10% then, and was made stricter
after them. All seven are supported there. At 16 times the demand, not being told the queue costs 16.7% with the
plant's law and 19.9% with the registered one, and the registered law costs the planner that is told 3.0%. If the new
workloads are like these, every claim has a power above 0.99 at Holm's strictest threshold.

**Readings without a test** (`queue_score.py` writes them under the tests): the mean J of every arm at every load; what
each difference between two planners costs, load by load, with WP9's bootstrap intervals; the headrooms; how often
something waits, tenants are turned away and several replicas run; the share of the plans that the sight of the queue
would change, which is the figure to hold beside H11's 0.5%; and whether the workloads in which it changes more plans
are those that lose more.

## 5. Meaning, fixed now

- **H12a holds:** on this plant, under load, not being told the queue costs a planner more than a tenth, whether its law
  is right or not, and although it has a headroom to tune. **If it fails**, the sight of the queue is not what makes the
  gain that H10 measured, and the paper says so.
- **H12b and H12c hold, with H12a:** H10 and H11 do not contradict each other. What the sight is worth goes with the
  load: nothing that matters where there is seldom a line, and more the more there is to do. **If one of them fails**,
  the loads are reported with their sizes and nothing is said about growth.
- **H12d holds:** to a planner that is told the queue and has one factor to tune, a wrong law costs less than a
  twentieth. So most of the 41% that H10's planner that forgets lost under load came from a law that nothing could
  correct, not from forgetting. H10a is then quoted with this beside it. **If it fails**, the law matters also to a
  planner that tunes its headroom.
- **H12e holds:** whoever can have one of the two tells the planner the queue before improving its law, at the loads
  tested. **If it fails**, no order between the two is stated.
- **H12f holds:** the larger part of what a planner loses that takes every interval by itself can be had back without
  measuring anything: its model has to carry on what an interval leaves. **If it fails**, the measurement is worth at
  least as much as the better model.
- **H12g holds:** under load it is the sight of the queue that makes planning worth more than the best plan that never
  moves.
- **No earlier verdict changes.** H10 and its check, and H11, stay as they were scored.
- **What this cannot show:** the size of an effect in a live service. H11's twin, which is of this plant's kind,
  expected a loss of 7.2% where the live service showed 0.5%: its lines were longer and came more often. So the loads at
  which the loss begins are this plant's. Nor does it show what other planners lose that size for what arrives, such as
  rules that react, or what a planner loses whose count of the queue is late or wrong.

## 6. Rules

- No load, arm, configuration, test or scorer changes after the draw.
- The campaign runs once, in forty parts on GitHub's machines (`.github/workflows/queue.yml`). A part writes its runs
  when all of them are done. One that the service stops before that is started again unchanged; its runs are the same,
  because their seeds are. The parts are put together when each has ended, every run there exactly once, and nothing is
  scored before.
- A run that raises is recorded with its error and not run again. Its workload leaves the tests that need it and is
  counted.
- Every test is reported in the paper as scored, whichever way it goes. Nothing is run again, widened or scored under
  another rule; a defect found later is answered by a new registration beside this record.
- A second count, written before the draw from this text alone (`test_queue_record.py`), works out the draw, the
  coverage and every verdict again.
