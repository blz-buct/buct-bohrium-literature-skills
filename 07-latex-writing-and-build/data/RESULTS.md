# measured facts — nothing here is an estimate

Every number below was produced by `harness_07.py` during the bundle build and is
stored in `results/*.json` inside this bundle. If a number is missing here, it was
not measured — it is not inferred.

## What it does

- **Static preflight** of one `.tex` + optional `.bib`: undefined refs, duplicate
  labels, environment/brace/math/booktabs defects, missing and unused bib entries,
  `static_compile_ready` verdict.
- **Mechanical fixes** written to `--fixed-out` with one record per applied fix
  (`fixes.json`), never silent rewrites of semantic content.
- **Real compile** only behind `--compile`: pdflatex/xelatex/lualatex from the
  machine, or the container's `LITREVIEW_LATEX_TOOL` template, run in a temporary
  directory; the report keeps `pdf_bytes` + `log_tail` and the directory is
  removed. No engine → `status: skipped`, never a fake pass.
- **Scaffold** behind `--scaffold`: the skeleton of a real report (every field,
  empty value of the right type) plus a `_todo` line per field. Written offline,
  read-only otherwise, byte-identical across runs; `--case case.json` adds the
  `output_contract` field names so an evaluation agent never guesses key names.
  The scaffold is a starting point, not a result: validating it unedited fails
  with `E_SCHEMA`.

## Measured numbers (from `results/`)

| probe | measured value |
|---|---|
| `fixtures/broken_paper.tex` | 18 errors, 5 warnings |
| broken: undefined refs / duplicate labels | 8 / 1 |
| broken: env errors / brace errors / missing bib entries | 2 / 1 / 2 |
| same file after `--fixed-out` | 7 errors, undefined refs 0, duplicate labels 0, env errors 0 |
| `fixtures/minimal.tex` | 0 errors, 0 warnings, `static_compile_ready: true` |
| `--compile` minimal.tex (MiKTeX 25.12 `pdflatex.exe`) | `status: ok`, rc 0, `pdf_bytes: 180244` |
| `--compile` with no engine | `status: skipped`, no PDF, no pass claimed |
| 1 MiB synthetic corpus | 1,048,713 B tex + 1,060,531 B bib in 604-628 ms across two builds (budget 5000 ms) |
| timeout probe | 4,020,056 B with `--timeout 0.05` → exit 2 in 169-194 ms across two builds |
| concurrent pair | 2 runs, byte-identical JSON, 0 temp files left, 115-120 ms across two builds |
| schema | real report exit 0; doctored report exit 2 with `E_SCHEMA` |
| compile timeout | exit 2, `compile.status: timeout` |
| `--scaffold --out draft.json` | exit 0, one line `scaffold: draft.json (fields=41 todo=39)`, 3,860 B, sha256 `a705ba27cf4d…`, two runs byte-identical |
| `--scaffold` output as a result | exit 2 with `E_SCHEMA` (5 mismatches: `_todo` unknown key, empty `status`/`input.name`/`input.encoding`/`compile_note`) — a skeleton is not an answer |
| `--scaffold` with `--case case.json` | 41 fields + 2 extra `_case` todo lines; `_case.output_contract_fields` echoes the requested names |
| `--scaffold --case` re-run by the harness (4 contract fields) | exit 0, `scaffold: … (fields=41 todo=43)`, 4,482 B, `_case` echoes `["status","counts","defects","static_compile_ready"]` — see `results/scaffold.json` |
| `--scaffold` without `--out` | exit 2, `error: E_USAGE: --scaffold 需要 --out <draft.json>` |

## Robustness

| check | result |
|---|---|
| self-test | `SELF-TEST OK 28/28` |
| unittest | `Ran 24 tests` / `OK` |
| `--timeout 0.05` | exit 2, `error: E_TIMEOUT: exceeded 0.05s` |
| `--validate` real | exit 0 |
| `--validate` doctored | exit 2, `E_SCHEMA` |
| `--json` byte-identical | true (two concurrent runs) |
| `--brief` | exactly one extra JSON line, parseable |
| `--scaffold` | exit 0, 17 contract keys present, `_todo` non-empty, byte-identical across runs |

## Exit codes

| code | meaning |
|---|---|
| 0 | `status=ok` — no error-level findings, report written |
| 1 | `status=findings` — error-level defects present, report written |
| 2 | usage/input/timeout/schema errors (`E_USAGE`, `E_EMPTY`, `E_MISSING`, `E_PATH_TYPE`, `E_TOO_LARGE`, `E_DECODE`, `E_WRITE`, `E_TIMEOUT`, `E_SCHEMA`); `--strict` promotes warnings to 2 |
| 3 | internal error (`E_INTERNAL`, one stderr line, no traceback) |

## Known limits

1. This is a static model of first-round compile failures, not a TeX engine:
   `static_compile_ready: true` does not mean "compiles under your journal class".
2. Engine discovery is environment-dependent (env vars, PATH, MiKTeX default dir);
   with no engine and no `LITREVIEW_LATEX_TOOL`, `--compile` is `skipped`.
3. One `.tex` + one `.bib` per invocation; `\include`/multi-file projects are not
   followed.
4. Fixes are mechanical (labels, bib entries, brace/env typos); content-level
   problems are reported, not rewritten.
5. Bib matching is a heuristic on `\cite` keys vs `@entry` keys, not a BibTeX
   parser; `\input`-generated citations are invisible.
6. CJK support is detected via `ctex` usage, not by checking installed fonts, so a
   machine with `ctex` but broken fonts still reports "no cjk warning".
