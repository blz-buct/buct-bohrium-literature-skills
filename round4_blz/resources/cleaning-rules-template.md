# Cleaning rule catalog (template)

Copy the rules the task actually requires into your case notes; delete the rest.
Each rule must leave a trace in `evidence.json` with a rule id, the affected row
count, and a before → after summary. Never apply a rule the workorder or
dictionary does not authorize.

| Rule id | When to use | Transformation | Evidence to record |
|-|-|-|-|
| `read_table` | always | parse encoding + delimiter; keep raw cell text | file, encoding, delimiter, data rows |
| `normalize_headers` | header spelling varies | trim, collapse spaces, casefold matching only; keep display names | renamed columns, collisions |
| `classify_missing` | `ND`, `-999`, `<LOD`, blank | map to null with a category; never impute unless asked | categories, null counts per field |
| `parse_types` | numeric/date columns | coerce; keep raw text in `raw_snapshot.csv` | coerced count, failed count |
| `harmonize_units` | unit spellings/scales differ | convert by scale to the dictionary `target_unit` or the metric's majority unit; rewrite trailing unit in wide headers | from/to unit, factor, value examples |
| `date_normalize` | mixed date formats | ISO-8601; ambiguous DMY flagged, unparseable left raw | source format, ambiguous count |
| `range_check` | dictionary min/max present | flag `out_of_range`; cap/delete only if instructed | range bounds, flagged rows |
| `outlier_diagnostic` | numeric columns | IQR fences / MAD z-score, flag only | method, thresholds, flagged rows |
| `dedupe` | duplicate or conflicting keys | normalize key text; exact duplicates quarantined; key conflicts quarantined with detail | rows before/after, reasons |
| `drop_empty_rows` | workorder says drop fully empty rows | remove only fully empty rows | removed count |
| `case_normalize` | workorder says lowercase/trim text | apply to text columns | affected cells |
| `round` | workorder specifies decimals | half-up rounding, trailing zeros trimmed | decimals, rounded cells |

## Precedence

1. `output_contract` decides file paths and formats.
2. `dictionary` decides types, required fields, units, and physical ranges.
3. `workorder` decides which optional rules to apply and their parameters.
4. If workorder and dictionary disagree, keep data, flag the conflict, state it in
   `result.json.limitations`.

## Never do

- Never delete a row without a `quarantine.csv` record.
- Never replace a missing measurement with 0, the mean, or a neighboring value.
- Never rename a unit without converting the value (a factor of 1 is not a change).
- Never widen a dictionary range to make a check pass.
- Never claim a rule was applied when its affected count is 0 — say "no change".
