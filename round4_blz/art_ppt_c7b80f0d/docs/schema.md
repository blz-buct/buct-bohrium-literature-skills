# JSON contracts

All artifacts are UTF-8 JSON, written with `ensure_ascii=False`, sorted keys and
2-space indentation. Every writer ignores BOMs when reading (`utf-8-sig`) so files
written by Windows tooling still parse. `schema_version` is `"1.0"` and
`skill_version` is `"1.0.0"` in every artifact this package produces.

```
/input/case.json ──► extract_spec.py ──► spec.json
                                            │
                                     build_deck.py ──► deck.pptx + plan.json
                                            │
                                     check_deck.py ──► check.json
                                            │
                                  assemble_result.py ──► result.json
```

## 1. Input: `/input/case.json`

The platform's case file. The fields this package reads are:

| field | type | meaning |
|---|---|---|
| `case_id` | string | case identifier, copied into every artifact |
| `title` | string | talk title (optional; the paper title is used when absent) |
| `language` | string | `"en"` or `"zh"` (aliases such as `"english"`, `"chinese"` are mapped) |
| `audience` | string | target audience, copied into `result.json` |
| `duration_minutes` | int | talk length, used for the slide-count sanity check |
| `slide_count` | object | `{min, max, target}`; `target` defaults to `round(duration_minutes * 0.75)` when absent |
| `max_bullets` | int | hard cap per slide (default 4) |
| `max_chars_per_bullet` | int | hard cap per bullet (default 110 for `en`, 60 for `zh`) |
| `template` | string/null | path (inside the input dir) to a `.pptx` template, or null for the built-in layout |
| `output_contract` | object | `{required_fields: [...]}`; the platform's required `result.json` fields |
| `materials` | array | `[{path, role}]`; `role` is `"paper"`, `"notes"`, `"figure"`, `"table"` or `"data"` |

Unknown fields are ignored and listed in `spec.diagnostics` only when they look
like contract fields the skill could have honoured (`output_contract` is checked
field by field). Missing `case.json` is an error (exit 3), not a silent default.

## 2. `spec.json` — parsed and planned source material

Top level: `schema_version`, `skill_version`, `generated_at`, `status`, `case`,
`constraints`, `source`, `narrative`, `diagnostics`, `stats`.

- `status`: `"ok"` | `"partial"` | `"failed"`. `failed` is written even when the
  input is unusable, so the platform can see the reason instead of a stack trace,
  and the script still exits non-zero.
- `case`: normalised input (`case_id`, `language`, `title`, `audience`,
  `duration_minutes`, `slide_count{min,max,target}`, `template{path,exists,name}`,
  `output_contract{required_fields,declared_in_case}`, `input_dir`, `task_path`,
  `materials[]`).
- `constraints`: the effective limits actually applied, including
  `budget{model_requests: 64, seconds: 900, tokens_per_response: 16384}`.
- `source`: `title`, `abstract`, `sections[]`, `sentences[]`, `figures[]`,
  `tables[]`, `numbers[]`, `materials[]`. Sentences are split on `.`/`!`/`?` and
  CJK `。！？` with a length floor (`>= 10` characters) so fragments and headings
  do not become slide claims.
- `narrative`: per rhetorical role (`problem`, `approach`, `method`, `setup`,
  `results`, `limitations`, `conclusion`, `future`), a list of
  `{sentence_id, text, locator, locator_text, section_id, section_heading, refs}`.
  Roles are assigned from section headings first and sentence cues second.
- `stats`: `{materials, sections, paragraphs, sentences, figures, tables, numbers,
  usable_sentences}` — the numbers quoted in `result.json.main_result` and used by
  `check_deck.py`.

## 3. `plan.json` — the deck plan

Top level: `schema_version`, `skill_version`, `generated_at`, `case_id`, `status`,
`language`, `audience`, `duration_minutes`, `slide_count{min,max,target,actual}`,
`theme`, `constraints`, `slides[]`, `evidence_map`, `diagnostics`, `spec_path`,
`template`, `layout_check`, `writer`, `render`, `build`.

