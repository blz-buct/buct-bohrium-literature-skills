# Verification checklist

Run this before declaring a deck done. Every box is something the package can prove
locally; anything you cannot check must be written into `result.json.limitations`
instead of being claimed.

## 1. Inputs and contract

- [ ] `/input/case.json` was read (UTF-8 **or** UTF-8-BOM; `read_json` accepts both).
- [ ] Every contracted output name is handled: `status`, `outputs`, `slides`,
      `evidence_map`, `limitations`, `summary`, `quality_checks`, plus any custom
      field the case defines (arbitrary keys are echoed verbatim).
- [ ] `unfilled_contract_fields` is empty, or every entry is explained in
      `limitations`.
- [ ] Materials used match the case (`materials` list wins; `case*.json`, templates and
      starting decks are never treated as the paper).

## 2. Deck structure (OPC level)

- [ ] `deck.pptx` exists and opens as a zip.
- [ ] `[Content_Types].xml`, `_rels/.rels`, `ppt/presentation.xml`,
      `ppt/_rels/presentation.xml.rels` are present.
- [ ] The slide list in `presentation.xml` matches the slide parts on disk.
- [ ] `python scripts/check_deck.py --pptx OUT/deck.pptx ...` exits 0.

## 3. Slides (content level)

- [ ] Slide count equals `meta.target_slides` (±0), or the shortfall is explained.
- [ ] Every slide has a non-empty title (≥ 3 characters).
- [ ] No `Click to add …` placeholder text survives.
- [ ] Content slides carry 3–5 bullets and speaker notes ≥ 12 characters.
- [ ] No bullet repeats the slide takeaway verbatim.
- [ ] Numbers (`92%`, `12 分钟`, `40 篇`) match the source character-for-character.
- [ ] No text box is estimated to overflow (`text_fit_estimate` in `check_report.json`).
- [ ] Title slide has the deck title, audience/talk length, and no invented author.

## 4. Evidence map

- [ ] `evidence_map.json` exists and lists one entry per slide.
- [ ] Every claim has `quote`, `source`, `section`, `locator`.
- [ ] Every quote appears in the source text (spot-check 3 at random with Ctrl+F).
- [ ] Claims with no traceable sentence are marked `unverified: true`, not silently dropped.
- [ ] `slides[].evidence` ids in `deck_plan.json` resolve to claims in the map.

## 5. Deliverables

- [ ] `result.json`, `summary.md`, `deck_plan.json`, `evidence_map.json`,
      `outline.json`, `check_report.json`, `change_log.json`, `usage.json` are all in
      `/app/output`.
- [ ] `result.json.outputs` lists only files that actually exist (with sizes).
- [ ] `result.json.verification.ok` is `true`; otherwise `status` is not `PASS`.
- [ ] `usage.json` records 1 request and the wall time (budget: 64 requests / 900 s).

## 6. Honesty

- [ ] Backend recorded truthfully (`python-pptx` vs `ooxml-stdlib`).
- [ ] Preview method recorded truthfully (`schematic` is **not** a PowerPoint render).
- [ ] Missing images / unsupported formats listed in `limitations`.
- [ ] Edit instructions that could not be applied are listed in `change_log.json` and
      `limitations`, never silently skipped.
- [ ] No invented citation, author, affiliation, date, or metric anywhere in the deck.

## 7. Negative tests (do once per package change)

```bash
python scripts/check_deck.py --pptx broken.pptx --out /tmp/check.json   # must exit 1
```

- [ ] Emptying every `<a:t>` on one slide makes `check_deck.py` fail with
      `empty slides: [n]`.
- [ ] Corrupting one `slideN.xml` makes it fail with `XML parse error`.
- [ ] Deleting a slide part makes it fail with `missing part`.
- [ ] A 50 %-truncated `.pptx` fails with `cannot open as zip`.
