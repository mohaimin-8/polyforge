# Release checklist — what goes out with the paper, and who does it

Everything the paper attaches or points at, in one place, with the state it
is in. Items marked **done** are maintained by scripts and gates and need no
hand; items marked **human** need an account, a name, or a payment method
and cannot be automated from this repo. (Revised 2026-09-16; the July
version predated the evidence site, the AWS sittings and the caption gate.)

## 1. Figures and captions — done, gated

- `eval/results/figures/fig01`–`fig23` as vector PDF + 600-DPI PNG;
  `content/*.json` is what each one plots; `FIGURES.md` is every caption.
- `python scripts/reproduce.py` rebuilds all 23 and fails on any figure that
  plots different data, carries a different caption, or has no caption.
- Every committed figure is in at least one document (`docs/THESIS_DRIFT.md` §3
  lists none left out, 2026-12-23).

## 2. Records and pre-registrations — done, gated

- 94 records regenerate byte-identically (`scripts/reproduce.py`; CI
  `reproduce` job; 23 figures with identical plotted data and captions); 18
  more carry a stated reason in `UNGATED`; 66 pre-registrations;
  `check_preregs.py` proves no registered text moved after its result existed,
  and `check_prereg_timing.py` judges that 79 of the 81 campaigns with run data
  ran after their protocol (the other 2 are disclosed). Counts as of 2026-12-25.
  By GitHub's own clock nine protocols arrived after their first run, all disclosed
  (`PUSH_ANCHORS.md`, 2027-01-02).
- `research/analysis/RECORDS_INDEX.md` (generated) enumerates all of them;
  `OSF_REGISTRATION.md` carries the 29 OSF rows.
- [ ] The 9 protocols written after the OSF mirror (FAIR_J, STRUCTURAL_MISMATCH,
      RETUNED, WAVE4_REPLICATION, JOINTNESS, ACTUATION, QUALITY, HELDOUT, WIDTH)
      are git-only; upload the files `research/analysis/PREREG_*.md` themselves.
      Their pushes carry server-side times (GitHub Actions run creation), which
      are the pre-run anchor for all nine. Software Heritage (checked against its
      API 2026-10-22): JOINTNESS/ACTUATION were archived before their first run
      (save 2560095, snapshot 10:10:04Z); QUALITY's snapshot (save 2560208) came
      at 11:02:16Z, after its campaign started, so it is a post-start witness
      only; the HELDOUT (2560399) and WIDTH (2568089) requests were accepted but
      their archival visits failed, so neither has a snapshot. (This item said
      HELDOUT was archived; corrected 2026-10-22.) **Human:** add them to the OSF
      project as a post-run registration, stated as such.
- [ ] Nine more protocols followed and are git-only too. LEVEL, LEVEL_LAG and
      LEVEL2 were pushed before their first runs, and REFUSAL half an hour before the
      public random round its seeds are made from was due; REVIEWER_FOLLOWUP,
      TRACE_AUDITED, CACHE_SENSITIVITY, BUDGET_MATCHED and SHED_ACCOUNTING were
      committed before their runs and published afterwards. **Human:** add them in the
      same post-run registration.
- [x] Programme 2's WP14 and H8 registered on OSF on 2026-12-26, late and marked so:
      https://osf.io/vmyus (WP14, public before its runs) and https://osf.io/mzetn
      (H8, which was not run; H11 was, in its place).
- [ ] Programme 2's later protocols are git-only, each fixed in public before its
      runs: H9 by its push (`research/registration/PROTOCOL_LOAD.md`), and by two public
      time stamps each H10 (`PROTOCOL_MEMORY.md`, same folder), its check
      (`CHECK_REQUESTS.md`), H12 (`PROTOCOL_QUEUE.md`), WP11c
      (`testbed/validation/PROTOCOL_V3.md`), H11
      (`testbed/h11/PROTOCOL_H11.md`) and the GPU test (`testbed/gpu/PROTOCOL_GPU.md`).
      **Human:** add them to the post-run registration as well.
