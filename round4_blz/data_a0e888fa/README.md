# data-cleaning-forensics — SKILL package

A submission-ready Skill for Bohrium Playground data-cleaning tasks: clean and
harmonize research tables against a written case specification, then deliver the
cleaned data together with evidence that a reviewer can reproduce every change.

- Package root: `data_a0e888fa/`
- Skill entry: `SKILL.md`
- Runtime: Python 3.8+ (verified on 3.13.2), standard library only; `pandas` is
  optional and was **not** installed on the verification machine.
- No network, no secrets, text files only.

## Layout

```
data_a0e888fa/
├── SKILL.md                     skill instructions + workflow + honest limits
├── SUBMISSION.md                task fit / what it does / verified results
├── GITHUB_URL.txt               submission location
├── README.md                    this file
├── scripts/
│   ├── common.py                encoding, parsing, units, dates, evidence helpers
│   ├── explore.py               profile inputs → work/explore.json (+ .md)
│   ├── clean.py                 apply rules → cleaned/quarantine/evidence/report
│   ├── check.py                 validate outputs; exit 1 on any hard failure
│   ├── assemble_result.py       build contract-compliant result.json
│   └── selftest.py              end-to-end + negative tests for both examples
├── resources/
│   ├── cleaning-rules-template.md
│   ├── evidence-log-template.json
│   └── verification-checklist.md
└── examples/
    ├── README.md                injected dirt and expected outcome per example
    ├── long/                    case.json + 2 CSV parts (27 rows, long format)
    └── wide/                    case.json + 1 CSV (8 rows, unit in header)
```

## Quickstart

Run from the package root. Paths default to the runtime contract
(`/input`, `/app/work`, `/app/output`); the examples below pass them explicitly.

```
python scripts/explore.py         --input examples/long --work _work --output _out
python scripts/clean.py           --input examples/long --work _work --output _out
python scripts/check.py           --input examples/long --work _work --output _out
python scripts/assemble_result.py --input examples/long --work _work --output _out
python scripts/check.py           --input examples/long --work _work --output _out
```

Or run everything, including the negative tests, in one shot:

```
python scripts/selftest.py
```

## Input contract (`case.json`)

| Field | Used for |
|-|-|
| `case_id` | evidence, report, `result.json` |
| `primary_key` / dictionary `key` | duplicate detection, key-uniqueness check |
| `dictionary` | per-field `type`, `required`, `unit`, `target_unit`, `min`, `max`, and per-metric entries |
| `workorder` | which optional rules to apply (dedupe, units, ranges, dates, rounding, text case, empty-row drops) |
| `output_contract.files[]` | output paths/formats that must exist |
| `result_fields` | fields `assemble_result.py` must fill |

`expected_traits` (if present in an example) is documentation only and is not
consumed by the scripts.

## Outputs (in `/app/output`)

`cleaned.csv` · `raw_snapshot.csv` · `quarantine.csv` · `field_issues.csv` ·
`conversions.csv` · `evidence.json` · `report.md` · `result.json`

Intermediate profiles and check reports live in `/app/work`
(`explore.json`, `clean_manifest.json`, `assemble_manifest.json`,
`check.json`). Output paths named in `output_contract` are honored; files not
named there are still produced when they carry evidence.

## Design rules

1. **No silent row loss.** `input = cleaned + quarantined`; every removal has a
   `_reason` and `_detail`; `check.py` fails otherwise.
2. **No invented values.** `ND`, `<0.01`, `-999`, blanks become documented nulls,
   never 0 / mean / last-observation-carried-forward.
3. **Units by scale.** Conversions log source unit, target unit, factor, and
   result; original cells stay in `raw_snapshot.csv`.
4. **Ranges flag, don't filter.** Dictionary bounds flag `out_of_range`; deletion
   or capping happens only when the workorder says so.
5. **Deterministic.** Files are processed in sorted order and rows keep source
   order, so a rerun produces the same rows in the same order.
6. **Ambiguity is reported.** Unparseable dates, key conflicts, and mixed units
   land in `field_issues.csv` / `quarantine.csv` / `limitations`, not guessed away.

## Verified results

- `scripts/selftest.py`: **25 assertions passed, 0 failed, exit 0**.
- `examples/long`: final `check.py` **13 passed / 0 warnings / 0 errors**;
  27 input = 24 cleaned + 3 quarantined; 120 µg/L → 0.12 mg/L, 5400 → 5.4,
  1234 → 1.234; pH 16.2 flagged, ND/`<0.01`/`-999` kept null; 2 decimals.
- `examples/wide`: final `check.py` **13 passed / 0 warnings / 0 errors**;
  8 input = 7 cleaned + 1 quarantined; `temperature (F)` → `temperature (C)`;
  68.5 F → 20.28 C; 120 F flagged `out_of_range`; blank stays blank.
- Negative: silently dropped row, duplicate key, unflagged out-of-range value,
  and mixed unit family each make `check.py` exit 1 with the matching check name.
- Dependency probe (Python 3.13.2): `pandas` missing; `numpy`, `matplotlib`,
  `Pillow`, `openpyxl` present but unused by the pipeline.

## Known limitations

- CSV/TSV/JSON text inputs only (no Excel/Parquet); whole-file in-memory.
- Workorder parsing covers common English/Chinese phrasings; anything unmapped is
  listed in `result.json.limitations` rather than guessed.
- Ambiguous `DD.MM.YYYY` dates are read as DMY and flagged; impossible dates
  (`2024-13-01`) stay raw and flagged.
- Encoding repair is heuristic (UTF-8 → GB18030 → CP1252); suspicious cells are
  reported, not rewritten.
- One output table per run by design; multi-table cases would need one run per
  table or a small adapter.
