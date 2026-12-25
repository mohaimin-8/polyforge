# PROTOCOL_LOAD: does searching the knobs apart lose where the replicas have work? (H9)

**Status:** registered 2026-12-25, before any run of this campaign, by a push to the public
branch `research-v2`. When GitHub created the first workflow run of that push is T0. The
workloads and their demand come from a public random round that is due half an hour after T0
(section 3), so nobody could know a single workload when this text was public. Frozen with it:
the runner `load_campaign.py`, the scorer `load_score.py`, the design `load_design.json` and the
draw `small_draw.py`, all beside this file, and what the first two take from
`wp14_campaign.py`, `wp14_score.py`, `research/comparators/` and, in `research/analysis/`, from
`exploratory_knobs.py` and `analysis_exploratory_knobs.py`. **This file never changes again**, not
even by a note at its end, because the seeds are made from its bytes; anything to be said later
goes into `research/registration/LOAD_NOTES.md`.

## 1. Why

WP9 tuned five controllers and compared them on 120 held-out workloads (`research/comparators/`).
Joint search and per-knob search, in which every knob answers the state before the interval on
its own, tied in five of its six campaigns. The last audit of the project (December 2026) counted
for the first time what those controllers did. Joint search held a single replica on
99.1% of the tenant-steps in plant B with its synthetic mix and on 100.0% in plant A.
Where one idle replica is enough there is nothing to coordinate, and such a tie does not say what
separate search costs a system that has work.

The audit then ran the five arms again where the replicas have work, each tuned anew with the
campaigns' own tuning budget (`research/analysis/EXPLORATORY_RERUNS.md`, section 20):

- At 16 times the load per-knob search lost 12.3% of J against joint search. Its J was higher by
  0.102 on average in the 94 workloads in which it refused tenants for longer than joint search
  did, and by 0.022 in the other 26. Deciding one knob at a time, each seeing the moves before
  it, lost 0.5%, and three independent layers, which never refused anyone, lost 1.3%.
- With a price on lost answer quality, which makes refusing dear, per-knob search refused nobody
  and lost 1.9%.

The proposed cause is a trap. With the tier at `none`, serving again looks bad on the replicas
there are, and more replicas look useless while nobody is served; so two knobs that each answer
the old state stay where they are, and the replicas leave. 51% of per-knob search's refusing
decisions came at or after one, since the tenant was last served, at which a joint search with
the same weights would have served it from the same state. So the trap is not the whole of it.

Those runs used WP9's held-out workloads, which had been looked at, and the settings were chosen
among several after seeing them. They can suggest, not confirm. This campaign repeats the two
settings once, on workloads nobody has seen, with the tests and their meaning fixed here. It is
not a blind test: only the workloads are new.

WP14's H3 and H4 compare the same planners at the campaigns' light load. They stay as registered.

## 2. Design

**Plant.** Plant B (self-hosted pools with measured constants), its synthetic demand mix, budgets
enforced on every arm, steps of at most two replicas. A request takes 16 times the work that the
constants give it, which is the same as 16 times the requests. It puts the mean demand of the
median tenant at 1.2 replicas. A tenant's replicas serve its AI requests and nothing else, so what
a refused request leaves on them, which `PREREG_REFUSAL.md` is about, does not matter here.

| setting | objective |
|---|---|
| `B load` | WP9's J: cost, violations and unfairness |
| `B load and quality` | the same plus 1.0 for each unit of answer quality lost against the large tier; a refused request loses all of it |

**Arms.** WP9's five: joint search; per-knob search; one knob at a time, in rounds in which each
knob sees the moves before it, until none changes; three independent layers; and rules. For each
setting they have the configuration that WP9's own rule chose with WP9's own tuning budget, 64
configurations on 120 tuning workloads. `load_design.json` holds them. None of WP8's 240 workloads,
on which all of this was tuned and seen, is used here.

**Workloads.** 300 new ones from WP8's population process, eight tenants and 120 steps each. Every
arm sees the same demand of a workload, in both settings: 2 x 5 x 300 = 3,000 runs. If the
exploratory runs have the size and the spread of the effects right, 300 workloads give every test
below a power of at least 0.90, even at Holm's strictest threshold.

## 3. Seeds

D is the SHA-256 of this file's bytes in the commit that was pushed. The round is the first of
drand's quicknet chain due at or after T0 + 30 minutes, fetched from two relays that must agree,
its randomness checked against its signature. The master seed is SHA-256(D || randomness). The
sampler of the population process starts from the first 8 bytes of
SHA-256(master || "comp|population"), as WP14's does from its own master; the workloads it draws
are named pop2000 to pop2299. A workload's demand seed is the first 8 bytes of
SHA-256(master || "demand|" and its name), modulo 2^31 - 1. There is no other round and no second
draw. The draw is written once, to `research/registration/LOAD_DRAW.json`; the runner and the
scorer refuse a draw that does not follow by these rules, and the scorer refuses runs that are not
exactly the ones the draw and the design ask for.

