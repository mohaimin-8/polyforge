# H11: seven ways to scale one service, live, registered before its demands exist

Date: 28 December 2026. This file is fixed by two public time stamps on its SHA-256 (`stamps/`, checked by
`research/registration/timestamps.py`); T0 is the later of the two. It is never changed after them, not even by a note
at its end: later remarks go into `DEVIATIONS_H11.md`. The demands come from a public random number that is due half
an hour after T0 (section 5). Frozen with it at commit `79e71c37c599576af489b5dba936f1b18d1423b7`: everything in
`testbed/h11/`, the workflow `.github/workflows/h11.yml` with its action, and what these import.

## 1. Why

The main study is about language models and a simulator. This campaign asks its questions once more on something else
and for real: one web service on Kubernetes, whose two knobs are the number of its pods and the CPU of each pod.

- Do two knobs have to be decided together, or is it enough to move them one after the other?
- Does a planner have to know how many requests are waiting?
- Do Kubernetes' own autoscalers, well tuned, need a planner beside them at all?
- Can a simulator be trusted to answer such questions, and does it have to remember the waiting requests for that?

H8 (`research/registration/PROTOCOL_H8.md`) was the first plan for it: 486 one-hour runs on one laptop. That laptop's
battery and power socket failed in December 2026. A pilot of H8's arms on hosted machines (`FIRST_PILOT.md`) then
showed two more reasons for a new design. Its machinery had defects, all named there. And at H8's demand and prices a
fixed plan that holds the whole node beats every autoscaler in the twin, by a fifth: nothing is left to scale. This
campaign is run in its place (`testbed/hvpa/DEVIATIONS.md`, 28 December). H8 stays registered as it is, and undecided.

## 2. The system

One of GitHub's hosted Arm machines (`ubuntu-24.04-arm`, four cores of its own, a fresh system for every job), made
the testbed of H8 by `testbed/hvpa_hosted/machine.py`: one kind node, the service `cpuburn`, KEDA, the Vertical Pod
Autoscaler, Prometheus and k6 in the versions that H8 fixed. Every request comes on a new connection, at even
distances, whether the service keeps up or not.

GitHub gives two kinds of processor under that one name, a Neoverse-N2 and a Neoverse-V3, and nobody can ask for one.
The campaign runs on the N2 only, which came in 49 of the first 60 cases. Its calibration (`calibration/`, 27 December
2026, one machine, two hours): a request costs 40.4 ms of CPU. It is late when its answer takes more than 0.413 s, ten
times that of a lone request on one core. The node leaves 3.29 cores for the service: up to eight pods of 0.25, 0.5, 1
or 2 cores each. A machine with the other processor, one that hashes more than 5% faster or slower than the calibrated
one, and one that leaves the service another share of its cores run nothing.

**The price of a run** is J = the cores that the service held, at 0.1315 USD per core and hour, + 2e-5 USD per late
request. Late is an answer after the 0.413 s, an error, and a request that k6 could not send. At this price a late
request costs as much as serving 7.2 (the joint planner in the twin, on the tuning's demands). In the main study it is
6.6 (H10, `B load`, the joint controller that remembers). This ratio decides which plan is best, so the two systems
had to have it in common.

**The demand** is 60% of H8's: six shapes (a step up, a step down, a ramp, trains of bursts, two days of real Azure
functions) at three volatilities (0.05, 0.2, 0.4), 40 minutes, a new rate every 10 s.

## 3. The arms

| arm | what decides |
|---|---|
| joint | a planner that knows the requests in the service, and picks the best pair of pods and CPU |
| joint, no memory | the same planner without that knowledge, as H8's planners are |
| pods first, then CPU | the planner with the knowledge picks the pods at the present CPU, then the CPU at that number |
| pods and CPU apart | the same two choices at the same moment, neither knowing of the other |
| KEDA | Kubernetes' horizontal autoscaler on the request rate, pods of one size |
| KEDA + VPA | the same, and the Vertical Pod Autoscaler sets the CPU beside it, neither knowing of the other |
| fixed plan | the same pods all the time |

The planners share one program (`planner/`), decide every 30 s, may ask for any number of pods and move the CPU by one
level. All controllers have their first say 30 s after the load was first seen, which is 35 to 40 s after its start.
Each arm starts from an empty service at its own first allocation, one core in all but the fixed plan's. An arm
without a planner keeps an idle pod of the planner's size.

