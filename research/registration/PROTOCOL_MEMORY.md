# PROTOCOL_MEMORY: programme 2's comparison on a plant that remembers (H10)

**Status:** registered @@DATE@@, before any run of this campaign, by two public time stamps on this
file's SHA-256 (`memory_stamps/`, checked by `timestamps.py`). T0 is the later of the two. The file is on
the public branch `research-v2` from its commit on. The workloads and their demand come from a public
random round that is due half an hour after T0 (section 3), so nobody could know a single workload when
this text was public. Frozen with it: the runner `memory_campaign.py`, the scorer `memory_score.py`, the
design `memory_design.json` and the draw `small_draw.py`, all beside this file; the plant,
`research/plant2/memory_plant.py` and `memory_fixed.py`; and what they take from `load_campaign.py`,
`load_score.py`, `wp14_campaign.py`, `wp14_score.py`, `research/comparators/`, `research/theory/clairvoyant.py`
and `research/analysis/`. **This file never changes again**, not even by a note at its end, because the
seeds are made from its bytes; anything to be said later goes into `MEMORY_NOTES.md`.

## 1. Why

Programme 2 compares its controllers on a simulated plant that judges every 10 s step by itself: what a
busy step leaves waiting is forgotten when the step ends. A real server does not forget. That plant missed
its validation target on the testbed twice, with a median error of attainment of 65.4% (WP11) and 29.8%
(WP11b) against a target of 25%, and the breakdown of the errors named the missing memory as one cause.
So a reader may ask whether the comparison rests on the forgetting.

It could. A controller that falls behind pays here in the steps after it, too. Refusing a tenant lets its
line drain, which is worth something here and nothing there. And the best fixed plan, which WP9's
controllers never beat, holds spare capacity that memory may make more valuable, or less.

This campaign repeats the comparison once, on new workloads, on a plant that remembers.

## 2. Design

**Plant.** Plant B (self-hosted pools with measured constants) with the registered costs, budgets, quality
and planners. Only the service of the requests is new (`memory_plant.py`): the misses of a step arrive
evenly over it and wait in one line per tenant, first come, first served; a replica serves up to 64 at
once, `k` together at `k^theta` times the speed of one; a request waits until fewer than all slots are
ahead of it and is served at the speed of the crowd it finds, itself included; one that is not answered
after 120 s leaves. The latency of a lone request and the capacity of a full replica are the registered
plant's, so the two plants agree where nothing waits and where everything is full. These are the laws of
the step form that WP11c tests on the testbed (`testbed/validation/PROTOCOL_V3.md`).

A request is late by the answer it really gets, also when that comes in a later step. Every controller
plans as before, on the registered model, from the step's demand and from what is waiting, counted as
demand that came again; none is told anything else.

| setting | requests |
|---|---|
| `B own` | WP9's own demand, for which one replica per tenant is mostly enough |
| `B load` | sixteen times as many, as in H9 (`PROTOCOL_LOAD.md`), where the replicas have work |

**Arms.** WP9's five: joint search; per-knob search; one knob at a time, in rounds; three independent
layers; and rules. Each was tuned anew on this plant, in each setting, by WP9's own rule with WP9's own
budget: 64 configurations on 120 tuning workloads (`memory_tuning.py`, every run in `memory/tuning.csv.gz`).
`memory_design.json` holds the choices. Beside them stands the best fixed plan in hindsight: for every
tenant the replicas, the cache and the tier that would have been best for the whole run, inside an equal
share of the cluster, with the demand known (`memory_fixed.py`). No controller has that knowledge.

**Workloads.** 300 new ones from WP8's population process, eight tenants and 120 steps each. Every arm sees
the same demand of a workload, in both settings: 2 x 6 x 300 = 3,600 runs.

## 3. Seeds

D is the SHA-256 of this file's bytes. The round is the first of drand's quicknet chain due at or after
T0 + 30 minutes, fetched from two relays that must agree, its randomness checked against its signature.
The master seed is SHA-256(D || randomness). From it the workloads and their demand follow as in H9
(`PROTOCOL_LOAD.md`, section 3); they are named pop3000 to pop3299. There is no other round and no second
draw. The draw is written once, to `MEMORY_DRAW.json`; the runner and the scorer refuse a draw that does not
follow by these rules, and the scorer refuses runs that are not exactly the ones the draw and the design
ask for.

## 4. Tests

@@TESTS@@

**What the same tests say on runs seen before.** The tuned arms were run on WP9's 120 held-out workloads,
which had been looked at, before this protocol (`memory/explored/`, `EXPLORED.md`):

@@EXPLORED@@

**Readings without a test:** every arm against joint search and against the best fixed plan, with WP9's
bootstrap intervals; what the arms did with their knobs; the gain apart for the workloads in which the
other search refused tenants for longer than joint search did, and for the rest; and the interaction index
of the joint planner's decisions.

## 5. Meaning, fixed now

@@MEANING@@

- **No earlier verdict changes.** WP9's campaigns stay as reported, H1 to H4 and H9 as registered.
- **What this cannot show:** the size of an effect on hardware. This plant's law is under test in WP11c;
  whatever that says goes with every sentence about this campaign.

## 6. Rules

- No setting, arm, configuration, test or scorer changes after the draw.
- The runs are written only when all are done, and a campaign that has its file is not run again. If the
  machine stops before that, no result exists yet and the campaign is started again unchanged; its runs
  are the same, because their seeds are.
- A run that raises is recorded with its error and not run again. Its workload leaves the tests that need
  it and is counted.
- Every test is reported in the paper as scored, whichever way it goes. Nothing is run again, widened or
  scored under another rule; a defect found later is answered by a new registration beside this record.
