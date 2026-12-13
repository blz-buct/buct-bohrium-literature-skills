# Failure modes and recovery

The ledger classifies every failure so the fix targets the right layer:

- `source_data` — the input or plan is wrong. Fix the source/plan, re-run;
  unchanged steps are reused from checkpoints.
- `contract` — a step produced output violating its declared shape
  (`scripts/contracts.py`). The fault is in the step, not the data.
- `step_logic` — data passed its input contract but the step crashed.
  Inspect the step; the partial `result.json` and ledger say where.

| Situation | Detection | Behaviour |
|---|---|---|
| Empty table / header only | ingest row count 0 | `source_data` failure, partial result, no fabricated analysis |
| Target/group column absent | plan vs column list | `source_data` failure naming actual columns; never guess a substitute |
| Dictionary names unknown columns | dictionary vs header | Warning anomaly (field-name mismatch), analysis continues |
| Duplicate headers | ingest | Renamed `name_2`, recorded in source info |
| Encoding not UTF-8 | decode fallback utf-8-sig → gb18030 → latin-1 | Encoding recorded in ledger source info |
| Non-numeric cells in numeric column | coercion step | Set to missing, row ids + examples logged, warning anomaly |
| Missing values | profile + cleaning log | Kept and handled pairwise by default; imputation only if plan requests it, with fill value logged |
| Exact duplicate rows | dedup step | First kept, removed→kept mapping logged |
| Outliers (1.5×IQR) | cleaning step | Flagged with row ids, kept by default; rank tests reported beside parametric ones |
| Zero variance / all tied | stats functions | Statistic returned as null with a note, never NaN/Inf |
| Division by zero, singular design | OLS solver | Explicit error in model block; suggest ridge or dropping a collinear feature |
| SQLite table/query wrong | ingest | `source_data` failure listing available tables; query recorded verbatim |
| Database file unreadable | sqlite error | `source_data` failure with the driver message |
| Spreadsheet (.xlsx) input | extension check | Clear error: convert to CSV first and record the conversion |
| Report number edited by hand | verify step | Lineage markers mismatch the registry → verification fails before delivery |
| Interrupted run | ledger checkpoints | Re-run resumes: steps with unchanged input hash + plan are skipped |
| Very small groups (n<8) | assumption checks | Rank test becomes primary; low-power warning in report |

Partial results are honest: `status: "partial"`, the failed step and
error class in the summary, completed artifacts retained, and every
`output_contract` field still present.
