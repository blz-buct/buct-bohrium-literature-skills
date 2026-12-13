# Verification checklist

Run these before submitting. Any `no` is a stop signal: fix, rerun
`scripts/check.py`, then fill this list honestly in `verification.md`.

## Contract

- [ ] `case.json` was read and every `output_contract` path exists with the
      declared format.
- [ ] `result.json` contains every declared `result_fields`; it is absent from
      `unfilled_contract_fields`.
- [ ] `result.json.status` reflects reality (`completed` only when check passed).
- [ ] `outputs[]` entries carry path, bytes, sha256, rows/columns where relevant.

## Row accounting

- [ ] `evidence.counts.input_rows == cleaned rows + quarantine rows`.
- [ ] `check.py` reports `row_accounting` pass.
- [ ] Every cleaned row has `_source_file` / `_source_row` pointing at a
      `raw_snapshot.csv` row (`traceability` pass).
- [ ] No source row id appears twice (`row_identity` pass).
- [ ] `quarantine.csv` has `_reason` and `_detail` for every removed row.

## Values

- [ ] No cell was imputed; missing categories are documented.
- [ ] Every unit conversion was a real scale change; `conversions.csv` factors
      reproduce the values (`raw * factor == cleaned`, within rounding).
- [ ] Rounding exactly as requested (decimals, half-up), and not applied when not
      requested.
- [ ] Dates are ISO-8601 or left raw with an issue record.
- [ ] Out-of-range values are flagged in `_qc_notes` and not silently capped.
- [ ] Duplicate/key-conflict decisions are consistent with the stated policy.

## Evidence

- [ ] Every step has `rule`, `affected_rows`, and a before → after summary.
- [ ] Step counts match the tables (no step claims work that did not happen).
- [ ] `field_issues.csv` explains every empty required field.
- [ ] Limitations list every unresolved case with row references.

## Reproducibility

- [ ] Commands in `report.md` / `SKILL.md` match the ones actually run.
- [ ] Rerunning the pipeline on the same input produces byte-identical
      `cleaned.csv` (deterministic ordering by source file + row).
- [ ] No absolute paths from the author's machine in deliverables.
- [ ] No secrets, tokens, or personal data in the package.

## Final gate

- [ ] `python scripts/selftest.py` exits 0.
- [ ] `python scripts/check.py ...` exits 0 against the delivered output.
- [ ] File count / size limits respected (text-only package).
