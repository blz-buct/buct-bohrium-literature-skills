#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1 - explore: find the real data, profile it, and snapshot the raw cells.

Inputs : --input DIR (case.json + task.md + data), --work DIR, --output DIR
Outputs: <work>/explore.json, <work>/explore.md,
         <output>/raw_snapshot.csv, <output>/field_dictionary.csv

The raw snapshot is the audit trail: every later script reads original cells from
it, so a cleaning or analysis decision can always be checked against the source.
Exit code is 0 when a table was profiled, 1 when nothing usable could be read.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402


def build_parser():
    parser = argparse.ArgumentParser(
        prog="explore_data.py",
        description="Discover, load and profile the case data; write a raw snapshot and a field dictionary.",
        epilog="Exit codes: 0 profiled, 1 no usable table (details in work/explore.json), 2 bad arguments.",
    )
    parser.add_argument("--input", default="/input", help="directory containing case.json and task.md")
    parser.add_argument("--work", default="/app/work", help="scratch directory for intermediates")
    parser.add_argument("--output", default="/app/output", help="deliverable directory")
    parser.add_argument("--dataset", default=None,
                        help="explicit data file (absolute, or relative to --input); overrides auto-discovery")
    parser.add_argument("--table", default=None, help="SQLite table name (default: first table)")
    parser.add_argument("--query", default=None, help="read-only SELECT query for a SQLite database")
    parser.add_argument("--encoding", default=None, help="force the text encoding of a CSV/TSV file")
    parser.add_argument("--max-rows", type=int, default=None, help="profile at most N data rows (documented in output)")
    parser.add_argument("--quiet", action="store_true", help="suppress progress lines")
    return parser


def dictionary_of(case):
    """Normalise the case dictionary/fields block into {column: spec}."""
    raw = C.get_any(case, ["dictionary", "fields", "columns", "schema", "字段字典"], {})
    out = {}
    if isinstance(raw, dict):
        for name, spec in raw.items():
            if isinstance(spec, dict):
                out[str(name)] = spec
            else:
                out[str(name)] = {"description": str(spec)}
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                name = C.get_any(item, ["name", "field", "column", "字段"])
                if name:
                    out[str(name)] = item
    return out


def lookup_dictionary(dictionary, header, name):
    for key in (header, name):
        if key in dictionary:
            return dictionary[key]
    lowered = {str(k).lower(): v for k, v in dictionary.items()}
    for key in (header, name):
        if str(key).lower() in lowered:
            return lowered[str(key).lower()]
    return {}


def choose_dataset(case, candidates, task_text):
    """Return (candidate, reason) using explicit hints first, then heuristics."""
    explicit = C.get_any(case, ["data_file", "dataset", "data", "input_file", "table_file"])
    if isinstance(explicit, dict):
        explicit = C.get_any(explicit, ["path", "file", "name"])
    if explicit:
        for candidate in candidates:
            if os.path.abspath(str(explicit)) == candidate["path"] or \
                    os.path.basename(str(explicit)) == os.path.basename(candidate["path"]):
                return candidate, "explicitly named by case.json"
        # not in candidates but may still exist relative to input dir
        return {"path": str(explicit), "kind": "unknown", "rel": str(explicit), "bytes": 0}, \
            "explicitly named by case.json (not discovered under --input)"

    # input_files entries: prefer role/kind hints such as data/dataset/table
    entries = C.get_any(case, ["input_files", "inputs", "files"], [])
    for entry in entries if isinstance(entries, list) else []:
        if isinstance(entry, str):
            path = C.resolve_input_path(os.path.dirname(candidates[0]["path"]) if candidates else ".", entry)
            role = ""
        elif isinstance(entry, dict):
            path = C.resolve_input_path(os.path.dirname(candidates[0]["path"]) if candidates else ".", C.get_any(entry, ["path", "file", "name"]))
            role = str(C.get_any(entry, ["role", "purpose", "kind", "description"], ""))
        else:
            continue
        if not path:
            continue
        for candidate in candidates:
            if os.path.abspath(path) == candidate["path"]:
                if any(word in role.lower() for word in ("data", "dataset", "table", "数据")):
                    return candidate, "input_files role=%r" % role
                break

    if not candidates:
        return None, "no candidate data file found"

    def score(candidate):
        base = 0
        if candidate["kind"] == "csv":
            base += 30
        elif candidate["kind"] == "json":
            base += 20
        elif candidate["kind"] == "sqlite":
            base += 10
        if os.path.basename(candidate["path"]).lower().startswith(("data", "assay", "measure", "experiment", "table")):
            base += 10
        if task_text and os.path.basename(candidate["path"]) in task_text:
            base += 15
        return base

    ranked = sorted(candidates, key=lambda item: (score(item), item["bytes"]), reverse=True)
    return ranked[0], "auto-selected by format/name/task-mention score"


