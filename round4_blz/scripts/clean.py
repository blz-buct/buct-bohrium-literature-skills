#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Field-level cleaning with a full evidence log.

Policy (fixed, documented in SKILL.md):
  * never impute and never invent values;
  * never delete silently - duplicate / conflicting rows go to quarantine.csv;
  * every converted value keeps its raw text, source unit and factor;
  * physical ranges come from the data dictionary; distribution outliers are
    flagged, not removed, unless the workorder explicitly asks for capping.

Reads /input, writes data + evidence to /app/output and working files to /app/work.
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

DATE_NAME_RE = re.compile(r"date|time|日期|时间", re.I)


# --------------------------------------------------------------------------
# policy
# --------------------------------------------------------------------------

def default_policy():
    return {
        "impute": False,
        "dedupe": True,
        "unit_harmonize": True,
        "range_check": True,
        "outlier_flag": True,
        "date_normalize": True,
        "sort": True,
        "round_digits": None,
        "drop_rows": False,
        "quarantine_duplicates": True,
        "renames": {},
        "unit_overrides": {},
    }


MISSING_FLAGS = {"missing", "not_detected", "missing_code", "below_lod", "above_range"}


def retitle_header(name, unit):
    """Return a header whose trailing unit annotation now states `unit`."""
    m = re.search(r"[\(\[]([^\)\]]+)[\)\]]\s*$", name)
    if m:
        return name[:m.start()] + "(" + unit + ")"
    return name + " (" + unit + ")"


_WORKORDER_PATTERNS = (
    (r"不(?:要|得|允许|应)?\s*(?:插补|填补|填充|impute)|no\s+imputation|do\s+not\s+impute", "impute", False),
    (r"去重|去重复|删除重复|dedup|duplicate", "dedupe", True),
    (r"单位(?:换算|统一|标准化|转换)|unit\s+convert|harmoni[sz]e\s+(?:[a-z]+\s+){0,2}?units?", "unit_harmonize", True),
    (r"异常(?:值)?(?:检测|识别|标记|保留)|outlier", "outlier_flag", True),
    (r"范围(?:检查|校验)|上下限|合理范围|range\s*check|physical\s+range|"
     r"outside\s+(?:the\s+)?(?:dictionary\s+)?(?:physical\s+)?range|超(?:出|过)?(?:合理)?范围",
     "range_check", True),
    (r"日期(?:格式|标准化|统一)|normalize\s+(?:all\s+)?dates?|date\s+(?:format|normal)", "date_normalize", True),
    (r"保留\s*(\d+)\s*位(?:小数)?|round(?:ed)?\s+(?:[a-z]+\s+){0,3}?to\s+(\d+)|(\d+)\s*(?:位小数|decimal\s+places?)",
     "round_digits", None),
    (r"排序|sort", "sort", True),
    (r"(?:剔除|删除|移除|drop|exclude|remove)", "drop_rows", True),
)


def build_policy(text, items, specs):
    policy = default_policy()
    applied, unmatched = [], []
    for item in items or []:
        op = C.get_any(item, ["op", "action", "operation", "rule_type", "type", "操作", "动作"])
        column = C.get_any(item, ["column", "field", "name", "字段", "列"])
        op_text = str(op or "").casefold().strip()
        if op_text in ("dedupe", "deduplicate", "去重", "drop_duplicates"):
            policy["dedupe"] = True
            applied.append({"rule": op, "column": column, "source": "structured workorder"})
        elif op_text in ("convert_unit", "unit_convert", "unit", "convert", "单位换算", "换算单位"):
            target = C.get_any(item, ["to", "target", "target_unit", "unit", "目标单位"])
            if column and target:
                policy["unit_overrides"][str(column)] = str(target)
            applied.append({"rule": op, "column": column, "target": target, "source": "structured workorder"})
        elif op_text in ("round", "rounding", "四舍五入", "保留位数"):
            digits = C.get_any(item, ["digits", "precision", "n", "位数"])
            if digits is not None:
                policy["round_digits"] = int(digits)
            applied.append({"rule": op, "digits": digits, "source": "structured workorder"})
        elif op_text in ("rename", "rename_column", "重命名"):
            old = C.get_any(item, ["from", "old", "column", "原字段"])
            new = C.get_any(item, ["to", "new", "target", "新字段"])
            if old and new:
                policy["renames"][str(old)] = str(new)
            applied.append({"rule": op, "from": old, "to": new, "source": "structured workorder"})
        elif op_text in ("range", "range_check", "rangecheck", "outlier", "异常值", "范围检查"):
            applied.append({"rule": op, "column": column, "source": "structured workorder"})
        elif op:
            unmatched.append({"rule": op, "column": column,
                              "reason": "no matching built-in operation; left to manual review"})

    clauses = [c.strip() for c in re.split(r"[\n。；;]+", text or "") if c.strip()]
    for clause in clauses:
        hits = []
        for pattern, key, value in _WORKORDER_PATTERNS:
            m = re.search(pattern, clause, re.I)
            if m:
                hits.append((key, value, m))
        for key, value, m in hits:
            if key == "round_digits":
                digits = next((group for group in m.groups() if group), None)
                if digits is not None:
                    policy["round_digits"] = int(digits)
            elif value is not None:
                policy[key] = value
            applied.append({"rule": clause[:200], "action": key, "source": "workorder text"})
    # de-duplicate applied entries for readability
    seen, deduped = set(), []
    for entry in applied:
        marker = json.dumps(entry, ensure_ascii=False, sort_keys=True)
        if marker not in seen:
            seen.add(marker)
            deduped.append(entry)
    return policy, deduped, unmatched, clauses


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def spec_for_column(header, specs):
    base = C.norm_header(header)
    bare = re.sub(r"[\(\[]([^\)\]]+)[\)\]]\s*$", "", base).strip()
    for name, spec in specs.items():
        if C.norm_header(name).casefold() in (base.casefold(), bare.casefold()):
            return spec
    return None


