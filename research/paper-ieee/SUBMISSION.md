# ICEEICT 2027 submission sheet

**Not used: the paper was not submitted, and the deadline has passed (25 December
2026).** The sheet is kept as a checklist for a later IEEE conference. "Submission
copy" below is the version prepared for this deadline (commit 8788691).

Venue: 7th International Conference on Electrical Engineering and Information &
Communication Technology (ICEEICT 2027), MIST, Dhaka, 28–30 January 2027.
Rules read on 2026-10-23, re-checked on 2026-10-24 (unchanged), from https://iceeict.mist.ac.bd/authors/paper-submission/,
/authors/camera-ready/, /authors/important-dates/ and the CFP PDF. Dates
re-checked on 2026-11-09. The dates, the camera-ready page and the registration
page were read again on 2026-12-24: the later dates had moved and the PDF
eXpress ID had changed. Both are corrected below.

## Deadline

**10 November 2026, "Last Date of Paper Submission (Strictly Final)"**
(important-dates page, read 2026-11-09; the page gives no time of day, so
submit well before the end of 10 November, Dhaka time). (The 25 October
deadline recorded here earlier was extended.)

**Notification 25 December 2026; camera-ready and registration 1 January
2027** (read 2026-12-24; on 2026-11-09 the page said 20 and 27 December). The
dates have moved more than once, so read the page again before relying on them.

**Before submitting:** the IEEE multiple-submission rule below applies. This
paper was also prepared for ECCE 2027; it must not be under review at ECCE
(or anywhere else) while it is submitted here.

## What the rules require, and where the paper stands

| Rule (quoted from the site) | Status |
|---|---|
| "Maximum 6 pages including all figures, tables, and references" | 6 pages |
| "Paper Size: A4" | `a4paper`; PDF reports 595 x 842 pt |
| IEEE double-column template, conference mode | `IEEEtran` (conference) |
| "Type 3 fonts are not allowed. All fonts are to be embedded" | all fonts embedded; none Type 3 (`pdffonts`) |
| "File size: 3 MB" | about 0.35 MB |
| Double-blind: no names, affiliations, addresses, "our previous/earlier work" self-citation, or anything that "directly or indirectly" discloses identity | `\blindtrue`: authors, links and the self-citation hidden; system names replaced by SysX / JC (both lead to the public repository) |
| "similarity index must be less than 30%" (camera-ready: also below 3% from a single source) | at most 1.8% from one other file of the public repository, 4.4% from all of them together (25 December 2026; see "Similarity" below) |
| IEEE multiple-submission policy (linked from the submission page) | the work must not be under review elsewhere: this paper and the journal manuscript in `research/paper-jss/` go out one after the other, never at the same time |

## Similarity: what a report may show

Measured with `python scripts/text_overlap.py <paper>.pdf`: the share of this paper's words,
references left out, that stand in a run of eight or more words in another tracked file.

| Source | Submission copy | Camera-ready PDF |
|---|---|---|
| journal manuscript, `research/paper-jss/main.pdf` | 1.8% | 1.6% |
| thesis, `thesis/report/main.pdf` | 0.7% | 0.8% |
| every tracked file outside this folder, together | 4.4% | 4.1% |

What is still shared is equations, table cells, axis labels, test names and the university's name.

- **An older match is possible.** The journal manuscript was added on 10 November 2026 as an extended
  version of this paper, and up to commit 7bdcc13 it shared 32% of the camera-ready text (35% of the
  submission copy); the thesis shared 3%. Both were reworded on 24 December. A report made from an
  earlier copy of the repository can still show those numbers. If the organizers ask: it is the
  authors' own draft, not submitted anywhere, and the public version has been rewritten.
- **This folder is not counted.** It holds the LaTeX source of this paper, which is public in the same
  repository. A match there is the paper itself.
- The figures given here before (1.2%, 3.8% together) were measured on 24 October, before the journal
  manuscript existed.

## CMT fields (paste as plain text)

**Title** (must match the PDF): The Value of Joint Search in LLM Gateway
Control: A Pre-Registered Simulation Study of Autoscaling, Caching, and Model
Routing

**Subject area / track:** Track 1, Artificial Intelligence and Data Analytics
(topic "Distributed and Cloud Computing").

**Keywords:** autoscaling; large language model serving; semantic caching; model
routing; pre-registered evaluation

**Abstract:** the abstract of `main.tex`, without LaTeX. It mentions no system
name, so it is safe for the double-blind form.

**Authors:** entered in CMT only (not in the PDF). Every co-author needs a CMT
account, and all authors confirm the author order, so fix it before submitting.

**File:** upload `ICEEICT2027_submission.pdf`, built with `\blindtrue` (the
default in `main.tex`). Do not put author names in the file name.

## Camera-ready (if accepted), 1 January 2027

- `main.tex` now holds the corrected text (25 December 2026): thirteen corrections
  found after the submission copy was made, listed in `REVIEW_RESPONSE.md`,
  "Thirteenth round" and "Fourteenth round". A new submission starts from this version.

- Set `\blindfalse` and `\camerareadytrue`: this prints the authors, the real
  system names, the data links and the conference header. The copyright line is
  empty in `main.tex`; type it into `\copyrightline`. The preview PDF shows the line
  the camera-ready page gives, `979-8-3503-8577-9/26/$31.00 ©2027 IEEE`. It still
  has the ISBN of the 2024 conference (the site's own 2024 sample page prints
  `979-8-3503-8577-9/24/$31.00 ©2024 IEEE`), so ask the organizers for the 2027
  line before generating the final PDF.
- The camera-ready version must also fit 6 pages. It does: with `\blindfalse`
  and `\camerareadytrue` the paper builds to 6 pages, header and copyright line
  included, with about five lines left for the authors' e-mail lines. Re-check
  the page count after any edit made during review.
- PDF eXpress conference ID: **72922**. (The page gave 62016X, the 2024 ID, when it
  was first read.)
- Files, with the names the page asks for (PID is the paper ID). `PID.zip` holds
  `PID.pdf` (passed by PDF eXpress), `PID_PDF_Express_Email.pdf` (the pass e-mail),
  `PID_Revision_Summary.pdf`, `PID_Abstract.pdf` (the site's Word template: paper
  ID, title, authors, affiliations, e-mails, abstract) and, for an oral,
  `PID_Video.mp4` (7 minutes) with `PID_Slide.pdf`, or, for a poster,
  `PID_Poster.pdf`. `PID_Copyright.pdf` (the IEEE eCF, reached from the CMT author
  console) is uploaded separately; authors in Bangladesh choose "None of the above"
  as the employment category.
- Registration: one per paper. Pay to the bank account on the registration page with
  the paper ID on the slip, then fill in the registration form. Local author fee:
  BDT 7,000 for an IEEE student member, BDT 9,000 for a student who is not a member
  (read 2026-12-24).
- One author must register and present; no-show papers are not sent to IEEE Xplore,
  and "no refund of the paid fees may be claimed by the no-show author."