- [x] OSF mirror registered 2026-09-19: **https://doi.org/10.17605/OSF.IO/DYZKV**
      (all 48 protocols + index + commit map, frozen and public; project
      https://osf.io/wt7em/). A post-run witness, stated as such; the git
      push timestamps stay the pre-run anchor.

## 3. Zenodo deposits — published 2026-09-17; two uploads are due

- [x] `eval/zenodo_creators.json` (author as creator with ORCID
      0009-0003-3254-9532; supervisor as contributor, role Supervisor)
- [x] `cd eval && python scripts/archive_zenodo.py` — 1023 files, 49.8 MB,
      SHA-256 manifest, no placeholder
- [x] Published. **Cite the concept DOI https://doi.org/10.5281/zenodo.22801195**
      (always the latest version). Versions: v1 10.5281/zenodo.22801196
      (2026-09-17, 1023 files); v2 10.5281/zenodo.22807022 (2026-09-17,
      1025 files, adds docs/COMMIT_MAP.md); v3 10.5281/zenodo.23542675
      (2026-10-21, 1082 files: every campaign through QUALITY; HELDOUT ran
      after it — its export is in the repository, its DuckDB goes in v4).
      (Islam, M. M. (2026). PolyForge evaluation artifact: pre-registered
      controller-comparison campaigns (harness, baselines, raw results,
      live-run data, IaC) [Dataset]. Zenodo.)
- [x] DOI in `README.md`, `docs/REPRODUCE.md`, the thesis (traceability
      appendix, discussion, `references.bib` entry `polyforge2026zenodo`)
- [ ] **Human:** publish version 4 of this deposit. Version 3 stops at QUALITY.
      Since then 27 run databases and 11 protocols were added (HELDOUT, WIDTH,
      REVIEWER_FOLLOWUP, TRACE_AUDITED, CACHE_SENSITIVITY, BUDGET_MATCHED,
      SHED_ACCOUNTING, LEVEL, LEVEL_LAG, LEVEL2, and REFUSAL, whose runs are four
      CSV files instead of databases), and the conference paper, the
      journal manuscript and the thesis cite this DOI for their run data. Rebuild
      with the command above, upload as *New version*, add the version DOI to the
      list; citations do not change. The builder now takes every tracked file with
      the bytes of the last commit, whatever line ends a Windows checkout has (the
      build of 2026-12-25 held 138 files with CRLF), and refuses a file changed
      since the commit.
- [ ] **Human:** publish programme 2's deposit as a record of its own
      (`scripts/bundle_programme2.py`; the steps are in `research/PROGRAMME2.md`).

## 4. Evidence site — LIVE (2026-09-17)

- **https://mohaimin-8.github.io/polyforge/** — every record, pre-registration
  and figure with its caption, rebuilt by `.github/workflows/pages.yml` on
  every push to main (`PAGES_ENABLED=true`, source: GitHub Actions).
- [x] Repository public (2026-09-17); CI green on main, 12/12 jobs.
- [x] `scripts/test_build_pages.py` fails on a gated record without a page, a
      dead link, or two builds that differ.

## 5. Images and charts — public (2026-09-19)

- [x] Tag `v1.0.0` → `release.yml` built, SBOM'd and cosign-signed
      `ghcr.io/mohaimin-8/polyforge/{control-plane,ai-gateway,operator,planner}:v1.0.0`
      and pushed both charts as OCI packages
      `oci://ghcr.io/mohaimin-8/polyforge/charts/{polyforge-operator,polyforge}:1.0.0`
      (the chart's OCI tag is the release tag, not `Chart.yaml`'s `version`).
- [x] All six packages set to Public by the owner (2026-09-19); verified
      anonymously: every tag list answers HTTP 200 and
      `helm pull oci://ghcr.io/mohaimin-8/polyforge/charts/polyforge-operator --version 1.0.0`
      succeeds with no login.
- [x] Tag `v1.0.1` (2026-10-16) → `release.yml` passed its govulncheck gate, then
      built, SBOM'd and cosign-signed all four images at `:v1.0.1` and pushed
      both charts at OCI tag `1.0.1` (charts `polyforge` 0.2.1 /
      `polyforge-operator` 0.3.1, appVersion `v1.0.1`). Verified anonymously: all
      four `v1.0.1` manifests answer HTTP 200 and `helm pull
      oci://ghcr.io/mohaimin-8/polyforge/charts/polyforge-operator --version 1.0.1`
      succeeds with no login. v1.0.1 carries the go1.26.9 toolchain and the
      planner/operator fixes of 2026-10-16; **superseded by v1.0.2** (below); never install v1.0.0, whose
      images carry go1.25.14 and known advisories.
- [x] Tag `v1.0.2` (2026-10-22): GO-2026-6809 (`crypto/x509`, reachable) was
      published after v1.0.1 shipped; go1.26.10 fixes it. Release gate, four
      signed images and both charts (OCI `1.0.2`; `polyforge` 0.2.2,
      `polyforge-operator` 0.3.2, appVersion `v1.0.2`) all green; superseded by
      v1.0.3 (below). See `docs/SECURITY.md`.
- [x] Tag `v1.0.3` (2027-01-02): seven advisories published after v1.0.2, six in the
      standard library and `x/net` (GO-2026-6859, 7037, 7039, 7049, 7051, 7052) and
      one in OpenTelemetry (GO-2026-6974), and three of 2026-12-29 on its trace
      exporter, are fixed in `go.mod` (go1.26.12, `x/net` v0.64.0, OpenTelemetry
      v1.48.0). The v1.0.2 images carry them. The Go Dockerfiles had pinned
      `golang:1.26.10` for H8's sake; H8 is not run, so they and the planner's base
      image were moved on 2027-01-01, and CI now builds and starts all four images.
      Run 53259508133: release gate, four signed images and both charts (OCI `1.0.3`;
      `polyforge` 0.2.3, `polyforge-operator` 0.3.3, appVersion `v1.0.3`) all green.
      Verified anonymously: all six manifests answer HTTP 200, and `helm pull` of both
      charts succeeds with no login. **Install v1.0.3.**
- [ ] Optional: register the chart on artifacthub.io.

## 6. Live evidence — done

The live sittings that the paper cites ran on rented hosts and are in the
gate as records: the 24 h CRUD-plane soak (`RESULTS_LIVE_SOAK_V8.md`), the
multi-node sitting (`RESULTS_MULTINODE.md`), the trace-driven cluster
(`RESULTS_TRACE_LIVE.md`), and the three-knob live plane B1/B1′/B1″
(`RESULTS_WAVE4_LIVE_PLANE.md`, `RESULTS_WAVE4_CALIBRATED.md`,
`RESULTS_WAVE4_DWELL.md`; runbook `WAVE4_RENTED_HOST_RUNBOOK.md`). Every box
is terminated and the AWS key is deactivated; nothing is running.

## 7. The text — current with the records of 2026-12-25

`thesis/report`, `thesis/slides`, `docs/DEFENSE_QA.md` and `docs/DEMO.md` say what
the records say now, the level-field campaigns and programme 2 included.
`docs/THESIS_DRIFT.md` (generated; CI keeps it current) lists no withdrawn claim
made bare, no record left uncited and no figure left out. The manuscripts are
`research/paper-jss/` (programme 1) and `research/paper-p2/` (programme 2, a
draft); the FGCS draft (`research/paper/`) is superseded. Not in the texts yet: the
results since 2026-12-27 (WP11c, WP14, H10 with its check, H11, H12, the GPU test), where the thesis and
`research/paper-p2/` still say pending, H8 among them. Left for the author: the e-mail
address and funding statement there, and the red fields on the thesis's first pages
with its date (`thesis/README.md` lists them).

## 8. Submission-adjacent — human

- [ ] arXiv preprint, journal submission, artifact-track application
- [ ] Demo video (optional): kind cluster up → `helm install` → apply
      `tenant-acme.yaml` → load → replicas + cache move together on Grafana