def header_unit(header):
    m = re.search(r"[\(\[]([^\)\]]+)[\)\]]\s*$", header)
    if m and C.parse_unit(m.group(1)):
        return m.group(1)
    return None


def metric_spec(value, specs):
    if value is None:
        return None
    token = C.norm_header(str(value)).casefold()
    for name, spec in specs.items():
        if C.norm_header(name).casefold() == token:
            return spec
    for name, spec in specs.items():
        other = C.norm_header(name).casefold()
        if other and token and (other in token or token in other) and abs(len(other) - len(token)) <= 12:
            return spec
    return None


def resolve_keys(headers, specs, case):
    keys = [k for k in C.case_keys(case) if C.find_col(headers, [k])]
    if keys:
        return [C.find_col(headers, [k]) for k in keys], "case primary_key"
    keys = [name for name, spec in specs.items() if spec.get("key")]
    keys = [k for k in keys if C.find_col(headers, [k])]
    if keys:
        return [C.find_col(headers, [k]) for k in keys], "dictionary key"
    found = []
    for h in headers:
        low = C.norm_header(h).casefold()
        if low in C.KEY_HINTS or low.endswith("_id") or low.endswith("编号"):
            found.append(h)
    return found, "header heuristic" if found else "none"


def add_step(steps, name, rule, source, scope, affected, before, after, details=None, examples=None):
    steps.append({
        "seq": len(steps) + 1,
        "name": name,
        "rule": rule,
        "source": source,
        "scope": scope,
        "affected_rows": int(affected),
        "before": before,
        "after": after,
        "details": details or {},
        "examples": (examples or [])[:5],
    })


def column_layout(headers, specs, raw_rows):
    metric_col = C.find_col(headers, C.ROLE_METRIC)
    unit_col = C.find_col(headers, C.ROLE_UNIT)
    value_col = C.find_col(headers, C.ROLE_VALUE)
    long_format = bool(metric_col and value_col)
    meta = []
    for idx, header in enumerate(headers):
        spec = spec_for_column(header, specs)
        numeric = text = date = 0
        for row in raw_rows:
            cls = C.classify_cell(row[idx], spec.get("missing_codes") if spec else None)
            if cls["category"] == "value":
                if isinstance(cls["value"], float):
                    numeric += 1
                else:
                    text += 1
            elif cls["category"] == "text":
                date += 1 if C.parse_date(cls["value"])[0] else 0
                text += 1
        filled = numeric + text
        declared = spec.get("type", "unknown") if spec else "unknown"
        if long_format and header == value_col:
            col_type = "numeric"
        elif declared == "numeric":
            col_type = "numeric"
        elif declared == "date":
            col_type = "date"
        elif numeric and numeric / max(filled, 1) >= 0.8:
            col_type = "numeric"
        elif DATE_NAME_RE.search(header) and date and date / max(filled, 1) >= 0.6:
            col_type = "date"
        else:
            col_type = "text"
        meta.append({
            "name": header, "index": idx, "spec": spec, "declared_type": declared,
            "type": col_type, "numeric_ratio": round(numeric / max(filled, 1), 4),
            "unit_from_header": header_unit(header),
        })
    roles = {"metric": metric_col, "unit": unit_col, "value": value_col, "long": long_format}
    return meta, roles


def group_targets(long_format, roles, meta, raw_rows, specs, policy):
    """Choose the canonical unit per metric (long) or per column (wide)."""
    targets = {}
    if long_format:
        metric_idx = meta_names_index(meta, roles["metric"])
        unit_idx = meta_names_index(meta, roles["unit"])
        if metric_idx is None or unit_idx is None:
            return targets
        groups = {}
        for row in raw_rows:
            metric = C.norm_header(str(row[metric_idx])).casefold()
            unit = str(row[unit_idx]).strip()
            if not metric or not unit:
                continue
            spec = metric_spec(row[metric_idx], specs)
            parsed = C.parse_unit(unit)
            if not parsed:
                continue
            key = (metric, parsed["family"], parsed["factor"])
            groups.setdefault(metric, []).append((unit, parsed))
        for metric, entries in groups.items():
            spec = metric_spec(metric, specs)
            target = (spec.get("target_unit") or spec.get("unit")) if spec else None
            if target and any(C.unit_compatible(target, u) for u, _ in entries):
                targets[metric] = target
                continue
            override = policy["unit_overrides"].get(metric)
            if override and any(C.unit_compatible(override, u) for u, _ in entries):
                targets[metric] = override
                continue
            counts = {}
            for unit, parsed in entries:
                counts[parsed["text"]] = counts.get(parsed["text"], 0) + 1
            if counts:
                targets[metric] = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    else:
        for col in meta:
            spec = col["spec"]
            source = col["unit_from_header"]
            target = (spec.get("target_unit") or spec.get("unit")) if spec else None
            override = policy["unit_overrides"].get(col["name"])
            target = override or target
            if target and source and C.unit_compatible(source, target):
                targets[col["name"]] = target
            elif target and not source:
                targets[col["name"]] = target
    return targets


def meta_names_index(meta, name):
    for col in meta:
        if col["name"] == name:
            return col["index"]
    return None


# --------------------------------------------------------------------------
# main cleaning of one logical table
# --------------------------------------------------------------------------

