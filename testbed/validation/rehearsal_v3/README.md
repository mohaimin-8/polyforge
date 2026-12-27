# The rehearsals of WP11c

Two runs of the whole procedure on cells of made-up draws, on 27 December 2026, before the protocol
(`../PROTOCOL_V3.md`) was fixed. They shaped the model, so they count neither for it nor against it.

| file | what it is |
|---|---|
| `REHEARSAL.md` | every run beside its predictions (`../rehearsal_report.py`) |
| `REHEARSAL_CROWD.md` | the law that lost, on the same cells (`../rehearsal_crowd.py`) |
| `RULE.txt` | the rule that chose the primary form, written before a result of the second rehearsal was read |
| `first/`, `second/` | cells, request tables, tokens per prompt, predictions and runs |

In `first/`, `predictions.json` is the model as first planned. In `second/`, `predictions.json` is the batch
law with `step(k)` on a straight line and `predictions_crowd.json` the law of `k^theta`: these two decided the
rule. `predictions_measured_steps.json` is in both the model as registered, computed after the runs.

## Why the first rehearsal missed

The model as first planned was too high in both cells. Attainment:

| cell | measured | as first planned | with each prompt's own length | and batch by batch, as registered |
|---:|---:|---:|---:|---:|
| 1 | 0.485 | 0.607 | 0.564 | 0.461 |
| 16 | 0.202 | 0.370 | 0.261 | 0.174 |

1. **The prompts were longer than the calibration's.** Every cell of WP11, of WP11b and of this rehearsal
   replayed the trace's turns from the same place on. So both cells had the same block of prompts: 104.9 and
   103.2 tokens on average, against 90.4 in the calibration's loops. The model drew a request's size from the
   calibration, whatever its prompt was. Since then every cell has prompts of its own, and their tokens are
   counted beforehand.
2. **A long prompt holds up its whole pod.** llama.cpp works batch after batch, and a new prompt goes whole into
   one batch. The other requests of the pod wait for that batch, too. `k^theta` spreads the work evenly over the
   requests in service and does not know this. The batch law does.

The servers' logs of the second rehearsal give the tokens of 464 requests. Each has the number of tokens that
`../prompt_tokens.py` had counted for a prompt of its cell and tier.
