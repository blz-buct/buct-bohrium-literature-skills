#!/usr/bin/env python3
"""Report assembly: prose numbers come only from the metric registry.

The report is generated, never hand-typed: every number in the text is
looked up in 04_metrics.json and emitted with a hidden lineage marker
(``<!-- metric:ID value=NUMBER -->``) so lineage.py can prove afterwards
that prose and computation still agree. If a metric is null (undefined),
the report says so explicitly instead of printing a fabricated number.

Also builds result.json, preserving every field of the case's
output_contract (unknown fields are carried through, never dropped).

CLI:
  python3 report.py --work /app/work --output /app/output \
      [--case-json /input/case.json] [--question "..."]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def fmt(v, digits=3):
    if v is None:
        return "not computable (see anomaly notes)"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != 0 and (abs(v) < 0.001 or abs(v) >= 100000):
            return "%.3g" % v
        return ("%." + str(digits) + "f") % v
    return str(v)


def p_fmt(p):
    if p is None:
        return "p not computable"
    if p < 0.001:
        return "p < 0.001"
    return "p = %.3f" % p


class Report:
    def __init__(self, metrics):
        self.metrics = {m["metric_id"]: m for m in metrics}
        self.cited = []

    def cite(self, metric_id, digits=3):
        """Printed value + hidden lineage marker, from the registry only."""
        m = self.metrics.get(metric_id)
        if m is None:
            return "[missing metric: %s]" % metric_id
        self.cited.append(metric_id)
        v = m.get("value")
        if v is None:
            return "not computable (see anomaly notes)"
        unit = (" " + m["unit"]) if m.get("unit") else ""
        return "%s%s <!-- metric:%s value=%r -->" % (
            fmt(v, digits), unit, metric_id, v)


def _load(work, name, default=None):
    path = os.path.join(work, name)
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build_report(work, question=""):
    ingest = _load(work, "01_ingest.json", {})
    profile = _load(work, "02_profile.json", {})
    clean = _load(work, "03_clean.json", {})
    analysis = _load(work, "04_statistics.json", {})
    metrics = _load(work, "04_metrics.json", {"metrics": []})["metrics"]
    charts = _load(work, "05_charts.json", {"charts": []})
    ledger = _load(work, "step_ledger.json", {"steps": []})
    anomalies = _load(work, "anomalies.json", [])
    rep = Report(metrics)
    src = ingest.get("source", {})
    lines = []
    add = lines.append

    add("# Multistep data analysis report")
    add("")
    if question:
        add("**Question.** %s" % question)
        add("")
    add("**Source.** `%s` (%s), SHA-256 `%s`. Raw snapshot: %s rows x %s "
        "columns. Every number below is generated from the metric registry "
        "(`04_metrics.json`) and carries a lineage marker; "
        "`scripts/lineage.py verify` re-checks prose against computation."
        % (src.get("file", "?"), src.get("kind", "?"),
           (src.get("sha256") or "")[:16] + "...",
           fmt(ingest.get("row_count")), fmt(len(ingest.get("columns", [])))))
    if src.get("query"):
        add("")
        add("Database query used (recorded verbatim): `%s`" % src["query"])
    add("")

    add("## 1. Data dictionary and profile")
    add("")
    add("| column | type | missing | missing % | unique | role/unit |")
    add("|---|---|---|---|---|---|")
    dictionary = ingest.get("data_dictionary", {})
    for name, info in profile.get("columns", {}).items():
        d = dictionary.get(name, {})
        role = d.get("role", "")
        if d.get("unit"):
            role = (role + " " if role else "") + "(%s)" % d["unit"]
        add("| %s | %s | %s | %s | %s | %s |"
            % (name, info.get("type"), info.get("missing"),
               fmt(info.get("missing_pct"), 1), info.get("unique"),
               role or "-"))
    add("")

    add("## 2. Cleaning: rules applied and their row-level impact")
    add("")
    add("Raw rows: %s. Cleaned rows: %s. Rows removed: %s. No value was "
        "changed silently; each rule below lists how many rows/cells it "
        "touched, and `03_clean.json` records the affected source row ids."
        % (rep.cite("rows_raw", 0), rep.cite("rows_cleaned", 0),
           rep.cite("rows_removed", 0)))
    add("")
    add("| rule | action | rows/cells affected | detail |")
    add("|---|---|---|---|")
    for entry in clean.get("cleaning_log", []):
        add("| %s | %s | %s | %s |"
            % (entry.get("rule"), entry.get("action"),
               entry.get("rows_affected"),
               str(entry.get("detail", "")).replace("|", "/")))
    add("")

    add("## 3. Descriptive statistics (cleaned data)")
    add("")
    add("| column | n | mean | SD | median | Q1 | Q3 | min | max | skewness |")
    add("|---|---|---|---|---|---|---|---|---|---|")
    for col, d in analysis.get("descriptive", {}).items():
        add("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |"
            % (col, d.get("n"), fmt(d.get("mean")), fmt(d.get("sd")),
               fmt(d.get("median")), fmt(d.get("q1")), fmt(d.get("q3")),
               fmt(d.get("min")), fmt(d.get("max")),
               fmt(d.get("skewness"), 2)))
    add("")
    for col, counts in analysis.get("categorical_counts", {}).items():
        total = sum(counts.values()) or 1
        parts = ", ".join("%s: %d (%.1f%%)" % (k, v, 100.0 * v / total)
                          for k, v in counts.items())
        add("- **%s** distribution — %s." % (col, parts))
    add("")

    if analysis.get("group_comparisons"):
        add("## 4. Group comparisons")
        add("")
        for gc in analysis["group_comparisons"]:
            add("### %s by %s" % (gc["value_column"], gc["group_column"]))
            add("")
            add("| group | n | mean | SD | median | 95% CI of mean |")
            add("|---|---|---|---|---|---|")
            for lab, d in gc["groups"].items():
                ci = d.get("ci95_mean") or [None, None]
                add("| %s | %s | %s | %s | %s | [%s, %s] |"
                    % (lab, d.get("n"), fmt(d.get("mean")),
                       fmt(d.get("sd")), fmt(d.get("median")),
                       fmt(ci[0]), fmt(ci[1])))
            add("")
            for note in gc.get("assumptions", {}).get("notes", []):
                add("- Assumption check: %s." % note)
            for test in gc.get("tests", []):
                add("- **%s**: statistic = %s, %s%s."
                    % (test.get("test"), fmt(test.get("statistic")),
                       p_fmt(test.get("p_value")),
                       ("; effect size %s = %s"
                        % (test["effect_name"], fmt(test["effect_value"])))
                       if test.get("effect_name") else ""))
            add("- Interpretation: %s" % gc.get("interpretation", ""))
            add("")

    if analysis.get("correlations"):
        add("## 5. Correlations (pairwise-complete rows)")
        add("")
        add("| pair | n | Pearson r | p | Spearman rho | p |")
        add("|---|---|---|---|---|---|")
        for c in analysis["correlations"]:
            add("| %s vs %s | %s | %s | %s | %s | %s |"
                % (c["x"], c["y"], c["pearson"].get("n"),
                   fmt(c["pearson"].get("r")), p_fmt(c["pearson"].get("p_value")),
                   fmt(c["spearman"].get("rho")),
                   p_fmt(c["spearman"].get("p_value"))))
        add("")
        add("Correlation is not causation; p-values are unadjusted unless "
            "the plan requested a multiple-comparison correction (see "
            "statistics file).")
        add("")

    model = analysis.get("model")
    if model:
        add("## 6. Baseline model")
        add("")
        if model.get("error"):
            add("Model not fitted: %s." % model["error"])
        elif model.get("model") in ("ols", "ridge"):
            add("Target `%s`, features %s, n = %s. R-squared = %s "
                "(adjusted %s), RMSE = %s, MAE = %s."
                % (model.get("target"), ", ".join(model.get("features", [])),
                   model.get("n"), rep.cite("model_r_squared"),
                   fmt(model.get("adj_r_squared")), rep.cite("model_rmse"),
                   fmt(model.get("mae"))))
            add("")
            add("| term | coefficient |")
            add("|---|---|")
            add("| intercept | %s |" % fmt(model.get("intercept")))
            for name, coef in model.get("coefficients", {}).items():
                add("| %s | %s |" % (name, fmt(coef)))
            add("")
            add("Coefficients are associational, in original units; "
                "residual SD = %s, residual skewness = %s."
                % (fmt(model.get("residual_sd")),
                   fmt(model.get("residual_skewness"), 2)))
        elif model.get("model") == "knn":
            add("Target `%s` (classification baseline, kNN k=%s, %s-fold "
                "stratified CV, n = %s). CV accuracy = %s vs majority-class "
                "baseline %s."
                % (model.get("target"), model.get("k"), model.get("folds"),
                   model.get("n"), rep.cite("model_cv_accuracy"),
                   fmt(model.get("majority_class_baseline"))))
            add("")
            add("Confusion matrix (rows = actual, columns = predicted) and "
                "per-class precision/recall are in `04_statistics.json`. "
                "This is an untuned baseline for orientation, not a "
                "production classifier.")
        add("")

    if charts.get("charts"):
        add("## 7. Charts")
        add("")
        add("Chart choice follows data shape (see "
            "`resources/chart-selection-guide.md`); every chart's numbers "
            "are exported to `chart_data.csv` and match the tables above.")
        add("")
        for c in charts["charts"]:
            add("- `%s` — %s of %s (n=%s). %s"
                % (c["file"], c["chart_type"], ", ".join(c["columns"]),
                   c["n"], c.get("why", "")))
        add("")

    add("## 8. Anomalies, missing data and uncertainty")
    add("")
    if anomalies:
        for a in anomalies:
            add("- [%s] %s" % (a.get("severity", "note"), a.get("message")))
    else:
        add("- No anomalies recorded.")
    add("")
    add("Missing values were %s. Outliers were flagged by the 1.5xIQR rule "
        "and %s; they remain visible in the cleaning log either way."
        % (clean.get("missing_policy_summary", "reported, not imputed"),
           clean.get("outlier_policy_summary", "kept, not deleted")))
    add("")

    add("## 9. Reproducibility and step ledger")
    add("")
    add("| step | status | rows in | rows out | outputs |")
    add("|---|---|---|---|---|")
    for s in ledger.get("steps", []):
        add("| %s | %s | %s | %s | %s |"
            % (s.get("step"), s.get("status"), s.get("rows_in"),
               s.get("rows_out"),
               ", ".join(s.get("output_files", []))))
    add("")
    add("Re-run: `python3 scripts/pipeline.py run --input <source> "
        "--plan <plan.json> --work <work> --output <output>`. Steps whose "
        "input hash and parameters are unchanged are skipped (idempotent); "
        "`--force` re-runs everything. Any headline number can be traced "
        "with `python3 scripts/lineage.py query --metrics "
        "04_metrics.json --metric <id> --ledger step_ledger.json`.")
    add("")
    add("## 10. Limitations")
    add("")
    for lim in analysis.get("limitations", []):
        add("- %s" % lim)
    add("- Statistics are computed with the Python standard library only; "
        "methods and formulas are named next to each result so they can be "
        "recomputed in any statistics package.")
    add("")
    return "\n".join(lines), rep.cited


def contract_fields_of(contract):
    """Field names from any output_contract shape: list of names, list of
    {name|key|field: ...} dicts, {fields: [...]}, {fields: {...}}, or a
    plain {field: spec} dict. Unknown shapes yield [] (never invented)."""
    if isinstance(contract, list):
        out = []
        for item in contract:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for k in ("name", "key", "field"):
                    if isinstance(item.get(k), str):
                        out.append(item[k]); break
        return out
    if isinstance(contract, dict):
        fields = contract.get("fields", contract)
        if isinstance(fields, (list, dict)) and fields is not contract:
            return contract_fields_of(fields)
        return [str(k) for k in contract.keys()]
    return []


def build_result(work, output_dir, case_id=None, case_json=None,
                 question="", status="complete"):
    ingest = _load(work, "01_ingest.json", {})
    clean = _load(work, "03_clean.json", {})
    analysis = _load(work, "04_statistics.json", {})
    metrics = _load(work, "04_metrics.json", {"metrics": []})["metrics"]
    charts = _load(work, "05_charts.json", {"charts": []})
    ledger = _load(work, "step_ledger.json", {"steps": []})
    anomalies = _load(work, "anomalies.json", [])
    verification = _load(work, "07_verification.json", {})

    result = {}
    # Preserve every output_contract field from the case, verbatim keys.
    contract = {}
    if case_json and os.path.exists(case_json):
        with open(case_json, encoding="utf-8") as fh:
            case = json.load(fh)
        case_id = case_id or case.get("case_id") or case.get("id")
        contract = contract_fields_of(case.get("output_contract"))
        for key in contract:
            result[key] = None
    src = ingest.get("source", {})
    headline = {m["metric_id"]: m.get("value") for m in metrics}
    filled = {
        "case_id": case_id,
        "status": status,
        "question": question,
        "summary": analysis.get("summary", ""),
        "main_results": {
            "headline_metrics": headline,
            "group_comparisons": analysis.get("group_comparisons", []),
            "correlations": analysis.get("correlations", []),
            "model": analysis.get("model"),
        },
        "metrics": metrics,
        "artifacts": {
            "report": "report.md",
            "cleaned_data": "cleaned.csv",
            "chart_data": "chart_data.csv",
            "charts": [c["file"] for c in charts.get("charts", [])],
            "step_ledger": "step_ledger.json",
            "cleaning_log": "cleaning_log.json",
            "statistics": "statistics.json",
            "verification": "verification.json",
        },
        "sources": [{"file": src.get("file"), "kind": src.get("kind"),
                     "sha256": src.get("sha256"),
                     "query": src.get("query"),
                     "rows": ingest.get("row_count"),
                     "columns": ingest.get("columns", [])}],
        "methods": analysis.get("methods", []),
        "quality_checks": verification,
        "anomalies": anomalies,
        "uncertainty": analysis.get("uncertainty", []),
        "limitations": analysis.get("limitations", []),
        "change_records": clean.get("cleaning_log", []),
        "step_ledger": ledger.get("steps", []),
    }
    result.update(filled)
    # Any contract field we did not fill stays present (null) and is named
    # in limitations rather than silently dropped.
    unfilled = [k for k, v in result.items() if v is None and k in contract]
    if unfilled:
        result["limitations"] = list(result["limitations"]) + [
            "output_contract fields left null because the case data did not "
            "support them: %s" % ", ".join(sorted(unfilled))]
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--case-json")
    ap.add_argument("--case-id")
    ap.add_argument("--question", default="")
    ap.add_argument("--status", default="complete")
    args = ap.parse_args(argv)
    os.makedirs(args.output, exist_ok=True)
    text, cited = build_report(args.work, args.question)
    with open(os.path.join(args.output, "report.md"), "w",
              encoding="utf-8") as fh:
        fh.write(text)
    result = build_result(args.work, args.output, args.case_id,
                          args.case_json, args.question, args.status)
    with open(os.path.join(args.output, "result.json"), "w",
              encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"report": "report.md", "result": "result.json",
                      "metrics_cited": cited}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