def process_group(label, tables, case, specs, policy, steps, issues, conversions,
                  quarantine, field_summaries, limitations, warnings):
    headers = tables[0]["headers"]
    raw_rows = []
    for table in tables:
        mapping = [table["headers"].index(h) for h in headers]
        for i, row in enumerate(table["rows"]):
            raw_rows.append({
                "source_file": table["rel"],
                "source_row": i + 2,
                "values": [row[j] for j in mapping],
            })
    meta, roles = column_layout(headers, specs, [r["values"] for r in raw_rows])
    targets = group_targets(roles["long"], roles, meta, [r["values"] for r in raw_rows], specs, policy)
    key_cols, key_source = resolve_keys(headers, specs, case)
    value_col = roles["value"]

    add_step(steps, "read_table", "parse with detected encoding/delimiter", "input files", label,
             len(raw_rows), "%d source file(s)" % len(tables), "%d data rows" % len(raw_rows),
             details={"files": [t["rel"] for t in tables], "headers": headers})

    # ---- pass 1: cell cleaning (missing, type, date, unit) ----------------
    cleaned = []
    converted_count = 0
    missing_count = 0
    text_repairs = 0
    date_converted = 0
    ambiguous_dates = 0
    unit_unparsed = {}
    unit_incompatible = {}
    header_updates = {}
    for row in raw_rows:
        row_id = "%s:%d" % (os.path.splitext(row["source_file"])[0], row["source_row"])
        values_out, flags, notes = [], [], []
        row_specs = []
        for col in meta:
            spec = col["spec"]
            if roles["long"] and col["name"] == roles["value"]:
                spec = metric_spec(row["values"][meta_names_index(meta, roles["metric"])], specs) or spec
            row_specs.append(spec)
        for col in meta:
            idx = col["index"]
            raw = row["values"][idx]
            spec = row_specs[idx]
            repaired, did_repair = C.repair_mojibake(raw)
            if did_repair:
                text_repairs += 1
            raw = repaired
            cls = C.classify_cell(raw, spec.get("missing_codes") if spec else None)
            out = raw
            if cls["category"] in ("missing", "not_detected", "missing_code", "below_lod", "above_range"):
                out = ""
                meaningful = cls["category"] != "missing" or bool(
                    spec and (spec.get("required") or col["type"] in ("numeric", "date")))
                if meaningful:
                    missing_count += 1
                    flags.append(cls["category"])
                    notes.append("%s:%s" % (cls["category"], cls["raw"]))
                    issues.append({
                        "row_id": row_id, "field": col["name"], "issue": cls["category"],
                        "raw_value": "" if cls["raw"] is None else str(cls["raw"]),
                        "cleaned_value": "", "rule": "missing/LOD classification",
                        "action": "kept as null; reported", "severity": "warning",
                    })
            elif col["type"] == "numeric":
                number, info = C.parse_number(cls["value"])
                if number is None:
                    out = cls["value"]
                    flags.append("non_numeric")
                    notes.append("non_numeric:%s" % cls["value"])
                    issues.append({
                        "row_id": row_id, "field": col["name"], "issue": "non_numeric",
                        "raw_value": str(cls["raw"]), "cleaned_value": str(out),
                        "rule": "numeric field must parse", "action": "kept as text; reported",
                        "severity": "warning",
                    })
                else:
                    out = number
            elif col["type"] == "date" and policy["date_normalize"]:
                iso, fmt, ambiguous = C.parse_date(cls["value"])
                if iso:
                    if ambiguous:
                        ambiguous_dates += 1
                        flags.append("date_ambiguous")
                        notes.append("date_ambiguous:%s" % cls["raw"])
                    if str(cls["value"]).strip() != iso:
                        date_converted += 1
                        conversions.append({
                            "row_id": row_id, "field": col["name"], "raw_value": str(cls["raw"]),
                            "from_unit": "date:%s" % (fmt or "unknown"), "to_unit": "ISO-8601",
                            "factor": "", "converted_value": iso, "method": "date parse",
                        })
                    out = iso
                else:
                    out = cls["value"]
                    flags.append("date_unparsed")
                    notes.append("date_unparsed:%s" % cls["raw"])
            else:
                out = cls["value"] if isinstance(cls["value"], str) else raw
            values_out.append(out)

        # ---- unit conversion --------------------------------------------
        if policy["unit_harmonize"]:
            if roles["long"]:
                metric_idx = meta_names_index(meta, roles["metric"])
                unit_idx = meta_names_index(meta, roles["unit"])
                value_idx = meta_names_index(meta, roles["value"])
                metric_raw = row["values"][metric_idx] if metric_idx is not None else ""
                metric_key = C.norm_header(str(metric_raw)).casefold()
                target = targets.get(metric_key)
                source_unit = row["values"][unit_idx] if unit_idx is not None else ""
                value = values_out[value_idx] if value_idx is not None else None
                source_unit = C.repair_mojibake(str(source_unit))[0].strip()
                source_parsed = C.parse_unit(source_unit)
                target_parsed = C.parse_unit(target) if target else None
                if target and source_parsed and target_parsed and \
                        C.same_unit(source_unit, target):
                    values_out[unit_idx] = target
                elif target and source_unit and isinstance(value, float):
                    converted, ratio, note = C.convert_value(value, source_unit, target)
                    if converted is None:
                        unit_incompatible.setdefault(source_unit, 0)
                        unit_incompatible[source_unit] += 1
                        flags.append("unit_incompatible")
                        notes.append("unit_incompatible:%s->%s" % (source_unit, target))
                    else:
                        values_out[value_idx] = converted
                        values_out[unit_idx] = target
                        converted_count += 1
                        conversions.append({
                            "row_id": row_id, "field": roles["value"], "raw_value": C.fmt_num(value),
                            "from_unit": source_unit, "to_unit": target,
                            "factor": C.fmt_num(ratio) if ratio is not None else "affine",
                            "converted_value": C.fmt_num(converted),
                            "method": "metric unit harmonization",
                        })
                elif source_unit and not C.parse_unit(source_unit):
                    unit_unparsed.setdefault(source_unit, 0)
                    unit_unparsed[source_unit] += 1
                    flags.append("unit_unparsed")
                    notes.append("unit_unparsed:%s" % source_unit)
            else:
                for col in meta:
                    target = targets.get(col["name"])
                    source = col["unit_from_header"]
                    idx = col["index"]
                    value = values_out[idx]
                    source_parsed = C.parse_unit(source) if source else None
                    target_parsed = C.parse_unit(target) if target else None
                    if target and source_parsed and target_parsed and \
                            C.same_unit(source, target):
                        continue
                    if target and source and isinstance(value, float):
                        converted, ratio, note = C.convert_value(value, source, target)
                        if converted is None:
                            flags.append("unit_incompatible")
                            notes.append("unit_incompatible:%s->%s" % (source, target))
                        else:
                            values_out[idx] = converted
                            header_updates[idx] = retitle_header(col["name"], target)
                            converted_count += 1
                            conversions.append({
                                "row_id": row_id, "field": col["name"], "raw_value": C.fmt_num(value),
                                "from_unit": source, "to_unit": target,
                                "factor": C.fmt_num(ratio) if ratio is not None else "affine",
                                "converted_value": C.fmt_num(converted),
                                "method": "header unit harmonization",
                            })

        cleaned.append({
            "row_id": row_id,
            "source_file": row["source_file"], "source_row": row["source_row"],
            "values": values_out, "flags": flags, "notes": notes, "raw": row["values"],
            "status": "flagged" if flags else "ok",
        })

    add_step(steps, "classify_missing", "missing / not-detected / below-LOD kept as null, never imputed",
             "default token list + dictionary missing_codes", label, missing_count,
             "%d filled cells" % (len(raw_rows) * len(headers)),
             "%d null cells (categories: missing, missing_code, not_detected, below_lod, above_range)" % missing_count,
             details={"not_imputed": True})
    add_step(steps, "parse_types", "numeric / date / text coercion, raw text retained",
             "dictionary types + observed ratios", label, len(raw_rows),
             "raw strings", "typed values with per-cell raw kept in snapshot",
             details={"date_normalized": date_converted, "ambiguous_dates": ambiguous_dates,
                      "mojibake_cells_repaired": text_repairs})
    add_step(steps, "harmonize_units", "unit spelling/scale conversion to dictionary or majority unit",
             "dictionary target units", label, converted_count,
             "source units as written", "%d values converted; targets: %s" % (
                 converted_count, json.dumps(targets, ensure_ascii=False)),
             examples=conversions[:5])

    # ---- pass 2: physical range + distribution outliers -------------------
    range_flagged = 0
    outlier_flagged = 0
    range_examples = []
    groups_for_stats = {}
    for ri, row in enumerate(cleaned):
        metric_key = None
        if roles["long"]:
            metric_idx = meta_names_index(meta, roles["metric"])
            metric_key = C.norm_header(str(row["raw"][metric_idx])).casefold()
        for col in meta:
            if col["type"] != "numeric":
                continue
            value = row["values"][col["index"]]
            if not isinstance(value, float):
                continue
            spec = metric_spec(row["raw"][meta_names_index(meta, roles["metric"])], specs) if roles["long"] else col["spec"]
            low = _as_float(spec.get("min")) if spec else None
            high = _as_float(spec.get("max")) if spec else None
            if policy["range_check"] and (low is not None or high is not None):
                if (low is not None and value < low) or (high is not None and value > high):
                    range_flagged += 1
                    action = str(spec.get("action") or "").casefold()
                    if action in ("cap", "clip", "winsorize", "盖帽", "截断") and high is not None and low is not None:
                        new_value = min(max(value, low), high)
                        row["values"][col["index"]] = new_value
                        note = "out_of_range_capped:%s->%s" % (C.fmt_num(value), C.fmt_num(new_value))
                    else:
                        note = "out_of_range:%s(%s..%s)" % (C.fmt_num(value), C.fmt_num(low), C.fmt_num(high))
                    row["flags"].append("out_of_range")
                    row["notes"].append(note)
                    row["status"] = "flagged"
                    issues.append({
                        "row_id": row["row_id"], "field": col["name"], "issue": "out_of_range",
                        "raw_value": C.fmt_num(value), "cleaned_value": C.fmt_num(row["values"][col["index"]]),
                        "rule": "physical range [%s, %s]" % (C.fmt_num(low), C.fmt_num(high)),
                        "action": "flagged; not dropped", "severity": "warning",
                    })
                    if len(range_examples) < 5:
                        range_examples.append({"row": ri, "field": col["name"], "value": value})
            stat_key = (col["name"], metric_key) if roles["long"] else (col["name"],)
            groups_for_stats.setdefault(stat_key, []).append(value)

    for stat_key, values in groups_for_stats.items():
        bounds = C.robust_bounds(values)
        if not bounds:
            continue
        limit = bounds.get("mad_limit")
        for ri, row in enumerate(cleaned):
            col = next(c for c in meta if c["name"] == stat_key[0])
            value = row["values"][col["index"]]
            if not isinstance(value, float):
                continue
            if roles["long"]:
                metric_idx = meta_names_index(meta, roles["metric"])
                if C.norm_header(str(row["raw"][metric_idx])).casefold() != stat_key[1]:
                    continue
            is_outlier = value < bounds["iqr_low"] or value > bounds["iqr_high"]
            if limit and abs(value - bounds["median"]) > limit:
                is_outlier = True
            if is_outlier:
                outlier_flagged += 1
                if "statistical_outlier" not in row["flags"]:
                    row["flags"].append("statistical_outlier")
                    row["notes"].append("statistical_outlier:%s" % C.fmt_num(value))
                    row["status"] = "flagged"
                    issues.append({
                        "row_id": row["row_id"], "field": col["name"], "issue": "statistical_outlier",
                        "raw_value": C.fmt_num(value), "cleaned_value": C.fmt_num(value),
                        "rule": "IQR 1.5 fences + MAD z>3.5", "action": "flagged; kept",
                        "severity": "info",
                    })

    add_step(steps, "range_check", "compare with dictionary min/max; flag, cap only if instructed",
             "data dictionary physical ranges", label, range_flagged,
             "values untouched", "%d out-of-range values flagged" % range_flagged,
             examples=range_examples)
    add_step(steps, "outlier_diagnostic", "IQR fences + MAD z>3.5, flag only",
             "within-table distribution diagnostics", label, outlier_flagged,
             "values untouched", "%d distribution outliers flagged, none deleted" % outlier_flagged)

    # ---- pass 3: dedupe ---------------------------------------------------
    if key_cols:
        key_indices = [headers.index(k) for k in key_cols]
        compare_indices = [c["index"] for c in meta if c["name"] not in key_cols]
        seen = {}
        kept = []
        dup_rows = conflict_rows = key_missing_rows = 0
        for row in cleaned:
            key_values = [row["values"][i] for i in key_indices]
            if any(v is None or (isinstance(v, str) and not v.strip()) for v in key_values):
                key_missing_rows += 1
                row["flags"].append("key_missing")
                row["notes"].append("key_missing")
                row["status"] = "flagged"
                kept.append(row)
                continue
            key = tuple(C.norm_key_text(C.fmt_num(v) if isinstance(v, float) else v) for v in key_values)
            if key not in seen:
                seen[key] = row
                kept.append(row)
                continue
            first = seen[key]
            same = all(
                C.fmt_num(row["values"][i]) == C.fmt_num(first["values"][i])
                for i in compare_indices
            )
            reason = "duplicate" if same else "key_conflict"
            if same:
                dup_rows += 1
            else:
                conflict_rows += 1
            quarantine.append({
                "row": row, "headers": headers, "reason": reason,
                "detail": "key=%s; first kept at %s:%s" % (
                    json.dumps([C.fmt_num(v) if isinstance(v, float) else v for v in key_values],
                               ensure_ascii=False),
                    first["source_file"], first["source_row"]),
            })
        cleaned = kept
        if conflict_rows:
            limitations.append("%d row(s) share a primary key but differ in values; first kept, "
                               "others quarantined for manual review." % conflict_rows)
        if key_missing_rows:
            limitations.append("%d row(s) have an empty primary key and could not be de-duplicated."
                               % key_missing_rows)
        add_step(steps, "dedupe", "normalized key (case/space/unit-insensitive), compare all values",
                 key_source, label, dup_rows + conflict_rows,
                 "%d rows before" % (len(cleaned) + dup_rows + conflict_rows),
                 "%d unique rows; %d duplicates, %d key conflicts quarantined" % (
                     len(cleaned), dup_rows, conflict_rows),
                 details={"key_columns": key_cols, "duplicates": dup_rows, "conflicts": conflict_rows,
                          "key_missing": key_missing_rows})
    else:
        seen = {}
        kept = []
        dup_rows = 0
        for row in cleaned:
            signature = tuple(C.fmt_num(v) if isinstance(v, float) else C.norm_key_text(v)
                              for v in row["values"])
            if signature in seen:
                dup_rows += 1
                quarantine.append({
                    "row": row, "headers": headers, "reason": "duplicate",
                    "detail": "identical row (all fields) to %s:%s" % (
                        seen[signature]["source_file"], seen[signature]["source_row"]),
                })
            else:
                seen[signature] = row
                kept.append(row)
        cleaned = kept
        limitations.append("No reliable primary key found; duplicates were detected on the full "
                           "normalized row only (near-duplicates with one changed field are kept).")
        add_step(steps, "dedupe", "full-row normalized equality (no key available)",
                 "fallback", label, dup_rows, "%d rows before" % (len(cleaned) + dup_rows),
                 "%d rows after; %d exact duplicates quarantined" % (len(cleaned), dup_rows))

    # Conversion log should describe delivered rows only; drop quarantined rows.
    if quarantine:
        removed_ids = {item["row"]["row_id"] for item in quarantine}
        conversions[:] = [item for item in conversions if item.get("row_id") not in removed_ids]
        converted_count = sum(1 for item in conversions if item["method"].endswith("unit harmonization"))
        kept_by_id = {row["row_id"]: row for row in cleaned}
        missing_count = sum(
            1 for row_id, row in kept_by_id.items()
            for flag in row["flags"] if flag in MISSING_FLAGS and row_id not in removed_ids)
        for step in steps:
            if step["scope"] != label:
                continue
            if step["name"] == "harmonize_units":
                step["affected_rows"] = converted_count
                step["after"] = "%d values converted; targets: %s" % (
                    converted_count, json.dumps(targets, ensure_ascii=False))
                step["examples"] = [item for item in conversions
                                    if item["method"].endswith("unit harmonization")][:5]
            elif step["name"] == "classify_missing":
                step["affected_rows"] = missing_count
                step["after"] = ("%d null cells (categories: missing, missing_code, not_detected, "
                                 "below_lod, above_range)" % missing_count)

    # ---- pass 4: rounding + ordering -------------------------------------
    if policy["round_digits"] is not None:
        digits = int(policy["round_digits"])
        rounded = 0
        for row in cleaned:
            for col in meta:
                value = row["values"][col["index"]]
                if isinstance(value, float):
                    new_value = round(value, digits)
                    if new_value != value:
                        rounded += 1
                        row["values"][col["index"]] = new_value
        add_step(steps, "round", "round numeric values to %d decimals (requested)" % digits,
                 "workorder", label, rounded, "full precision", "%d rounded values" % rounded)
    if policy["sort"] and key_cols:
        try:
            cleaned.sort(key=lambda r: tuple(_sort_key(r["values"][headers.index(k)]) for k in key_cols))
        except TypeError:
            warnings.append("could not sort table %s by key; original order kept" % label)

    # ---- output table ------------------------------------------------------
    out_headers = (["_row_id", "_source_file", "_source_row"]
                   + [header_updates.get(i, h) for i, h in enumerate(headers)]
                   + ["_qc_status", "_qc_notes"])
    out_rows = []
    for row in cleaned:
        row_id = "%s:%d" % (os.path.splitext(row["source_file"])[0], row["source_row"])
        row["row_id"] = row_id
        out_rows.append(
            [row_id, row["source_file"], row["source_row"]]
            + [C.fmt_num(v) if isinstance(v, float) else ("" if v is None else v) for v in row["values"]]
            + [row["status"], "; ".join(row["notes"])]
        )
    return {
        "label": label, "headers": headers, "meta": meta, "roles": roles, "header_updates": header_updates,
        "targets": targets, "key_columns": key_cols, "key_source": key_source,
        "cleaned": cleaned, "out_headers": out_headers, "out_rows": out_rows,
        "input_rows": len(raw_rows), "raw_rows": raw_rows,
        "range_flagged": range_flagged, "outlier_flagged": outlier_flagged,
        "quarantine_rows": dup_rows if not key_cols else dup_rows + conflict_rows,
    }


