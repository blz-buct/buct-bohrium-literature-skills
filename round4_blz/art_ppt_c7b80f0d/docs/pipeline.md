# Pipeline design — how a paper becomes a checked deck

Four stages, four JSON contracts, no model calls. Each stage can be re-run alone
and every stage fails loudly.

```
/input/case.json + /input/task.md + materials
        │
        ▼  extract_spec.py          (read, normalise, segment)
   spec.json  ── sections, sentences, figures, tables, numeric facts, narrative
        │
        ▼  build_deck.py            (plan narrative, render, write notes)
   deck_plan.json  ── pages: role/title/claim/bullets/notes/evidence
   deck.pptx       ── python-pptx when available, stdlib OOXML otherwise
        │
        ▼  check_deck.py            (independent gate, stdlib only)
   check.json      ── pass/fail per rule: count, claim, bullets, notes, numbers
        │
        ▼  assemble_result.py       (contract reducer)
   result.json     ── status + main_result + evidence_map + render_record + uncertainty
```

## Stage 1 — `extract_spec.py`

* Resolves `case.json` / `task.md` (also `--case`, `--task`, `--material`), so
  the same script works in-container (`/input`) and on a laptop.
* Parses Markdown/TXT directly; DOCX through the OOXML text model inside the
  zip; PDF through `pdftotext` when installed, else a bounded text heuristic;
  JSON materials are walked for strings.
* Segments into sections → paragraphs → sentences. Every unit keeps a locator
  (`paper L12`, `1 Introduction`) so a slide can point back to the paper.
* Detects `Figure N.` / `Table N.` captions, Markdown images and their on-disk
  paths (relative to the material, not to the machine).
* Collects **numeric facts** only when they carry a unit or a decimal, so
  "41.2%", "2.7x", "18.4 ms" are kept while section numbers and years are not.
* Builds the narrative buckets (`problem/approach/method/setup/results/
  limitations/conclusion/future`) with cue patterns per language (EN/ZH).
* Writes `status = ok | partial | failed` plus `diagnostics`; exits 2 on missing
  input, 3 when no usable text was found, 4 in `--strict` mode when the spec is
  partial.

## Stage 2 — `build_deck.py`

* `Planner` assigns a role sequence to the page budget (title, problem, gap,
  contributions, approach, method, setup, results, results2, limitations,
  conclusion, future, discussion), then drafts each page:
  claim = the role's strongest unused sentence; bullets = the next 0–4
  supporting sentences, shortened clause-wise to the character limit without
  breaking numbers from their units.
* Each page gets an **evidence map** row from the source paragraph/caption, and
  **speaker notes** with five lines: page focus, delivery order, evidence
  location, transition to the next page, anticipated question.
* `compose_slide()` (in `_layout.py`) is the single layout authority: it returns
  boxes in inches and is consumed by both renderers, so the python-pptx deck and
  the stdlib deck have identical geometry.
* Writer selection: `--writer auto` uses python-pptx if importable, otherwise
  `ooxml_fallback.build()` — a zip with `[Content_Types].xml`, package rels,
  presentation, one slide + notes slide per page, blank layout, master, two
  themes and docProps. The fallback runs `selftest()` (unzip + parse every part)
  before returning, so a corrupt package can never be reported as success.
* Template handling: a `.pptx` master supplied in `case.json` is opened with
  python-pptx, its minor font and accent colour are adopted, and the deck is
  rendered into its slide size. Without python-pptx the template is skipped and
  the substitution is recorded as a diagnostic.

## Stage 3 — `check_deck.py`

Independent of python-pptx: unzips the deck, parses every XML part, extracts
runs and notes, then checks

| id | severity | rule |
|---|---|---|
| `deck_zip` | error | zip opens, no corrupt member, every XML part parses |
| `deck_slide_parts` | error | at least one slide; `presentation.xml` count agrees with parts |
| `deck_notes_parts` | error | notes part exists for every slide |
| `slide_count_min/max/expect/plan` | error | window from `case.json`, exact count from the runner, agreement with the plan |
| `slideNN_title/claim/bullets/notes/evidence` | error | page completeness |
| `slideNN_bullet_length` | error | character limit from `case.json` |
| `slideNN_claim_on_deck` | error | claim text really landed in the slide XML |
| `slideNN_numbers_from_source` | error | every numeric token traces to the source |
| `layout_overflow` | error | no box leaves the slide |
| `plan_deck_sha256`, `slideNN_%s_quote` | warning | integrity / empty quotes |

Exit 1 when any error row fails (or any warning under `--strict`), 2 on usage
errors. The JSON report is copied into `result.check`.

## Stage 4 — `assemble_result.py`

Emits the organizer contract. Top-level fields are always present: `case_id`,
`status`, `main_result`, `evidence_map`, `render_record`, `uncertainty`, plus
`sources`, `slides`, `compliance`, `check`, `budget`, `contract`, `diagnostics`.
A required field the pipeline cannot produce is still emitted as `null` and
listed in `contract.unresolved_fields`, which forces `status = partial` — the
result never overstates itself. Exit 0 only when the check passed and the
contract is fully satisfied.

## Failure handling

| Situation | Behaviour |
|---|---|
| Material unparsable | keep going, record in `uncertainty.unreported`, `partial` if it was the only source |
| Too few sentences for the page budget | fewer pages, dropped roles listed, no filler |
| Figure caption without image | text-only page, `figure_image_missing` diagnostic |
| python-pptx missing | stdlib writer, `images_omitted_fallback` diagnostic, notes kept |
| Template unreadable | built-in layout, `template_unreadable` error diagnostic, still renders |
| Check fails | `result.json` still written with failing ids and `status = partial/failed`, process exits non-zero |

## Deliberate non-goals

* no LLM rewriting of paper prose (the deck quotes the paper's own sentences);
* no automatic chart generation from tables (a chart drawn from a table without
  the authors' plotting choices would misrepresent the paper);
* no pixel-level visual QA (the package validates structure and text, not how a
  font renders on a specific machine — see README limitations).
