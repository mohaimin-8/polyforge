# CHECK_REQUESTS: H10's ten tests with every request followed by itself

**Status:** written on 2026-12-28 and given two public time stamps (`requests/stamps/`, checked by `timestamps.py`)
before any of its runs on H10's workloads. What had been seen by then stands in section 5. This file never changes
again; anything to be said later goes into `MEMORY_NOTES.md`. Frozen with it, by their SHA-256:

| file | SHA-256 |
|---|---|
| `research/registration/request_check.py` | `43d0ddb136b50f8a489ea78e765f9d5bae58c77ecae9b31d9ba794b24330aadd` |
| `research/plant2/request_plant.py` | `ef4fab3d15c53d7400f1241dad7b6972ca342de03277c19c23dab1428805f8e2` |
| `research/plant2/request_fixed.py` | `47257c41425c6310c6034df280ea703eac4153bb23cf783a9c90a21f4db93d74` |

## 1. Why

H10 (`PROTOCOL_MEMORY.md`) compared the controllers on a plant that remembers what waits, but leaves chance out: the
requests of a step arrive evenly and are served as one stream. WP11c put this step law and a second one to the
testbed (`testbed/validation/VALIDATION_V3.md`). The step law missed the measured attainment by a median 33.8% and is
not validated. The second follows every request, batch by batch, and missed it by 2.5%. So a reader may ask whether
H10's claims rest on the law that failed. This check asks it with H10's own runs.

## 2. What is run

- **The plant** (`request_plant.py`) has the rules of the second law. A step has as many requests as in H10. They come
  at random moments, the cache answers each by chance, and each has a size of its own, for its prompt and its answer
  alike. Each goes to the less loaded of two replicas picked at random and waits there for one of 64 slots. A replica
  reads the prompt of a request that gets a slot at once, and until it has, none of its answers advances. Between
  prompts all answers under way advance together. A request that is not answered after 120 s leaves.
- **Its constants are H10's.** A replica that is kept at `k` requests finishes as many per second as on H10's plant,
  for every `k`. The spread of the sizes, prices, budgets, quality and the objective J are H10's too. What H10's
  constants leave open is the part of a request's time that is reading. It is set to the longest that they allow: with
  more, the answers of a full replica would advance faster than one alone. That is 1.8, 36 and 61 ms for a request of
  mean size on the small, middle and large tier, or 7%, 50% and 56% of a full replica's time. On cards of the same
  kind the GPU test's rehearsal measured 48 and 62 ms for the models of the middle and the large tier, 50% and 52% of
  the time (`testbed/gpu/rehearsal/`).
- **One thing is simpler than in the second law:** answers advance steadily, not token by token, so no request waits
  for the end of the batch under way. A test (`test_request_plant.py`) sends the same requests to this plant and to
  the program that WP11c validated (`testbed/validation/batch_sim.py`), on every tier at 0.6 and 1.1 of the capacity.
  With 48 tokens per answer, as in the measurement behind H10's plant, the mean latencies differ by less than 1.5% and
  the shares on time by less than 0.02.
- **Workloads:** H10's 400, with the same demand.
- **Arms:** the twenty that H10's ten tests name, eleven in `B load` and nine in `B own`, with H10's configurations.
  Nothing is tuned again. The planners that remember go on planning with the step law, so their model now leaves out
  the chance and the prompts that the plant has. All arms meet the same requests of a workload.
- **The best fixed plan in hindsight** is H10's reference: for every tenant the best fixed state inside an equal share
  of the cluster (`request_fixed.py`). States are judged request by request. One is left out only if its cost, and the
  requests that must be late in it, already come to more than the best state found. Late must be those that no pool of
  its size could answer in time. And with the same servers a smaller cache is taken to leave no fewer late than a
  larger one, less a margin of one step's requests.

8,000 runs, once.

## 3. Tests

H10's ten, as `memory_design.json` has them and `memory_score.py` computes them: one-sided t tests over the
workloads, Holm's correction over the ten claims, at 0.05 for all together.

## 4. Meaning, fixed now

- **A claim that is supported here too** does not rest on the step law. It is reported with both results.
- **A claim that is not supported here** is reported as one that holds under the step law only, in every place where
  the claim stands.
- H10's verdicts themselves do not change.
- **What this cannot show.** The workloads are H10's, so it is no new sample of workloads. Chance counts for less on
  this plant than on the testbed: on the trial's workloads a replica of the tuned layers gets a median of 227
  requests in a step of `B load` and 19 in `B own`, a pod of the testbed about one. The second law was validated
  on a laptop's pods with four slots, not on a server with 64. That is asked by the GPU test
  (`testbed/gpu/PROTOCOL_GPU.md`).

## 5. What had been seen

The program was tried on eight of the 120 workloads that H10's exploration had looked at, to see that it works and how
long it takes. They are not among H10's 400. In its first version the requests in service shared their replica's speed
evenly and no prompt held up the others. WP11c had tested that form too, and it had missed by 30.1%. So the prompts
were put in before anything was run on H10's workloads. `requests/looked_at/` has the trial of the plant as it is now
(`reading_1`) and of the plant without the prompts (`reading_0`). Between the two an arm's mean J differs by at most
0.3%.

What these eight workloads say about the claims was seen, too. For every claim the mean of its weakest sum has the same
sign as under the step law. H10c is the one to watch: there per-knob search that remembers costs 1.6% more than joint
search that remembers, where 2% is the limit. Under the step law it cost 1.7% less.

The rule about smaller caches was tried on these workloads as well. In 20,520 pairs of states the smaller cache left
at most 0.21 of a step's requests fewer late, a fifth of the margin, and all sixteen best fixed plans were those found
without the rule.

## 6. Rules

A run that raises is recorded with its error and not run again; its workload leaves the tests that need it and is
counted. A part of the runs that the computer stops is started again unchanged; its runs are the same, because their
seeds are. Nothing is scored before every part is there.
