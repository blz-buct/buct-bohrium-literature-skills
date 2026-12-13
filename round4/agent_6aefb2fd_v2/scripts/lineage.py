#!/usr/bin/env python3
"""Lineage queries and report-number verification.

Every headline number the pipeline produces is registered as a metric with
its formula, the step that computed it, the columns and row set it used,
and the SHA-256 of the source file. The report cites metrics with hidden
markers of the form ``<!-- metric:ID value=NUMBER -->`` next to the printed
number. This tool answers two questions:

  * "Where did this number come from?"   ->  lineage.py query
  * "Does the report still agree with the computation?" -> lineage.py verify

CLI:
  python3 lineage.py query  --metrics work/04_metrics.json --metric mean_strength
  python3 lineage.py list   --metrics work/04_metrics.json
  python3 lineage.py verify --metrics work/04_metrics.json --report output/report.md
Exit 0 = ok; exit 1 = mismatch / unknown metric.
"""
import argparse
import json
import re
import sys

MARKER = re.compile(r"<!--\s*metric:([A-Za-z0-9_.\-]+)\s+value=([^ ]+?)\s*-->")


def load_metrics(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    metrics = data["metrics"] if isinstance(data, dict) else data
    return {m["metric_id"]: m for m in metrics}


def query(metrics, metric_id, ledger=None):
    m = metrics.get(metric_id)
    if m is None:
        return {"found": False, "metric_id": metric_id,
                "known_metrics": sorted(metrics)}
    chain = {
        "found": True,
        "metric_id": metric_id,
        "label": m.get("label"),
        "value": m.get("value"),
        "unit": m.get("unit"),
        "computed_in_step": m.get("step"),
        "formula": m.get("formula"),
        "columns_used": m.get("columns"),
        "n_rows_used": m.get("n"),
        "row_filter": m.get("filter"),
        "row_ids_sample": m.get("row_ids_sample"),
        "source_file": m.get("source_file"),
        "source_sha256": m.get("source_sha256"),
        "cleaning_rules_applied_before": m.get("cleaning_rules"),
        "note": m.get("note"),
    }
    if ledger:
        steps = {s["step"]: s for s in ledger.get("steps", [])}
        step_rec = steps.get(m.get("step"), {})
        chain["step_record"] = {
            k: step_rec.get(k) for k in
            ("step", "status", "rows_in", "rows_out", "input_sha256",
             "output_files", "warnings")}
        chain["upstream_steps"] = [
            {"step": s["step"], "status": s["status"],
             "rows_in": s.get("rows_in"), "rows_out": s.get("rows_out")}
            for s in ledger.get("steps", [])
            if s["step"] != m.get("step")]
    return chain


def verify_report(metrics, report_text, rel_tol=0.005, abs_tol=0.005):
    """Compare every metric marker in the report against the registry.

    Tolerance covers display rounding (report prints 2-4 significant
    decimals); anything larger is a real disagreement between prose and
    computation and must be fixed before delivery.
    """
    cited, mismatches, unknown = [], [], []
    for metric_id, raw in MARKER.findall(report_text):
        cited.append(metric_id)
        m = metrics.get(metric_id)
        if m is None:
            unknown.append(metric_id)
            continue
        try:
            printed = float(raw)
        except ValueError:
            mismatches.append({"metric_id": metric_id, "printed": raw,
                               "registered": m.get("value"),
                               "reason": "printed value not numeric"})
            continue
        registered = m.get("value")
        if registered is None:
            mismatches.append({"metric_id": metric_id, "printed": printed,
                               "registered": None,
                               "reason": "metric is null (undefined) but "
                                         "report prints a number"})
            continue
        tol = max(abs_tol, abs(registered) * rel_tol)
        if abs(printed - registered) > tol:
            mismatches.append({"metric_id": metric_id, "printed": printed,
                               "registered": registered,
                               "difference": printed - registered,
                               "tolerance": tol})
    return {"ok": not mismatches and not unknown,
            "metrics_cited_in_report": cited,
            "unknown_metric_ids": unknown,
            "mismatches": mismatches,
            "registered_metrics_not_cited": sorted(set(metrics) - set(cited))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("query", "list", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--metrics", required=True)
        if name == "query":
            p.add_argument("--metric", required=True)
            p.add_argument("--ledger")
        if name == "verify":
            p.add_argument("--report", required=True)
    args = ap.parse_args(argv)
    metrics = load_metrics(args.metrics)
    if args.cmd == "list":
        print(json.dumps(
            [{"metric_id": m["metric_id"], "label": m.get("label"),
              "value": m.get("value"), "unit": m.get("unit")}
             for m in metrics.values()], ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "query":
        ledger = None
        if args.ledger:
            with open(args.ledger, encoding="utf-8") as fh:
                ledger = json.load(fh)
        result = query(metrics, args.metric, ledger)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["found"] else 1
    with open(args.report, encoding="utf-8") as fh:
        result = verify_report(metrics, fh.read())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
