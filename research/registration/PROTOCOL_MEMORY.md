# PROTOCOL_MEMORY: programme 2's comparison on a plant that remembers (H10)

**Status:** registered 2026-12-27, before any run of this campaign, by two public time stamps on this
file's SHA-256 (`memory_stamps/`, checked by `timestamps.py`). T0 is the later of the two. The file is on
the public branch `research-v2` from its commit on. The workloads and their demand come from a public
random round that is due half an hour after T0 (section 3), so nobody could know a single workload when
this text was public. Frozen with it: the runner `memory_campaign.py`, the scorer `memory_score.py`, the
design `memory_design.json` and the draw `small_draw.py`, all beside this file; in `research/plant2/`, the
plant `memory_plant.py`, the planners `memory_planner.py` and the fixed plans `memory_fixed.py`; and what
they take from `load_campaign.py`, `load_score.py`, `wp14_campaign.py`, `wp14_score.py`,
`research/comparators/`, `research/theory/clairvoyant.py` and `research/analysis/`. **This file never
changes again**, not even by a note at its end, because the seeds are made from its bytes; anything to be
said later goes into `MEMORY_NOTES.md`.

## 1. Why

Programme 2 compares its controllers on a simulated plant that judges every 10 s step by itself: what a
busy step leaves waiting is forgotten when the step ends. A real server does not forget. That plant missed
its validation target on the testbed twice, with a median error of attainment of 65.4% (WP11) and 29.8%
(WP11b) against a target of 25%, and the breakdown of the errors named the missing memory as one cause.
So a reader may ask whether the comparison rests on the forgetting.

It could. A controller that falls behind pays here in the steps after it, too. Refusing a tenant lets its
line drain, which is worth something here and nothing there. And the best fixed plan, which WP9's
controllers never beat, holds spare capacity that memory may make more valuable, or less.

There is a second reason. WP9's planners look ahead with the plant's own model. On a plant that remembers,
that model is wrong, and a controller can lose by its model as well as by its search. The two have to be
told apart before anything is said about coordination.

This campaign repeats the comparison once, on new workloads, on a plant that remembers, with planners that
forget and with planners that remember.

## 2. Design

**Plant.** Plant B (self-hosted pools with measured constants) with the registered costs, budgets, quality
and planners. Only the service of the requests is new (`memory_plant.py`): the misses of a step arrive
evenly over it and wait in one line per tenant, first come, first served; a replica serves up to 64 at
once, `k` together at `k^theta` times the speed of one; a request waits until fewer than all slots are
ahead of it and is served at the speed of the crowd it finds, itself included; one that is not answered
after 120 s leaves. The latency of a lone request and the capacity of a full replica are the registered
plant's, so the two plants agree where nothing waits and where everything is full. A request is late by
the answer it really gets, also when that comes in a later step.

**How far this law is tested.** It is the step form, `steps`, of WP11c (`testbed/validation/PROTOCOL_V3.md`),
which leaves chance out. On the laptop's testbed a pod gets about one request in a step, chance is large,
and in WP11c's second rehearsal the form promised far too much: attainments of 0.70 to 0.93 where 0.20 to
0.60 were measured. It will probably miss its targets there. A replica of plant B serves up to 385 small
requests in a step. Whether the law holds for a server of that kind is to be asked in a test of its own, on
GPUs of the kind that the plant's constants were measured on; its protocol will be
`testbed/gpu/PROTOCOL_GPU.md`. What the two tests say goes with every sentence about this campaign.

| setting | requests |
|---|---|
| `B own` | WP9's own demand, for which one replica per tenant is mostly enough |
| `B load` | sixteen times as many, as in H9 (`PROTOCOL_LOAD.md`), where the replicas have work |

**Arms.** Nine in both settings, ten more in `B load`.

- *WP9's five:* joint search; per-knob search; one knob at a time, in rounds; three independent layers; and
  rules. They plan as before, on the registered model, from the step's demand and from what is waiting,
  counted as demand that came again.
- *The three searches with a model that remembers* (`memory_planner.py`). Objective, forecast, moves, search
  and budget are WP9's. One thing is new: how late a candidate's requests would be is worked out by the
  plant's own laws, from the tenant's line as it stands, with the candidate in force over the whole
  forecast. These planners are told the step's demand and the line, which a serving stack reports.
- *The same with a wrong belief,* in `B load`, for joint and per-knob search. No operator has the plant's own
  model. So the planner takes the servers for 0.5, 0.75, 1.25, 1.5 or 2 times as fast as they are. It sees
  the line as it is, and keeps the configuration of the arm with the right belief.
- *The best fixed plan in hindsight:* for every tenant the replicas, the cache and the tier that would have
  been best for the whole run, inside an equal share of the cluster, with the demand known
  (`memory_fixed.py`). No controller has that knowledge.

The eight controllers were tuned anew on this plant, in each setting, by WP9's own rule with WP9's own
budget: 64 configurations on 120 tuning workloads (`memory_tuning.py`, every run in `memory/tuning.csv.gz`).
`memory_design.json` holds the choices.

**Workloads.** 400 new ones from WP8's population process, eight tenants and 120 steps each. Every arm sees
the same demand of a workload: 28 arms, 11,200 runs.

## 3. Seeds

