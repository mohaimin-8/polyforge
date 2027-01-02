# Notes on H9's campaign

`PROTOCOL_LOAD.md` never changes, because the campaign's seeds are made from its bytes. What has to be
said later about the campaign stands here. The verdicts are in `load/SCORE.md`; nothing here changes one.

## 2026-12-25: how it ran

| UTC | step |
|---|---|
| 09:02:20 | commit 695725d pushed to the public branch `research-v2` |
| 09:02:24 | T0: GitHub created the first workflow run of that push |
| 09:32:24 | drand round 35,129,260 due, the first at least half an hour after T0 |
| 09:32:30 | the round fetched from two relays, which agreed; `LOAD_DRAW.json` written, once |
| 09:32:40 | `load_campaign.py` started on the author's laptop, 7 processes |
| 10:01:13 | `load/runs.csv.gz` written: 3,000 runs, none failed, 28.5 minutes |
| 10:05:14 | `load_score.py` run, once |

The working tree held uncommitted edits to papers, documents and tools while the campaign ran. None of the
repository's 30 modules that the campaign imports differed from commit 695725d. As a check, 12 of the 300
workloads, 120 runs, were run again the same day from that commit's files alone: every score and every count came out
the same to the last digit.

## Beside the exploratory runs

The exploratory runs are WP9's 120 held-out workloads, seen before (`research/analysis/EXPLORATORY_RERUNS.md`,
section 20). H9 has 300 new ones. Each cell is J(arm) - J(joint) in % of J(joint).

| setting | arm | exploratory | H9 | 95% interval of H9 |
|---|---|---:|---:|---|
| `B load` | per-knob | 12.3 | 14.2 | [12.7, 15.7] |
| `B load` | one knob at a time | 0.5 | 0.3 | [-0.2, 0.9] |
| `B load` | independent layers | 1.3 | 0.2 | [-0.7, 1.1] |
| `B load` | rules | 3.7 | 3.5 | [2.3, 4.7] |
| `B load and quality` | per-knob | 1.9 | 2.0 | [1.6, 2.5] |
| `B load and quality` | one knob at a time | 1.1 | 2.1 | [1.3, 3.0] |
| `B load and quality` | independent layers | 1.3 | 1.0 | [0.5, 1.6] |
| `B load and quality` | rules | 0.6 | 1.0 | [0.2, 1.8] |

## What a reader could take from it wrongly

- **Two remedies do not add up.** Under load alone, deciding one knob at a time gives back nearly all that
  per-knob search loses (H9b, H9c). With a price on lost answer quality it does not: it loses 2.1% there
  against per-knob search's 2.0%, and refuses tenants on 7.7% of the tenant-steps, where joint and per-knob
  search refuse nobody. H9c was registered for `B load` only.
- **H9g is not a case for independent layers.** It says that they lose less than per-knob search. Against
  joint search they lose 0.2% [-0.7, 1.1] under load, which shows neither a loss nor its absence beyond that
  interval, and they pay for never refusing anyone: their cost term is 0.127 higher.
- **The test is not blind.** The settings, the arms' configurations and the tests were chosen after the
  exploratory runs. Only the workloads and their demand were new.
- **Nothing here is a measurement.** The simulator missed its validation target (WP11, WP11b).

## The score computed a second time

A second program, which shares no code with `load_score.py`, read the draw and `load/runs.csv.gz`. D, the master
seed, every demand seed and the round follow from the protocol's rules; the seven means, intervals, p-values
and Holm p-values are the scorer's. Wilcoxon's signed-rank test and a sign-flip test on the same sums
support the same seven claims. That program was not kept. `test_load_record.py`, written from the protocol's
text on 2 January 2027, counts the same again whenever the tests run.
