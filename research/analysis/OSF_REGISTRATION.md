# OSF prospective registration — mirror index (closes DEFENSE_QA #17)

DEFENSE_QA #17 concedes that git-push forensics is a weaker pre-registration
anchor than an external registry, and commits: "New experiments will mirror
their pre-registrations to an external registry (OSF) prospectively." This
file is the registry-ready mirror. Every protocol below was **committed and
pushed before its first run** (or, for the deferred live protocols, before
any live number exists); the git push is the primary timestamp anchor and
the OSF registration is the independent secondary witness.

*Corrected 2027-01-02:* that sentence is not true of four protocols below. By GitHub's
own log, `PREREG_EVICTION_PARITY` and `PREREG_ORDER_PERMUTATION` were committed after
their first runs, and `PREREG_V2` and `PREREG_TIER_RATIO_V2` were committed before them
but pushed only afterwards (`docs/PUSH_ANCHORS.md`).

## REGISTERED 2026-09-19 — one frozen mirror of all 48 protocols

**OSF registration DOI: https://doi.org/10.17605/OSF.IO/DYZKV** (public; project https://osf.io/wt7em/,
registration https://osf.io/dyzkv/, template "Open-Ended Registration",
registered 2026-09-19T07:24:22Z). The registration freezes all 48
`PREREG_*.md` files, this index and `docs/COMMIT_MAP.md` as pushed.

**What it witnesses, stated exactly.** It was made *after* every campaign
had run, so it is not a pre-run timestamp for any protocol; the git push
timestamp per row below remains the primary pre-run anchor and
`scripts/check_preregs.py` proves from the history that no registered text
was altered after its result existed. What OSF adds is an independent,
DOI-bearing, non-editable copy of the protocols exactly as pushed — the
external witness DEFENSE_QA #17 promised. One registration was made rather
than 29, because a per-protocol registration made today would carry the
same post-run date and add nothing; the per-row "OSF DOI" column therefore
carries this single DOI.

## Registry rows (git anchor is the pre-run evidence; the OSF DOI is the post-run witness)

