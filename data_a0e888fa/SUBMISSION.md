# Submission notes

## 好任务 (good task fit)

The task is a data-cleaning case where correctness is judged against a written
specification, not an answer table: a `case.json` carries the primary key, the
field dictionary (types, units, physical ranges, required flags), a
natural-language workorder, and an `output_contract`. That shape rewards a
solution that reads the contract first, applies rules that are explicitly
authorized, and can prove every transformation — which is what this package is
built for. The two bundled examples exercise the two layouts that show up in
practice: long format (one measurement per row) and wide format (one
measurement per column, units baked into headers).

## 好作品 (what the package does)

- **Evidence-first cleaning.** Every step records its rule, affected row count,
  and before → after summary in `evidence.json`; `report.md` renders the same
  for a human. Every cleaned row keeps `_source_file`/`_source_row`, and the
  original cells are preserved in `raw_snapshot.csv`, so a conversion can be
  replayed arithmetic by arithmetic.
- **No silent loss, no invented values.** Removed rows go to `quarantine.csv`
  with a reason and detail; missing/ND/below-LOD cells stay null with a
  category. `input_rows = cleaned + quarantined` is enforced, not just claimed.
- **Real unit handling.** Conversions scale the value and log
  `from_unit → to_unit`, factor, and result; a unit rename with factor 1 is not
  logged as a change. Wide headers are rewritten (`temperature (F)` →
  `temperature (C)`) so column semantics stay correct.
- **A checker that actually fails.** `check.py` validates row accounting,
  traceability, key uniqueness, documented required fields, numeric parsing,
  per-metric ranges, unit-family consistency, output inventory, and the final
  `result.json`; it exits 1 on any hard failure. The self-test tampers with
  cleaned output four ways and confirms the relevant check fires in each case.
- **Contract assembly.** `assemble_result.py` builds `result.json` from the
  declared `result_fields`, with bytes/sha256/rows per output, the evidence log,
  limitations, and the check verdict; unfillable fields are listed in
  `unfilled_contract_fields` instead of being guessed.
- **Stdlib only.** Python 3.8+; `pandas` is used when importable but not
  required. No network, no pip install, no secrets, text files only.

## 好效果 (verified results)

All numbers below come from runs in this package; the exact commands are in
`README.md` and the self-test.

| Check | Result |
|-|-|
| `python scripts/selftest.py` | 25 assertions passed, 0 failed, exit 0 |
| `examples/long` pipeline | all 5 steps exit 0; final `check.py` 13 passed / 0 warnings / 0 errors |
| `examples/long` row accounting | 27 input = 24 cleaned + 3 quarantined |
| `examples/long` conversions | 120 µg/L → 0.12 mg/L, 5400 → 5.4, 1234 → 1.234; 9 date normalizations |
| `examples/long` value handling | ND / `<0.01` / `-999` kept null with category; pH 16.2 flagged `out_of_range`, not deleted |
| `examples/wide` pipeline | all 5 steps exit 0; final `check.py` 13 passed / 0 warnings / 0 errors |
| `examples/wide` row accounting | 8 input = 7 cleaned + 1 quarantined |
| `examples/wide` conversions | 68.5 F → 20.28 C, 120 F → 48.89 C flagged, blank stays blank, header rewritten to `temperature (C)` |
| Negative tests | dropped row → `row_accounting` fails; duplicate key → `key_unique` fails; unflagged 999 → `metric_range_flagged` fails; mixed unit family → `unit_family` fails (each exit 1) |

Environment probe: Python 3.13.2 with `openpyxl`, `numpy`, `matplotlib`,
`Pillow` present; **`pandas` absent**. The pipeline was written to the stdlib
path and verified on that interpreter; nothing was installed.

## 已知限制 (honest limits)

- Text tables only (CSV/TSV/JSON): no Excel/Parquet/database inputs; the whole
  table is held in memory, so extremely large inputs are out of scope.
- The natural-language workorder parser covers common English/Chinese phrasings
  (dedupe, unit harmonization, range flags, ISO dates, rounding, case/space,
  unparseable-date handling). Instructions it cannot map are not guessed — they
  are named in `result.json.limitations`.
- Ambiguous dates (`05.03.2024`) are resolved as DMY and flagged; this is a
  documented convention, not proof of the author's intent.
- Encoding repair is heuristic: valid UTF-8 is trusted, legacy fallbacks are
  tried in a fixed order, and suspicious cells are reported in
  `field_issues.csv` rather than rewritten silently.
- Calendar validation rejects impossible dates (`2024-13-01`) but does not
  infer the intended correction; they stay raw and flagged.
- The dictionary, not statistics, defines physical ranges; IQR/MAD outliers are
  advisory flags only.
