# Changelog

## 1.0.1 (2026-12-12, pre-submission audit)
- `assemble_result.py`: new `--case-json` copies `case_id` verbatim and
  carries every `output_contract` field into `result.json` (unfilled =
  null + `unfilled_contract_fields`); `--case-id` now optional.
  Re-ran box/scatter/histogram/bar/heatmap/concrete-scatter:
  check_figure PASS on all (8-13 checks each).

## 1.0 (2026-12-11)
- Initial release: data profiling (types/units/missing/duplicates/outliers),
  rule-based chart recommendation with anti-recommendations, six chart types
  (scatter/line/bar/box/histogram/heatmap), Okabe-Ito + shape coding,
  SD/SEM/95% CI error bars always defined in the caption, Welch t-test and
  Pearson r with exact p-values (stdlib incomplete beta), SVG/PDF/300dpi PNG
  export at journal column widths with stdlib SVG fallback, and a verifier
  that recomputes plotted values from source data.