| protocol file | closes | git commit | pushed (ISO 8601) | executed | OSF DOI |
|---|---|---|---|---|---|
| `PREREG_TIER_RATIO.md` | DEFENSE_QA #15 | `d34a9ce` | 2026-07-16T12:47:08+06:00 | yes (session 20, RESULTS_TIER_RATIO.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_HK_ADOPTION.md` | DEFENSE_QA #16 | `d34a9ce` | 2026-07-16T12:47:08+06:00 | session 20 | 10.17605/OSF.IO/DYZKV |
| `PREREG_CHAOS_SIM.md` | DEFENSE_QA #19 (sim) | `d34a9ce` | 2026-07-16T12:47:08+06:00 | session 20 | 10.17605/OSF.IO/DYZKV |
| `PREREG_PSEUDO_TENANT.md` | DEFENSE_QA #18 | `d34a9ce` | 2026-07-16T12:47:08+06:00 | yes (session 20, PSEUDO_TENANT.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_WIRE_ATTACK.md` | DEFENSE_QA #19 (security, live) | `6c12921` | 2026-07-16T13:24:16+06:00 | deferred (Codespace) | 10.17605/OSF.IO/DYZKV |
| `PREREG_LIVE_CHAOS_P99.md` | DEFENSE_QA #19 (chaos, live) + #11 (p99) | `6c12921` | 2026-07-16T13:24:16+06:00 | deferred (Codespace) | 10.17605/OSF.IO/DYZKV |
| `PREREG_LM_ADOPTION.md` | DEFENSE_QA #16 (latency-model half) + #24 | `7519958` | 2026-07-18T23:57:47+06:00 | yes (session 24, RESULTS_LM_ADOPTION.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_MIXTURE_P95.md` | DEFENSE_QA #24 (mixture percentile) | `7519958` | 2026-07-18T23:57:47+06:00 | session 24 | 10.17605/OSF.IO/DYZKV |
| `PREREG_TIER_WU.md` | DEFENSE_QA #24 (tier capacity coherence) | `7519958` | 2026-07-18T23:57:47+06:00 | session 24 | 10.17605/OSF.IO/DYZKV |
| `PREREG_COORD_GAP.md` | DEFENSE_QA #25 (solver exactness) | `14636fc` | 2026-07-19T00:02:30+06:00 | yes (session 24, COORD_GAP.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_MOVE_CLAMP.md` | DEFENSE_QA #25 (actuation-clamp violation) | `6cfe29f` | 2026-07-19T00:11:08+06:00 | session 24 | 10.17605/OSF.IO/DYZKV |
| `PREREG_PLANNER_CELLS.md` | DEFENSE_QA #13 (scale) | `c898b5a` | 2026-07-16 (session 21) | yes (session 21, PLANNER_CELLS.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_PLANNER_CELLS_DEALIAS.md` | DEFENSE_QA #13 (scale, confound follow-up) | `54dde6e` | 2026-07-16 (session 21) | yes (session 21, PLANNER_CELLS_DEALIAS.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_DEGRADE.md` | gap 4.4 (graceful-degradation policy) | `57a8a4d` | 2026-07-19T03:27:44+06:00 | yes (session 25, DEGRADE_PROBE.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_WAVE4_LIVE_PLANE.md` | DEFENSE_QA #21 (three-knob live plane) | `796c223` | 2026-07-17T21:40:46+06:00 | yes (session 48, RESULTS_WAVE4_LIVE_PLANE.md: WL-H1 FAIL as scored, WL-H2 PASS x16) | 10.17605/OSF.IO/DYZKV |
| `PREREG_WAVE4_CALIBRATED.md` | DEFENSE_QA #21 (follow-up: one changed factor, the corrected controller; 4 dated amendments after the registered text) | `054090e` | 2026-09-15T15:43:55+06:00 | yes (session 48, RESULTS_WAVE4_CALIBRATED.md: WL-H1' PASS, WL-H4 PASS x4) | 10.17605/OSF.IO/DYZKV |
| `PREREG_WAVE4_SIM_TRANSFER.md` | DEFENSE_QA #21 (does the simulator transfer once its plant is fitted to the live evidence; frozen fit rule) | `24ea1e9` | 2026-09-16T04:49:30+06:00 | yes (session 48, RESULTS_WAVE4_SIM_TRANSFER.md: WL-H3' PASS 3 of 4, control 1 of 4) | 10.17605/OSF.IO/DYZKV |
| `PREREG_WAVE4_DWELL.md` | DEFENSE_QA #21 (damping the corrected controller's replica oscillation) | `dae1eb8` | 2026-09-16T11:05:03+06:00 | yes (session 48, RESULTS_WAVE4_DWELL.md: WL-H6 FAIL, WL-H7 FAIL as scored) | 10.17605/OSF.IO/DYZKV |
| `PREREG_TRACE_AZURE.md` | DEFENSE_QA #12 (second real trace) | `0b96d70` | 2026-07-19T16:11:38+06:00 | yes (session 27, RESULTS_TRACE_AZURE.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_CONCURRENCY.md` | DEFENSE_QA #22 (2026-stack reactive arm) | `33ab619` | 2026-07-19T16:19:52+06:00 | yes (session 27, RESULTS_CONCURRENCY.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_TENANT_SCALE.md` | DEFENSE_QA #13 (end-to-end width) | `8e01ce6` | 2026-07-19T16:24:11+06:00 | yes (session 27, RESULTS_TENANT_SCALE.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_LEARNED_CONTROL.md` | DEFENSE_QA #26 (why not RL?) | `3a7528a` | 2026-07-22T00:19:46+06:00 | yes (session 29, RESULTS_LEARNED.md) | 10.17605/OSF.IO/DYZKV |
| `PREREG_RISK_MPC.md` | DEFENSE_QA #27 (SLO-tolerance dial) | `0e73ec1` | 2026-07-22T00:53:16+06:00 | yes (session 29, RESULTS_RISK.md — both gates FAIL, published null) | 10.17605/OSF.IO/DYZKV |
| `PREREG_RISK_BUDGET.md` | DEFENSE_QA #27 (one-changed-factor follow-up) | `7595819` | 2026-07-22T02:28:18+06:00 | yes (session 30, RESULTS_RISK_BUDGET.md — RB-H1 PASS, RB-H2/H3 FAIL) | 10.17605/OSF.IO/DYZKV |

Prior-campaign preregs (PREREG_V2/V3/VTC/TRACE/TRACE2) predate this OSF
commitment and remain git-anchored only, as disclosed in DEFENSE_QA #17;
they are listed here for completeness and may be registered retroactively as
"registration of existing analysis" if the venue prefers, clearly labeled as
such — never as prospective.

| prior protocol | git commit (pushed pre-run) |
|---|---|
| `PREREG_V2.md` | 9c85610 |
| `PREREG_V3.md` | 5dab1de |
| `PREREG_VTC.md` | 5e0914d |
| `PREREG_TRACE.md` | 050ff63 |
| `PREREG_TRACE2.md` | 825c349 |

Reproduce the anchors: `git log --diff-filter=A --format="%h %cI" -- research/analysis/<file>`
(the commit that ADDED the file; `git log -1` returns the latest commit touching it, which
for a protocol with post-result amendments is the results commit -- audit 2026-09-26).
This table covers 29 protocols; 51 exist as of 2026-09-26, and
`scripts/check_prereg_timing.py` judges every campaign against its protocol in CI.
