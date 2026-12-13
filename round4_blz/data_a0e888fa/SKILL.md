---
name: data-cleaning-forensics
description: Clean, harmonize, and quality-check tabular research data (CSV/TSV/JSON) against a case specification, and deliver results plus reproducible evidence. Use when a task gives raw data files in /input with a case.json and asks for cleaned tables, removed-row accounting, unit/date normalization, range checks, a report, and a result.json that satisfies an output contract — especially when every transformation must be justified and never silently drop or invent rows.
---

# Data cleaning with evidence

Turn dirty research tables into a cleaned deliverable that a reviewer can audit:
same row count, every change traceable to a rule, every unusable row kept in a
quarantine file instead of disappearing.

## Budget

64 model requests / 900 seconds per task. The scripts are offline and
deterministic; run them, do not iterate on data by hand.

## Inputs (read before touching data)

- `/input/case.json` — the specification. Read every field, especially
  `primary_key`, `dictionary` (type/unit/target_unit/min/max/required),
  `workorder` (natural-language cleaning instructions) and `output_contract`
  (exact output paths and formats). If the contract contradicts the workorder,
  the contract wins for delivery, and note the conflict in limitations.
- Data files referenced by the case (CSV/TSV/JSON), in `/input` or a subdirectory.
- Optional: `resources/cleaning-rules-template.md` for rule wording, and
  `resources/evidence-log-template.json` for the evidence shape.

If `case.json` is missing, inspect the data files and state the assumption in
`result.json.limitations`; never invent thresholds that the task did not give.

## Workflow

1. **Explore** — `python scripts/explore.py --input /input --work /app/work --output /app/output`
   Profiles encodings, delimiters, headers, row counts, per-field types, missing
   cells, unit spellings, and candidate anomalies into `/app/work/explore.json`
   (plus `explore.md`). Read that file before deciding rules.
2. **Clean** — `python scripts/clean.py ...` applies the case workorder:
   missing-value classification, type coercion, unit harmonization (scale and
   spelling), date normalization, range flags, IQR/MAD outlier diagnostics,
   key-based deduplication with quarantine, and rounding when requested. Outputs
   `cleaned.csv`, `raw_snapshot.csv`, `quarantine.csv`, `field_issues.csv`,
   `conversions.csv`, `evidence.json`, `report.md`.
3. **Check** — `python scripts/check.py ...` validates the result and exits 1 on
   any failed check: output presence, row accounting (`input = cleaned +
   quarantined`), header/key requirements, key uniqueness, required fields,
   numeric parsing, unit-family consistency, range flags. Read every `[fail]`
   line; fix the rule, not the checker.
4. **Assemble** — `python scripts/assemble_result.py ...` writes `result.json`
   from the declared `result_fields`, with sha256/bytes/rows per output, the
   evidence log, limitations, and the check verdict. Any contract field it
   cannot fill is listed in `unfilled_contract_fields`; if that list is
   non-empty, report it honestly instead of fabricating a value.
5. **Re-check** — rerun `check.py`; it must exit 0. Then produce the final
   answer from `result.json` and `report.md`, not from memory.

## Non-negotiable rules

- **Never drop rows silently.** Duplicates and key conflicts go to
  `quarantine.csv` with `_reason`/`_detail`; `input_rows == cleaned_rows +
  quarantined_rows` must hold and is enforced by `check.py`.
- **Never invent values.** `ND`, `-999`, `<0.01`, blanks: keep null and record
  the category. No imputation unless the workorder explicitly asks for it,
  and then record the method and affected count.
- **Flag, do not filter** out-of-range and distribution outliers unless
  instructed. Thresholds come from the dictionary; unknown columns get an
  observed-type policy that is stated in limitations.
- **Units are converted by scale, not renamed.** Keep the original cell in
  `raw_snapshot.csv`; log `from_unit`, `to_unit`, `factor`, `converted_value`.
  A conversion whose factor would be 1 must not be logged as a change.
- **Ambiguity is a finding.** Unparseable or ambiguous dates, conflicting
  duplicates, and unit mismatches are reported, not guessed away.
- **Every step has a rule, an affected row count, and a before → after summary**
  in `evidence.json`; evidence is the deliverable, not a debug log.

## Commands

```
python scripts/explore.py        --input /input --work /app/work --output /app/output
python scripts/clean.py          --input /input --work /app/work --output /app/output
python scripts/check.py          --input /input --work /app/work --output /app/output
python scripts/assemble_result.py --input /input --work /app/work --output /app/output
```

All scripts accept `--quiet` and default to the paths above. They need only
Python 3.8+ and the standard library; `pandas` is used if present but is not
required. Use `/app/work` for intermediates, `/app/output` for deliverables.

## Deliverables

- `cleaned.csv` — canonical table, `_row_id`/`_source_file`/`_source_row`
  traceability columns plus `_qc_status`/`_qc_notes`.
- `raw_snapshot.csv` — original cells with row IDs (audit trail for conversion).
- `quarantine.csv` — removed rows with reason and detail.
- `field_issues.csv` — field-level problems and their resolution status.
- `conversions.csv` — every unit/date conversion with factor and result.
- `evidence.json` — steps, counts, policy, conversions, issues, limitations.
- `report.md` — human-readable summary of the same.
- `result.json` — contract-compliant result with outputs, evidence, quality.
- `verification.md` (optional) — checklist filled from `resources/verification-checklist.md`.

## Failure handling

- Missing/unreadable input file: record in limitations, continue with the files
  that do exist; do not invent a table.
- Unparseable encoding: try UTF-8 (BOM), then GB18030, then CP1252/Latin-1; log
  the encoding used and any mojibake repaired.
- A required contract file cannot be produced: deliver the rest, set
  `status` accordingly, and list the missing field in `unfilled_contract_fields`.
- `check.py` exit 1 is a stop signal: fix and rerun; never submit a package
  whose checker fails.

## Limitations (honest)

- Stdlib CSV/JSON only: no Excel, Parquet, or database inputs; very large
  files are loaded into memory (stay well under ~100 MB).
- The dictionary threshold is the only authority for ranges; statistical
  outlier diagnostics are advisory and flag-only.
- Natural-language workorder parsing covers common English/Chinese phrasings
  (dedupe, units, ranges, dates, rounding, case/whitespace, drop-empty,
  outlier). Anything it cannot map remains unapplied and is listed in
  `limitations` rather than guessed.
- Date parsing is conservative: ambiguous `DD.MM.YYYY` is read as DMY and
  flagged; ambiguous rows that cannot be resolved are quarantined or left
  unparsed with an issue record.
- Encoding repair is heuristic; when confidence is low the raw cell is kept and
  flagged in `field_issues.csv`.
