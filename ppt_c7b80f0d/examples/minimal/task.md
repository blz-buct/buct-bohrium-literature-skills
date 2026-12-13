# Task: 8-minute conference talk from the attached paper

Turn `materials/paper.md` into a 6-slide academic talk for systems researchers.

Hard constraints:

- Exactly 6 slides, 16:9, at most 4 bullets per slide and at most 110 characters per bullet.
- Every page carries one claim; every claim must be traceable to a figure, table, section or quoted sentence in the paper.
- Speaker notes are required and must not repeat the slide text.
- Keep measured values, units and figure/table numbers exactly as written in the source.
- The organizer template (when supplied as `template` in `case.json`) must be used; the built-in academic layout is only a fallback.
- Return `result.json` with the case id, status, main result, page-level evidence map, render record and uncertainty.