Each slide:

| field | meaning |
|---|---|
| `index` | 1-based page number |
| `role` | `title`, `problem`, `approach`, `method`, `setup`, `results`, `limitations`, `conclusion`, `future`, `discussion` |
| `layout` | `title` for the cover, `content` for every body page |
| `title` | page title, sentence-cased from the source heading |
| `claim` | one sentence, the page's assertion, taken from `source` |
| `bullets` | up to `max_bullets` supporting sentences, each shortened to the character cap |
| `notes` | speaker notes: `Page focus: <role sentence>. <guidance>.` plus `Question: …` |
| `evidence` | list of `{source_type, label, source_id, locator, quote, quote_truncated}` |
| `evidence_line` | the rendered evidence line, e.g. `Evidence: Results (Sec. 4, para 2): "…"` |
| `source_sentence_ids` | ids of every sentence used on the page |
| `section_ids` | sections those sentences came from |
| `meta` | cover only: `{title, audience, duration_minutes}` |

`evidence_map` maps slide number (as a string) to the slide's `evidence` list and
is what `check_deck.py` cross-checks against the deck text. `writer` records the
writer that produced `deck.pptx`: `ooxml-stdlib` (stdlib fallback) or
`python-pptx` (when installed and selected).

`diagnostics` is a list of `{code, severity, message}`. Typical codes:
`role_skipped` (no unused sentence could ground a page), `slide_count_below_min`,
`slide_count_above_max`, `bullet_shortened`, `template_unsupported`,
`writer_fallback`, `duplicate_claim`, `overflow_estimate`.

## 4. `check.json` — deterministic deck audit

Top level: `schema_version`, `checks[]`, `deck`, `deck_bytes`, `deck_sha256`,
`expect_slides`, `failures[]`, `generated_at`, `plan`, `slide_count`, `spec`,
`status`, `strict`, `summary{checks,passed,errors,warnings}`.

Each check is `{id, category, slide, ok, severity, message, expected?, actual?}`.
`status` is `"pass"` when `summary.errors == 0`, otherwise `"fail"`, and the
process exit code is 0 / 1 accordingly (`--strict` also fails on warnings).
`failures` repeats only the failing checks, which keeps the artifact readable on
the platform side. `slide_count` is the number of pages found in the `.pptx`,
independently of the plan.

## 5. `result.json` — the platform deliverable

Always contains all six `output_contract` fields:

| field | contents |
|---|---|
| `case_id` | copied from the case |
| `status` | `"ok"` / `"partial"` / `"failed"`, never optimistic |
| `main_result` | `title`, `one_line`, `deck_path`, `deck_bytes`, `deck_sha256`, `slide_count`, `audience`, `duration_minutes`, `language`, `check_status` |
| `evidence_map` | slide number → evidence entries (sources: section, paragraph, figure/table label) |
| `render_record` | `writer`, `deck_path`, `deck_bytes`, `deck_sha256`, `actual_slide_count`, `slide_size_in`, `fonts`, `template`, `layout_check`, `zip_entries`, `built_at`, `self_test` |
| `uncertainty` | `policy`, `reported[]`, `unreported[]`, `risks[]`, `assumptions[]` |

Additional keys: `schema_version`, `skill_version`, `generated_at`, `budget`
(`model_requests_allowed: 64`, `model_requests_used: 0`, `note`), `check`
(the whole `check.json`), `compliance` (slide count, bullets per slide, bullet
characters, notes, claims, evidence, numeric fidelity), `contract`
(`required_fields`, `satisfied`, `unresolved_fields`, `declared_in_case`, `note`),
`diagnostics[]`, `slides[]` (planned slide summaries, claims and evidence),
`sources[]`.

`budget.model_requests_used` is always 0: the pipeline is deterministic and
calls no model. `contract.satisfied` is false and `status` degrades to
`"partial"`/`"failed"` whenever a required field cannot be produced; nothing is
invented to make the contract look complete.
