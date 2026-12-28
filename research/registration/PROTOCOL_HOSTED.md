# PROTOCOL_HOSTED: joint control of replicas and CPU, live, in nine regimes (H11)

**Status:** registered @@DATE@@, before any run of this campaign, by two public time stamps on this file's
SHA-256 (`hosted_stamps/`, checked by `timestamps.py`). T0 is the later of the two. The file is on the public
branch `research-v2` from its commit on. The demands come from a public random round that is due half an hour
after T0 (section 3), so nobody could know one of them when this text was public. Frozen with it: in
`testbed/hvpa_hosted/`, the programs `campaign.py`, `account.py`, `four_arms.py`, `hosted.py` and `machine.py`,
the design `main_design.json`, `kind.yaml`, `patches/`, `measure/due_arrivals.py`, and the plant and the twin's
predictions in `calibration/`; the workflow `.github/workflows/hvpa.yml` with its action; beside this file,
`small_draw.py`, `load_score.py` and what they import; and what H8 froze in `testbed/hvpa/` and `research/hvpa/`.
**This file never changes again**, not even by a note at its end, because the seeds are made from its bytes;
anything to be said later goes into `HOSTED_NOTES.md`.

## 1. Why

H8 (`PROTOCOL_H8.md`) asks whether the account under test carries to a second system, unrelated to LLM serving:
Kubernetes, which scales a service's replicas and the CPU of its pods. It was registered for one laptop, with 486
one-hour runs in three of the nine regimes that its simulated twin had searched. In December 2026 that laptop's
battery and its power socket failed, and three weeks without a break are out of its reach. H8 stays registered as it
is.

This campaign asks the question on hosted machines, and it asks more:

- in all nine regimes, so that no regime is chosen by the index that is under test;
- against a fourth arm, the pair of autoscalers that the VPA's documentation advises, beside the pair it warns
  against;
- by the account's own quantity. The account says that joint control gains where the loss that the per-knob planner
  logs is large. H8 tests the index in the place of that loss, by the order of three regimes.

## 2. Design

**Machine.** GitHub's hosted Arm machine (`ubuntu-24.04-arm`): four cores of its own and a fresh system for every job.
`machine.py` makes it the testbed of H8: one kind node of the same image, with the same releases of the VPA,
metrics-server, KEDA and k6 and the same service, `cpuburn`, which burns a fixed amount of CPU per request and changes
a pod's CPU without a restart. `hosted.py` lists what differs from the laptop, and why; the most important is the size:
the node leaves 3.29 cores for the service, where the laptop left 5.30. A machine that hashes more than 10% faster or
slower than the one that was calibrated, or whose node leaves another share, runs nothing.

**Plant and twin.** The service was calibrated on such a machine on 27 December (`calibration/calibration.json`): 42.5 ms
of CPU per request, linear in the pod's CPU within 0.2%; a request is on time within 0.430 s, ten times that of a lone
one on a core. The twin's predictions for the nine regimes (`calibration/predictions.json`) were made from it before any
live run on these machines entered anything but a check of the machinery.

**Regimes.** Every pair of a width, 1, 2 or 4, and a volatility sigma, 0.05, 0.2 or 0.4. Every 30 s a planner picks
replicas within the width of the present number (1 to 8) and the CPU per pod one level down, the same or up (0.25,
0.5, 1 or 2 cores). Sigma is the spread of the demand's noise.

**Arms.** Four, all from the same start of two pods with half a core:

- *A4, joint:* the best pair of the box (`research/hvpa/lattice.py`), by the calibrated plant, at the rate just seen;
- *A3, per-knob:* the best number of replicas at the present CPU, with the best CPU at the present number;
- *A1, HPA on CPU + VPA:* Kubernetes' own two autoscalers on the same metric, which the VPA's documentation warns
  against;
- *A2, HPA on the rate + VPA:* the horizontal one on the requests per second instead, through KEDA, which it advises.

The targets of A1 and A2 are the best of a grid on the twin's tuning demands, for each sigma.

**Schedules.** @@SCHEDULES@@ per regime. Schedule k of the p-th regime has the demand shape (k + p) mod 6 (step up, step
down, ramp, burst train, two Azure apps) and one of four orders of the arms, in which every arm takes every place and
follows every other arm once. In 24 schedules a regime meets every pair of a shape and an order once. The four runs of
a schedule, an hour each, are made back to back on one machine, and every schedule on a machine of its own.

**J** of a run = the CPU that its scheduled pods asked for, at 0.1315 USD per core and hour, + 0.0001 USD per late
request. A request that the load generator could not send counts as late.

@@PILOT@@

## 3. Seeds

D is the SHA-256 of this file's bytes. The round is the first of drand's quicknet chain due at or after T0 + 30
minutes, fetched from two relays that must agree, its randomness checked against its signature. The master seed is
SHA-256(D || randomness). The seed of a schedule's demand is formed from the first 8 bytes of SHA-256(master seed ||
"wp17|w<width>|s<sigma>|k<k>"), as in H8. There is no other round and no second draw. The draw is written once, to
`HOSTED_DRAW.json`, and the plan once, to `testbed/hvpa_hosted/main_plan.json`; both are committed before the first
run. The programs refuse a draw that does not follow by these rules.

## 4. Tests

Two families, each with Holm's correction at 0.05 for all of its tests together.

**The arms.** Every sum below is computed per schedule number k, over the regimes the claim is about, and its mean over
the k has to be above zero: a one-sided t test (`campaign.py`). A claim with several sums needs all of them, and its p
is the largest of theirs.

@@CLAIMS@@

**The account.** A schedule's loss and index are the means over the decisions of its per-knob run; its gain is
J(per-knob) − J(joint).

| # | claim | test |
|---|---|---|
| **H11r** | the loss that the per-knob planner logs ranks the gain of joint control | Spearman's correlation of loss and gain within the regimes, above zero; p by permutations within the regimes |
| **H11s** | the loss ranks it better than the interaction index does | the difference of the two correlations, above zero; p by a bootstrap of the schedules within the regimes |
| **H11t** | the twin knows the order of the regimes | Spearman's correlation of its nine predicted gains with the nine measured ones, above zero; p over all orders |

**What the same tests say on the pilot.** @@ONPILOT@@

**Readings without a test:** the gain of joint control against every arm in every regime, beside the twin's
prediction; cost, attainment, resizes and changes of direction of every arm.

## 5. Meaning, fixed now

@@MEANING@@

- **No earlier verdict changes,** and H8 is not decided by this campaign: it names other machines, other regimes and
  other tests.
- **What this cannot show:** a service whose requests differ, more than one node, or planners that do not know the
  plant's constants.

## 6. Rules

- No regime, arm, target, test or scorer changes after the draw.
- A run is not a measurement when it raised, its load generator failed or left no summary, or two looks at the pods lay
  more than 30 s apart (`pilot.problems`). Then its whole schedule is started again on another machine, as is a
  schedule that the service stops or whose machine is refused; at most three times. What such an attempt left is kept
  beside the record. Nobody decides this by a value: the job's exit code does.
- A schedule that has no four measurements after that is left out of the claims that need the missing run, and
  counted.
- Nothing is scored before every job has ended. No early stopping, no extension.
- Every test is reported in the paper as scored, whichever way it goes. A defect found later is answered by a new
  registration beside this record.