D is the SHA-256 of this file's bytes. The round is the first of drand's quicknet chain due at or after
T0 + 30 minutes, fetched from two relays that must agree, its randomness checked against its signature.
The master seed is SHA-256(D || randomness). From it the workloads and their demand follow as in H9
(`PROTOCOL_LOAD.md`, section 3); they are named pop3000 to pop3399. There is no other round and no second
draw. The draw is written once, to `MEMORY_DRAW.json`; the runner and the scorer refuse a draw that does not
follow by these rules, and the scorer refuses runs that are not exactly the ones the draw and the design
ask for.

## 4. Tests

J is WP9's objective; lower is better. Every sum below is computed per workload, and its mean over the
workloads has to be above zero: a one-sided t test. A claim with several sums needs all of them, and its p
is the largest of theirs. Holm's correction goes over the ten claims, at 0.05 for all together.

| # | setting | claim | sums that have to be above zero |
|---|---|---|---|
| **H10a** | `B load` | each of the three searches costs more with the model that forgets than with the one that remembers, by more than 2% | J(forgets) − 1.02 J(remembers), for joint, per-knob and one knob at a time |
| **H10b** | `B load` | with the model that forgets, per-knob search is more than 2% worse than joint search | J(per-knob) − 1.02 J(joint) |
| **H10c** | `B load` | with the model that remembers, per-knob search is within 2% of joint search | 1.02 J(joint) − J(per-knob); J(per-knob) − 0.98 J(joint) |
| **H10d** | `B load` | with the model that remembers, one knob at a time is within 2% of joint search | the same two for one knob at a time |
| **H10e** | `B load` | the layers and the rules are more than 2% worse than joint search with the model that remembers | J(layers) − 1.02 J(joint, remembers); the same for the rules |
| **H10f** | `B load` | joint search with the model that remembers costs less than the best fixed plan in hindsight | J(fixed) − J(joint, remembers) |
| **H10g** | `B own` | each of the other seven controllers is within 2% of joint search | fourteen sums, two for each controller |
| **H10h** | `B own` | each of the eight controllers is worse than the best fixed plan in hindsight | J(controller) − J(fixed), eight sums |
| **H10i** | `B load` | joint search with a model that remembers, and takes the servers for 25% slower than they are, still costs less than with the model that forgets, by more than 2% | J(joint) − 1.02 J(joint, remembers, 0.75) |
| **H10j** | `B load` | when it takes them for 25% faster, it costs more than the best fixed plan in hindsight | J(joint, remembers, 1.25) − J(fixed) |

**What the same tests say on runs seen before.** The claims were written after a look at the tuned arms on
WP9's 120 held-out workloads (`memory/explored/`, `EXPLORED.md`). There:

- all ten claims came out as written, by the tests above. The weakest was H10h, at p = 0.015;
- in `B load` J was 0.562 for joint search with the model that forgets and 0.674 for per-knob search. With
  the model that remembers it lay between 0.401 and 0.402 for the three searches. The best fixed plan had
  0.429, the layers 0.434;
- with servers taken for 25% slower than they are, joint search with memory had 0.431; for 25% faster, 0.617;
- in `B own` J lay between 0.188 and 0.190 for every arm;
- with 400 workloads of that mean and spread, at Holm's strictest threshold of 0.005, H10h would be found
  with a probability of 0.92 and each of the others with more than 0.99.

So the outcome is expected. The campaign asks whether it holds on workloads that did not shape the claims.

**Readings without a test:** every arm, those with a wrong belief included, against joint search and
against the best fixed plan, with WP9's bootstrap intervals; what the arms did with their knobs; the gain
apart for the workloads in which the other search refused tenants for longer than joint search did, and for
the rest; and the interaction index of the decisions of joint search, with either model.

## 5. Meaning, fixed now

- **H10a, H10c and H10d hold:** on this plant the planner's model decides, and searching the knobs jointly
  adds nothing that matters once the model is right. The paper says that per-knob control is enough when
  its model remembers what is waiting.
- **H10b holds as well:** what joint search gains over per-knob search, here and in H9, it gains by making up
  for a model that is wrong. If H10b fails, H9's result belongs to the plant that forgets, and the paper
  says that too.
- **H10a holds, H10c or H10d fails:** the model matters and the coordination matters with it. The gain is
  reported with its size.
- **H10a fails:** forgetting is not what holds the planners back on this plant.
- **H10e and H10f hold:** under load a planner with the right model is worth having: it beats simple
  autoscalers and the best plan that never moves. If H10f fails, no controller of this programme has beaten
  a fixed plan chosen with hindsight.
- **H10g and H10h hold:** at WP9's own demand the choice of the controller does not matter, and none is as
  good as the fixed plan, on a plant that remembers as on one that forgets.
- **H10i and H10j hold:** the model need not be exact, but its error has a safe side. A planner has to take
  its servers for slower rather than for faster than they are.
- **No earlier verdict changes.** WP9's campaigns stay as reported, H1 to H4 and H9 as registered.
- **What this cannot show:** the size of an effect on hardware, or how a planner does that learns its model
  while it runs.

## 6. Rules

- No setting, arm, configuration, test or scorer changes after the draw.
- The campaign runs once, in twenty parts on GitHub's machines (`.github/workflows/memory.yml`). A part
  writes its runs when all of them are done. One that the service stops before that is started again
  unchanged; its runs are the same, because their seeds are. The parts are put together when each has ended,
  every run there exactly once, and nothing is scored before.
- A run that raises is recorded with its error and not run again. Its workload leaves the tests that need
  it and is counted.
- Every test is reported in the paper as scored, whichever way it goes. Nothing is run again, widened or
  scored under another rule; a defect found later is answered by a new registration beside this record.
