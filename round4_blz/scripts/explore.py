#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Profile every input table and its columns before cleaning.

Outputs (under <work>/):
  explore.json  machine-readable profile
  explore.md    human-readable profile

Exit codes: 0 = profile written, 1 = no input table could be read.
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

METRIC_NAMES = {"metric", "analyte", "parameter", "measure", "measure_name", "indicator",
                "item", "variable", "test", "test_item", "指标", "项目", "参数", "检测项目",
                "分析物", "污染物", "测定项目", "变量"}
UNIT_NAMES = {"unit", "units", "uom", "unit_name", "单位", "计量单位"}
VALUE_NAMES = {"value", "result", "measurement", "concentration", "reading", "obs",
               "observation", "数值", "结果", "测定值", "浓度", "检测值", "测量值"}
KEY_HINTS = {"id", "sample_id", "sampleid", "record_id", "subject_id", "patient_id",
             "participant_id", "sample", "样品编号", "样本编号", "编号", "受试者编号",
             "记录编号", "code"}


def find_col(headers, names):
    lowered = {h.casefold(): h for h in headers}
    for name in names:
        if name.casefold() in lowered:
            return lowered[name.casefold()]
    for h in headers:
        base = h.casefold()
        for name in names:
            if base.startswith(name.casefold() + " ") or base.startswith(name.casefold() + "("):
                return h
    return None


def header_unit(header):
    m = re.search(r"[\(\[]([^\)\]]+)[\)\]]\s*$", header)
    if m and C.parse_unit(m.group(1)):
        return m.group(1)
    return None


def spec_for_column(header, specs):
    base = C.norm_header(header)
    bare = re.sub(r"[\(\[]([^\)\]]+)[\)\]]\s*$", "", base).strip()
    for name, spec in specs.items():
        if C.norm_header(name).casefold() in (base.casefold(), bare.casefold()):
            return spec
    return None


def guess_keys(headers, specs, case):
    keys = [name for name, spec in specs.items() if spec.get("key")]
    if keys:
        return [k for k in keys if find_col(headers, [k])]
    keys = C.case_keys(case)
    if keys:
        return [k for k in keys if find_col(headers, [k])]
    found = []
    for h in headers:
        low = C.norm_header(h).casefold()
        if low in KEY_HINTS or low.endswith("_id") or low.endswith("编号"):
            found.append(h)
    return found


def profile_column(values, spec, extra_missing):
    categories = {}
    nums = []
    texts = []
    samples = []
    for value in values:
        cls = C.classify_cell(value, extra_missing)
        categories[cls["category"]] = categories.get(cls["category"], 0) + 1
        if cls["category"] == "value":
            if isinstance(cls["value"], float):
                nums.append(cls["value"])
            else:
                texts.append(str(cls["value"]))
        if cls["raw"] is not None and str(cls["raw"]).strip() and len(samples) < 3:
            if str(cls["raw"]) not in samples:
                samples.append(str(cls["raw"]))
    total = len(values) or 1
    filled = sum(1 for v in values if str(v).strip())
    profile = {
        "rows": len(values),
        "filled": filled,
        "missing": len(values) - filled,
        "missing_rate": round((len(values) - filled) / total, 4),
        "categories": categories,
        "numeric_count": len(nums),
        "text_count": len(texts),
        "samples": samples,
    }
    if nums:
        profile["numeric"] = C.numeric_summary(nums)
        bounds = C.robust_bounds(nums)
        if bounds:
            out = [v for v in nums if v < bounds["iqr_low"] or v > bounds["iqr_high"]]
            profile["iqr_outliers"] = len(out)
            profile["outlier_bounds"] = [bounds["iqr_low"], bounds["iqr_high"]]
            profile["iqr_outlier_examples"] = sorted(out)[:5]
    if spec:
        profile["declared"] = {
            "type": spec.get("type"),
            "unit": spec.get("unit"),
            "target_unit": spec.get("target_unit"),
            "min": spec.get("min"),
            "max": spec.get("max"),
            "required": spec.get("required"),
            "key": spec.get("key"),
        }
        low, high = _as_float(spec.get("min")), _as_float(spec.get("max"))
        if nums and (low is not None or high is not None):
            profile["out_of_declared_range"] = sum(
                1 for v in nums if (low is not None and v < low) or (high is not None and v > high)
            )
    return profile