def profile(headers, rows, dictionary, input_dir):
    columns = []
    total_rows = len(rows)
    for index, header in enumerate(headers):
        name, header_unit = C.split_unit(header)
        spec = lookup_dictionary(dictionary, header, name)
        dict_unit = C.get_any(spec, ["unit", "units", "单位"], "")
        unit = str(dict_unit or header_unit or "")
        unit_source = "case_dictionary" if dict_unit else ("header" if header_unit else "none")
        values = [row.get(header, "") for row in rows]
        observed = C.infer_type(values)
        parsed, statuses, parse_rate = C.numeric_column(values)
        present = [v for v, s in zip(values, statuses) if s not in ("missing", "sentinel")]
        numeric_values = [v for v in parsed if v is not None]
        status_counts = {}
        for status in statuses:
            status_counts[status] = status_counts.get(status, 0) + 1
        unique = len({C.norm_space(v) for v in present})
        column = {
            "index": index,
            "header": header,
            "name": name,
            "unit": unit,
            "unit_source": unit_source,
            "observed_type": observed,
            "parse_rate": parse_rate,
            "n_present": len(present),
            "missing": status_counts.get("missing", 0),
            "sentinel": status_counts.get("sentinel", 0),
            "unparseable": status_counts.get("unparseable", 0),
            "n_unique": unique,
            "status_counts": status_counts,
            "min": min(numeric_values) if numeric_values else None,
            "max": max(numeric_values) if numeric_values else None,
            "mean": C.mean(numeric_values) if numeric_values else None,
            "examples": [C.norm_space(v) for v in present[:3]],
        }
        if spec:
            column["dictionary"] = {
                key: spec[key] for key in ("unit", "type", "min", "max", "required", "role", "description", "单位", "类型", "说明")
                if key in spec
            }
            column["label"] = C.get_any(spec, ["label", "title", "name", "名称", "说明"])
            description = C.get_any(spec, ["description", "说明", "desc"])
            if description:
                column["notes"] = str(description)
        if observed == "numeric" and unit_source == "none":
            column["notes"] = "numeric column without a unit; treated as unitless in the report"
        columns.append(column)

    # exact duplicate rows on the normalised raw cells
    seen = {}
    duplicate_ids = []
    for index, row in enumerate(rows):
        key = tuple(C.norm_space(row.get(header, "")) for header in headers)
        if key in seen:
            duplicate_ids.append(index)
        else:
            seen[key] = index

    missing_cells = sum(column["missing"] + column["sentinel"] for column in columns)
    payload = {
        "schema_version": C.SCHEMA_VERSION,
        "case_id": None,
        "generated_by": "explore_data.py",
        "input_dir": os.path.abspath(input_dir),
        "columns": columns,
        "shape": {"rows": total_rows, "columns": len(headers)},
        "duplicates": {"exact_duplicate_rows": len(duplicate_ids),
                       "duplicate_row_ids": duplicate_ids[:50],
                       "policy": "exact duplicates on all raw cells are removed in analyze.py; kept here"},
        "missing": {"cells": missing_cells,
                    "rate": (missing_cells / (total_rows * len(headers))) if total_rows and headers else 0.0,
                    "by_column": {column["header"]: column["missing"] + column["sentinel"] for column in columns}},
        "numeric_columns": [column["header"] for column in columns if column["observed_type"] == "numeric"],
        "categorical_columns": [column["header"] for column in columns
                                if column["observed_type"] in ("categorical", "boolean", "date")],
        "unit_columns": [column["header"] for column in columns if column["unit"]],
        "dictionary": dictionary,
        "anomalies": [],
        "warnings": [],
    }
    if duplicate_ids:
        payload["anomalies"].append({
            "code": "exact_duplicate_rows", "count": len(duplicate_ids),
            "detail": "identical rows at data indices %s" % duplicate_ids[:10],
        })
    if missing_cells:
        payload["anomalies"].append({
            "code": "missing_cells", "count": missing_cells,
            "detail": "blank/NA/ND/sentinel cells; counted per column, never silently imputed",
        })
    for column in columns:
        if column["sentinel"]:
            payload["anomalies"].append({
                "code": "sentinel_values", "column": column["header"], "count": column["sentinel"],
                "detail": "sentinel codes such as -999 are treated as missing and counted separately",
            })
        if column["unparseable"]:
            payload["anomalies"].append({
                "code": "unparseable_cells", "column": column["header"], "count": column["unparseable"],
                "detail": "cells that are neither numeric nor a recognised missing token",
            })
        if column["observed_type"] == "numeric" and not column["unit"]:
            payload["warnings"].append(
                "%s is numeric but has no unit; results are reported as unitless" % column["header"])
    return payload