**Settings.** What an operator can choose beforehand was chosen in the twin (section 6), for each volatility, for
every arm on the same 48 demands, by the lowest mean J: a planner's headroom (11 values); for both KEDA arms the first
pods' size, the target and the window before a pod is taken away (81 combinations); the fixed plan's pods and CPU (all
18 that fit). `settings.json` has the result, `tuning/tuning.csv.gz` every run of it. The campaign's demands are
others.

## 4. The runs

72 schedules: every shape at every volatility four times, each with a demand of its own. A schedule is one machine and
one demand, under the seven arms back to back. Their orders are the 14 rows of a design in which every arm takes every
place, and follows every other arm, equally often. Over 72 schedules each row comes five or six times.

A run counts unless `h11_run.problems` finds a reason against it: k6 failed or sent another number of requests than
planned (1%), more than 30 s passed between two looks at the pods, a planner's pod restarted, missed decisions or
could not read its data more than twice, an autoscaler started late or read nothing, or a controller decided less than
30 s after the load's start, when it can only have seen the requests of the arm before. None of these looks at how the
arm did.

Whether another customer of the same host took processor time from a run cannot be seen: these machines report none,
in any run so far. The arms of a schedule share their machine, and their orders are balanced.

`h11-try.yml` gives a schedule to one machine after another, without anybody's decision, until one of them has seven
runs that count, or six machines are used up. Machines that were refused are among the six. A schedule that has none
after them starts once more with six others. If it has none then either, it is left out and named. The first attempt
with seven runs that count is the one that is scored. The others are kept and named.

## 5. Seeds

D is the SHA-256 of this file. The randomness is drand quicknet's first round due at or after T0 plus 30 minutes,
fetched and checked by `research/registration/small_draw.py`. The master seed is SHA-256(D || randomness); the plan's
seed is that tool's seed of the name `H11 schedules`. It gives every schedule its demand and its order of arms. There
is one draw. `draw.json`, `main_plan.json` and the twins' predictions for every run (`main_expected.csv`) are public
before the first run, and the last two have time stamps of their own.

## 6. The twins

Two simulators run the seven arms on every demand beforehand. They share the arms, the clock, the prices and the
calibration, and differ in one thing:

- the one that **holds every request** (`queue_twin.py`): what is not served waits, and pods share their CPU among
  what they hold;
- the one that **forgets** (`step_twin.py`): every 10 s are judged by themselves, as in H8's twin and in the
  registered simulator of the main study.

## 7. The tests

**The arms.** On every schedule d = log J(a) - log J(b). A claim that a costs more than b is a one-sided paired t test
of d > 0. The last two claims are equivalence: two one-sided tests that the ratio of the costs lies within 1/1.1 and
1.1. Holm's correction runs over all eight, at 0.05. The test does not use that the demands are stratified, which can
only make it more cautious.

| claim | costs more | than | |
|---|---|---|---|
| **H11a** | pods and CPU apart | joint | two knobs that do not know of each other cost more than one decision about both |
| **H11b** | pods and CPU apart | pods first, then CPU | moving the same two knobs one after the other saves part of that |
| **H11c** | pods first, then CPU | joint | but not all of it |
| **H11d** | joint, no memory | joint | a planner that does not see the waiting requests costs more |
| **H11e** | KEDA + VPA | KEDA | a second autoscaler that does not know of the first costs more than none |
| **H11f** | fixed plan | joint | here scaling pays: the best fixed plan costs more |
| **H11g** | KEDA | joint | equal within 10%: one knob whose settings are all well chosen does as well as the joint planner |
| **H11h** | joint, no memory | joint | equal within 10%: what the sight of the waiting requests is worth to a planner here, if anything, is less than a tenth of the cost |

**The twins.** What each says about every run is public before the first one. The rank correlation is Spearman's, of
the expected with the live J over all runs. The typical error is the median of |log(live / expected)|, as a
percentage. Both get 95% intervals from 5,000 draws of the schedules with replacement. A claim is supported when both
of its parts hold over the whole interval. So each is tested one-sided at 0.025, and the two together at 0.05.

| claim | | rank correlation | typical error |
|---|---|---|---|
| **H11i** | a simulator that holds every request ranks the runs and is right about their cost | at least 0.8, as in the main study's validations | at most 10% |
| **H11j** | a simulator has to hold them: the one that forgets is worse at both | higher than that of the twin that forgets | smaller than that of the twin that forgets |