## 4. Tests (one Holm family of 7, alpha 0.05)

The unit is the workload. Each test is a one-sided t test that the mean over the workloads of one
weighted sum of the arms' values is above zero. H9c has two such sums, one per side, and stands on
the larger p. H9e takes one sum over both settings, in which each workload has the same demand. A
claim is supported when its Holm-adjusted p is below 0.05. The margin of 2% is the one WP14
registered for H3.

| id | setting | claim | tested > 0, per workload |
|---|---|---|---|
| H9a | `B load` | per-knob search is more than 2% worse than joint search | J(per-knob) − 1.02 J(joint) |
| H9b | `B load` | one knob at a time gives back more than half of what per-knob search loses | J(per-knob) + J(joint) − 2 J(one knob at a time) |
| H9c | `B load` | one knob at a time is within 2% of joint search | 1.02 J(joint) − J(one knob at a time), and J(one knob at a time) − 0.98 J(joint) |
| H9d | `B load` | per-knob search refuses tenants for longer than joint search | refused(per-knob) − refused(joint) |
| H9e | both | a price on lost answer quality takes away more than half of what per-knob search loses | `B load`: J(per-knob) − J(joint); `B load and quality`: −2 J(per-knob) + 2 J(joint) |
| H9f | `B load and quality` | with that price, per-knob search is still worse than joint search | J(per-knob) − J(joint) |
| H9g | `B load` | independent layers lose less than per-knob search | J(per-knob) − J(independent layers) |

`refused` is the share of a workload's tenant-steps on which the tenant's requests are refused.

**What the same tests say on the exploratory runs** (120 workloads; for H9c the sum with the
larger p):

| id | mean of the sum | 95% CI | p | power with 300 workloads |
|---|---:|---|---:|---:|
| H9a | +0.0706 | [+0.0564, +0.0849] | 3e-17 | > 0.99 |
| H9b | +0.0771 | [+0.0571, +0.0972] | 3e-12 | > 0.99 |
| H9c | +0.0101 | [+0.0017, +0.0186] | 0.01 | 0.90 |
| H9d | +0.0743 | [+0.0598, +0.0888] | 5e-18 | > 0.99 |
| H9e | +0.0418 | [+0.0211, +0.0624] | 5e-05 | > 0.99 |
| H9f | +0.0213 | [+0.0128, +0.0298] | 1e-06 | > 0.99 |
| H9g | +0.0756 | [+0.0608, +0.0904] | 5e-18 | > 0.99 |

All seven would be supported there, and we predict that all seven are. The least certain is H9c:
it has the largest p here, and the power given is the one at Holm's strictest threshold.

**Readings without a test:** every arm against joint search, with WP9's bootstrap intervals; what
the arms did with their knobs; the gain apart for the workloads in which the other search refused
tenants for longer than joint search did, and for the rest; and the interaction index of the joint
planner's decisions.

## 5. Meaning, fixed now

- **H9a supported:** where the replicas have work, letting every knob answer the old state on its
  own costs more than the margin within which WP14 calls two planners equal. The paper then says
  that the tie of WP9's campaigns came from controllers with nothing to do, and gives this
  campaign's gain as the answer for a loaded system. **Not supported:** it says that the
  exploratory gain was not confirmed on new workloads, and states none under load as established.
- **H9b supported, with H9a:** most of that cost comes from answering the old state, not from
  searching one knob at a time. **Not supported:** the paper does not say so.
- **H9c supported:** separate loops can stay, at no cost beyond the margin, if they decide in
  turn. **Not supported:** that advice is given with the loss that remains, not as equivalence.
- **H9d supported:** the cost comes with longer refusals, as the trap says. **Not supported:** the
  trap is not offered as the reason.
- **H9e supported:** most of the cost depends on refusing being free of charge; the paper then
  names a price on lost answers as a second way out. **Not supported:** it does not.
- **H9f supported:** that price does not make the two searches equal; the paper gives the loss that
  remains, with its interval. **Not supported:** it says that no loss was shown where refusing is
  priced, and gives the interval all the same.
- **H9g supported:** what costs so much is not separate control as such. Layers that each follow a
  signal of their own do better than planners that each search the shared objective alone. **Not
  supported:** the paper does not say so.
- **No earlier verdict changes.** WP9's campaigns stay as reported, and H1 to H4 and H8 as
  registered.
- **What this cannot show:** the size of the effect on hardware, since the simulator missed its
  validation target (WP11, WP11b); the effect at other loads; or how often a real gateway refuses.

## 6. Rules

- No setting, arm, configuration, test or scorer changes after the draw.
- The runs are written only when all are done, and a campaign that has its file is not run again.
  If the machine stops before that, no result exists yet and the campaign is started again
  unchanged; its runs are the same, because their seeds are.
- A run that raises is recorded with its error and not run again. Its workload leaves the tests
  that need it and is counted.
- Every test is reported in the paper as scored, whichever way it goes. Nothing is run again,
  widened or scored under another rule; a defect found later is answered by a new registration
  beside this record.
