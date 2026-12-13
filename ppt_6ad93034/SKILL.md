---
name: academic-evidence-deck
description: Generate or edit an academic .pptx from a paper, report, or pasted material (Markdown/TXT/DOCX/text-layer PDF), optionally filling a template or applying revision instructions, with a verbatim evidence map (claim → quote → section → line), an OPC-level self-check, and a contract-conformant result.json. Use when a task gives you a paper and asks for slides, a deck, a presentation, or a PPT, or gives a starting deck plus edit instructions; especially when the deliverable contract mentions evidence mapping, citations, page structure, or result.json.
---

# Academic evidence deck

Build a deck that can be **interrogated**: every claim on a slide must be a verbatim
quote from the source, and every quote must be locatable by section and line. The
pipeline is deterministic, offline, and needs no API key.

## When to use

- A case supplies a paper/material and asks for a presentation (生成 PPT / 演示文稿 /
  slides / deck), with or without a page count.
- A case supplies a starting `.pptx` plus revision notes → edit mode.
- A case supplies a `.pptx` template and asks to fill it → template mode.
- The output contract mentions `evidence_map`, `citations`, `slides`, `result.json`.

## Budget and environment

- Budget: **64 requests / 900 seconds** per case. One local run uses **1 request,
  0 model calls, < 2 s**; reserve the rest for reading materials and fixing failures.
- Python 3.8+, standard library only. `python-pptx` is used when importable; otherwise
  the stdlib OOXML writer takes over automatically. Do not `pip install` anything.
- Inputs: `/input`. Outputs: `/app/output`. Scripts run from the package root:
  `python scripts/<name>.py`.

## Workflow

### 1. Read the case and the material

```bash
python scripts/build_deck.py --input /input --work /app/work --out /app/output
```

The entry point already does steps 2–6. Read its stdout JSON, then inspect:

- `/app/output/deck_plan.json` — the deck skeleton (order, bullets, takeaway, visuals)
- `/app/output/evidence_map.json` — claim → quote mapping
- `/app/output/check_report.json` — every check with numbers

If the material is a `.docx`, `.pdf` with a text layer, `.md`, `.txt`, `.tex` or
`.rst`, nothing else is needed. If `/input` contains no readable text, stop and write
a `FAILED` result with the concrete reason — never invent content.

### 2. Extract structure (standalone)

```bash
python scripts/extract_outline.py --input /input/paper.md --out /app/work/outline.json
```

Produces `title`, `sections` (level + heading + role hints), `bullets`, `figure_refs`,
`table_refs`, `numbers`, `warnings`. Check that the section roles are plausible
(`摘要/引言/方法/实验/局限/结论` or English equivalents); if a section is mis-roled,
fix `deck_plan.json` rather than the outline.

### 3. Plan the pages

`plan_deck.py` builds the plan from the outline:

- fixed spine: cover → agenda → (overview) → body sections → limitation → conclusion
  → closing;
- 3–5 bullets per content slide, each ≤ 110 characters, clipped at clause boundaries
  only (never paraphrase);
- one takeaway per slide that does **not** repeat a bullet;
- results slides turn Markdown tables into `指标 — 基线 v；本文 v` bullets so numbers
  survive;
- trims to `requirements.target_slides` by dropping `discussion → related → overview →
  background` first, and reports the shortfall in `limitations` when it cannot reach
  the target.

Budget one page per source section, minus the fixed spine. If the target is smaller
than the number of sections, merge the two shortest body sections into an overview.

### 4. Render

Auto (recommended):

```bash
python scripts/build_deck.py --input /input --work /app/work --out /app/output
```

Force the zero-dependency writer (useful when python-pptx output looks broken):

```bash
python scripts/build_deck.py --input /input --work /app/work --out /app/output --backend ooxml
```

Template:

```bash
python scripts/build_deck.py --input /input --work /app/work --out /app/output \
  --template /input/template.pptx
```

Edit (no regeneration; only matching runs are rewritten):

```bash
python scripts/build_deck.py --input /input --work /app/work --out /app/output \
  --mode edit
```

### 5. Self-check

```bash
python scripts/check_deck.py --pptx /app/output/deck.pptx \
  --plan /app/output/deck_plan.json --evidence /app/output/evidence_map.json \
  --result /app/output/result.json --case /input/case.json \
  --out /app/output/check_report.json
```

Exit `0` = pass. On `1`, read `errors` in `check_report.json`; the usual causes are an
empty slide, a missing title, an untraceable bullet, or a `result.json` field that the
assembler could not fill. Fix the plan or the source mapping, rebuild, re-check. Do
**not** silence a check by deleting it.

### 6. Assemble the contract result

`build_deck.py` already writes `result.json` and `summary.md`. To re-assemble after a
manual fix:

```bash
python scripts/assemble_result.py --case /input/case.json --out /app/output \
  --plan /app/output/deck_plan.json --evidence /app/output/evidence_map.json \
  --check /app/output/check_report.json --change-log /app/output/change_log.json
```

Rules:

- `output_contract` keys are matched case-insensitively against known fields; unknown
  keys are echoed with `null` and listed in `unfilled_contract_fields`;
- `status` is `PASS` only when the checker passed, `PARTIAL` when a deck exists but a
  check failed, `FAILED` when no deck was produced;
- `limitations` must state every unimplemented or degraded behaviour (text-first
  fallback, schematic preview, skipped images, unmatched edits, shortfall pages).

## Failure handling (honest, not heroic)

| Situation | What to do |
| --- | --- |
| No readable text in `/input` | write `result.json` with `status: FAILED`, list searched paths, exit non-zero |
| python-pptx missing | stdlib backend runs automatically; say so in `limitations` |
| Template has pre-existing slides | appending only; report that the template must start empty |
| `find` string not found for an edit | keep the deck unchanged for that item; `change_log.json` says `applied: false`; mention it in `limitations` |
| Preview cannot be rendered | keep PNG schematic preview and label it `schematic`, never call it a render |
| Target page count unreachable | produce what the material supports; report the shortfall |

## Deliverable checklist (before you answer)

- `deck.pptx` opens; `check_deck.py` exits 0; slide count matches the plan.
- `result.json` exists, has `case_id`, `status`, `outputs`, `slides`, `limitations`,
  and no unexplained `unfilled_contract_fields`.
- `evidence_map.json` quotes are verbatim (spot-check 3 with search).
- `limitations` names the backend and every degraded capability truthfully.
- No invented citation, author, date, institution, or metric anywhere.