def write_snapshot(path, headers, rows, source_rel):
    out_rows = []
    for index, row in enumerate(rows):
        record = {"_row_id": index + 1, "_source_file": source_rel, "_source_row": index + 2}
        for header in headers:
            record[header] = C.norm_space(row.get(header, ""))
        out_rows.append(record)
    C.write_csv(path, ["_row_id", "_source_file", "_source_row"] + list(headers), out_rows)


def write_field_dictionary(path, columns):
    rows = []
    for column in columns:
        rows.append({
            "field": column["header"],
            "name": column["name"],
            "label": column.get("label") or "",
            "unit": column["unit"],
            "unit_source": column["unit_source"],
            "observed_type": column["observed_type"],
            "parse_rate": "%.4f" % column["parse_rate"],
            "n_present": column["n_present"],
            "missing": column["missing"],
            "sentinel": column["sentinel"],
            "n_unique": column["n_unique"],
            "min": "" if column["min"] is None else column["min"],
            "max": "" if column["max"] is None else column["max"],
            "mean": "" if column["mean"] is None else "%.6g" % column["mean"],
            "examples": " | ".join(column["examples"]),
        })
    C.write_csv(path, ["field", "name", "label", "unit", "unit_source", "observed_type",
                       "parse_rate", "n_present", "missing", "sentinel", "n_unique",
                       "min", "max", "mean", "examples"], rows)


def render_markdown(explore):
    lines = ["# Data exploration", "",
             "- case: `%s`" % (explore.get("case_id") or "unknown"),
             "- source: `%s`" % ((explore.get("chosen") or {}).get("rel") or "none"),
             "- rows: %d, columns: %d" % (explore["shape"]["rows"], explore["shape"]["columns"]),
             "- exact duplicate rows: %d" % explore["duplicates"]["exact_duplicate_rows"],
             "- missing/sentinel cells: %d (%.2f%%)" % (
                 explore["missing"]["cells"], 100.0 * explore["missing"]["rate"]),
             "", "## Columns", "",
             "| field | unit | type | n | missing | unique | min | max |",
             "|---|---|---|---|---|---|---|---|"]
    for column in explore["columns"]:
        lines.append("| %s | %s | %s | %d | %d | %d | %s | %s |" % (
            column["header"], column["unit"] or "-", column["observed_type"],
            column["n_present"], column["missing"] + column["sentinel"], column["n_unique"],
            C.fmt_value(column["min"]), C.fmt_value(column["max"])))
    if explore["anomalies"]:
        lines += ["", "## Anomalies", ""]
        for item in explore["anomalies"]:
            lines.append("- `%s` %s: %s" % (item["code"], item.get("column", ""), item["detail"]))
    if explore["warnings"]:
        lines += ["", "## Warnings", ""]
        lines += ["- %s" % warning for warning in explore["warnings"]]
    lines += ["", "## Next step", "",
              "```", "python scripts/analyze.py --input <input> --work <work> --output <output>", "```", ""]
    return "\n".join(lines)


