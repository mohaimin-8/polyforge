# Cover letter: Journal of Systems and Software

> Author decisions to make before sending (delete this box):
>
> 1. **Overlapping submissions.** A six-page paper on eleven of the campaigns was
>    prepared for ICEEICT 2027 and an earlier version of it for ECCE 2027. A
>    journal does not review work that is under review elsewhere unless the overlap
>    is disclosed and the journal accepts it. So either send this letter after the
>    conference decision, or withdraw the conference paper first. Then keep one of
>    the two paragraphs marked [A] and [B] below.
> 2. **Contact.** Fill in the corresponding author's e-mail and ORCID here and in
>    `main.tex`, and confirm the CRediT roles printed there.
> 3. **Archive and review copy.** Publish the Zenodo version that contains HELDOUT,
>    WIDTH, the follow-ups, LEVEL and its two re-tests, and REFUSAL, and put its DOI below. The
>    journal's guide describes single-anonymised review (read on 25 December 2026):
>    build and upload the author copy (`.\build.ps1 -Author`), with the names, the
>    repository and the DOI in it. Look at the guide again on the day; if it has
>    changed to double-anonymised review, upload the default build (`main.pdf`)
>    and give the links only here.

[Date]

Dear Editors,

We submit the manuscript "Joint versus per-layer control of large language model
gateways: evidence from pre-registered simulation campaigns" for publication as a
research article in the Journal of Systems and Software.

A gateway that serves large language models to many tenants has three resources to
manage: application replicas, a semantic cache and the choice of model. Each usually
has its own controller, and several published systems report gains from configuring
such resources jointly. We built a joint controller and asked what the coordination
itself is worth when nothing else differs. Fifteen simulation campaigns with 50,724 runs
answer the question, and the protocol and the scoring script of each were committed
before its first run.

The answer is mostly negative. Searching the three resources jointly improved our
objective by 1.6% over searching them one at a time, which lies inside the registered
equivalence margin, and a registered experiment on step length explains why. There is
one exception. If a gateway may refuse requests, and refused requests leave the replicas
idle, two separate loops can keep each other refusing, and joint search gains 5.5 to
20.3%. We registered this finding and tested it on demand drawn from a public random
source after the protocol was public; all twenty tests passed. Deciding the replicas
before the refusals gives most of the gain back without a joint planner. Our own
early gains of 27.5 to 60% over per-layer controllers came from defects in the way we
had set those controllers up. After our audits, one campaign removed the advantages they
had found on both sides: there the joint controller passed one of eleven registered
tests, and its best variant later passed three of nineteen.

We believe this is of use to the journal's readers for two reasons. Engineers who
run such gateways learn that tuned and capped per-layer controllers are the stronger
default, and under which conditions that may change. Researchers who evaluate
self-adaptive systems get seven rules for a fair comparison, each paired with the
error it would have caught in our study and with the size of that error. Every
protocol, run, script and correction is public, and the tables and figures are
regenerated from the archived runs.

[A: keep if the conference paper was accepted or published] A six-page paper on
eleven of these campaigns [was accepted at / appeared in] ICEEICT 2027 [reference,
DOI]; a copy is enclosed. This manuscript goes beyond it with the level-field campaign,
its two re-tests and the registered test on refusals (25,944 of the 50,724 runs), the
accounting of refused requests,
the results per cluster size, the live case study, the full list of registered tests
and an extended discussion of threats to validity. The text was written anew, and the
tables and figures that report the same campaigns contain additional data.

[B: keep if no other version is published or under review] No version of this work
has been published or is under review elsewhere.

The campaigns are also reported in the first author's bachelor's thesis at Rajshahi
University of Engineering & Technology, which the second author supervised. The thesis
is public in the project's repository.

All authors have approved the manuscript and its submission. We have no competing
interests to declare. Code, protocols and data: [repository and DOI].

Yours sincerely,

[Corresponding author, e-mail, ORCID]
on behalf of the authors
