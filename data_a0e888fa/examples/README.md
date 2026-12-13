# Examples

Two self-contained cases used by `scripts/selftest.py`. Both are synthetic —
no real study data — and both are deliberately dirty so every cleaning rule has
something to act on. `expected_traits` in each `case.json` documents the
intended outcome; the scripts do not read it.

Run either case:

```
python scripts/explore.py         --input examples/long --work /app/work --output /app/output
python scripts/clean.py           --input examples/long --work /app/work --output /app/output
python scripts/check.py           --input examples/long --work /app/work --output /app/output
python scripts/assemble_result.py --input examples/long --work /app/work --output /app/output
python scripts/check.py           --input examples/long --work /app/work --output /app/output
```

or both at once, including the negative tests: `python scripts/selftest.py`.

## `long/` — nutrient monitoring in long format

`measurements_part1.csv` (15 rows) + `measurements_part2.csv` (12 rows), key
`sample_id + metric`, dictionary per metric (pH 0–14; DOC/NO3-N/NH4-N/TSS in
mg/L with physical maxima). 27 input rows.

Injected dirt and expected handling:

| Dirt | Expected handling |
|-|-|
| 2 duplicate rows (`S03` DOC, `S04` TSS both repeated) | quarantined as `duplicate`, 24 rows stay |
| `S05` DOC appears as 7.1 and 7.3 mg/L | first kept, 7.3 quarantined as `key_conflict` |
| `S02` cells `ND` (DOC), `<0.01` (NH4-N), `-999` (NO3-N) | null with category, never imputed |
| one NH4-N row at 120 µg/L | converted ×0.001 → 0.12 mg/L |
| `S03` DOC 5400 µg/L, `S04` TSS 1234 µg/L | 5.4 / 1.234 mg/L (rounded per workorder) |
| `S02` pH 16.2 | flagged `out_of_range`, kept |
| dates `2024/03/06`, `05.03.2024`, `2024-13-01` | ISO-8601; ambiguous DMY flagged; invalid date left raw |
| pH 7.149 | rounded to 7.15 (half-up, 2 decimals) |

Verified result: 27 input = 24 cleaned + 3 quarantined; 12 conversions;
`check.py` exits 0.

## `wide/` — one measurement per column

`wide_measurements.csv`, 8 rows, header `temperature (F)` with dictionary
target unit Celsius. Injected dirt: a duplicate pair (W01/W02), a blank
temperature (W03 sensor offline), a slash date (W04), `120 F` sensor spike
(W05), values needing rounding.

Expected handling: 8 = 7 cleaned + 1 quarantined; header becomes
`temperature (C)`; 68.5 F → 20.28 C; 120 F → 48.89 C flagged `out_of_range`
(kept); blank stays blank; duplicate quarantined.

Verified result: 7 cleaned + 1 quarantined, check exits 0.

## Notes

- Package files are UTF-8. The loader also accepts UTF-8 BOM, GB18030 and
  CP1252/Latin-1 and records the encoding it used.
- The examples are small on purpose so the evidence log can be read end to end.
- Re-running the pipeline on the same input produces the same rows in the same
  order (files sorted, source row order preserved).
