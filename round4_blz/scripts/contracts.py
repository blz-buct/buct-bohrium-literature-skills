#!/usr/bin/env python3
"""Inter-step contract validation.

Each pipeline step hands the next a payload with a declared shape. This
module checks that shape *before* the next step consumes it, so a failure
is attributed to the exact boundary where it appeared (bad source data vs
a step that changed the result) instead of surfacing as a wrong number in
the final report.

CLI:
  python3 contracts.py check --step clean --payload work/03_clean.json
Exit 0 = contract satisfied; exit 1 = violations listed as JSON.
"""
import argparse
import json
import sys

# Required keys per step payload, and the type each must have.
CONTRACTS = {
    "ingest": {"columns": list, "rows": list, "source": dict,
               "row_count": int},
    "profile": {"columns": dict, "row_count": int, "column_count": int},
    "clean": {"columns": list, "rows": list, "row_count": int,
              "cleaning_log": list, "rows_removed": int},
    "analyze": {"descriptive": dict, "metrics": list,
                "group_comparisons": list, "correlations": list},
    "charts": {"charts": list, "chart_data_rows": int},
    "report": {"report_path": str, "metrics_cited": list},
}


class ContractError(Exception):
    """A step output violated its declared contract."""


def validate(step, payload):
    """Return a list of violation strings (empty = contract satisfied)."""
    problems = []
    spec = CONTRACTS.get(step)
    if spec is None:
        return ["unknown step %r (known: %s)"
                % (step, ", ".join(sorted(CONTRACTS)))]
    if not isinstance(payload, dict):
        return ["payload for step %r is not an object" % step]
    for key, typ in spec.items():
        if key not in payload:
            problems.append("step %r payload missing required key %r"
                            % (step, key))
        elif not isinstance(payload[key], typ):
            problems.append("step %r key %r must be %s, got %s"
                            % (step, key, typ.__name__,
                               type(payload[key]).__name__))
    if problems:
        return problems

    if step in ("ingest", "clean"):
        cols, rows = payload["columns"], payload["rows"]
        if payload["row_count"] != len(rows):
            problems.append("step %r row_count=%d but %d rows present"
                            % (step, payload["row_count"], len(rows)))
        if len(set(cols)) != len(cols):
            problems.append("step %r has duplicate column names: %s"
                            % (step, cols))
        for i, row in enumerate(rows[:50]):
            extra = set(row) - set(cols) - {"_row_id"}
            if extra:
                problems.append("step %r row %d has undeclared fields %s"
                                % (step, i, sorted(extra)))
                break
        ids = [r.get("_row_id") for r in rows]
        if any(i is None for i in ids):
            problems.append("step %r rows missing _row_id (lineage anchor)"
                            % step)
        elif len(set(ids)) != len(ids):
            problems.append("step %r has duplicate _row_id values" % step)
    if step == "clean":
        for entry in payload["cleaning_log"]:
            for key in ("rule", "action", "rows_affected"):
                if key not in entry:
                    problems.append("cleaning_log entry missing %r: %s"
                                    % (key, entry))
                    break
    if step == "profile":
        for name, info in payload["columns"].items():
            for key in ("type", "missing", "missing_pct", "unique"):
                if key not in info:
                    problems.append("profile column %r missing %r"
                                    % (name, key))
    if step == "analyze":
        seen = set()
        for m in payload["metrics"]:
            for key in ("metric_id", "label", "value", "step", "formula",
                        "n", "columns", "source_sha256"):
                if key not in m:
                    problems.append("metric missing lineage key %r: %s"
                                    % (key, m.get("metric_id", m)))
            if m.get("metric_id") in seen:
                problems.append("duplicate metric_id %r" % m.get("metric_id"))
            seen.add(m.get("metric_id"))
            v = m.get("value")
            if isinstance(v, float) and (v != v or v in (float("inf"),
                                                         float("-inf"))):
                problems.append("metric %r value is NaN/Inf; undefined "
                                "quantities must be null with a note"
                                % m.get("metric_id"))
    if step == "charts":
        for c in payload["charts"]:
            for key in ("name", "file", "chart_type", "columns", "n"):
                if key not in c:
                    problems.append("chart entry missing %r: %s" % (key, c))
    return problems


def check_or_raise(step, payload):
    problems = validate(step, payload)
    if problems:
        raise ContractError(
            "contract violation at step %r boundary: %s"
            % (step, "; ".join(problems)))
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--step", required=True)
    c.add_argument("--payload", required=True)
    args = ap.parse_args(argv)
    with open(args.payload, encoding="utf-8") as fh:
        payload = json.load(fh)
    problems = validate(args.step, payload)
    print(json.dumps({"step": args.step, "ok": not problems,
                      "violations": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
