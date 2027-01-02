# Notes on REFUSAL's campaign

`PREREG_REFUSAL.md` never changes, because the campaign's seeds are made from its bytes. What has to be
said later about the campaign stands here. The verdicts are in `RESULTS_REFUSAL.md`; nothing here changes one.

## 2026-12-25: how it ran

| UTC | step |
|---|---|
| 07:31:56 | commit 552446f made, with the protocol, the runner, the scorer and the four experiment files |
| 07:35:39 | T0: GitHub created the first workflow run of its push to the public branch `research-v2` |
| 08:05:39 | drand round 35,127,525 due, the first at least half an hour after T0 |
| 08:05:45 | the round fetched from two relays, which agreed; `REFUSAL_DRAW.json` written, once |
| 08:05:54 | the frozen files, the simulator and the harness compared with commit 552446f: no difference; `refusal_campaign.py` started on the author's laptop |
| 08:20, 08:35, 08:52, 09:00 | the four files of runs written, each when all of its runs were done: 4,800 runs, none failed; 14.7, 15.4, 16.8 and 7.7 minutes |
| 09:01:09 | `analysis_refusal.py` run for the first time |

## Beside the exploratory runs

The mean differences in J_L, first as the protocol quotes them from the exploratory runs, then on the new
demand. None moved by more than 0.0042.

| claim | main matrix | monotone agent row | replicas one interval late | held-out workload |
|---|---|---|---|---|
| 1 joint beats separate search | -0.0563, -0.0570 | -0.1275, -0.1273 | -0.0409, -0.0402 | -0.0686, -0.0715 |
| 2 by more than under full refusals | -0.0364, -0.0369 | -0.1076, -0.1100 | -0.0251, -0.0253 | -0.0261, -0.0285 |
| 3 by more than for LEVEL2's controller | -0.0524, -0.0521 | -0.1228, -0.1240 | -0.0367, -0.0355 | -0.0561, -0.0587 |
| 4 replicas first gives back over half | -0.0144, -0.0119 | -0.0516, -0.0537 | -0.0100, -0.0115 | -0.0102, -0.0099 |
| 5 replicas first beats tier first | -0.0347, -0.0345 | -0.1081, -0.1122 | -0.0260, -0.0280 | -0.0351, -0.0352 |

## What a reader could take from it wrongly

- **Joint search is not worth 5.5 to 20.3% to every controller.** It is to LEVEL's, which lets a replica go as
  soon as the load falls. LEVEL2's keeps its replicas, and on the same demand joint search is worth 0.7 to
  2.0% to it.
- **Nor does the result say that the controller beats anything else.** The campaign compares ways to decide
  with one controller. No tuned per-layer autoscaler ran in it.
- **Twenty passed tests are not twenty findings.** The first three sets share their 36 design points, and the
  five claims share their cells. The held-out workload has 12 design points.
- **The test is not blind.** The controller, the sets and the claims were chosen after the exploratory runs.
  Only the demand was new.

## 2026-12-27: the question that only a live measurement can settle

Section 5 of the protocol leaves open how much work a refused request leaves on real machines, 5% of a chat
request's (the light plant) or all of it (the full plant). It was measured two days later on the project's
testbed (`testbed/measure/refusal_cost/REFUSAL_COST.md`). A request that the gateway turns away takes 0.068%
of the processor time of a served one, and 0.64 times that of a CRUD read. By the rule written down before the
run, the nearer on a log scale, the light plant describes this testbed better.

What limits it: one laptop, whose processor also runs the model; three blocks of each kind; and a refusal by
the gateway's rate limiter, not by a planner that has set a tenant's tier to `none`. It also holds only where
the replicas carry the model. A reading made afterwards, from the same blocks: the gateway, the control plane
and the database alone spend 1.8 ms on a refusal and 5.3 ms on a served request, a share of 34%. Where the
model runs on other machines, the same rule would call the full plant the nearer one.

## 2027-01-02: the record computed a second time

`test_refusal_record.py`, written from the protocol's text and without the runner or the scorer, draws the
seeds again, computes J_L from LEVEL's formula, and counts the Wilcoxon p-values out. All twenty verdicts come
out the same, and a t test on the same differences supports the same twenty claims.

In three contrasts (M2, R2, L2) three design points do not differ at all. The scorer's library then takes a
normal approximation, and its p is the larger one: 1.29e-05, 1.77e-06 and 4.89e-04, against 1.94e-06, 5.2e-08
and 3.01e-04 counted out. The record errs on the careful side there.
