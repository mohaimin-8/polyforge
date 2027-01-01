# How often the sight of the waiting requests changed a decision in H11

Written by `testbed/h11_recount/sight.py` from the campaign's records. Nothing is tested here: it was asked after the score, to understand H11d.

All 11,441 live decisions of the two joint planners were made again from their logs, and every one came out as it was logged. Each was then made once more as if no request had waited. **The sight of the waiting requests changes 0.5% of them**, and not one in 103 of the 144 runs.

Two reasons can be read from the records:

- there is seldom a line: 3.0% of the decisions found more requests waiting than can be answered in time;
- and where there is one, it is mostly worked off without the planner: 84% of these lines were short again at the next decision, 30 s later, and the sight changes 12% of the decisions that met one. A request needs 40 ms of a core.

The twin had expected the planner without the sight to cost 7.2% more. In it the sight changes 1.0% of the decisions, and the longest lines are longer: one decision in a hundred finds more than 211 requests in the service, live more than 58.

| | planner | volatility | decisions | found more waiting than can be answered in time | the sight changes | the two planners would make differently | requests in the service: median | 99th percentile |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| live | joint | 0.05 | 1,908 | 1.8% | 0.5% | 0.9% | 1 | 40 |
| live | joint | 0.2 | 1,907 | 3.0% | 0.4% | 5.1% | 1 | 53 |
| live | joint | 0.4 | 1,908 | 5.0% | 0.5% | 4.9% | 1 | 89 |
| live | joint | all | 5,723 | 3.3% | 0.5% | 3.7% | 1 | 60 |
| live | joint, no memory | 0.05 | 1,908 | 2.1% | 0.8% | 1.2% | 1 | 61 |
| live | joint, no memory | 0.2 | 1,907 | 3.3% | 0.4% | 4.4% | 1 | 65 |
| live | joint, no memory | 0.4 | 1,903 | 2.7% | 0.4% | 6.3% | 1 | 45 |
| live | joint, no memory | all | 5,718 | 2.7% | 0.5% | 3.9% | 1 | 57 |
| twin | joint | 0.05 | 1,896 | 1.6% | 1.2% | 1.8% | 1 | 190 |
| twin | joint | 0.2 | 1,896 | 3.1% | 1.0% | 5.6% | 1 | 162 |
| twin | joint | 0.4 | 1,896 | 5.5% | 0.7% | 5.3% | 1 | 267 |
| twin | joint | all | 5,688 | 3.4% | 1.0% | 4.2% | 1 | 209 |
| twin | joint, no memory | 0.05 | 1,896 | 2.3% | 1.4% | 2.2% | 1 | 223 |
| twin | joint, no memory | 0.2 | 1,896 | 4.0% | 1.5% | 5.4% | 1 | 215 |
| twin | joint, no memory | 0.4 | 1,896 | 3.1% | 0.3% | 5.5% | 1 | 154 |
| twin | joint, no memory | all | 5,688 | 3.1% | 1.1% | 4.4% | 1 | 215 |

A planner without the sight differs in two more things, which the last share includes: it judges by the service's steady state, and it takes every pod for ready. Too many wait when the pods that serve need longer for them than the 0.413 s in which an answer is on time.