**Power** (`power/POWER.md`, made by `h11_power.py`): 4,000 made-up campaigns from what the twins say about 288
made-up schedules and from the pilot's errors, scored by the rules above. With 72 schedules, and if the truth is as
the pilot says, every claim is supported in at least 97% of them, except H11c (77%) and H11d (8%: the pilot saw no
such effect). If it is as the twin says, every claim is supported in at least 99%, except H11h (76%). A fifth round of
schedules would add five hours and five points for H11c.

**Described without a test:** cost, late requests and attainment of every arm; every claim by shape and by volatility;
Wilcoxon's signed-rank test beside every t test; the twins' contrasts beside the live ones; how well each twin orders
the arms within a schedule; what it costs to run, on every schedule, the arm that a twin holds for the best. Beside
both twins stands what needs no simulator: what an arm cost per request on the other live schedules of the same
volatility, times the run's requests. A simulator that does no better than this table of averages has added nothing.

## 8. What was known

**The pilot** (28 December 2026, GitHub run 52208200019, `pilot/PILOT.md`): 18 other schedules, one per shape and
volatility, on the same machinery with the same settings.

| claim | in the pilot | 95% interval | the twin that holds every request had expected |
|---|---:|---|---:|
| H11a | +36.5% | +22.4% to +52.3% | +50.6% |
| H11b | +31.3% | +19.9% to +43.7% | +36.6% |
| H11c | +4.0% | -0.7% to +8.9% | +10.2% |
| H11d, H11h | -1.9% | -6.2% to +2.5% | +5.0% |
| H11e | +8.6% | +0.5% to +17.4% | +13.5% |
| H11f | +25.5% | +14.7% to +37.4% | +22.7% |
| H11g | -2.5% | -7.6% to +2.9% | +0.1% |

The twin that holds every request had a rank correlation of 0.94 and a typical error of 6.9%, the one that forgets
0.65 and 14.4%, and the table of averages 0.68 and 13.4%.

**What the pilot changed.** The arms, their settings, the demand, the price and the claims H11a to H11g were public
before it ended (commit `1647198`) and are the same now. Five things are new:

- A defect of the machinery is repaired. From the second arm of a schedule on, a planner still saw the last requests
  of the arm before it. So it decided for the first time 15 s after its own load's start instead of 35 s, on half of
  the rate. KEDA started up to 5 s early for the same reason. Now nothing of an arm starts before the last load has
  left the window of the rate, and a run whose controller decides too early does not count. A check of every arm,
  twice back to back on one machine (GitHub run 52249014805), had all first decisions 35 to 40 s after the load's
  start, in the second run as in the first.
- H11h is new, because the pilot saw nothing of H11d's effect. H11d stays as it was.
- H11i and H11j have their targets. The 10% were set after the pilot's 6.9%.
- The table of averages stands beside the twins, without a test.
- The number of schedules follows from the pilot's spread (section 7).

Two earlier things were known as well: a first pilot of H8's arms (`FIRST_PILOT.md`), and what the twins say about the
tuning's, the pilot's and the 288 made-up demands.

These runs take no part in the test.

## 9. Meaning, fixed now

- **A claim that is supported** holds for this service, this node, these demands and prices, with every arm's settings
  tuned on the twin. One that is not supported is reported as not shown, and its interval says how large the effect
  could still be.
- **H11d and H11h** ask two questions of one contrast: is the sight of the waiting requests worth anything to a
  planner here, and is it worth less than a tenth? In the main study's simulated system a joint planner without it
  costs 41% more (H10, `B load`). If H11h holds, that finding about planners does not carry over to this service.
- **H11e and H11g together** would say: on one node, the cheapest remedy for two uncoordinated autoscalers is to
  switch one of them off and to choose the settings of the other well.
- **H11i holds:** the twin that holds every request may be used for such questions about this kind of service. **It
  does not:** its other results on this service are withdrawn as evidence.
- **H11j holds:** for a simulator the memory of the waiting requests matters here, whatever it is worth to a planner.
- **What this cannot show:** requests that differ in size, more than one node, a planner whose calibration is wrong,
  arms tuned live rather than on a twin, or anything about language models.

## 10. Rules

- No arm, setting, test, program or scorer changes after the stamps.
- Nobody looks at a result before every schedule is complete. The programs' logs say only whether a run counts.
- No early stopping, no extension, no second draw.
- Every test is reported as scored, whichever way it goes. A defect found afterwards is answered by a new registration
  beside this record.
