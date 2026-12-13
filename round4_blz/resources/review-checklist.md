# Review checklist — second pass before delivery

Run after verify_pptx.py passes and the rendered preview exists.
Read the deck as a listener, then as an auditor.

## Listener pass
- [ ] Titles alone, read in order, reconstruct the argument.
- [ ] Each slide makes exactly one claim; no slide needs the previous
      slide's bullets to be understood.
- [ ] Slide count fits the duration budget; timing sum is realistic.
- [ ] Limitations/conditions are a real slide, spoken before Q&A.

## Auditor pass (against the paper, not memory)
- [ ] Every number/unit/method name on every slide matches the paper
      verbatim (spot-check against evidence quotes).
- [ ] Figure/table numbers on slides match the paper's numbering and
      the cited content is actually that figure/table.
- [ ] Schematics are labelled as schematics; measured data is measured.
- [ ] Prior-work results are attributed on-slide.
- [ ] Captions keep units, n, and conditions.
- [ ] Evidence map covers every content slide; locators resolve.

## Deck pass (rendered preview, every page)
- [ ] No overflow, overlap, or text touching slide edges.
- [ ] Body text ≥18pt everywhere; footer legible.
- [ ] Placeholders are visibly placeholders with insertion instructions.
- [ ] Template master/footer/branding intact (if template was given).
- [ ] Notes present on every content slide and add guidance beyond
      the bullets (transition, emphasis, caveats, Q&A backup).

Record findings and fixes in the change record of result.json.
Unresolved items go to limitations — never silently dropped.
