---
name: ppt-c7b80f0d
description: Turn a research paper (Markdown/TXT/DOCX/PDF/JSON) into a page-by-page academic presentation as a real editable .pptx — one claim per page, figure/table evidence per page, speaker notes per page — with a stdlib-only OOXML fallback when python-pptx is unavailable, and a machine-checked result.json. Use for the "Research Paper to Academic Presentation" challenge (ppt-c7b80f0d) when the task is to build a 6-minute-to-20-minute talk from a paper.
---

# ppt-c7b80f0d — From Research Paper to Academic Presentation

A deterministic, dependency-light skill that turns a paper into a defensible
slide deck:

* every page carries **one claim** plus supporting bullets;
* every page carries an **evidence map** (figure/table/section + locator + quote);
* every page carries **speaker notes** that do not repeat the slide text;
* the deck is a real `.pptx` that opens in PowerPoint/WPS/Keynote and stays
  editable, produced by `python-pptx` when present, or by a **stdlib-only
  OOXML writer** (`zipfile` + hand-written XML) when it is not;
* a `check_deck.py` gate and an `assemble_result.py` reducer produce an honest
  `result.json` (status `ok` / `partial` / `failed`).

## Mount conventions (read this first)

| What | Where |
|---|---|
| Skill package | `/skills/<name>/` — the directory name is this skill's `name`, `ppt-c7b80f0d` |
| Submission entry | `/app/submission/SKILL.md` |
| Task input | `/input/case.json` (machine contract) and `/input/task.md` (human brief) |
| Working directory | `/app/work` (all intermediates: `spec.json`, `deck_plan.json`, `deck.pptx`, `check.json`) |
| Delivery | `/app/output/result.json` (the only file the organizer reads) |
| Figure/table images | resolved relative to each material's path; never hard-coded |

The organizer's `case.json` is the source of truth for `case_id`, title, audience,
duration, slide-count window, template, language and `output_contract`.
`task.md` adds human constraints (page count, bullet limits, required sections);
when the two disagree, follow `case.json` for structure and `task.md` for tone,
and record the conflict under `result.uncertainty`.

## Budget

| Resource | Budget | How this skill stays inside it |
|---|---|---|
| Model requests | 64 | the pipeline makes **0** model calls; parsing, planning, rendering and checking are deterministic |
| Wall clock | 900 s | a 40-page paper parses in ~1 s and renders in ~2 s on a laptop |
| Tokens per response | 16384 | no LLM response is ever requested |

If a future variant does call a model (e.g. for prose polishing), every call must
be counted against the 64-request budget and the count written to
`result.budget.model_requests_used`.

## Usage

```bash
# 1. parse inputs -> spec.json
python scripts/extract_spec.py --input-dir /input --out /app/work/spec.json

# 2. plan + render -> deck.pptx and deck_plan.json
python scripts/build_deck.py --spec /app/work/spec.json \
    --out /app/work/deck.pptx --plan-out /app/work/deck_plan.json \
    --work-dir /app/work

# 3. gate the deck
python scripts/check_deck.py --deck /app/work/deck.pptx \
    --spec /app/work/spec.json --plan /app/work/deck_plan.json \
    --report /app/work/check.json --expect-slides 6

# 4. reduce to the contract
python scripts/assemble_result.py --spec /app/work/spec.json \
    --plan /app/work/deck_plan.json --deck /app/work/deck.pptx \
    --check /app/work/check.json --out /app/output/result.json --copy-deck
```

Every script supports `--help`, validates its arguments, exits non-zero on
failure and never depends on a machine-specific absolute path. `build_deck.py`
also accepts `--writer ooxml` to force the stdlib writer and `--from-plan` to
re-render an edited plan without re-parsing the paper.

## Non-negotiable rules

1. **One claim per page.** The claim is a single sentence at the top of the page;
   bullets support it and must not repeat it.
2. **Every factual value comes from the source.** Numbers, units, model names,
   dataset names and figure/table labels are copied verbatim. If a value is not
   in the parsed source it is not allowed on a slide — `check_deck.py` fails the
   run when it sees an untraceable numeric token.
3. **Every body page has evidence.** At least one `{source_type, label, locator,
   quote}` row, taken from a figure/table caption, a section, or the exact
   paragraph. "See the paper" alone is not evidence.
4. **Speaker notes are mandatory** and must add delivery guidance (focus,
   order, transition, anticipated question), not a copy of the bullets.
5. **Respect the organizer contract.** Slide count window, bullet limit,
   character limit, language, aspect ratio and template come from `case.json`.
   A supplied `.pptx` template is used when `python-pptx` is available;
   otherwise the built-in 16:9 academic layout is used and the substitution is
   recorded in `result.uncertainty.assumptions`.
6. **Editable output only.** No screenshots of slides, no flattened images of
   text, no PDF-only delivery.
7. **Determinism.** Same input → same plan text. Nothing is randomised; no
   network access; no timestamps inside slide text.

## Honest-failure rules

* If a material cannot be parsed (scanned PDF, encrypted file, unsupported
  format), continue with the remaining materials and record the failure in
  `result.uncertainty.unreported`; set `status` to `partial` if the lost
  material was the only source of a requested section.
* If the requested slide count cannot be met with real content, do **not**
  invent filler pages. Deliver fewer pages, mark the run `partial`, and explain
  which roles were dropped in `result.uncertainty.assumptions`.
* If a figure exists only as a caption (no image file), render the page
  text-only and record `figure_image_missing` — never fabricate a chart.
* If `check_deck.py` fails, still write `result.json` with `status = partial`
  (or `failed`), keep the failing check ids, and exit non-zero so the caller
  cannot mistake the run for success.
* Never claim the deck was validated in PowerPoint if only the OOXML package was
  parsed. Say exactly what was checked (zip integrity, XML validity, part graph,
  text, notes, numbers).

## Acceptance checklist

- [ ] `SKILL.md` has YAML frontmatter with `name` and `description`.
- [ ] `python3 -m py_compile scripts/*.py` passes for every script.
- [ ] `examples/minimal` runs extract → build → check → assemble, all exit 0.
- [ ] `examples/negative/negative_test.py` exits 0 and prints four caught faults.
- [ ] The deck opens in `python-pptx` (when installed) and every slide has notes.
- [ ] `result.json` contains every field declared in `case.json → output_contract`.
- [ ] No binary artefacts, caches or credentials inside the package.
- [ ] `result.uncertainty` names every assumption and every unparsed source.

See `README.md` for the measured end-to-end transcript and the negative-test
evidence, `SUBMISSION.md` for the submission route, and `docs/` for the schema
and design notes.
