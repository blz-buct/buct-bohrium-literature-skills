#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate cleaned outputs before they are assembled for submission.

Hard checks fail the run (exit 1):
  * row accounting: input_rows == cleaned_rows + quarantined_rows
  * every cleaned row traces back to a raw snapshot row (source file + row)
  * no source row appears twice in the cleaned table
  * primary-key uniqueness
  * required columns exist; empty required cells are documented in field_issues.csv
  * values outside dictionary physical ranges are flagged in _qc_notes
  * numeric columns only contain parseable numbers or documented nulls
  * units of one metric share one measurement family
  * contract-listed data/report outputs exist
  * evidence.json has steps and case_id
  * result.json, when present, exposes case_id/status/outputs/limitations

Writes a machine-readable report to <work>/check.json.
"""

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402


MISSING_ISSUES = {"missing", "missing_code", "not_detected", "below_lod", "above_range", "required_missing"}


def load_cleaned(output_dir):
    paths = sorted(glob.glob(os.path.join(output_dir, "cleaned*.csv")))
    tables = []
    for path in paths:
        table = C.read_table(path)
        table["path"] = path
        table["name"] = os.path.basename(path)
        tables.append(table)
    return tables


def data_columns(table):
    return [h for h in table["headers"] if not h.startswith("_")]


def col_index(table, name):
    try:
        return table["headers"].index(name)
    except ValueError:
        return None


def spec_for(name, specs):
    stripped = name.strip()
    if stripped in specs:
        return specs[stripped]
    for key, spec in specs.items():
        if C.norm_header(key).casefold() == C.norm_header(stripped).casefold():
            return spec
    return None


def read_csv_safe(path):
    if not os.path.isfile(path):
        return None
    try:
        return C.read_table(path)
    except Exception:  # noqa: BLE001
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate cleaned outputs.")
    parser.add_argument("--input", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    os.makedirs(args.work, exist_ok=True)
    errors, warnings, checks = [], [], []

    def ok(name, detail=""):
        checks.append({"check": name, "status": "pass", "detail": detail})

    def bad(name, detail):
        errors.append({"check": name, "detail": detail})
        checks.append({"check": name, "status": "fail", "detail": detail})

    def warn(name, detail):
        warnings.append({"check": name, "detail": detail})
        checks.append({"check": name, "status": "warn", "detail": detail})

    case, task_text, case_warnings = C.load_case(args.input)
    warnings.extend({"check": "case_load", "detail": w} for w in case_warnings)
    case_id = C.get_any(case, ["case_id", "caseId", "id", "案例编号", "案例id"]) or ""
    specs = C.extract_specs(case)
    contract, result_fields, _raw_contract = C.parse_contract(case)

    evidence_path = os.path.join(args.output, "evidence.json")
    evidence = None
    if os.path.isfile(evidence_path):
        try:
            with open(evidence_path, encoding="utf-8") as fh:
                evidence = json.load(fh)
        except Exception as exc:  # noqa: BLE001
            bad("evidence_json", "cannot parse evidence.json: %s" % exc)
    else:
        bad("evidence_json", "missing %s" % evidence_path)
    if isinstance(evidence, dict):
        if not evidence.get("steps"):
            bad("evidence_steps", "evidence.json has no cleaning steps")
        else:
            ok("evidence_steps", "%d steps" % len(evidence["steps"]))
        if not evidence.get("case_id"):
            bad("evidence_case_id", "evidence.json has no case_id")
        else:
            ok("evidence_case_id", evidence["case_id"])

    tables = load_cleaned(args.output)
    if not tables:
        bad("cleaned_tables", "no cleaned*.csv in %s" % args.output)
        summary = {"ok": False, "errors": errors, "warnings": warnings, "checks": checks}
        C.write_json(os.path.join(args.work, "check.json"), summary)
        _print(summary, args.quiet)
        return 1
    ok("cleaned_tables", "%d table(s)" % len(tables))

    # ---- row accounting ----------------------------------------------------
    counts = (evidence or {}).get("counts", {}) if isinstance(evidence, dict) else {}
    input_rows = counts.get("input_rows")
    cleaned_rows = sum(len(t["rows"]) for t in tables)
    quarantine = read_csv_safe(os.path.join(args.output, "quarantine.csv"))
    quarantined_rows = len(quarantine["rows"]) if quarantine else 0
    if isinstance(input_rows, str) and input_rows.strip().isdigit():
        input_rows = int(input_rows)
    if input_rows is None:
        warn("row_accounting", "evidence has no input_rows count")
    elif input_rows != cleaned_rows + quarantined_rows:
        bad("row_accounting", "input_rows=%s but cleaned=%d + quarantined=%d" % (
            input_rows, cleaned_rows, quarantined_rows))
    else:
        ok("row_accounting", "%d = %d cleaned + %d quarantined" % (
            input_rows, cleaned_rows, quarantined_rows))

    # ---- traceability ------------------------------------------------------
    snapshot_ids = set()
    snapshot_rows = 0
    for path in sorted(glob.glob(os.path.join(args.output, "raw*.csv"))):
        table = read_csv_safe(path)
        if not table:
            continue
        snapshot_rows += len(table["rows"])
        fi = col_index(table, "_source_file")
        ri = col_index(table, "_source_row")
        if fi is None or ri is None:
            bad("snapshot_schema", "%s lacks _source_file/_source_row" % os.path.basename(path))
            continue
        for row in table["rows"]:
            snapshot_ids.add((row[fi], str(row[ri])))
    cleaned_ids = []
    for table in tables:
        fi = col_index(table, "_source_file")
        ri = col_index(table, "_source_row")
        if fi is None or ri is None:
            bad("cleaned_schema", "%s lacks _source_file/_source_row" % table["name"])
            continue
        for row in table["rows"]:
            cleaned_ids.append((row[fi], str(row[ri])))
    if len(cleaned_ids) != len(set(cleaned_ids)):
        duplicates = len(cleaned_ids) - len(set(cleaned_ids))
        bad("row_identity", "%d cleaned row(s) reuse a source row id" % duplicates)
    else:
        ok("row_identity", "%d unique source row ids" % len(cleaned_ids))
    unknown = [rid for rid in cleaned_ids if rid not in snapshot_ids]
    if unknown:
        bad("traceability", "%d cleaned row(s) not found in raw snapshots (e.g. %s)" % (
            len(unknown), unknown[0]))
    else:
        ok("traceability", "all cleaned rows trace to raw snapshots")
    if snapshot_rows != (input_rows if isinstance(input_rows, int) else snapshot_rows):
        warn("snapshot_rows", "raw snapshots contain %d rows, evidence input_rows=%s" % (
            snapshot_rows, input_rows))
    else:
        ok("snapshot_rows", "%d raw rows preserved" % snapshot_rows)

    # ---- field-level checks ------------------------------------------------
    issues_table = read_csv_safe(os.path.join(args.output, "field_issues.csv"))
    issue_keys = set()
    if issues_table:
        for row in issues_table["rows"]:
            issue_keys.add((row[0], row[1], row[2]))

    long_format_units = {}
    for table in tables:
        cols = data_columns(table)
        headers = table["headers"]
        index = {h: i for i, h in enumerate(headers)}
        if not cols:
            bad("table_columns", "%s has no data columns" % table["name"])
            continue
        # key uniqueness
        key_cols = [k for k in C.case_keys(case) if C.find_col(cols, [k])]
        if not key_cols:
            key_cols = [name for name, spec in specs.items() if spec.get("key")]
            key_cols = [k for k in key_cols if C.find_col(cols, [k])]
        if not key_cols:
            key_cols = [h for h in cols
                        if C.norm_header(h).casefold() in C.KEY_HINTS
                        or C.norm_header(h).casefold().endswith("_id")]
        if key_cols:
            keys = []
            for row in table["rows"]:
                keys.append(tuple(
                    C.norm_key_text(row[index[k]]) for k in key_cols))
            dupes = len(keys) - len(set(keys))
            if dupes:
                bad("key_unique", "%s: %d duplicate key value(s) on %s" % (table["name"], dupes, key_cols))
            else:
                ok("key_unique", "%s: %d unique key(s) on %s" % (table["name"], len(keys), ", ".join(key_cols)))
        else:
            warn("key_unique", "%s: no key column detected" % table["name"])

        qc_notes = []
        for row in table["rows"]:
            qc_notes.append(row[index["_qc_notes"]] if "_qc_notes" in index else "")
        for name in cols:
            spec = spec_for(name, specs)
            pos = index[name]
            values = [row[pos] for row in table["rows"]]
            non_empty = [v for v in values if str(v).strip() != ""]
            missing = len(values) - len(non_empty)
            if spec and spec.get("required") and missing:
                undocumented = 0
                for row, row_out in zip(table["rows"], qc_notes):
                    if str(row[pos]).strip():
                        continue
                    if not any((row[0], name, issue) in issue_keys for issue in MISSING_ISSUES):
                        undocumented += 1
                if undocumented:
                    bad("required_documented",
                        "%s.%s: %d empty required value(s) lack a field_issues record" % (
                            table["name"], name, undocumented))
                else:
                    ok("required_documented", "%s.%s: %d empty required value(s) documented" % (
                        table["name"], name, missing))
            col_type = (spec or {}).get("type")
            if col_type == "numeric" or (spec is None and non_empty and _looks_numeric(non_empty)):
                bad_numeric = 0
                for value in non_empty:
                    number, _ = C.parse_number(value)
                    if number is None:
                        bad_numeric += 1
                if bad_numeric:
                    bad("numeric_values", "%s.%s: %d non-numeric value(s)" % (
                        table["name"], name, bad_numeric))
                else:
                    ok("numeric_values", "%s.%s: %d numeric value(s)" % (
                        table["name"], name, len(non_empty)))
            if spec and (spec.get("min") is not None or spec.get("max") is not None):
                low = _float_or_none(spec.get("min"))
                high = _float_or_none(spec.get("max"))
                unmarked = 0
                for row, notes in zip(table["rows"], qc_notes):
                    number, _ = C.parse_number(row[pos])
                    if number is None:
                        continue
                    if (low is not None and number < low) or (high is not None and number > high):
                        if "out_of_range" not in (notes or ""):
                            unmarked += 1
                if unmarked:
                    bad("range_flagged", "%s.%s: %d out-of-range value(s) not flagged" % (
                        table["name"], name, unmarked))
                else:
                    ok("range_flagged", "%s.%s: physical range enforced/flagged" % (table["name"], name))

        # unit-family consistency for metric/value layouts
        metric = C.find_col(cols, C.ROLE_METRIC)
        unit = C.find_col(cols, C.ROLE_UNIT)
        value = C.find_col(cols, C.ROLE_VALUE)
        if metric and value:
            for row, notes in zip(table["rows"], qc_notes):
                cell_spec = spec_for(str(row[index[metric]]), specs)
                if not cell_spec:
                    continue
                number, _ = C.parse_number(row[index[value]])
                if number is None:
                    continue
                low = _float_or_none(cell_spec.get("min"))
                high = _float_or_none(cell_spec.get("max"))
                if (low is not None and number < low) or (high is not None and number > high):
                    if "out_of_range" not in (notes or ""):
                        bad("metric_range_flagged",
                            "%s: metric %s value %s outside [%s, %s] is not flagged" % (
                                table["name"], row[index[metric]],
                                C.fmt_num(number), low, high))
                        break
            else:
                ok("metric_range_flagged", "%s: per-metric physical ranges enforced" % table["name"])
        if metric and unit:
            families = {}
            unparsed_units = 0
            for row in table["rows"]:
                u = str(row[index[unit]]).strip()
                if not u:
                    continue
                parsed = C.parse_unit(u)
                if not parsed:
                    unparsed_units += 1
                    continue
                families.setdefault(row[index[metric]], set()).add(parsed["family"])
            if unparsed_units:
                warn("unit_parse", "%s: %d unit string(s) could not be parsed and were left as written"
                     % (table["name"], unparsed_units))
            mixed = {k: v for k, v in families.items() if len(v) > 1}
            if mixed:
                bad("unit_family", "%s: metric(s) with mixed unit families: %s" % (
                    table["name"], ", ".join(str(k) for k in mixed)))
            else:
                ok("unit_family", "%s: %d metric(s) consistently measured" % (table["name"], len(families)))

    # ---- contract inventory ------------------------------------------------
    listed = []
    for item in contract:
        path = C.get_any(item, ["path", "file", "filename", "name", "输出", "文件"]) if isinstance(item, dict) else item
        if isinstance(path, str) and path:
            listed.append(path)
    if not listed:
        warn("contract_inventory", "no output paths found in output_contract")
    else:
        missing_outputs = []
        for path in listed:
            if os.path.basename(path) == "result.json":
                continue  # assembled later
            if not os.path.isfile(os.path.join(args.output, os.path.basename(path))) and \
                    not os.path.isfile(os.path.join(args.output, path)):
                missing_outputs.append(path)
        if missing_outputs:
            bad("contract_inventory", "missing contract output(s): %s" % ", ".join(missing_outputs))
        else:
            ok("contract_inventory", "%d contract output path(s) present or deferred" % len(listed))

    # ---- result.json (optional at check time) -----------------------------
    result_path = os.path.join(args.output, "result.json")
    if os.path.isfile(result_path):
        try:
            with open(result_path, encoding="utf-8") as fh:
                result = json.load(fh)
        except Exception as exc:  # noqa: BLE001
            bad("result_json", "cannot parse result.json: %s" % exc)
            result = None
        if isinstance(result, dict):
            problems = []
            if not result.get("case_id"):
                problems.append("missing case_id")
            elif case_id and str(result["case_id"]) != str(case_id):
                problems.append("case_id mismatch")
            if not result.get("status"):
                problems.append("missing status")
            outputs_value = result.get("outputs")
            if not outputs_value:
                problems.append("missing outputs")
            if "limitations" not in result:
                problems.append("missing limitations")
            if problems:
                bad("result_json", "; ".join(problems))
            else:
                ok("result_json", "case_id/status/outputs/limitations present")
    else:
        warn("result_json", "not assembled yet (run assemble_result.py after check)")

    summary = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "counts": {"cleaned_rows": cleaned_rows, "quarantined_rows": quarantined_rows},
        "generated_at": C.now_iso(),
    }
    C.write_json(os.path.join(args.work, "check.json"), summary)
    _print(summary, args.quiet)
    return 0 if not errors else 1


def _looks_numeric(values):
    numeric = 0
    for value in values:
        number, _ = C.parse_number(value)
        if number is not None:
            numeric += 1
    return numeric / max(len(values), 1) >= 0.9


def _float_or_none(value):
    try:
        return None if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return None


def _print(summary, quiet):
    if quiet:
        return
    for check in summary["checks"]:
        if check["status"] != "pass":
            print("[%s] %s: %s" % (check["status"], check["check"], check["detail"]))
    print("check: %d passed, %d warnings, %d errors" % (
        sum(1 for c in summary["checks"] if c["status"] == "pass"),
        len(summary["warnings"]), len(summary["errors"])))
    if summary["errors"]:
        print("FAILED")


if __name__ == "__main__":
    sys.exit(main())