def _as_float(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Profile input tables for cleaning.")
    parser.add_argument("--input", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    if not os.path.isdir(args.input):
        sys.stderr.write("ERROR: input directory not found: %s\n" % args.input)
        return 1
    os.makedirs(args.work, exist_ok=True)

    case, task_text, warnings = C.load_case(args.input)
    case_id = C.get_any(case, ["case_id", "caseId", "id", "案例编号", "案例id"]) or os.path.basename(
        os.path.abspath(args.input))
    specs = C.extract_specs(case)
    files = C.discover_data_files(args.input, case)
    warnings = list(warnings)
    if not files:
        warnings.append("no CSV/TSV/JSON/XLSX data file found under %s" % args.input)

    report = {
        "case_id": case_id,
        "generated_at": C.now_iso(),
        "input_dir": os.path.abspath(args.input),
        "case_path": case.get("_path"),
        "case_encoding": case.get("_encoding"),
        "task_excerpt": (task_text or "")[:800],
        "files": [],
        "dictionary": {"declared_fields": len(specs), "fields": list(specs)},
        "warnings": warnings,
    }

    all_headers = set()
    for path in files:
        rel = C.relpath(path, args.input)
        entry = {"path": rel, "bytes": os.path.getsize(path)}
        try:
            table = C.read_table(path)
        except Exception as exc:  # noqa: BLE001 - report, never crash the profile
            entry["error"] = "%s: %s" % (type(exc).__name__, exc)
            report["files"].append(entry)
            warnings.append("could not read %s: %s" % (rel, exc))
            continue
        headers = C.unique_headers(table["headers"])
        all_headers.update(headers)
        entry.update({
            "format": table["meta"].get("format"),
            "encoding": table["meta"].get("encoding"),
            "delimiter": table["meta"].get("delimiter"),
            "bytes": os.path.getsize(path),
            "rows": len(table["rows"]),
            "columns": len(headers),
            "headers": headers,
            "ragged_rows": table["meta"].get("ragged", 0),
            "meta_notes": table["meta"].get("notes", []),
        })
        metric_col = find_col(headers, METRIC_NAMES)
        unit_col = find_col(headers, UNIT_NAMES)
        value_col = find_col(headers, VALUE_NAMES)
        entry["layout"] = "long" if metric_col and value_col else "wide"
        entry["role_columns"] = {"metric": metric_col, "unit": unit_col, "value": value_col}
        entry["key_guess"] = guess_keys(headers, specs, case)

        columns = []
        for idx, header in enumerate(headers):
            values = [row[idx] if idx < len(row) else "" for row in table["rows"]]
            spec = spec_for_column(header, specs)
            extra = spec.get("missing_codes") if spec else None
            profile = profile_column(values, spec, extra)
            unit = header_unit(header)
            if unit:
                profile["unit_from_header"] = unit
            if unit_col and header == unit_col:
                variants = {}
                for value in values:
                    key = str(value).strip()
                    if key:
                        variants[key] = variants.get(key, 0) + 1
                profile["unit_variants"] = dict(sorted(variants.items(), key=lambda kv: -kv[1])[:15])
            columns.append({"name": header, "profile": profile})
        entry["column_profiles"] = columns

        # duplicate structure (before cleaning)
        rows = table["rows"]
        if rows:
            full = {}
            for row in rows:
                key = tuple(C.norm_key_text(v) for v in row)
                full[key] = full.get(key, 0) + 1
            entry["exact_duplicate_rows"] = sum(count - 1 for count in full.values() if count > 1)
        keys = entry["key_guess"]
        if keys and rows:
            indices = [headers.index(k) for k in keys if k in headers]
            if len(indices) == len(keys) and indices:
                groups = {}
                for row in rows:
                    key = tuple(C.norm_key_text(row[i]) for i in indices)
                    groups[key] = groups.get(key, 0) + 1
                entry["duplicate_key_groups"] = sum(1 for count in groups.values() if count > 1)
                entry["duplicate_key_rows"] = sum(count - 1 for count in groups.values() if count > 1)
        report["files"].append(entry)

    # dictionary coverage
    metrics_seen = set()
    for entry in report["files"]:
        metric_col = entry.get("role_columns", {}).get("metric")
        if metric_col and metric_col in entry.get("headers", []):
            # re-read is cheap for small cases; only report declared coverage by names
            pass
    declared = set(specs)
    present = {h.casefold() for h in all_headers}
    missing = [name for name in declared if name.casefold() not in present]
    report["dictionary"]["unmatched_fields"] = missing
    report["dictionary"]["undeclared_columns"] = sorted(
        h for h in all_headers if not spec_for_column(h, specs)
    )
    report["dictionary"]["note"] = (
        "unmatched_fields are metric-level entries when tables use a long format; "
        "they are applied per row through the metric column."
    )

    C.write_json(os.path.join(args.work, "explore.json"), report)
    _write_markdown(os.path.join(args.work, "explore.md"), report)

    if not args.quiet:
        print("explore: case=%s files=%d warnings=%d" % (case_id, len(report["files"]), len(warnings)))
        for entry in report["files"]:
            if "error" in entry:
                print("  ! %s: %s" % (entry["path"], entry["error"]))
                continue
            dup = entry.get("duplicate_key_rows", 0)
            print("  - %s: %dx%d enc=%s layout=%s dup_key_rows=%d" % (
                entry["path"], entry["rows"], entry["columns"],
                entry.get("encoding"), entry.get("layout"), dup))
        if warnings:
            for warning in warnings:
                print("  warning: %s" % warning)
    return 0 if report["files"] else 1


def _write_markdown(path, report):
    lines = [
        "# Data exploration report",
        "",
        "- case_id: `%s`" % report["case_id"],
        "- generated_at: %s" % report["generated_at"],
        "- input_dir: `%s`" % report["input_dir"],
        "- files: %d" % len(report["files"]),
        "",
    ]
    if report.get("task_excerpt"):
        lines += ["## Task excerpt", "", "> " + report["task_excerpt"].replace("\n", " ")[:500], ""]
    lines += ["## Files", ""]
    for entry in report["files"]:
        lines += ["### `%s`" % entry["path"], ""]
        if "error" in entry:
            lines += ["- ERROR: %s" % entry["error"], ""]
            continue
        lines += [
            "- rows x columns: %s x %s" % (entry["rows"], entry["columns"]),
            "- encoding / delimiter: %s / `%s`" % (entry.get("encoding"), entry.get("delimiter")),
            "- layout: %s" % entry.get("layout"),
            "- key guess: %s" % (", ".join(entry.get("key_guess") or []) or "(none)"),
            "- exact duplicate rows: %s" % entry.get("exact_duplicate_rows", 0),
            "- duplicate key rows: %s" % entry.get("duplicate_key_rows", 0),
            "",
            "| column | filled | missing% | numeric | missing cats | declared unit | outliers(IQR) |",
            "|-|-|-|-|-|-|-|",
        ]
        for col in entry["column_profiles"]:
            prof = col["profile"]
            cats = ", ".join("%s=%s" % (k, v) for k, v in sorted(prof["categories"].items()))
            declared = prof.get("declared", {})
            lines.append("| `%s` | %s | %.1f%% | %s | %s | %s | %s |" % (
                col["name"], prof["filled"], prof["missing_rate"] * 100, prof["numeric_count"],
                cats, declared.get("unit") or prof.get("unit_from_header") or "",
                prof.get("iqr_outliers", 0)))
        lines.append("")
    if report["dictionary"].get("unmatched_fields"):
        lines += ["## Dictionary entries not matched to a column",
                  "", ", ".join("`%s`" % x for x in report["dictionary"]["unmatched_fields"]), ""]
    if report.get("warnings"):
        lines += ["## Warnings", ""] + ["- %s" % w for w in report["warnings"]] + [""]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
