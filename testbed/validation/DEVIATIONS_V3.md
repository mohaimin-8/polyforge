# WP11c: what happened beside the plan

`PROTOCOL_V3.md` is fixed by its time stamps of 27 December 2026 and is not changed. This file says what happened while
its 60 runs were made. Until all of them were done, only the rules of validity were read, and no latency, with one
exception: the row of 28 December, 11:16.

| time (UTC) | what happened | what follows |
|---|---|---|
| 28 December, 00:00 to 02:55 | The laptop was used for other work of the project while runs were being made. | Runs of these hours fail the rule for a quiet laptop. They are repeated, and their first records are kept. |
| 28 December, 07:29:34 | The runs were stopped by hand, with 48 of 60 valid, to prepare the live campaign H11 on the same laptop. It was no break of the power. | The run under way (cell 7, run 1) was cut and is made again. The first pass of repetitions was not finished: it goes on after the pause. |
| 28 December, 09:06:29 | The runs were started again with the same command. | The pass that the pause cut counts as the first of the three. 12 runs were left. |
| 28 December, 09:22:15 and 11:28:22 | The second and the third pass of repetitions began. | After the third, all 60 runs were valid. The protocol allows three. |
| 28 December, 11:16:01 | A mistake: between two runs a check that was meant to name the programs that had kept the laptop busy printed the whole summary of two rejected runs, cell 4 run 2 and cell 19 run 1, with their attainment and latencies. The protocol forbids that before all runs are done. | Both had been rejected by the rule for a quiet laptop before, and were repeated; no cell's value uses them. Four runs were still to be made or repeated. The program that was already at work made them, and nothing was changed: cells, predictions and scorer are those of commit 8a6d83a. |
| 28 December, 12:02:39 | The single requests were sent a last time. | Their speed is 1.003 (small) and 0.982 (mid) of the calibration's. |
| 28 December, 12:13:00 | The score was computed, once: `VALIDATION_V3.md`. | 26 records were rejected on the way, all because the laptop was not quiet. `REJECTED_V3.md`, written after the score, says what they would have changed. |
