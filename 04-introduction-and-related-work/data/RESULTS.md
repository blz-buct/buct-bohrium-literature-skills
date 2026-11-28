# measured facts — nothing here is an estimate

`intro-ledger` 1.1.0. Every number below was produced by running the shipped CLI
(`python3 data/ledger.py`) on the shipped fixtures (`data/fixture/case_*.json`)
from the bundle root; the command that produced each row is named next to it.

## What it does

- Parses a case JSON (topic, literature entries, claim drafts), builds a placeholder
  citation ledger `C1..Cn` in input order, and records for every claim which ledger
  labels it cites.
- Runs seven rule checks (`UNSUPPORTED_CLAIM`, `UNREGISTERED_CITATION`, `VAGUE_GAP`,
  `CONTRIBUTION_WITHOUT_EVIDENCE`, `ORPHAN_LITERATURE`, `MISSING_METADATA`,
  `UNKNOWN_ROLE`) and renders a four-paragraph intro skeleton whose sentences are the
  claim text verbatim, with `[Cn]` placeholders attached.
- Emits `intro_<case>.md`, `ledger_<case>.json`, `gap_<case>.json`, `gap_<case>.md`, plus
  an optional sorted-key `--json` payload carrying `input_sha256`; missing years, venues
  or support references become TODO lines with questions, never filled-in guesses.

## Fixtures as measured

Run per row: `python3 data/ledger.py --in data/fixture/<case>.json --out out --json out/result.json --quiet`.

| case | exit | literature | claims | needing support | supported | errors | warnings | todos | citation_coverage | support_coverage |
|---|---|---|---|---|---|---|---|---|---|---|
| case_a | 0 | 4 | 4 | 3 | 3 | 0 | 0 | 0 | 1.0 | 1.0 |
| case_b | 1 | 3 | 4 | 3 | 2 | 2 | 1 | 3 | 0.6667 | 0.6667 |
| case_c | 1 | 4 | 4 | 3 | 3 | 2 | 0 | 0 | 1.0 | 1.0 |

Codes observed: case_a `[]`; case_b `MISSING_METADATA, ORPHAN_LITERATURE, UNSUPPORTED_CLAIM, VAGUE_GAP`;
case_c `CONTRIBUTION_WITHOUT_EVIDENCE, UNREGISTERED_CITATION`.

The same runs with `--brief --quiet` printed exactly one line each, e.g.

```
{"case_id": "case_a", "counts": {"claims": 4, "claims_needing_support": 3, "claims_supported": 3, "errors": 0, "literature": 4, "todos": 0, "warnings": 0}, "elapsed_ms": 35.0, "missing": 3, "status": "ok"}
```

`elapsed_ms` is wall clock for that invocation (13–36 ms on these fixtures; interpreter
start-up dominates). The payload itself carries no timestamp, so it stays byte-stable.

## Robustness probes

| probe | command | observed |
|---|---|---|
| self-test | `python3 data/ledger.py --self-test` | `SELF-TEST OK 43/43`, exit 0 |
| unittest | `python3 -m unittest discover -s tests -q` | `Ran 16 tests in 5.090s`, `OK` |
| review (read-only) | `python3 data/ledger.py --review` | five dimension lines then `review: 5/5 PASS`, exit 0, nothing written |
| timeout | `--timeout 0.001` on a synthetic 4,000 literature × 4,000 claims case | `error: E_TIMEOUT: exceeded 0.001s` on stderr, exit 2, no output directory created |
| validate, real payload | `--validate` on case_a | `schema: ok (result.schema.json)`, exit 0 |
| validate, doctored payload | `status` forced to `"definitely-not-ok"` | `error: E_SCHEMA: result payload does not match the schema: $.status: 'definitely-not-ok' is not one of ['ok', 'findings', 'gate']`, exit 2 |
| json determinism | two `--json` runs on case_b | byte-identical, 2,323 bytes each |
| encoding tolerance | GBK / UTF-8-BOM / CRLF copies of case_a | same `input_sha256` and same case, no error |
| scaffold, canonical | `python3 data/ledger.py --scaffold --out draft.json` | one line `scaffold: draft.json (fields=13 todo=11)`, exit 0, 13 payload keys plus `_todo` with 11 entries, reads nothing |
| scaffold, contract | `--scaffold --case tmp/contract_input/case.json --out draft.json` | one line `scaffold: draft.json (fields=5 todo=5)`, keys exactly the five `output_contract.fields`, two runs byte-identical |
| scaffold, no `--out` | `python3 data/ledger.py --scaffold` | `error: usage_error: --scaffold needs an explicit --out FILE (e.g. --out draft.json)`, exit 2 |

## Exit codes

| code | meaning |
|---|---|
| 0 | finished; no error-level finding |
| 1 | error-level findings (all four artifacts are still written) |
| 2 | usage/input error (missing file, empty file, directory, >5 MB, malformed JSON, non-UTF-8/GBK text) or the `--strict` gate tripped |
| 3 | internal error (defensive only; normal inputs never reach it) |

Errors are one stderr line `error: <code>: <message>`; no traceback is ever printed.

## Known limits

- Vague-gap detection is rule-based (word count, a short list of vague quantifiers, a
  concrete-dimension list), not semantic understanding; the rules live in
  `VAGUE_RE` / `CONCRETE_RE` in `data/ledger.py` and must be changed together with fixtures.
- The skeleton keeps claim sentences verbatim and adds no transitions; it does not write
  a literature review or summarise the cited works.
- Ledger labels `C1..Cn` follow the input `literature` order and are placeholders, not real
  citation numbers.
- Inputs are text JSON only (UTF-8 with optional BOM, or GBK/GB18030); PDF/DOCX conversion
  is out of scope and >5 MB inputs are rejected before parsing.
- The fixtures are fictitious (`FIXTURE-` venues, `demo-ozone` topics) — they are not real
  papers, and the three cases are not real submissions.
- `support_coverage` only counts claims whose `role` needs support; contribution claims are
  judged by the evidence rule instead, so the two coverage numbers are not comparable.
