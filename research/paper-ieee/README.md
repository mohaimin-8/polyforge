# Six-page conference paper (IEEE format, prepared for ICEEICT 2027)

**Status (25 December 2026): not submitted.** The conference closed on 10 November
2026. The paper is kept, corrected, for a later conference: change the header and the
copyright line, and check the new venue's rules. Below, "the submission copy" is the
version prepared for that deadline (commit 8788691).

7th International Conference on Electrical Engineering and Information &
Communication Technology (ICEEICT 2027), MIST, Dhaka. IEEEtran conference
template, A4, two columns, 6 pages including references, double-blind review.
Deadline and rules: `SUBMISSION.md`.

## Files

- `main.tex` – the paper
- `IEEEtran.cls` – IEEE class file
- `figures/*.pdf`, `tables/*.tex` – figures and generated tables (`make_assets.py`)
- `ICEEICT2027_submission.pdf` – the submission copy of 9 November 2026, double-blind;
  superseded by the corrected text
- `ICEEICT2027_camera_ready_preview.pdf` – preview of the final version with
  authors and links: **never upload it for review**
- `ICEEICT2027_corrected_blind.pdf` – the corrected text in the blind layout, for
  comparing with the submission copy; a later blind submission would start from it
- `PID_Abstract.docx` – the abstract in the conference's own Word template. Put in
  the paper ID and the two e-mail addresses, then save it as `PID_Abstract.pdf`
- `REVIEW_RESPONSE.md` – point-by-point responses to the internal and external reviews
- `CHANGES_round11.pdf` – the eleventh round (31 Oct 2026): the second
  external review and three registered follow-up experiments, marked against
  the tenth-round version. See "Eleventh round" in `REVIEW_RESPONSE.md`.
- `main.tex` holds the corrections for the camera-ready version (24 and 25 Dec 2026,
  "Thirteenth round" and "Fourteenth round" in `REVIEW_RESPONSE.md`); the submission
  copy's text is commit 8788691. The PDFs and the Word file named here are in the paper's zip, not in git.
- `CHANGES_round14.pdf` – the thirteenth and fourteenth rounds together, marked
  against the submission copy.
- `CHANGES_round12.pdf` – the twelfth round (9 Nov 2026): the ICEEICT audit,
  marked against the eleventh-round version. This round adds results from new
  registered experiments (CS: three cache-hit curves; BM: the comparators
  under the joint controller's budget; SA: request-level shed accounting), the
  cost-normalisation check, the tier table, the two research questions and the
  count reconciliation. See "Twelfth round" in `REVIEW_RESPONSE.md`.

## Build

```bash
python make_assets.py            # tables and figures from the committed records
pdflatex main.tex && pdflatex main.tex && pdflatex main.tex
```

On Overleaf, upload `main.tex`, `IEEEtran.cls`, `figures/` and `tables/`.

## Switches (top of `main.tex`)

| Setting | Result |
|---|---|
| `\blindtrue` (default) | Review copy: no authors, links or system names (SysX / JC) |
| `\blindfalse` + `\camerareadytrue` | Final version: authors, PolyForge / JCAC, archive links, ICEEICT header and IEEE copyright line |

Both versions build to 6 pages, with the conclusion in the left column of
page 6. The camera-ready version has about five lines left at the end of page 6
for the e-mail addresses. If they push it over, cut repetition, not qualifiers
or conditions.

## Before the camera-ready version

- Put the copyright line ICEEICT sends with its camera-ready instructions into
  `\copyrightline` (near the author block in `main.tex`; it is empty there). The
  preview PDF shows the line on the conference's page, which still has the ISBN of
  2024 (`SUBMISSION.md`).
- Add author e-mail addresses to the author blocks.
