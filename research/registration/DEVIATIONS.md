# WP14 deviations log

Kept as `PROTOCOL.md` section 10 asks: anything done after commit C that the protocol does not
describe, written down when it happens, newest last, and reported with the results. A shard re-run
after the CI service lost it (section 9) is recorded here too, as an event, not a deviation, and so
is a start the draw refused (a tag naming another round than T0's: it fetched no round and ran
nothing, and its run stays in the repository's Actions history).

| when (UTC) | what | why | effect on the results |
|---|---|---|---|
| 2026-12-20 17:40 | The OSF registration that the Status line and section 7 ask for was not made before round 34183619 was due (2026-11-22T13:30:21Z). The author decided on 2026-12-20 to register late, with the same C, D, T0 and round, and to run the campaign on that round once registered. The registration's date is added below when it is made. | Section 7 point 5 allows no alternate round and no re-roll, so freezing again with a new round is not open; not running would leave the registered test without a result. | None on the computation: the round, M and every run's seed are the ones C fixes, and the draw refuses any other round. What changes is the evidence of order: the registry entry postdates the round, so the plan's time stamp before the round is GitHub's T0 for C (tag `wp14-c`, pushed 2026-11-21T13:30:20Z, 24 h before it). Before this entry the repository's Actions history held no run of the `confirmatory` workflow, and round 34183619 had not been drawn. |
