# ppt-c7b80f0d — academic deck skill (challenge `ppt-c7b80f0d`)

A self-contained, deterministic Skill that turns an academic paper plus a slide
brief into a valid, audited `.pptx` deck and a contract-shaped `result.json`.
No network, no model calls, Python standard library only; `python-pptx` is used
when present and a hand-written OOXML writer is used when it is not.

## Requirements

- Python 3.9+ (verified on CPython 3.13.5, Windows 11).
- Standard library only. `python-pptx` is optional and probed at runtime:
  detected -> used for native template styling; missing -> `ooxml_fallback.py`
  writes the OOXML parts directly with `zipfile`.
- Budget: 64 model requests / 900 s / 16384 tokens per response. The pipeline
  spends **0** of them (`result.json.budget.model_requests_used = 0`).

## Mounting on the platform

| inside the sandbox | meaning |
|---|---|
| `/skills/<name>/` | this package, mounted to the submission path below |
| `/app/submission/SKILL.md` | submission entry point (this package's `SKILL.md`) |
| `/input/case.json`, `/input/task.md` | run inputs; paper and assets are referenced from `case.json` |
| `/app/work` | scratch space: `spec.json`, `deck.pptx`, `plan.json`, `check.json` |
| `/app/output/result.json` | the single deliverable |

Run with the working directory at `/app/work`; every script takes absolute paths
and never hard-codes a machine path.

## Pipeline

```
python scripts/extract_spec.py   --input-dir /input --out spec.json
python scripts/build_deck.py     --spec spec.json --out deck.pptx --plan-out plan.json --work-dir .
python scripts/check_deck.py     --deck deck.pptx --spec spec.json --plan plan.json --report check.json
python scripts/assemble_result.py --spec spec.json --plan plan.json --deck deck.pptx --check check.json --out result.json
```

| script | one line |
|---|---|
| `scripts/extract_spec.py` | Parses `case.json` plus materials into source sentences, assigns each a rhetorical role and an evidence locator, and writes `spec.json`; never invents text and reports unparseable material as a diagnostic. |
| `scripts/build_deck.py` | Plans the slides (one claim plus up to N evidence bullets each), fills speaker notes, and renders `deck.pptx` through `python-pptx` or the stdlib OOXML writer. |
| `scripts/check_deck.py` | Audits the produced `.pptx` against the spec and plan (slide count, claim/notes/evidence on every page, bullet caps, numeric fidelity, zip and XML validity) and exits non-zero on any error. |
| `scripts/assemble_result.py` | Merges spec, plan, deck hash and check report into `result.json` with `case_id`, `status`, `main_result`, `evidence_map`, `render_record` and `uncertainty`. |

A convenience example copies `examples/minimal` to a temp dir and runs all four
stages end to end:

```
python examples/run_example.py                    # python-pptx writer, if installed
python examples/run_example.py --writer ooxml     # force the stdlib writer
python examples/run_example.py --keep             # keep the temp workspace
```

## End-to-end evidence (this machine, 2026-12-13)

```
$ python examples/run_example.py
extract_spec.py ... [exit 0]
build_deck.py   ... [exit 0]
check_deck.py   ... PASS deck=deck.pptx slides=6 checks=96 errors=0 warnings=0 [exit 0]
assemble_result.py ... [exit 0]
result.json status=ok case=example-specdec-001 slides=6 deck=48749 bytes
```

```
$ python examples/run_example.py --writer ooxml
extract_spec.py ... [exit 0]
build_deck.py   ... [exit 0]
check_deck.py   ... PASS deck=deck.pptx slides=6 checks=96 errors=0 warnings=0 [exit 0]
assemble_result.py ... [exit 0]
result.json status=ok case=example-specdec-001 slides=6 deck=25013 bytes
```

Deck byte counts vary by a few bytes between runs because the OOXML core
properties carry a build timestamp; slide count and the 96-check audit do not
change.

Both writers pass the same 96-check audit: 6 pages, one unique claim per page,
speaker notes on every page, evidence on every body page, no bullet over
110 characters, no numeric drift from the parsed source, and a zip whose XML
parts parse.

## Negative tests (the checker must fail, not flatter)

`python examples/negative/negative_test.py` copies the minimal case, breaks one
property at a time, and asserts `check_deck.py` exits non-zero and names the
violated check:

```
PASS positive control: 6-slide deck, check exit 0
PASS negative 1/4: expect-slides 7 on a 6-slide deck -> exit 1
PASS negative 2/4: slide 2 without a claim -> exit 1
PASS negative 3/4: slide 3 without notes -> exit 1
PASS negative 4/4: body slide without evidence -> exit 1
ALL NEGATIVE CASES CAUGHT
```

The suite exits 0 only when every injected fault is caught and 1 when one is
missed, so it can gate CI.

## File tree (bytes)

```
  GITHUB_URL.txt                       68
  README.md                            8,089
  SKILL.md                             7,019
  SUBMISSION.md                        3,177
  docs/pipeline.md                     6,310
  docs/schema.md                       7,779
  examples/minimal/case.json           624
  examples/minimal/materials/paper.md  3,605
  examples/minimal/task.md             779
  examples/negative/negative_test.py   6,346
  examples/run_example.py              3,724
  scripts/_common.py                   15,595
  scripts/_layout.py                   8,470
  scripts/assemble_result.py           13,688
  scripts/build_deck.py                43,259
  scripts/check_deck.py                20,907
  scripts/extract_spec.py              51,452
  scripts/ooxml_fallback.py            27,712
  templates/academic-16x9.theme.json   803
```

`19` files, `229,406` bytes in total, largest `51,452` bytes. Limits:
50 files / 500 KB per file / 2 MB total, so all three hold. No binaries, no
`__pycache__`, no credentials, no absolute paths: the only non-text artifacts are
written to `/app/work` at run time.

## What was checked

- `python -m py_compile` on all seven modules under `scripts/` and both example
  drivers: exit 0.
- Every script's `--help`: exit 0; missing or unknown required arguments: exit 2.
- `extract_spec.py` on a missing input dir: writes a `status: failed` spec and
  exits 3 (honest failure, no traceback-only exit).
- Windows UTF-8 BOM in `case.json`: accepted (all JSON readers use `utf-8-sig`).
- Both writer paths tested (`python-pptx` present and forced stdlib fallback):
  same audit result, both decks open as valid zip/OOXML.

## Known limitations

- A role whose source section holds only one sentence cannot fill a page (a claim
  plus at least one supporting bullet is required), so that page is skipped with
  a `role_skipped` diagnostic and the run reports `partial` instead of padding
  the slide with invented text. Papers with very short sections produce shorter
  decks than `slide_count.target`.
- The planner is deterministic and extractive: it selects and shortens source
  sentences, it does not paraphrase, summarise across sections, or translate.
  Wording quality is bounded by the paper's own sentences.
- Figures are placed only when a figure material with a readable file path is
  provided; otherwise figures appear as evidence lines, not as images.
- Template support: a `.pptx` template is honoured only by the `python-pptx`
  writer. The stdlib fallback renders the built-in layout and reports
  `template_unsupported`.
- Fonts are referenced by name (Arial / Microsoft YaHei / Consolas); they are not
  embedded, so a viewer without them substitutes its own.
- `check_deck.py` is a structural audit (OOXML text, geometry estimates, numeric
  fidelity), not a pixel render: overflow is estimated, not measured.
- One language per deck (`en` or `zh`), selected from `case.json`.
- No PDF export, no animations, no charts generated from tables.
- Non-text or malformed materials are skipped with a diagnostic rather than
  repaired.

## Status

Built locally on 2026-12-13 for challenge `ppt-c7b80f0d`. **Not committed, not
pushed**; no network access was used. Intended repository:
https://github.com/blz-buct/buct-bohrium-literature-skills (SKILL.md entry point).
