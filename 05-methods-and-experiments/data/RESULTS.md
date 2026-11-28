# measured facts — nothing here is an estimate

Every number below was produced by running `data/repro.py` (or the harness’s probes) on this machine; the fixtures are the three material bundles in `data/materials/`.

- **What it does**: reads a directory of experiment material (`protocol.md`, `params.cfg`, `run.log`, `.txt`/`.yaml`), extracts five reproducibility categories (materials, instrument, software, statistics, ethics/availability) plus a parameter table, and writes a methods skeleton.
- **What it refuses to do**: invent a value that no source states. A missing category becomes a `TODO` with a question (`MISSING_MATERIAL`); a parameter that two sources disagree on is reported as a conflict with both sources and left unset.
- **How it is checked**: `data/gold.json` holds hand-written expectations; `--self-test` rebuilds all three bundles in-process and compares counts/categories/conflicts/TODOs; `data/evaluate.py` re-scores the JSON against those expectations.

## Fixture measurements (`--in ... --out ... --json ...`)

| case | exit | status | coverage | found/total | conflicts | TODOs | files | parameters |
|---|---|---|---|---|---|---|---|---|
| case_full | 0 | ok | 1.0 | 5/5 | 0 | 0 | 3 | 6 |
| case_partial | 1 | findings | 0.4 | 2/5 | 0 | 3 (instrument, software, ethics) | 3 | 4 |
| case_conflict | 1 | findings | 0.8 | 4/5 | 2 (batch_size, seed) | 1 (ethics) | 3 | 4 |

`--brief` on `case_full` (one line, sorted keys, `--quiet`):

```json
{"case_id": "case_full", "counts": {"categories_found": 5, "categories_total": 5, "conflicts": 0, "files": 3, "parameters": 6, "todos": 0}, "elapsed_ms": 9.5, "missing": 0, "status": "ok"}
```

## Robustness probes

| probe | expected | measured |
|---|---|---|
| `--self-test` | one line | `SELF-TEST OK 65/65` |
| `python -m unittest discover -s tests -q` | all pass | `Ran 17 tests in 6.012s` / `OK` |
| `--review` (read-only) | five dimension lines | `完成度/正确性/完整性/可核验性/可靠体验` then `review: 5/5 PASS`, exit 0, nothing written |
| `--timeout 0.001` on a 400-file bundle | stop before writing | `error: E_TIMEOUT: exceeded 0.001s`, exit 2, no output dir |
| `--validate` (real payload) | accepted | `schema: ok (result.schema.json)`, exit 0 |
| `--validate` (doctored `status`) | rejected | `error: E_SCHEMA: result payload does not match the schema: $.status: 'definitely-not-ok' is not one of ['ok', 'findings', 'gate']`, exit 2 |
| `--json` twice on `case_partial` | byte-identical | identical, 2,540 bytes, exit 1 both times |
| GBK bytes vs UTF-8 | same digest | same `input_sha256` and same `coverage` |
| empty file | rejected | `error: empty_input: ...`, exit 2 |
| 6,000,000-byte file | refused before parsing | `error: input_too_large: ... the limit is 5242880 bytes`, exit 2 |
| `--scaffold --out draft.json` | one line + empty skeleton | `scaffold: draft.json (fields=15 todo=11)`, exit 0, 15 payload keys plus `_todo` with 11 entries, reads nothing |
| `--scaffold --case case.json --out draft.json` | keys follow the contract | `scaffold: draft.json (fields=5 todo=5)`, keys exactly the five `output_contract.fields`, two runs byte-identical |
| `--scaffold` without `--out` | usage error, no stray write | `error: usage_error: --scaffold needs an explicit --out FILE (e.g. --out draft.json)`, exit 2 |

## Exit codes

`0` — all five categories found, no conflicts (written artifacts anyway)
`1` — missing categories or unresolved conflicts; artifacts written so the author can fill them
`2` — usage/input error (missing dir, file where a dir is expected, empty file, >5 MB file, undecodable bytes) or `--strict` gate triggered
`3` — internal error fallback; never a traceback

## Known limits

- The category rules are regexes over the material text: they catch omissions, not wrong-but-present values.
- Only five categories are modelled; a journal asking for a different methods checklist item is out of scope.
- `FIXTURE-` names in the fixtures are fiction used to exercise the checks; no real experiment was run.
- Conflict detection compares raw strings, so `0.1` vs `0.10` counts as a conflict rather than equal numbers.
- There is no bibliography or citation handling; it writes section prose, not a formatted LaTeX manuscript.
- The 5 MB/5 category/5 source limits are fixed constants, not flags.
