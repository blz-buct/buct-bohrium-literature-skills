# Narrative playbook — paper → claim-evidence deck

The conversion is a structural rewrite, not paragraph slicing. A paper
argues linearly for a reader who can flip back; a deck argues one claim
per slide for a listener who cannot.

## 1. Extract the spine first (before any slide exists)

Write five lines, each with its paper locator:

1. **Problem** — what fails today, for whom, by how much (§1 numbers).
2. **Gap** — why existing approaches do not close it (cite the paper's
   own comparison, not your opinion).
3. **Idea** — the one-sentence mechanism the paper contributes.
4. **Key evidence** — the 2–4 results that carry the claim, each pinned
   to a figure/table. Everything else is support or backup.
5. **Limits** — conditions under which the claim was shown, and where
   it breaks (§Discussion/Limitations). This becomes a real slide.

If a result does not serve the spine, it goes to backup slides or is
cut. Cutting is the job; completeness means the spine is complete.

## 2. Slide budget from duration and audience

| Talk | Content slides | Notes |
|---|---|---|
| 5 min (lightning) | 4–5 | problem, idea, 1–2 evidence, takeaway |
| 10 min | 6–8 | + method sketch, limits |
| 12–15 min | 8–10 | + second evidence line, comparison table |
| 20 min | 11–14 | + ablation/robustness, related-work positioning |
| 30+ min (seminar) | 15–20 | full arc, backup for detail |

Rule: one content slide per 1.5–2 minutes; title and closing are free.
A fixed slide count in the task overrides this table. Audience shifts
the mix, not the count: experts get method/ablation depth; interdisciplinary
audiences get problem framing and plain-language mechanism; general
audiences get story and implications, method compressed to one slide.

## 3. Claim titles (the highest-leverage rule)

- Title = the slide's conclusion: "X cuts Y by 38% at equal cost",
  never "Results", "Experiment 2", "Our method".
- A listener who reads only the titles in sequence must reconstruct
  the whole argument. Test this literally before building.
- One claim per slide. Two claims = two slides or one goes to backup.

## 4. Bullets

- ≤6 per slide, ≤110 characters each, phrases not sentences.
- Numbers, units, method names verbatim from the paper — never round,
  convert units, or "improve" a value in transit.
- Every number on the slide must appear in that slide's evidence quote
  (validate_outline.py enforces this mechanically).

## 5. Figures and tables

- Cite the paper's own numbering (Fig. 2, Table 1) and keep it on the
  slide and in the footer; never renumber.
- Caption keeps units, sample size and conditions. A schematic is
  labelled as a schematic, never presented as measured data.
- Other groups' results are attributed on the slide, not in small print.
- If the artwork cannot be extracted, use a labelled placeholder with
  the caption and insertion instruction — never redraw invented data.
- Big tables: show the rows that carry the claim, full table to backup,
  and say so in the notes.

## 6. Speaker notes (separate from slide text)

Per slide: (a) transition sentence from the previous claim, (b) what to
point at / emphasise, (c) conditions and caveats behind the numbers,
(d) the likely question and which backup slide/figure answers it.
Notes that repeat the bullets are a defect (validator warns).

## 7. Layout discipline

Body ≥18pt, title ≥24pt, caption/footer ≥10.5pt. Overflow is fixed by
splitting or shortening, never by shrinking below the floor. With a
provided template, keep its master/layouts/footers and place content
in placeholders; do not paint over branding.