def main(argv=None):
    C.setup_stdout()
    args = build_parser().parse_args(argv)
    if args.max_rows is not None and args.max_rows < 1:
        print("error: --max-rows must be >= 1", file=sys.stderr)
        return 2
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)

    case, task_text, warnings = C.load_case(args.input)
    case_id = C.case_id_of(case)
    candidates = C.discover_tables(args.input)
    chosen, reason = choose_dataset(case, candidates, task_text)
    dictionary = dictionary_of(case)

    errors = []
    headers, rows, meta, loaded = [], [], {}, None
    if chosen is None:
        errors.append("no data file (CSV/TSV/JSON/SQLite) found under %s" % os.path.abspath(args.input))
    else:
        path = chosen["path"] if os.path.isabs(chosen["path"]) else C.resolve_input_path(args.input, chosen["path"])
        if not path or not os.path.exists(path):
            errors.append("selected data file does not exist: %s" % chosen["path"])
        else:
            query = args.query or C.get_any(case, ["sql", "query", "sql_query"])
            try:
                headers, rows, meta = C.load_table(
                    path, table=args.table or C.get_any(case, ["table", "sqlite_table"]),
                    query=query, encoding=args.encoding, limit=args.max_rows)
                loaded = {"path": path, "rel": os.path.relpath(path, args.input)
                          if os.path.abspath(path).startswith(os.path.abspath(args.input)) else path,
                          "kind": meta.get("kind"), "bytes": C.file_bytes(path),
                          "sha256": C.sha256_file(path), "table": meta.get("table"),
                          "query": meta.get("query"), "encoding": meta.get("encoding"),
                          "tables": meta.get("tables")}
            except Exception as exc:  # noqa: BLE001 - report, then try the next candidate
                errors.append("failed to load %s: %s: %s" % (path, type(exc).__name__, exc))
                for fallback in candidates:
                    if fallback["path"] == path:
                        continue
                    try:
                        headers, rows, meta = C.load_table(fallback["path"], encoding=args.encoding,
                                                           limit=args.max_rows)
                        loaded = {"path": fallback["path"], "rel": fallback["rel"],
                                  "kind": meta.get("kind"), "bytes": C.file_bytes(fallback["path"]),
                                  "sha256": C.sha256_file(fallback["path"]),
                                  "table": meta.get("table"), "query": meta.get("query"),
                                  "encoding": meta.get("encoding"), "tables": meta.get("tables")}
                        reason += " (fallback after load failure)"
                        break
                    except Exception as inner:  # noqa: BLE001
                        errors.append("failed to load %s: %s" % (fallback["path"], inner))

    payload = {
        "schema_version": C.SCHEMA_VERSION,
        "case_id": case_id,
        "generated_by": "explore_data.py",
        "input_dir": os.path.abspath(args.input),
        "task_excerpt": C.norm_space(task_text)[:600],
        "candidates": [{"rel": item["rel"], "kind": item["kind"], "bytes": item["bytes"]}
                       for item in candidates],
        "selection": {"reason": reason},
        "chosen": loaded,
        "warnings": warnings + errors,
        "errors": errors,
    }

    exit_code = 0
    if headers:
        headers, renames = C.dedupe_headers(headers)
        if renames:
            payload["warnings"].append("duplicate header names renamed: %s" % renames)
        # re-key rows onto the deduplicated headers
        original_headers = list(rows[0].keys()) if rows else []
        if original_headers and original_headers != headers and len(original_headers) == len(headers):
            rows = [{new: row.get(old, "") for old, new in zip(original_headers, headers)} for row in rows]
        payload.update(profile(headers, rows, dictionary, args.input))
        payload["case_id"] = case_id
        payload["chosen"] = loaded
        payload["warnings"] = payload.get("warnings", []) + warnings + errors
        source_rel = loaded["rel"] if loaded else "unknown"
        write_snapshot(os.path.join(args.output, "raw_snapshot.csv"), headers, rows, source_rel)
        write_field_dictionary(os.path.join(args.output, "field_dictionary.csv"), payload["columns"])
    else:
        exit_code = 1
        payload.update({"columns": [], "shape": {"rows": 0, "columns": 0},
                        "duplicates": {"exact_duplicate_rows": 0},
                        "missing": {"cells": 0, "rate": 0.0, "by_column": {}},
                        "numeric_columns": [], "categorical_columns": [], "unit_columns": [],
                        "anomalies": [], "dictionary": dictionary})

    C.write_json(os.path.join(args.work, "explore.json"), payload)
    C.write_text(os.path.join(args.work, "explore.md"), render_markdown(payload))

    if not args.quiet:
        if headers:
            print("explore: case=%s source=%s rows=%d cols=%d duplicates=%d missing_cells=%d" % (
                case_id, payload["chosen"]["rel"], payload["shape"]["rows"], payload["shape"]["columns"],
                payload["duplicates"]["exact_duplicate_rows"], payload["missing"]["cells"]))
            print("explore: snapshot=raw_snapshot.csv dictionary=field_dictionary.csv")
        else:
            print("explore: FAILED - %s" % (errors[0] if errors else "no data"), file=sys.stderr)
        for warning in payload["warnings"]:
            print("  warning: %s" % warning, file=sys.stderr)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
