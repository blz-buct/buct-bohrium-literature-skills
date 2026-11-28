# measured facts — nothing here is an estimate

Every number below came from running `notes.py` on the shipped fixtures in this directory; the harness in the bundle's `src/reproduce.py` re-runs and re-asserts them on every build.

- **What it does**: `build` turns a paper JSON (sections → paragraphs with page numbers) into an outline — one row per paragraph with id, page, char count, numbers and figure/table refs — which is the only legal evidence set for notes.
- **What it checks**: `check` matches every note claim back to an outline paragraph, then reports anchor coverage, whether quoted numbers really occur in the anchored paragraph, missing/duplicate claims, block order, skipped sections, and unresolved `fig:`/`tab:` refs.
- **What it refuses to do**: invent anchors or numbers. A claim that cannot be tied to a paragraph becomes `missing`; a number absent from its anchor is an error, not a rounding story.

## Fixture measurements

| fixture | command | exit | status | claims | anchored | coverage | numbers verified | review | errors |
|---|---|---|---|---|---|---|---|---|---|
| paper_a + notes_a | check | 0 | pass | 10 | 10 | 1.0 | 5/5 (rate 1.0) | 0 | 0 |
| paper_a + notes_b | check | 1 | fail | 6 | 2 | 0.3333 | 0/3 (rate 0.0) | 1 (`unresolved-ref:fig:5`) | 11 |
| paper_c + notes_c | check | 0 | partial | 8 | 8 | 1.0 | 4/4 (rate 1.0) | 3 (`no-tags`, `skipped-without-reason`, `unresolved-ref:tab:3`) | 0 |

`build` on `paper_a` gives `stats = {sections: 5, paragraphs: 9, chars: 524, figures: 2, tables: 1}`; `--brief --quiet` prints exactly one line:

```json
{"case_id": "demo-ozone-svi", "counts": {"chars": 524, "figures": 2, "paragraphs": 9, "sections": 5, "tables": 1}, "elapsed_ms": 2.7, "missing": 0, "status": "ok"}
```

and for `check` on the clean pair:

```json
{"case_id": "demo-ozone-svi", "counts": {"claims": 10, "duplicates": 0, "errors": 0, "missing": 0, "review": 0}, "elapsed_ms": 3.5, "missing": 0, "status": "pass"}
```

## Robustness probes

| probe | expected | measured |
|---|---|---|
| `--self-test` | one line | `SELF-TEST OK 72/72` |
| `python -m unittest discover -s tests -q` | all pass | `Ran 21 tests in 2.968s` / `OK` |
| `--review` | five dimension lines + summary | five `%-12s | %-4s | %s` lines, `review: 5/5 PASS`, exit 0, nothing written |
| `--timeout 0.001` on a 20-section × 400-paragraph paper | stop before writing | `error: E_TIMEOUT: exceeded 0.001s`, exit 2, no output file |
| `--validate` (real payload) | accepted | `schema: ok (result.schema.json)`, exit 0 |
| `--validate` (doctored `status`) | rejected | `error: E_SCHEMA: ... $.status: 'definitely-not-ok' is not one of ['ok', 'pass', 'partial', 'fail']`, exit 2 |
| same input twice (`--json`) | byte-identical | identical, 377 bytes, exit 1 both times |
| GBK / UTF-8 BOM / CRLF copies | same sha, same report | same `input_sha256` and identical report JSON |
| empty file / missing file / directory | rejected with a code | `empty_input` / `missing_input` / `wrong_path_type`, exit 2 |
| 5 MB + 1 byte file | refused before parsing | `input_too_large`, exit 2 |
| `--scaffold --out draft.json` | one line, 11 fields, 8 todos | `scaffold: draft.json (fields=11 todo=8)`, exit 0 |
| `case_entry.py --scaffold --case case.json --out draft.json` | keys exactly the contract | `scaffold: draft.json (fields=4 todo=4)` for `status`/`mode`/`paper_id`/`stats` |
| `--scaffold` twice | byte-identical, and same via `notes.py` or `case_entry.py` | identical 985 bytes, exit 0 |
| `--scaffold` with no `--out` | usage error | `error: usage_error: --scaffold needs an explicit --out FILE (e.g. --out draft.json)`, exit 2 |

## Exit codes

`0` — build ok; check pass (or partial without `--strict`)
`1` — check found hard errors (status=fail); the report is still written
`2` — usage/input error, or `--strict` turns partial/fail into a gate (exit 2)
`3` — internal error fallback; never a traceback

## Known limits

- Paragraph identity comes from the input JSON; if a paper's paragraph ids collide, the outline cannot tell them apart.
- Number matching is textual: `10%` in the paper and `10` in a note are different strings, so a true statement can be flagged.
- The block skeleton (`question/method/results/extension/limitations`) is fixed; a paper that organizes differently must be mapped by the author.
- Figure/table resolution only understands `fig:`/`tab:` ids that appear in paragraph text; images without ids are invisible.
- It writes notes prose from the draft, not from the paper — it verifies, it never generates the summary.
- Limits (5 MB per file, 200k paragraphs) are constants, not flags.
