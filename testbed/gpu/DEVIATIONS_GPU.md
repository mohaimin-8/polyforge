# Log of the GPU test

The protocol is `PROTOCOL_GPU.md`, time-stamped 2026-12-28T03:06:17Z and never edited since. By its section 8 every
session that was started is listed here with its time and how it ended. The verdicts are in `GPU_VALIDATION.md`;
nothing here changes one.

| session | started (UTC) | where | ended | how |
|---|---|---|---|---|
| 0 | 2027-01-02 00:02:42 | Kaggle, two T4 cards, private notebook `polyforge-gpu-cells-0`, version 1, at commit 26892e2 | about 04:34 | by itself, all 20 cells done |
| 1 | 2027-01-02 00:02:45 | the same, `polyforge-gpu-cells-1`, version 1, at commit 26892e2 | about 04:30 | by itself, all 20 cells done |

The sessions could have started on 28 December. They waited for the week in which the account, which other projects
share, had enough GPU hours left. No other session was started. There is no deviation from the protocol.

## From the recordings to the score

| UTC, 2 January | step |
|---|---|
| 04:34:13 | both notebooks seen to be complete; their files fetched |
| 04:36:28 | the recordings committed as 405979d, not yet scored, and public on the branch `wip/checks` at 04:36:36 |
| 04:36:44 to 04:37:43 | `gpu_score.py` on the author's laptop, once |
| 04:39:00 | counted a second time (`testbed/validation_recount/GPU.md`): every error, correlation and verdict is the same |

`runs/` holds the folders of both sessions as they came, but for the servers' own logs. Those are about 200 MB a session
and hold the text of every prompt; they stay with the notebooks. `runs/packages.txt` lists what was installed on the
machines, the same on both. The SHA-256 of every set of predictions stands in the notebook's log from before the first
cell, and it is that of the file.

## What a reader could take from it wrongly

- **In two of the cells an error in percent says nothing.** In cells 2 and 16 no request was on time in either session.
  `batches` and `steps` had expected none, and that counts as an error of 0%. Without these cells the median errors are
  2.2% and 17.1%, and 46.7% for `forgets`. No verdict changes.
- **`steps` meets its targets and still promises too much.** It expects more than was measured in 17 of the 20 cells,
  0.07 on average. `forgets` does in all 20, by 0.35.
- **Where few requests are on time the errors are larger.** In the four cells with an attainment above 0 and below 0.3,
  `batches` misses by a median 10.0% and `steps` by 26.0%.
- **The law is each machine's own.** A lone request of the smaller model took 1.77 s in session 0 and 2.86 s in
  session 1, and a replica with full batches answered 10.4 requests a second in the one and 9.2 in the other. Each
  session measured its cards for about an hour before it predicted. Nothing here says that a law may be carried from one
  machine to another.
- **The forms knew more about the cards than the plants of H10 and H12 do.** They had the speed at every number of
  requests in service. The plants have a power law between a lone request and a full replica. With that law H10's plant
  misses these cells by a median 6.1%, and the plant of H12 and of H10's check by 17.1%, never upwards. Both stay inside
  the limits, but this was worked out after the score and is no test (`testbed/validation_recount/PLANTS.md`).
- **The registered simulator's form had no target.** `static` misses by 48.8% and promises too little in 17 of 20 cells.
- **What the test cannot show** stands in section 7 of the protocol: other cards, longer answers, answers of unknown
  length, more than two replicas, pools that change while they serve, and more.

`testbed/validation_recount/test_gpu_notes.py` holds these numbers against the record on every push.