def _as_float(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _sort_key(value):
    if isinstance(value, float):
        return (0, value)
    text = str(value or "")
    try:
        return (0, float(text))
    except ValueError:
        return (1, text.casefold())


# --------------------------------------------------------------------------
# output writers
# --------------------------------------------------------------------------

def write_report(path, case_id, groups, policy, steps, issues, conversions, quarantine,
                 limitations, warnings, outputs):
    lines = [
        "# Data cleaning report",
        "",
        "- case_id: `%s`" % case_id,
        "- generated_at: %s" % C.now_iso(),
        "- policy: no imputation, no silent row loss",
        "",
        "## Row accounting",
        "",
        "| table | input rows | cleaned rows | quarantined | flagged |",
        "|-|-|-|-|-|",
    ]
    for group in groups:
        flagged = sum(1 for row in group["cleaned"] if row["status"] == "flagged")
        lines.append("| `%s` | %d | %d | %d | %d |" % (
            group["label"], group["input_rows"], len(group["cleaned"]),
            group["quarantine_rows"], flagged))
    lines += [
        "| **total** | **%d** | **%d** | **%d** | **%d** |" % (
            sum(g["input_rows"] for g in groups), sum(len(g["cleaned"]) for g in groups),
            sum(g["quarantine_rows"] for g in groups),
            sum(1 for g in groups for row in g["cleaned"] if row["status"] == "flagged")),
        "",
        "## Cleaning steps",
        "",
        "| # | step | rule | affected | before → after |",
        "|-|-|-|-|-|",
    ]
    for step in steps:
        before = step["before"] if isinstance(step["before"], str) else json.dumps(step["before"], ensure_ascii=False)
        after = step["after"] if isinstance(step["after"], str) else json.dumps(step["after"], ensure_ascii=False)
        lines.append("| %s | %s | %s | %s | %s → %s |" % (
            step["seq"], step["name"], str(step["rule"]).replace("|", "/"),
            step["affected_rows"], before.replace("|", "/"), after.replace("|", "/")))
    lines += ["", "## Field summary", "",
              "| table | field | type | unit | missing | converted | out-of-range | distribution outliers |",
              "|-|-|-|-|-|-|-|-|"]
    for group in groups:
        for col in group["meta"]:
            field = group.get("header_updates", {}).get(col["index"], col["name"])
            missing = sum(1 for row in group["cleaned"]
                          if row["values"][col["index"]] is None
                          or (isinstance(row["values"][col["index"]], str)
                              and not str(row["values"][col["index"]]).strip()))
            conv = sum(1 for item in conversions if item["field"] == field)
            out_range = sum(1 for issue in issues if issue["field"] == field and issue["issue"] == "out_of_range")
            outliers = sum(1 for issue in issues if issue["field"] == field and issue["issue"] == "statistical_outlier")
            lines.append("| `%s` | `%s` | %s | %s | %d | %d | %d | %d |" % (
                group["label"], field, col["type"],
                (col["spec"].get("target_unit") or col["spec"].get("unit") or col["unit_from_header"]
                 or "") if col["spec"] else (col["unit_from_header"] or ""),
                missing, conv, out_range, outliers))
    if quarantine:
        reasons = {}
        for item in quarantine:
            reasons[item["reason"]] = reasons.get(item["reason"], 0) + 1
        lines += ["", "## Quarantine", "",
                  "%d row(s) were removed from the analysis table and kept in "
                  "`quarantine.csv` with the reason and the row that superseded them." % len(quarantine),
                  "", ", ".join("%s=%d" % kv for kv in sorted(reasons.items())), ""]
    if conversions:
        lines += ["", "## Unit / date conversions (first 10 of %d)" % len(conversions), "",
                  "| field | raw | from | to | factor | result |", "|-|-|-|-|-|-|"]
        for item in conversions[:10]:
            lines.append("| `%s` | %s | %s | %s | %s | %s |" % (
                item["field"], item["raw_value"], item["from_unit"], item["to_unit"],
                item["factor"], item["converted_value"]))
    lines += ["", "## Limitations", ""]
    lines += ["- %s" % text for text in (limitations or ["none recorded"])]
    if warnings:
        lines += ["", "## Warnings", ""] + ["- %s" % w for w in warnings]
    lines += ["", "## Output files", ""] + ["- `%s`" % name for name in outputs]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description="Clean input tables with evidence.")
    parser.add_argument("--input", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)
    case, task_text, warnings = C.load_case(args.input)
    case_id = C.get_any(case, ["case_id", "caseId", "id", "案例编号", "案例id"]) or os.path.basename(
        os.path.abspath(args.input))
    specs = C.extract_specs(case)
    workorder_items, workorder_text = C.extract_workorder(case, task_text)
    policy, applied_rules, unmatched_rules, clauses = build_policy(workorder_text, workorder_items, specs)
    files = C.discover_data_files(args.input, case)
    limitations = []
    if not files:
        sys.stderr.write("ERROR: no data file found under %s\n" % args.input)
        return 1

    tables_by_sig = {}
    read_meta = []
    for path in files:
        rel = C.relpath(path, args.input)
        try:
            table = C.read_table(path)
        except Exception as exc:  # noqa: BLE001
            warnings.append("could not read %s: %s" % (rel, exc))
            continue
        headers = C.unique_headers(table["headers"])
        if not headers:
            warnings.append("empty table skipped: %s" % rel)
            continue
        table["headers"] = headers
        table["rel"] = rel
        sig = tuple(sorted(h.casefold() for h in headers))
        tables_by_sig.setdefault(sig, []).append(table)
        read_meta.append({"path": rel, "sha256": C.sha256_file(path), "encoding": table["meta"].get("encoding"),
                          "delimiter": table["meta"].get("delimiter"), "rows": len(table["rows"]),
                          "columns": len(headers), "meta_notes": table["meta"].get("notes", [])})
    if not tables_by_sig:
        sys.stderr.write("ERROR: no readable table under %s\n" % args.input)
        return 1

    steps, issues, conversions, quarantine, groups = [], [], [], [], []
    for index, (sig, tables) in enumerate(sorted(tables_by_sig.items(), key=lambda kv: kv[1][0]["rel"])):
        stems = [os.path.splitext(os.path.basename(t["rel"]))[0] for t in tables]
        label = _group_label(stems, index, len(tables_by_sig))
        group = process_group(label, tables, case, specs, policy, steps, issues, conversions,
                              quarantine, [], limitations, warnings)
        groups.append(group)

    outputs = []
    for group in groups:
        cleaned_name = "cleaned.csv" if len(groups) == 1 else "cleaned_%s.csv" % _safe(group["label"])
        C.write_csv(os.path.join(args.output, cleaned_name), group["out_headers"], group["out_rows"])
        outputs.append(cleaned_name)
        snapshot_name = "raw_snapshot.csv" if len(groups) == 1 else "raw_%s.csv" % _safe(group["label"])
        snapshot_headers = ["_source_file", "_source_row"] + group["headers"]
        snapshot_rows = [[row["source_file"], row["source_row"]] +
                         ["" if v is None else str(v) for v in row["values"]] for row in group["raw_rows"]]
        C.write_csv(os.path.join(args.output, snapshot_name), snapshot_headers, snapshot_rows)
        outputs.append(snapshot_name)

    # quarantine table
    quarantine_rows = []
    if len(groups) == 1 and quarantine:
        qheaders = quarantine[0]["headers"]
        q_out_headers = ["_row_id", "_source_file", "_source_row", "_reason", "_detail"] + qheaders
        for item in quarantine:
            row = item["row"]
            quarantine_rows.append([
                "%s:%d" % (os.path.splitext(row["source_file"])[0], row["source_row"]),
                row["source_file"], row["source_row"], item["reason"], item["detail"],
            ] + ["" if v is None else str(v) for v in row["raw"]])
    else:
        q_out_headers = ["_row_id", "_source_file", "_source_row", "_reason", "_detail", "_row_json"]
        for item in quarantine:
            row = item["row"]
            quarantine_rows.append([
                "%s:%d" % (os.path.splitext(row["source_file"])[0], row["source_row"]),
                row["source_file"], row["source_row"], item["reason"], item["detail"],
                json.dumps(dict(zip(item["headers"], ["" if v is None else str(v) for v in row["raw"]])),
                           ensure_ascii=False),
            ])
    if q_out_headers:
        C.write_csv(os.path.join(args.output, "quarantine.csv"), q_out_headers, quarantine_rows)
        outputs.append("quarantine.csv")

    # field issues
    issue_headers = ["row_id", "field", "issue", "raw_value", "cleaned_value", "rule", "action", "severity"]
    issue_rows = [[item.get("row_id", ""), item["field"], item["issue"], item["raw_value"],
                   item["cleaned_value"], item["rule"], item["action"], item["severity"]]
                  for item in issues]
    C.write_csv(os.path.join(args.output, "field_issues.csv"), issue_headers, issue_rows)
    outputs.append("field_issues.csv")

    # conversions
    if conversions:
        conv_headers = ["field", "raw_value", "from_unit", "to_unit", "factor", "converted_value", "method"]
        conv_rows = [[item["field"], item["raw_value"], item["from_unit"], item["to_unit"],
                      item["factor"], item["converted_value"], item["method"]] for item in conversions]
        C.write_csv(os.path.join(args.output, "conversions.csv"), conv_headers, conv_rows)
        outputs.append("conversions.csv")

    # evidence
    field_summary = []
    for group in groups:
        for col in group["meta"]:
            field = col["name"]
            values = [row["values"][col["index"]] for row in group["cleaned"]]
            missing = sum(1 for v in values if v is None or (isinstance(v, str) and not v.strip()))
            required = bool(col["spec"].get("required")) if col["spec"] else False
            if group["roles"]["long"] and field == group["roles"]["value"]:
                metric_idx = meta_names_index(group["meta"], group["roles"]["metric"])
                if metric_idx is not None:
                    required = required or any(
                        bool((metric_spec(row["values"][metric_idx], specs) or {}).get("required"))
                        for row in group["cleaned"])
            field_summary.append({
                "table": group["label"], "field": field,
                "declared_type": col["declared_type"], "output_type": col["type"],
                "unit": (col["spec"].get("target_unit") or col["spec"].get("unit")
                         if col["spec"] else None) or col["unit_from_header"],
                "rows": len(values), "missing": missing,
                "missing_rate": round(missing / max(len(values), 1), 4),
                "required": required,
                "converted": sum(1 for item in conversions if item["field"] == field),
                "out_of_range": sum(1 for item in issues if item["field"] == field and item["issue"] == "out_of_range"),
                "distribution_outliers": sum(1 for item in issues if item["field"] == field
                                             and item["issue"] == "statistical_outlier"),
            })
    unflagged_required = [row for row in field_summary
                          if row["required"] and row["missing"] > 0]
    if unflagged_required:
        limitations.append("%d required field(s) still contain empty cells (kept empty, reported in "
                           "field_issues.csv): %s" % (len(unflagged_required),
                                                      ", ".join(r["field"] for r in unflagged_required)))
    if policy["impute"] is False:
        limitations.append("No imputation was performed; missing / not-detected / below-LOD cells stay "
                           "null so downstream statistics cannot silently treat them as zero.")
    if unmatched_rules:
        limitations.append("%d workorder instruction(s) had no built-in operation and were not applied: %s"
                           % (len(unmatched_rules), "; ".join(str(r["rule"])[:80] for r in unmatched_rules)))
    unparsed_units = {}
    incompatible_units = {}
    for item in issues:
        if item["issue"] == "unit_unparsed":
            unparsed_units[item["raw_value"]] = unparsed_units.get(item["raw_value"], 0) + 1
    if unparsed_units:
        limitations.append("Unparsed unit strings left unchanged: %s" % ", ".join(
            "%s x%d" % (k, v) for k, v in sorted(unparsed_units.items())))
    if any(col["spec"] is None for group in groups for col in group["meta"]):
        undeclared = sorted({col["name"] for group in groups for col in group["meta"] if col["spec"] is None})
        limitations.append("No dictionary entry for column(s): %s; treated with observed-type policy."
                           % ", ".join(undeclared))
    if not specs:
        limitations.append("No data dictionary found in case.json; field rules were inferred from values only.")

    totals = {
        "input_rows": sum(group["input_rows"] for group in groups),
        "cleaned_rows": sum(len(group["cleaned"]) for group in groups),
        "quarantined_rows": sum(group["quarantine_rows"] for group in groups),
        "flagged_rows": sum(1 for group in groups for row in group["cleaned"] if row["status"] == "flagged"),
        "issue_rows": len(issues),
        "conversion_rows": len(conversions),
    }
    manifest = {
        "case_id": case_id,
        "generated_at": C.now_iso(),
        "policy": {k: v for k, v in policy.items() if k != "unit_overrides"},
        "inputs": read_meta,
        "tables": [{
            "label": group["label"],
            "sources": [row["source_file"] for row in group["raw_rows"][:0]] or
                       sorted({row["source_file"] for row in group["raw_rows"]}),
            "rows_input": group["input_rows"],
            "rows_cleaned": len(group["cleaned"]),
            "rows_quarantined": group["quarantine_rows"],
            "columns": group["headers"],
            "key_columns": group["key_columns"],
            "key_source": group["key_source"],
            "target_units": group["targets"],
        } for group in groups],
        "totals": totals,
        "outputs": outputs,
        "limitations": limitations,
        "warnings": warnings,
        "workorder": {
            "applied_rules": applied_rules,
            "unmatched_rules": unmatched_rules,
            "clause_count": len(clauses),
        },
    }
    evidence = {
        "case_id": case_id,
        "generated_at": manifest["generated_at"],
        "policy": manifest["policy"],
        "inputs": read_meta,
        "steps": steps,
        "field_summary": field_summary,
        "counts": totals,
        "quarantine": {
            "file": "quarantine.csv" if q_out_headers else None,
            "rows": len(quarantine),
            "reasons": _count_reasons(quarantine),
        },
        "evidence_files": outputs,
        "hashes": {},
        "limitations": limitations,
        "warnings": warnings,
        "workorder": manifest["workorder"],
    }
    C.write_json(os.path.join(args.output, "evidence.json"), evidence)
    outputs.append("evidence.json")
    C.write_json(os.path.join(args.work, "clean_manifest.json"), manifest)
    C.write_json(os.path.join(args.work, "clean_evidence.json"), evidence)

    write_report(os.path.join(args.output, "report.md"), case_id, groups, policy, steps, issues,
                 conversions, quarantine, limitations, warnings, outputs)
    outputs.append("report.md")

    # hashes after all files exist (except evidence/report - update in place)
    for name in outputs:
        if name == "evidence.json":
            continue  # a file cannot contain its own final hash
        path = os.path.join(args.output, name)
        if os.path.isfile(path):
            evidence["hashes"][name] = C.sha256_file(path)
    C.write_json(os.path.join(args.output, "evidence.json"), evidence)

    if not args.quiet:
        print("clean: case=%s rows_in=%d rows_out=%d quarantined=%d flagged=%d" % (
            case_id, totals["input_rows"], totals["cleaned_rows"], totals["quarantined_rows"],
            totals["flagged_rows"]))
        for group in groups:
            print("  - %s: %d -> %d (quarantine %d)" % (
                group["label"], group["input_rows"], len(group["cleaned"]), group["quarantine_rows"]))
        for limitation in limitations:
            print("  limitation: %s" % limitation)
    return 0


def _safe(text):
    return re.sub(r"[^A-Za-z0-9_\-]+", "_", text).strip("_") or "table"


def _group_label(stems, index, total):
    stems = [s for s in stems if s]
    if not stems:
        return "table_%d" % index
    if len(stems) > 1:
        prefix = os.path.commonprefix(stems).strip("_-")
        if len(prefix) >= 3:
            return _safe(prefix)
    return _safe(stems[0]) if stems else "table_%d" % index


def _count_reasons(quarantine):
    counts = {}
    for item in quarantine:
        counts[item["reason"]] = counts.get(item["reason"], 0) + 1
    return counts


if __name__ == "__main__":
    sys.exit(main())
