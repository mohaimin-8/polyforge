# What a refused request costs on the testbed

Written by `testbed/measure/refusal_cost.py` from `blocks.json`. Milliseconds of processor time per request in every container on the path, less what the containers use when nothing is sent; medians over the blocks.

| request | blocks | ai-gateway | control-plane | postgres | embedder | tier-lb | llama-small | all (lowest to highest block) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| served | 3 | 3.803 | -0.776 | 2.312 | 69.529 | -1.615 | 2502.834 | **2580.490** (2247.585 to 2633.162) |
| read | 3 | -0.002 | 1.787 | 1.006 | -0.009 | -0.021 | -0.024 | **2.736** (2.719 to 2.780) |
| refused | 3 | 1.232 | -0.003 | 0.573 | -0.013 | -0.017 | -0.015 | **1.754** (1.735 to 1.758) |

A refused request takes **0.068%** of a served one's processor time and **0.64** times a CRUD read's. It is answered in 2.1 ms (95th percentile 4.1 ms), a read in 2.9 ms (95th percentile 5.4 ms), a served one in 4360.8 ms (95th percentile 9827.6 ms).

The simulator's light plant gives a refused request 5% of a chat request's work, the full plant 100%. By the rule fixed before the run (nearer on a log scale), the **light** plant describes this testbed better.

Blocks left out because of other answers than the kind's own: none. Served requests that the cache answered, not counted: 4.
