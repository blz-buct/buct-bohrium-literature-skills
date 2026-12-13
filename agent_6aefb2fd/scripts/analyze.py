#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 2 - analyze: clean the snapshot, run the statistics, draw the figure.

Nothing here is hand-entered.  Every number that reaches the report is computed
once, stored in <output>/analysis.json, rendered into <output>/report.md from
that file, and independently recomputed by check_analysis.py from
<output>/cleaned.csv.  That triangle is the "calculation basis" the task asks
for.

Inputs : <work>/explore.json, <output>/raw_snapshot.csv, case.json, task.md
Outputs: cleaned.csv, analysis.json, evidence.json, figure.svg,
         figure_spec.json, report.md, <work>/analysis_plan.json

Exit codes: 0 analysed, 1 not enough usable data (honest partial result is still
written), 2 bad arguments.
"""

from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402


# ---------------------------------------------------------------------------
# arguments
# ---------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="analyze.py",
        description="Clean the raw snapshot, run the planned statistics and render deterministic SVG + report.",
        epilog="Exit codes: 0 analysed, 1 insufficient usable data, 2 bad arguments.",
    )
    parser.add_argument("--input", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--group", default=None, help="group/factor column (overrides auto-selection)")
    parser.add_argument("--value", default=None, help="primary numeric outcome column (overrides auto-selection)")
    parser.add_argument("--x", default=None, help="x column for the correlation analysis")
    parser.add_argument("--y", default=None, help="y column for the correlation analysis")
    parser.add_argument("--test", default="auto",
                        choices=["auto", "welch", "anova", "pearson", "spearman", "chi2", "none"],
                        help="force a test; auto chooses from the data shape")
    parser.add_argument("--alpha", type=float, default=0.05, help="significance level (default 0.05)")
    parser.add_argument("--dedupe", default="exact", choices=["exact", "none"],
                        help="exact = remove fully identical rows and count them")
    parser.add_argument("--missing", default="drop", choices=["drop", "mean"],
                        help="drop rows with a missing analysis variable, or mean-impute (recorded)")
    parser.add_argument("--range", dest="range_policy", default="exclude", choices=["exclude", "flag"],
                        help="dictionary min/max violations: exclude from analysis or only flag")
    parser.add_argument("--outlier", default="flag", choices=["flag", "remove", "none"],
                        help="IQR outlier policy: flag only, remove, or ignore")
    parser.add_argument("--chart", default="auto",
                        choices=["auto", "box", "scatter", "hist", "grouped_bar"])
    parser.add_argument("--max-groups", type=int, default=12, help="refuse to compare more than N groups")
    parser.add_argument("--quiet", action="store_true")
    return parser


# ---------------------------------------------------------------------------
# loading and cleaning
# ---------------------------------------------------------------------------

def load_context(args):
    explore = C.read_json(os.path.join(args.work, "explore.json"))
    errors = []
    if explore is None:
        errors.append("explore.json missing: run `python scripts/explore_data.py --input %s --work %s --output %s` first"
                      % (args.input, args.work, args.output))
        return None, None, None, None, errors

    headers, rows, encoding = C.read_csv_dicts(os.path.join(args.output, "raw_snapshot.csv"))
    if not rows:
        errors.append("raw_snapshot.csv is empty; nothing to analyse")
    meta_headers = [h for h in headers if h.startswith("_")]
    data_headers = [h for h in headers if not h.startswith("_")]
    records = []
    for row in rows:
        record = {
            "_row_id": int(row.get("_row_id") or 0),
            "_source_row": int(row.get("_source_row") or 0),
            "raw": {h: C.norm_space(row.get(h, "")) for h in data_headers},
        }
        records.append(record)
    case, task_text, case_warnings = C.load_case(args.input)
    return explore, records, data_headers, (case, task_text, case_warnings), errors


def dictionary_bounds(explore):
    """column header -> {min,max} from the case dictionary (None when absent)."""
    bounds = {}
    for column in explore.get("columns", []):
        spec = column.get("dictionary") or {}
        lo = C.get_any(spec, ["min", "minimum", "lower", "最小值", "下限"])
        hi = C.get_any(spec, ["max", "maximum", "upper", "最大值", "上限"])
        try:
            lo = float(lo) if lo not in (None, "") else None
        except (TypeError, ValueError):
            lo = None
        try:
            hi = float(hi) if hi not in (None, "") else None
        except (TypeError, ValueError):
            hi = None
        if lo is not None or hi is not None:
            bounds[column["header"]] = {"min": lo, "max": hi}
    return bounds


def in_range(value, bound):
    if value is None or not bound:
        return True
    if bound.get("min") is not None and value < bound["min"]:
        return False
    if bound.get("max") is not None and value > bound["max"]:
        return False
    return True


def parse_columns(records, headers):
    """Attach parsed numeric values/statuses to every record."""
    parsed = {}
    for header in headers:
        values, statuses, rate = C.numeric_column([record["raw"][header] for record in records])
        parsed[header] = {"values": values, "statuses": statuses, "parse_rate": rate}
    for index, record in enumerate(records):
        record["num"] = {header: parsed[header]["values"][index] for header in headers}
        record["status"] = {header: parsed[header]["statuses"][index] for header in headers}
    return parsed


def dedupe_records(records, headers, policy):
    if policy == "none":
        return records, [], 0
    seen = {}
    kept, duplicates = [], []
    for record in records:
        key = tuple(record["raw"].get(header, "") for header in headers)
        if key in seen:
            duplicates.append(record["_row_id"])
        else:
            seen[key] = True
            kept.append(record)
    return kept, duplicates, len(duplicates)


def natural_key(value):
    text = C.norm_space(value)
    try:
        return (0, float(text), text)
    except ValueError:
        return (1, 0.0, text.lower())


def column_lookup(headers):
    def find(name):
        if name in headers:
            return name
        lowered = {header.lower(): header for header in headers}
        if str(name).lower() in lowered:
            return lowered[str(name).lower()]
        target = "".join(ch for ch in str(name).lower() if ch.isalnum())
        for header in headers:
            if "".join(ch for ch in header.lower() if ch.isalnum()) == target:
                return header
        for header in headers:
            if target and target in "".join(ch for ch in header.lower() if ch.isalnum()):
                return header
        return None
    return find


# ---------------------------------------------------------------------------
# variable selection
# ---------------------------------------------------------------------------

def plan_from_case(case):
    """Read explicit analysis declarations from case.json, if any."""
    plan = {}
    for key in ("questions", "analysis_plan", "analyses", "tasks", "requirements"):
        value = case.get(key)
        if isinstance(value, list) and value and isinstance(value[0], dict):
            plan["questions"] = value
            break
    for key, target in (("group_column", "group"), ("group", "group"), ("factor", "group"),
                        ("value_column", "value"), ("outcome", "value"), ("target", "value"),
                        ("dependent_variable", "value")):
        value = C.get_any(case, [key])
        if value and isinstance(value, str):
            plan.setdefault(target, value)
    return plan


def select_variables(explore, case, task_text, headers, args):
    find = column_lookup(headers)
    numeric = [column["header"] for column in explore.get("columns", [])
               if column["header"] in headers and column["observed_type"] == "numeric"]
    categorical = [column["header"] for column in explore.get("columns", [])
                   if column["header"] in headers and column["observed_type"] in ("categorical", "boolean")
                   and 2 <= column["n_unique"] <= max(2, args.max_groups)]
    scores = {"group": {}, "value": {}}
    reasons = {"group": {}, "value": {}}
    plan = plan_from_case(case)

    explicit_group = args.group or plan.get("group")
    explicit_value = args.value or plan.get("value")

    for column in explore.get("columns", []):
        header = column["header"]
        if header not in headers:
            continue
        if column["observed_type"] == "numeric":
            score = 1.0
            if column["parse_rate"] >= 0.95:
                score += 1.0
            if C.OUTCOME_WORDS.search(column["name"]):
                score += 2.0
            if C.COVARIATE_WORDS.search(column["name"]):
                score -= 1.0
            if C.ID_LIKE.search(column["name"]):
                score -= 3.0
            spec = column.get("dictionary") or {}
            if str(C.get_any(spec, ["role"], "")).lower() in ("outcome", "target", "dependent", "response", "y"):
                score += 3.0
            if task_text and column["name"] and column["name"].lower() in task_text.lower():
                score += 1.5
            scores["value"][header] = score
            reasons["value"][header] = "numeric; score=%.1f" % score
        if column["observed_type"] in ("categorical", "boolean"):
            levels = column["n_unique"]
            if levels < 2 or levels > args.max_groups:
                continue
            score = 2.0
            if 2 <= levels <= 6:
                score += 1.0
            if C.GROUP_WORDS.search(column["name"]):
                score += 2.0
            if C.ID_LIKE.search(column["name"]):
                score -= 4.0
            if task_text and column["name"] and column["name"].lower() in task_text.lower():
                score += 1.5
            spec = column.get("dictionary") or {}
            if str(C.get_any(spec, ["role"], "")).lower() in ("group", "factor", "independent", "x"):
                score += 3.0
            scores["group"][header] = score
            reasons["group"][header] = "categorical with %d levels; score=%.1f" % (levels, score)

    group_column = find(explicit_group) if explicit_group else None
    value_column = find(explicit_value) if explicit_value else None
    if explicit_group and not group_column:
        reasons["group"]["_requested"] = "requested column %r not found" % explicit_group
    if explicit_value and not value_column:
        reasons["value"]["_requested"] = "requested column %r not found" % explicit_value

    if group_column is None and scores["group"]:
        group_column = max(scores["group"], key=lambda key: (scores["group"][key], -headers.index(key)))
    if value_column is None and scores["value"]:
        value_column = max(scores["value"], key=lambda key: (scores["value"][key], -headers.index(key)))

    meta_by_header = {column["header"]: column for column in explore.get("columns", [])}

    selection = {
        "group": {"column": group_column, "name": (meta_by_header.get(group_column) or {}).get("name"),
                  "unit": (meta_by_header.get(group_column) or {}).get("unit", ""),
                  "reason": ("requested by caller/case" if explicit_group and group_column
                             else ("auto-selected: " + reasons["group"].get(group_column, "")) if group_column else "none"),
                  "alternatives": sorted(scores["group"], key=lambda k: -scores["group"][k])[:4]},
        "value": {"column": value_column, "name": (meta_by_header.get(value_column) or {}).get("name"),
                  "unit": (meta_by_header.get(value_column) or {}).get("unit", ""),
                  "reason": ("requested by caller/case" if explicit_value and value_column
                             else ("auto-selected: " + reasons["value"].get(value_column, "")) if value_column else "none"),
                  "alternatives": sorted(scores["value"], key=lambda k: -scores["value"][k])[:4]},
        "categorical": categorical,
        "numeric": numeric,
        "explicit": {"group": explicit_group, "value": explicit_value},
        "task_mentions": [],
        "questions": plan.get("questions", []),
    }
    for header in headers:
        if task_text and header.lower() in task_text.lower():
            selection["task_mentions"].append(header)

    role_by_column = {column["header"]: str((column.get("dictionary") or {}).get("role") or "").lower()
                      for column in explore.get("columns", [])}
    role_sets = {
        "group": {"group", "factor", "independent", "treatment", "block", "组别", "分组"},
        "value": {"outcome", "target", "dependent", "response", "y", "measure", "结果", "因变量"},
    }
    for key, column in (("group", group_column), ("value", value_column)):
        role = role_by_column.get(column, "")
        mentioned = bool(task_text and column and column.lower() in task_text.lower())
        selection[key]["role"] = role
        selection[key]["task_mentioned"] = mentioned
        selection[key]["grounded"] = bool(selection["explicit"].get(key)) or role in role_sets[key] or mentioned
    return selection


# ---------------------------------------------------------------------------
# mask and statistics
# ---------------------------------------------------------------------------

def build_mask(records, selection, bounds, args, test_kind):
    """Return (mask, exclusion_counts) with a documented priority order."""
    group = selection["group"]["column"]
    value = selection["value"]["column"]
    mask = [True] * len(records)
    counts = {"missing_group": 0, "missing_value": 0, "unparseable_value": 0,
              "out_of_range": 0, "outlier_removed": 0}
    for index, record in enumerate(records):
        reason = None
        if test_kind in ("group", "chi2"):
            if group and C.norm_space(record["raw"].get(group, "")) == "":
                reason = "missing_group"
            elif test_kind == "group" and (record["status"].get(value) in ("missing", "sentinel")):
                reason = "missing_value"
            elif test_kind == "group" and record["status"].get(value) == "unparseable":
                reason = "unparseable_value"
        elif test_kind == "correlation":
            xcol = selection.get("x") or value
            ycol = selection.get("y")
            for column in (xcol, ycol):
                if column and record["status"].get(column) in ("missing", "sentinel"):
                    reason = "missing_value"
                elif column and record["status"].get(column) == "unparseable":
                    reason = "unparseable_value"
        elif test_kind == "descriptive":
            if value and record["status"].get(value) in ("missing", "sentinel"):
                reason = "missing_value"
            elif value and record["status"].get(value) == "unparseable":
                reason = "unparseable_value"
        if reason:
            mask[index] = False
            counts[reason] += 1
            continue
        # dictionary range check on the numeric variables in play
        checked = []
        if test_kind == "group":
            checked = [value]
        elif test_kind == "correlation":
            checked = [selection.get("x") or value, selection.get("y")]
        elif test_kind == "descriptive":
            checked = [value]
        for column in [c for c in checked if c]:
            if not in_range(records[index]["num"].get(column), bounds.get(column)):
                if args.range_policy == "exclude":
                    reason = "out_of_range"
                    break
        if reason:
            mask[index] = False
            counts["out_of_range"] += 1
    # IQR outliers (flag or remove) on the primary value
    if args.outlier != "none" and value:
        used_values = [records[i]["num"][value] for i in range(len(records)) if mask[i] and records[i]["num"].get(value) is not None]
        if len(used_values) >= 4:
            q1, q3 = C.quantile(used_values, 0.25), C.quantile(used_values, 0.75)
            iqr = q3 - q1
            low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            for index, record in enumerate(records):
                if not mask[index]:
                    continue
                number = record["num"].get(value)
                if number is not None and (number < low or number > high):
                    record["_outlier"] = True
                    if args.outlier == "remove":
                        mask[index] = False
                        counts["outlier_removed"] += 1
    return mask, counts


def values_by_group(records, mask, group_column, value_column):
    groups = {}
    for index, record in enumerate(records):
        if not mask[index]:
            continue
        label = C.norm_space(record["raw"].get(group_column, ""))
        number = record["num"].get(value_column)
        if number is None:
            continue
        groups.setdefault(label, []).append(number)
    ordered = sorted(groups, key=natural_key)
    return [(label, groups[label]) for label in ordered]


def run_group_test(pairs, alpha):
    labels = [label for label, _ in pairs]
    samples = [values for _, values in pairs]
    if len(pairs) < 2:
        return {"ok": False, "reason": "fewer than two groups with at least one usable value"}
    usable = [(label, values) for label, values in pairs if len(values) >= 2]
    dropped = [label for label, values in pairs if len(values) < 2]
    if len(usable) < 2:
        return {"ok": False, "reason": "fewer than two groups with n>=2", "dropped_groups": dropped}
    if len(usable) == 2:
        result = C.welch_ttest(usable[0][1], usable[1][1], alpha=alpha)
        result["groups"] = [usable[0][0], usable[1][0]]
        result["group_sizes"] = [len(usable[0][1]), len(usable[1][1])]
    else:
        result = C.anova_oneway([values for _, values in usable], alpha=alpha)
        result["groups"] = [label for label, _ in usable]
        result["group_sizes"] = [len(values) for _, values in usable]
    result["dropped_groups"] = dropped
    if len(usable) >= 2:
        result["variance_test"] = C.brown_forsythe([values for _, values in usable])
    return result


def statistics_from_descriptives(descriptives, column, unit, evidence_id):
    stats = []
    mapping = [("n", "n"), ("mean", "mean"), ("sd", "sd"), ("se", "se"), ("median", "median"),
               ("q1", "q1"), ("q3", "q3"), ("min", "min"), ("max", "max")]
    for key, name in mapping:
        if descriptives.get(key) is None:
            continue
        stats.append({
            "id": "D_%s_%s_%s" % (column["name"], descriptives.get("group", "all"), name),
            "kind": "descriptive",
            "name": name,
            "column": column["header"],
            "column_name": column["name"],
            "group": descriptives.get("group"),
            "value": descriptives[key],
            "unit": "" if name == "n" else unit,
            "n": descriptives.get("n"),
            "reported": name in ("n", "mean", "sd", "median", "ci95_mean"),
            "evidence": [evidence_id],
        })
    if descriptives.get("ci95_mean"):
        low, high = descriptives["ci95_mean"]
        for suffix, value in (("ci95_low", low), ("ci95_high", high)):
            stats.append({
                "id": "D_%s_%s_%s" % (column["name"], descriptives.get("group", "all"), suffix),
                "kind": "descriptive", "name": suffix,
                "column": column["header"], "column_name": column["name"],
                "group": descriptives.get("group"), "value": value, "unit": unit,
                "n": descriptives.get("n"), "reported": True, "evidence": [evidence_id],
            })
    return stats


INFERENCE_NAMES = {
    "statistic": ["t", "F", "chi2", "r", "rho"],
    "p_value": ["p_value"],
    "df": ["df"],
    "mean_difference": ["mean_difference"],
    "cohens_d": ["cohens_d"],
    "hedges_g": ["hedges_g"],
    "eta_squared": ["eta_squared"],
    "omega_squared": ["omega_squared"],
    "cramers_v": ["cramers_v"],
    "r_squared": ["r_squared"],
}


def statistics_from_inference(inference, evidence_id):
    stats = []
    base = inference.get("id", "I1")
    test = inference.get("test")
    if not inference.get("ok"):
        return stats

    def add(name, value, unit=""):
        if value is None:
            return
        stats.append({
            "id": "%s.%s" % (base, name), "kind": "inference", "name": name,
            "inference_id": base, "value": value, "unit": unit,
            "reported": True, "evidence": [evidence_id],
        })

    if test in ("welch_t", "anova_oneway", "chi_square", "pearson_r", "spearman_rho"):
        add(inference.get("statistic_name"), inference.get("statistic"))
    if test == "anova_oneway":
        dfs = inference.get("df") or []
        for index, value in enumerate(dfs):
            add("df_%d" % (index + 1), value)
    else:
        add("df", inference.get("df"))
    add("p_value", inference.get("p_value"))
    add("mean_difference", inference.get("mean_difference"),
        inference.get("unit", ""))
    if inference.get("ci95_difference"):
        add("ci95_low", inference["ci95_difference"][0], inference.get("unit", ""))
        add("ci95_high", inference["ci95_difference"][1], inference.get("unit", ""))
    effect = inference.get("effect_size") or {}
    for key in ("cohens_d", "hedges_g", "eta_squared", "omega_squared", "cramers_v", "r_squared"):
        if key == "cohens_d" and effect.get("name") == "cohens_d":
            add("cohens_d", effect.get("value"))
        elif key == "hedges_g" and effect.get("name") == "cohens_d":
            add("hedges_g", effect.get("hedges_g"))
        elif key == "eta_squared" and effect.get("name") == "eta_squared":
            add("eta_squared", effect.get("value"))
        elif key == "omega_squared" and effect.get("name") == "eta_squared":
            add("omega_squared", effect.get("omega_squared"))
        elif key == "cramers_v" and effect.get("name") == "cramers_v":
            add("cramers_v", effect.get("value"))
        elif key == "r_squared" and test == "pearson_r":
            add("r_squared", inference.get("r_squared"))
    if test in ("pearson_r", "spearman_rho") and inference.get("ci95_r"):
        add("ci95_low", inference["ci95_r"][0])
        add("ci95_high", inference["ci95_r"][1])
    return stats


def effect_phrase(effect):
    if not effect:
        return "not applicable"
    name = effect.get("name", "effect")
    value = effect.get("value")
    magnitude = effect.get("magnitude", "unknown")
    return "%s = %s (%s)" % (name, C.fmt_value(value), magnitude)


# ---------------------------------------------------------------------------
# SVG figures
# ---------------------------------------------------------------------------

PALETTE = ["#3b6ea5", "#c26a4a", "#6a9a5b", "#8a6aa5", "#b5a04a", "#4a8f8f"]


def nice_ticks(low, high, count=5):
    if low is None or high is None or not math.isfinite(low) or not math.isfinite(high):
        return [0.0, 1.0], 0.0, 1.0
    if high == low:
        high, low = high + 1.0, low - 1.0
    span = high - low
    raw = span / max(1, count)
    exponent = math.floor(math.log10(raw))
    base = 10 ** exponent
    for multiple in (1, 2, 2.5, 5, 10):
        step = multiple * base
        if raw <= step:
            break
    start = math.floor(low / step) * step
    end = math.ceil(high / step) * step
    ticks = []
    value = start
    while value <= end + step * 0.5:
        ticks.append(round(value, 10))
        value += step
    return ticks, ticks[0], ticks[-1]


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def svg_frame(title, subtitle, width=760, height=500):
    return [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" role="img">' % (
            width, height, width, height),
        "<title>%s</title>" % esc(title),
        "<desc>%s</desc>" % esc(subtitle),
        '<rect width="100%%" height="100%%" fill="#ffffff"/>',
    ]


def axes(svg, ticks, y0, y1, plot, unit, x_labels=None, x_positions=None, y_label=None):
    left, right, top, bottom = plot
    svg.append('<g stroke="#333" stroke-width="1" fill="none">')
    svg.append('<line x1="%d" y1="%d" x2="%d" y2="%d"/>' % (left, top, left, bottom))
    svg.append('<line x1="%d" y1="%d" x2="%d" y2="%d"/>' % (left, bottom, right, bottom))
    svg.append("</g>")
    span = (y1 - y0) if y1 != y0 else 1.0
    for tick in ticks:
        y = bottom - (tick - y0) / span * (bottom - top)
        svg.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#d9d9d9" stroke-width="1"/>' % (
            left, y, right, y))
        svg.append('<text x="%d" y="%.1f" text-anchor="end" font-family="DejaVu Sans, Arial, sans-serif" '
                   'font-size="11" fill="#333">%s</text>' % (left - 6, y + 4, esc(C.fmt_value(tick, 2))))
    if x_labels and x_positions:
        for label, x in zip(x_labels, x_positions):
            svg.append('<text x="%.1f" y="%d" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" '
                       'font-size="11" fill="#333">%s</text>' % (x, bottom + 16, esc(label)))
    axis_label = y_label or "value"
    svg.append('<text x="%d" y="%d" text-anchor="middle" transform="rotate(-90 %d %d)" '
               'font-family="DejaVu Sans, Arial, sans-serif" font-size="12" fill="#333">%s</text>' % (
                   left - 44, (top + bottom) // 2, left - 44, (top + bottom) // 2,
                   esc(axis_label + ((" (%s)" % unit) if unit else ""))))


def render_boxplot(pairs, unit, title, subtitle, note):
    values = [value for _, sample in pairs for value in sample]
    stats = [C.describe(sample) for _, sample in pairs]
    ticks, y0, y1 = nice_ticks(min(values), max(values))
    left, right, top, bottom = 90, 720, 60, 410
    svg = svg_frame(title, subtitle)
    svg.append('<text x="%d" y="28" font-family="DejaVu Sans, Arial, sans-serif" font-size="15" '
               'font-weight="bold" fill="#111">%s</text>' % (left, esc(title)))
    svg.append('<text x="%d" y="46" font-family="DejaVu Sans, Arial, sans-serif" font-size="11" '
               'fill="#555">%s</text>' % (left, esc(subtitle)))
    positions = [left + (right - left) * (i + 0.5) / max(1, len(pairs)) for i in range(len(pairs))]
    axes(svg, ticks, y0, y1, (left, right, top, bottom), unit,
         x_labels=["%s (n=%d)" % (label, len(sample)) for label, sample in pairs],
         x_positions=positions)
    span = (y1 - y0) if y1 != y0 else 1.0

    def y_of(value):
        return bottom - (value - y0) / span * (bottom - top)

    for index, ((label, sample), desc) in enumerate(zip(pairs, stats)):
        color = PALETTE[index % len(PALETTE)]
        x = positions[index]
        half = min(52, (right - left) / max(1, len(pairs)) * 0.28)
        low_whisker = min((v for v in sample if v >= desc["q1"] - 1.5 * (desc["q3"] - desc["q1"])), default=desc["min"])
        high_whisker = max((v for v in sample if v <= desc["q3"] + 1.5 * (desc["q3"] - desc["q1"])), default=desc["max"])
        svg.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#444" stroke-width="1"/>' % (
            x, y_of(desc["min"]), x, y_of(desc["max"])))
        for whisker in (desc["min"], desc["max"]):
            svg.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#444" stroke-width="1"/>' % (
                x - 10, y_of(whisker), x + 10, y_of(whisker)))
        svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.25" '
                   'stroke="%s" stroke-width="1.2"/>' % (
                       x - half, y_of(desc["q3"]), 2 * half, max(1.0, y_of(desc["q1"]) - y_of(desc["q3"])),
                       color, color))
        svg.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (
            x - half, y_of(desc["median"]), x + half, y_of(desc["median"]), color))
        for point_index, value in enumerate(sample):
            jitter = (((point_index * 37) % 101) / 100.0 - 0.5) * half * 1.1
            svg.append('<circle cx="%.1f" cy="%.1f" r="2.6" fill="%s" fill-opacity="0.75"/>' % (
                x + jitter, y_of(value), color))
        svg.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" '
                   'font-size="10" fill="#444">mean %s</text>' % (
                       x, y_of(desc["q3"]) - 8, esc(C.fmt_value(desc["mean"], 2))))
    svg.append('<text x="%d" y="%d" font-family="DejaVu Sans, Arial, sans-serif" font-size="10" '
               'fill="#555">%s</text>' % (left, 470, esc(note)))
    svg.append("</svg>")
    spec_series = []
    for (label, sample), desc in zip(pairs, stats):
        spec_series.append({
            "label": label, "n": len(sample),
            "box": {"min": desc["min"], "q1": desc["q1"], "median": desc["median"],
                    "q3": desc["q3"], "max": desc["max"], "mean": desc["mean"]},
            "points": sample,
        })
    return "\n".join(svg) + "\n", {
        "chart_type": "box",
        "x": {"column": None, "unit": ""},
        "y": {"column": None, "unit": unit},
        "series": spec_series,
        "axis": {"y_ticks": ticks, "y_min": ticks[0], "y_max": ticks[-1]},
    }


def render_scatter(xs, ys, x_label, y_label, x_unit, y_unit, r_value, n, title, subtitle):
    ticks_x, x0, x1 = nice_ticks(min(xs), max(xs))
    ticks_y, y0, y1 = nice_ticks(min(ys), max(ys))
    left, right, top, bottom = 90, 720, 60, 410
    svg = svg_frame(title, subtitle)
    svg.append('<text x="%d" y="28" font-family="DejaVu Sans, Arial, sans-serif" font-size="15" '
               'font-weight="bold" fill="#111">%s</text>' % (left, esc(title)))
    svg.append('<text x="%d" y="46" font-family="DejaVu Sans, Arial, sans-serif" font-size="11" '
               'fill="#555">%s</text>' % (left, esc(subtitle)))
    axes(svg, ticks_y, y0, y1, (left, right, top, bottom), y_unit, y_label=y_label)
    for tick in ticks_x:
        x = left + (tick - x0) / ((x1 - x0) or 1) * (right - left)
        svg.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#efefef"/>' % (x, top, x, bottom))
        svg.append('<text x="%.1f" y="%d" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" '
                   'font-size="10" fill="#333">%s</text>' % (x, bottom + 16, esc(C.fmt_value(tick, 2))))
    svg.append('<text x="%d" y="%d" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" '
               'font-size="12" fill="#333">%s</text>' % (
                   (left + right) // 2, bottom + 42, esc(x_label + ((" (%s)" % x_unit) if x_unit else ""))))
    span_x = (x1 - x0) or 1.0
    span_y = (y1 - y0) or 1.0
    for x, y in zip(xs, ys):
        px = left + (x - x0) / span_x * (right - left)
        py = bottom - (y - y0) / span_y * (bottom - top)
        svg.append('<circle cx="%.1f" cy="%.1f" r="3.2" fill="#3b6ea5" fill-opacity="0.65"/>' % (px, py))
    mx, my = C.mean(xs), C.mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = None
    if sxx:
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
        intercept = my - slope * mx
        xa, xb = x0, x1
        ya, yb = intercept + slope * xa, intercept + slope * xb
        svg.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#c26a4a" stroke-width="1.6" '
                   'stroke-dasharray="6 4"/>' % (
                       left, bottom - (ya - y0) / span_y * (bottom - top),
                       right, bottom - (yb - y0) / span_y * (bottom - top)))
    svg.append('<text x="%d" y="%d" font-family="DejaVu Sans, Arial, sans-serif" font-size="10" '
               'fill="#555">n = %d; Pearson r = %s; dashed line = ordinary least squares fit</text>' % (
                   left, 470, n, esc(C.fmt_value(r_value))))
    svg.append("</svg>")
    return "\n".join(svg) + "\n", {
        "chart_type": "scatter",
        "series": [{"label": "dashed fit", "n": n, "slope": slope if sxx else None}],
        "points": {"x": xs, "y": ys},
        "axis": {"x_ticks": ticks_x, "y_ticks": ticks_y,
                 "x_min": ticks_x[0], "x_max": ticks_x[-1],
                 "y_min": ticks_y[0], "y_max": ticks_y[-1]},
    }


def render_histogram(values, unit, title, subtitle):
    ticks, y0, y1 = nice_ticks(min(values), max(values), count=6)
    span = (y1 - y0) or 1.0
    bins = max(5, min(20, int(round(math.sqrt(len(values))))))
    width = span / bins
    counts = [0] * bins
    for value in values:
        index = min(bins - 1, max(0, int((value - y0) / width)))
        counts[index] += 1
    max_count = max(counts) or 1
    left, right, top, bottom = 90, 720, 60, 410
    svg = svg_frame(title, subtitle)
    svg.append('<text x="%d" y="28" font-family="DejaVu Sans, Arial, sans-serif" font-size="15" '
               'font-weight="bold" fill="#111">%s</text>' % (left, esc(title)))
    svg.append('<text x="%d" y="46" font-family="DejaVu Sans, Arial, sans-serif" font-size="11" '
               'fill="#555">%s</text>' % (left, esc(subtitle)))
    y_ticks, cy0, cy1 = nice_ticks(0, max_count, count=5)
    axes(svg, y_ticks, cy0, cy1, (left, right, top, bottom), "count", y_label="count")
    for index, count in enumerate(counts):
        x = left + index / bins * (right - left)
        bar_width = (right - left) / bins * 0.86
        height = count / (cy1 - cy0 or 1) * (bottom - top)
        svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#3b6ea5" fill-opacity="0.65"/>' % (
            x + 2, bottom - height, bar_width, height))
    for index in range(bins + 1):
        if index % max(1, bins // 6) and index not in (0, bins):
            continue
        x = left + index / bins * (right - left)
        value = y0 + index * width
        svg.append('<text x="%.1f" y="%d" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" '
                   'font-size="10" fill="#333">%s</text>' % (x, bottom + 16, esc(C.fmt_value(value, 2))))
    svg.append('<text x="%d" y="%d" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" '
               'font-size="12" fill="#333">%s</text>' % (
                   (left + right) // 2, bottom + 42, esc("value" + ((" (%s)" % unit) if unit else ""))))
    svg.append('<text x="%d" y="%d" font-family="DejaVu Sans, Arial, sans-serif" font-size="10" '
               'fill="#555">n = %d; %d bins (Sturges-capped); bin width %s</text>' % (
                   left, 470, len(values), bins, esc(C.fmt_value(width, 3))))
    svg.append("</svg>")
    return "\n".join(svg) + "\n", {
        "chart_type": "histogram",
        "bins": [{"low": y0 + i * width, "high": y0 + (i + 1) * width, "count": counts[i]}
                 for i in range(bins)],
        "axis": {"y_ticks": y_ticks, "y_min": cy0, "y_max": cy1},
    }


def render_grouped_bar(table, row_labels, col_labels, title, subtitle):
    rows, cols = len(table), len(table[0])
    max_count = max(max(row) for row in table) or 1
    left, right, top, bottom = 90, 720, 60, 410
    svg = svg_frame(title, subtitle)
    svg.append('<text x="%d" y="28" font-family="DejaVu Sans, Arial, sans-serif" font-size="15" '
               'font-weight="bold" fill="#111">%s</text>' % (left, esc(title)))
    svg.append('<text x="%d" y="46" font-family="DejaVu Sans, Arial, sans-serif" font-size="11" '
               'fill="#555">%s</text>' % (left, esc(subtitle)))
    y_ticks, cy0, cy1 = nice_ticks(0, max_count, count=5)
    axes(svg, y_ticks, cy0, cy1, (left, right, top, bottom), "count",
         x_labels=row_labels,
         x_positions=[left + (right - left) * (i + 0.5) / rows for i in range(rows)],
         y_label="count")
    band = (right - left) / rows
    bar_width = band * 0.72 / cols
    for row_index, row in enumerate(table):
        for col_index, count in enumerate(row):
            x = left + row_index * band + band * 0.14 + col_index * bar_width
            height = count / (cy1 - cy0 or 1) * (bottom - top)
            color = PALETTE[col_index % len(PALETTE)]
            svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.7"/>' % (
                x, bottom - height, bar_width * 0.92, height, color))
    for col_index, label in enumerate(col_labels):
        legend_x = left + 10 + col_index * 150
        svg.append('<rect x="%d" y="486" width="10" height="10" fill="%s"/>' % (
            legend_x, PALETTE[col_index % len(PALETTE)]))
        svg.append('<text x="%d" y="495" font-family="DejaVu Sans, Arial, sans-serif" font-size="10" '
                   'fill="#333">%s</text>' % (legend_x + 14, esc(label)))
    svg.append("</svg>")
    return "\n".join(svg) + "\n", {
        "chart_type": "grouped_bar",
        "table": table, "row_labels": row_labels, "col_labels": col_labels,
        "axis": {"y_ticks": y_ticks, "y_min": cy0, "y_max": cy1},
    }


# ---------------------------------------------------------------------------
# claims / report / evidence
# ---------------------------------------------------------------------------

def claim_text_primary(inference, selection, value_column, alpha):
    value_name = selection["value"].get("name") or value_column
    unit = selection["value"].get("unit", "")
    test = inference.get("test")
    groups = inference.get("groups") or []
    p_text = C.fmt_p(inference.get("p_value"))
    if test == "welch_t":
        head = "%s 与 %s 的 %s 均值差异" % (groups[0], groups[1], value_name)
        stat_text = "Welch t = %s, df = %s, p = %s" % (
            C.fmt_value(inference["statistic"]), C.fmt_value(inference["df"], 2), p_text)
    elif test == "anova_oneway":
        head = "%s 个组的 %s 均值差异" % (len(groups), value_name)
        stat_text = "one-way ANOVA F = %s, df = %s/%s, p = %s" % (
            C.fmt_value(inference["statistic"]), inference["df"][0], inference["df"][1], p_text)
    elif test in ("pearson_r", "spearman_rho"):
        head = "%s 与 %s 的相关性" % (selection.get("x", value_name), selection.get("y", ""))
        stat_text = "%s = %s, p = %s" % (
            "Pearson r" if test == "pearson_r" else "Spearman rho",
            C.fmt_value(inference["statistic"]), p_text)
    elif test == "chi_square":
        head = "%s 与 %s 的关联" % (selection.get("row", ""), selection.get("col", ""))
        stat_text = "chi-square = %s, df = %s, p = %s" % (
            C.fmt_value(inference["statistic"]), inference["df"], p_text)
    else:
        head, stat_text = value_name, "p = %s" % p_text
    significant = inference.get("p_value") is not None and inference["p_value"] < alpha
    if significant:
        tail = "在 α = %s 下具有统计学意义（拒绝 H0）" % alpha
    else:
        tail = "在 α = %s 下未达统计学显著（不拒绝 H0）" % alpha
    return "%s%s：%s，%s。" % (head, "" if significant else "无统计学意义", stat_text, tail)


def build_claims(inference, selection, descriptives, cleaning, figure_spec, alpha, evidence_map):
    claims = []
    value_name = selection["value"].get("name") or selection["value"].get("column")
    unit = selection["value"].get("unit", "")
    test = inference.get("test") if inference else None

    if inference and inference.get("ok"):
        significant = inference.get("p_value") is not None and inference["p_value"] < alpha
        direction = None
        if inference.get("mean_a") is not None and inference.get("mean_b") is not None \
                and inference["mean_a"] != inference["mean_b"]:
            direction = "higher" if inference["mean_a"] > inference["mean_b"] else "lower"
            if direction == "lower":
                pass
        claims.append({
            "id": "C1", "kind": "significance",
            "text": claim_text_primary(inference, selection, value_name, alpha),
            "inference_id": inference.get("id"),
            "value": inference.get("p_value"), "unit": "",
            "significant": significant, "direction": direction,
            "groups": inference.get("groups", []),
            "evidence": [evidence_map["inference"]],
        })
        if inference.get("mean_difference") is not None and direction:
            signed = inference["mean_difference"]
            claims.append({
                "id": "C2", "kind": "direction",
                "text": "%s 的 %s 均值比 %s 高 %s %s（均值差 = %s，95%% CI [%s, %s]）。" % (
                    inference["groups"][0], value_name, inference["groups"][1],
                    C.fmt_value(abs(signed)), unit, C.fmt_value(signed),
                    C.fmt_value(inference["ci95_difference"][0]),
                    C.fmt_value(inference["ci95_difference"][1])),
                "inference_id": inference.get("id"),
                "value": signed, "unit": unit,
                "direction": direction, "groups": inference["groups"],
                "evidence": [evidence_map["effect"]],
            })
        claims.append({
            "id": "C3", "kind": "effect_size",
            "text": "效应量为 %s。" % effect_phrase(inference.get("effect_size")),
            "inference_id": inference.get("id"),
            "value": (inference.get("effect_size") or {}).get("value"), "unit": "",
            "direction": None, "groups": [],
            "evidence": [evidence_map["effect"]],
        })

    for index, desc in enumerate(descriptives):
        if desc.get("group") is None:
            continue
        low, high = desc.get("ci95_mean") or (None, None)
        claims.append({
            "id": "C%d" % (10 + index), "kind": "descriptive",
            "text": "%s 组 %s 均值 %s %s（95%% CI [%s, %s]），n = %d。" % (
                desc["group"], value_name, C.fmt_value(desc.get("mean")), unit,
                C.fmt_value(low), C.fmt_value(high), desc.get("n", 0)),
            "value": desc.get("mean"), "unit": unit,
            "direction": None, "groups": [desc["group"]],
            "evidence": [evidence_map["descriptives"]],
        })

    counts = cleaning["counts"]
    claims.append({
        "id": "C90", "kind": "data_quality",
        "text": "清洗记录：载入 %d 行，按整行完全重复删除 %d 行，因缺失/哨兵值排除 %d 行，因超出数据字典范围排除 %d 行，最终 %d 行进入分析。" % (
            counts["rows_loaded"], counts["duplicates_removed"], counts["excluded_missing"],
            counts["excluded_out_of_range"], counts["rows_analyzed"]),
        "value": {"rows_loaded": counts["rows_loaded"],
                  "duplicates_removed": counts["duplicates_removed"],
                  "excluded_missing": counts["excluded_missing"],
                  "excluded_out_of_range": counts["excluded_out_of_range"],
                  "rows_analyzed": counts["rows_analyzed"]},
        "unit": "",
        "direction": None, "groups": [],
        "evidence": [evidence_map["cleaning"]],
    })
    if figure_spec:
        claims.append({
            "id": "C91", "kind": "figure",
            "text": "图型为 %s：%s" % (figure_spec.get("chart_type"), figure_spec.get("rationale", "")),
            "value": figure_spec.get("chart_type"), "unit": "",
            "direction": None, "groups": [],
            "evidence": [evidence_map["figure"]],
        })
    return claims


def build_report(analysis, alpha):
    lines = []
    dataset = analysis["dataset"]
    cleaning = analysis["cleaning"]
    selection = analysis["selection"]
    inference = analysis["inference"]
    counts = cleaning["counts"]
    lines += ["# 科研数据分析报告", "",
              "- 案例：`%s`" % analysis["case_id"],
              "- 数据文件：`%s`（sha256 `%s...`）" % (dataset["source_file"], dataset["sha256"][:16]),
              "- 分析行数：%d / 载入 %d" % (counts["rows_analyzed"], counts["rows_loaded"]),
              ""]
    lines += ["## 1. 数据与口径", "",
              "字段字典（unit 来自数据字典，缺失时退回表头括号）：", "",
              "| 字段 | 单位 | 类型 | 非空 | 缺失/哨兵 | 说明 |",
              "|---|---|---|---|---|---|"]
    for column in analysis["columns"]:
        lines.append("| %s | %s | %s | %d | %d | %s |" % (
            column["header"], column["unit"] or "-", column["observed_type"],
            column["n_present"], column["missing"], column.get("notes", "")))
    lines += ["", "## 2. 清洗记录（规则 → 影响行数）", "",
              "| # | 规则 | 参数 | 影响行数 |", "|---|---|---|---|"]
    for rule in cleaning["rules"]:
        lines.append("| %s | %s | `%s` | %s |" % (
            rule["id"], rule["rule"], C.norm_space(str(rule.get("params", ""))) or "-",
            rule.get("affected_rows", "-")))
    lines += ["", "结论：`输入 %d = 分析 %d + 重复 %d + 缺失/哨兵 %d + 超范围 %d + 解析失败 %d + 离群剔除 %d`。" % (
        counts["rows_loaded"], counts["rows_analyzed"], counts["duplicates_removed"],
        counts["excluded_missing"], counts["excluded_out_of_range"],
        counts["excluded_unparseable"], counts["excluded_outlier"]), ""]
    lines += ["## 3. 描述统计", "",
              "| 组 | n | 均值 | SD | 中位数 | Q1 | Q3 | 95% CI（均值） |",
              "|---|---|---|---|---|---|---|---|"]
    for desc in analysis["descriptives"]:
        low, high = desc.get("ci95_mean") or (None, None)
        lines.append("| %s | %d | %s | %s | %s | %s | %s | [%s, %s] |" % (
            desc.get("group") or "全部", desc.get("n", 0), C.fmt_value(desc.get("mean")),
            C.fmt_value(desc.get("sd")), C.fmt_value(desc.get("median")),
            C.fmt_value(desc.get("q1")), C.fmt_value(desc.get("q3")),
            C.fmt_value(low), C.fmt_value(high)))
    lines += ["", "单位：%s。" % (selection["value"].get("unit") or "无（无量纲）"), ""]
    lines += ["## 4. 推断统计", "",
              "- 选择变量：分组 `%s`，结果 `%s`；%s" % (
                  selection["group"].get("column") or "无",
                  selection["value"].get("column") or "无",
                  selection["value"].get("reason") or ""),
              "- 方法选择：%s" % analysis["method"]["test_choice"],
              ""]
    if inference and inference.get("ok"):
        if inference.get("test") == "welch_t":
            lines.append("**Welch 双样本 t 检验**（不假设方差齐性，双侧，α = %s）：" % alpha)
            lines.append("")
            lines.append("t = %s，df = %s，p = %s；均值差 = %s %s，95%% CI [%s, %s]；%s。" % (
                C.fmt_value(inference["statistic"]), C.fmt_value(inference["df"], 2),
                C.fmt_p(inference["p_value"]), C.fmt_value(inference["mean_difference"]),
                selection["value"].get("unit", ""), C.fmt_value(inference["ci95_difference"][0]),
                C.fmt_value(inference["ci95_difference"][1]), effect_phrase(inference["effect_size"])))
        elif inference.get("test") == "anova_oneway":
            lines.append("**单因素方差分析**（双侧，α = %s）：" % alpha)
            lines.append("")
            lines.append("F = %s，df = %s/%s，p = %s；%s。" % (
                C.fmt_value(inference["statistic"]), inference["df"][0], inference["df"][1],
                C.fmt_p(inference["p_value"]), effect_phrase(inference["effect_size"])))
        elif inference.get("test") in ("pearson_r", "spearman_rho"):
            lines.append("**相关分析**（α = %s）：" % alpha)
            lines.append("")
            lines.append("%s = %s，n = %d，p = %s，95%% CI [%s, %s]，R² = %s。" % (
                "Pearson r" if inference["test"] == "pearson_r" else "Spearman rho",
                C.fmt_value(inference["statistic"]), inference.get("n", 0),
                C.fmt_p(inference["p_value"]), C.fmt_value(inference["ci95_r"][0]),
                C.fmt_value(inference["ci95_r"][1]), C.fmt_value(inference.get("r_squared"))))
        elif inference.get("test") == "chi_square":
            lines.append("**卡方独立性检验**（α = %s）：" % alpha)
            lines.append("")
            lines.append("chi² = %s，df = %s，p = %s；%s。" % (
                C.fmt_value(inference["statistic"]), inference["df"],
                C.fmt_p(inference["p_value"]), effect_phrase(inference["effect_size"])))
        lines += ["", "- 前提检查：%s" % analysis["method"]["assumptions"],
                  "- 结论：%s" % ("拒绝 H0（差异/关联具有统计学意义）" if inference.get("decision") == "reject_h0"
                                else "不拒绝 H0（证据不足以声称差异/关联）"),
                  ""]
    else:
        lines += ["未能完成推断检验：%s。" % (inference or {}).get("reason", "数据不足"), ""]
    if analysis.get("secondary"):
        lines += ["### 探索性次要比较（Holm 校正）", "",
                  "| 结果变量 | 检验 | 统计量 | p | Holm 校正 p |", "|---|---|---|---|---|"]
        for item in analysis["secondary"]:
            lines.append("| %s | %s | %s | %s | %s |" % (
                item["column"], item["test"], C.fmt_value(item["statistic"]),
                C.fmt_p(item["p_value"]), C.fmt_p(item.get("p_adjusted"))))
        lines += ["", "次要比较为探索性，不作因果或确证性结论。", ""]
    figure = analysis.get("figure")
    if figure:
        lines += ["## 5. 图表", "",
                  "![figure](figure.svg)", "",
                  "图型：**%s**。%s" % (figure["chart_type"], figure["rationale"]), ""]
    lines += ["## 6. 结论与不确定性", ""]
    for claim in analysis.get("claims", []):
        lines.append("- %s" % claim["text"])
    if analysis.get("uncertainties"):
        lines += ["", "不确定性："]
        for item in analysis["uncertainties"]:
            lines.append("- %s" % item)
    if analysis.get("warnings"):
        lines += ["", "警告："]
        for item in analysis["warnings"]:
            lines.append("- %s" % item)
    lines += ["", "## 7. 复现", "", "```"]
    lines += analysis["reproduce"]
    lines += ["```", "",
              "所有数字来自 `analysis.json`；`check_analysis.py` 会从 `cleaned.csv` 独立重算并逐项比对。",
              ""]
    return "\n".join(lines)


def build_steps(explore, cleaning, selection, inference, figure_spec, alpha, args):
    steps = []
    steps.append({
        "id": "S1", "action": "load_snapshot",
        "script": "explore_data.py",
        "inputs": {"source_file": explore["chosen"]["rel"], "sha256": explore["chosen"]["sha256"]},
        "params": {"encoding": explore["chosen"].get("encoding") or "utf-8",
                   "table": explore["chosen"].get("table")},
        "output": {"rows": cleaning["counts"]["rows_loaded"],
                   "columns": explore["shape"]["columns"]},
        "recompute": "python scripts/explore_data.py --input /input --work /app/work --output /app/output",
    })
    steps.append({
        "id": "S2", "action": "deduplicate",
        "script": "analyze.py",
        "inputs": {"rows": cleaning["counts"]["rows_loaded"]},
        "params": {"policy": args.dedupe, "key": "all raw cells after whitespace normalisation"},
        "output": {"duplicates_removed": cleaning["counts"]["duplicates_removed"],
                   "rows": cleaning["counts"]["rows_after_dedupe"],
                   "duplicate_row_ids": cleaning.get("duplicates", [])[:50]},
        "recompute": "python scripts/analyze.py --dedupe exact",
    })
    steps.append({
        "id": "S3", "action": "screen_rows",
        "script": "analyze.py",
        "inputs": {"rows": cleaning["counts"]["rows_after_dedupe"]},
        "params": {"missing": args.missing, "range": args.range_policy, "outlier": args.outlier,
                   "bounds": cleaning.get("bounds", {})},
        "output": {"excluded_missing": cleaning["counts"]["excluded_missing"],
                   "excluded_out_of_range": cleaning["counts"]["excluded_out_of_range"],
                   "excluded_unparseable": cleaning["counts"]["excluded_unparseable"],
                   "excluded_outlier": cleaning["counts"]["excluded_outlier"],
                   "rows_analyzed": cleaning["counts"]["rows_analyzed"]},
        "recompute": "python scripts/analyze.py --missing drop --range exclude --outlier flag",
    })
    steps.append({
        "id": "S4", "action": "select_variables",
        "script": "analyze.py",
        "inputs": {"numeric_columns": selection["numeric"], "categorical_columns": selection["categorical"]},
        "params": {"group": selection["group"].get("column"), "value": selection["value"].get("column"),
                   "max_groups": args.max_groups},
        "output": {"group_reason": selection["group"].get("reason"),
                   "value_reason": selection["value"].get("reason"),
                   "analysis_rows": cleaning["counts"]["rows_analyzed"]},
        "recompute": "python scripts/analyze.py --group <column> --value <column>",
    })
    steps.append({
        "id": "S5", "action": "descriptive_statistics",
        "script": "analyze.py",
        "inputs": {"rows": cleaning["counts"]["rows_analyzed"], "columns": [selection["value"].get("column")]},
        "params": {"sd_ddof": 1, "quantile": "linear interpolation (R type 7)",
                   "ci": "t interval, alpha=%s" % alpha},
        "output": {"groups": [desc.get("group") for desc in cleaning.get("descriptives", [])],
                   "statistics": ["n", "mean", "sd", "se", "median", "q1", "q3", "min", "max", "ci95_mean"]},
        "recompute": "python scripts/check_analysis.py  # recomputes every descriptive from cleaned.csv",
    })
    if inference and inference.get("ok"):
        steps.append({
            "id": "S6", "action": "inference",
            "script": "analyze.py",
            "inputs": {"groups": inference.get("groups"), "n": inference.get("group_sizes")},
            "params": {"test": inference.get("test"), "alpha": alpha,
                       "alternative": "two-sided",
                       "variance": "Welch (unequal variances)" if inference.get("test") == "welch_t" else None},
            "output": {"statistic": inference.get("statistic"), "df": inference.get("df"),
                       "p_value": inference.get("p_value"), "decision": inference.get("decision")},
            "recompute": "python scripts/check_analysis.py  # reruns the test on cleaned.csv",
        })
        steps.append({
            "id": "S7", "action": "effect_size_and_ci",
            "script": "analyze.py",
            "inputs": {"test": inference.get("test")},
            "params": {"cohens_d": "pooled SD", "hedges_g": "small-sample correction",
                       "ci": "t interval on the mean difference"},
            "output": inference.get("effect_size"),
            "recompute": "python scripts/check_analysis.py",
        })
    steps.append({
        "id": "S8", "action": "figure",
        "script": "analyze.py",
        "inputs": {"chart_type": figure_spec.get("chart_type") if figure_spec else None,
                   "rows": cleaning["counts"]["rows_analyzed"]},
        "params": {"renderer": "inline SVG (stdlib only)", "deterministic": True},
        "output": {"file": "figure.svg", "spec": "figure_spec.json"},
        "recompute": "python scripts/analyze.py  # figure.svg is rebuilt byte-identically",
    })
    steps.append({
        "id": "S9", "action": "render_report",
        "script": "analyze.py",
        "inputs": {"source": "analysis.json"},
        "params": {"format": "markdown"},
        "output": {"file": "report.md"},
        "recompute": "python scripts/analyze.py  # report numbers are copied from analysis.json",
    })
    return steps


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main(argv=None):
    C.setup_stdout()
    args = build_parser().parse_args(argv)
    if not (0.0 < args.alpha < 1.0):
        print("error: --alpha must be strictly between 0 and 1", file=sys.stderr)
        return 2
    if args.max_groups < 2:
        print("error: --max-groups must be >= 2", file=sys.stderr)
        return 2
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)

    explore, records, headers, case_context, errors = load_context(args)
    if errors:
        for error in errors:
            print("analyze: %s" % error, file=sys.stderr)
        return 1
    case, task_text, case_warnings = case_context
    case_id = C.case_id_of(case)
    bounds = dictionary_bounds(explore)

    parsed = parse_columns(records, headers)
    total_loaded = len(records)
    records, duplicate_ids, duplicates_removed = dedupe_records(records, headers, args.dedupe)

    selection = select_variables(explore, case, task_text, headers, args)
    group_column = selection["group"]["column"]
    value_column = selection["value"]["column"]

    # decide the analysis kind
    test_kind = args.test
    if test_kind == "auto":
        if group_column and value_column:
            test_kind = "group"
        elif value_column and len(selection["numeric"]) >= 2:
            test_kind = "correlation"
        elif value_column:
            test_kind = "descriptive"
        elif len(selection["categorical"]) >= 2:
            test_kind = "chi2"
        else:
            test_kind = "descriptive"
    elif test_kind in ("welch", "anova"):
        test_kind = "group"
    elif test_kind in ("pearson", "spearman"):
        test_kind = "correlation"

    if test_kind == "correlation" and not selection.get("y"):
        candidates = [column for column in selection["numeric"] if column != value_column]
        if value_column:
            candidates = candidates or selection["numeric"]
        selection["x"] = args.x or value_column or (candidates[0] if candidates else None)
        selection["y"] = args.y or next((column for column in candidates if column != selection["x"]), None)
        if args.x:
            selection["x"] = column_lookup(headers)(args.x) or selection["x"]
        if args.y:
            selection["y"] = column_lookup(headers)(args.y) or selection["y"]
    if test_kind == "chi2":
        categorical = selection["categorical"]
        selection["row"] = args.group if args.group else (categorical[0] if categorical else None)
        selection["col"] = args.value if args.value else (categorical[1] if len(categorical) > 1 else None)

    mask, exclusion = build_mask(records, selection, bounds, args, test_kind)
    analyzed = sum(1 for flag in mask if flag)
    counts = {
        "rows_loaded": total_loaded,
        "duplicates_removed": duplicates_removed,
        "rows_after_dedupe": len(records),
        "excluded_missing": exclusion["missing_group"] + exclusion["missing_value"],
        "excluded_unparseable": exclusion["unparseable_value"],
        "excluded_out_of_range": exclusion["out_of_range"],
        "excluded_outlier": exclusion["outlier_removed"],
        "rows_analyzed": analyzed,
    }
    counts["excluded_total"] = total_loaded - analyzed

    warnings = list(case_warnings) + [w for w in explore.get("warnings", []) if w not in case_warnings]
    uncertainties = []
    if not selection["value"].get("grounded") and value_column:
        uncertainties.append("结果变量 %r 由启发式规则选出（%s）；若题面指定了其他结果列，请用 --value 覆盖。"
                             % (value_column, selection["value"]["reason"]))
    if not selection["group"].get("grounded") and group_column:
        uncertainties.append("分组变量 %r 由启发式规则选出（%s）；请核对是否与题面口径一致。"
                             % (group_column, selection["group"]["reason"]))
    if args.missing == "mean":
        uncertainties.append("缺失值采用均值填补（--missing mean）；该做法会低估方差，报告中已记录。")
    if args.range_policy == "flag":
        uncertainties.append("超出数据字典范围的值仅标记未排除（--range flag），可能影响均值。")
    if args.outlier == "flag":
        uncertainties.append("IQR 离群点仅标记未剔除（--outlier flag），保留在分析中。")
    if analyzed < 3:
        uncertainties.append("可用于分析的行数只有 %d，任何统计结论都不稳健。" % analyzed)

    descriptives = []
    inference = {}
    secondary = []
    correlations = []
    figure_svg = None
    figure_spec = None

    value_meta = next((column for column in explore["columns"] if column["header"] == value_column), None) or {}
    value_unit = value_meta.get("unit", "")
    value_name = value_meta.get("name", value_column or "")

    if test_kind == "group" and group_column and value_column:
        pairs = values_by_group(records, mask, group_column, value_column)
        if len(pairs) > args.max_groups:
            pairs = pairs[:args.max_groups]
            warnings.append("组数超过 --max-groups=%d，仅比较前 %d 组" % (args.max_groups, args.max_groups))
        for label, sample in pairs:
            desc = C.describe(sample)
            desc["group"] = label
            desc["column"] = value_column
            desc["unit"] = value_unit
            descriptives.append(desc)
        inference = run_group_test(pairs, args.alpha)
        inference["id"] = "I1"
        inference["unit"] = value_unit
        inference["value_column"] = value_column
        inference["group_column"] = group_column
        if inference.get("ok"):
            inference["test_choice"] = (
                "两组比较使用 Welch t 检验（不要求方差齐性）；前提用 Brown-Forsythe 检验方差、"
                "偏度/峰度描述分布形态" if inference["test"] == "welch_t"
                else "三组及以上使用单因素方差分析；前提用 Brown-Forsythe 检验方差、偏度/峰度描述分布形态")
            variance_test = inference.get("variance_test") or {}
            inference["assumptions"] = {
                "independence": "assumed by design (one row = one independent unit); cannot be tested from the data",
                "normality": "skewness=%s, excess kurtosis=%s per group; n>=%d per group" % (
                    ", ".join(C.fmt_value(desc.get("skewness"), 2) for desc in descriptives),
                    ", ".join(C.fmt_value(desc.get("excess_kurtosis"), 2) for desc in descriptives),
                    min((desc.get("n", 0) for desc in descriptives), default=0)),
                "equal_variance": {
                    "test": "brown_forsythe", "p_value": variance_test.get("p_value"),
                    "note": ("variances differ (p<alpha); Welch/ANOVA on raw scale still reported"
                             if variance_test.get("p_value") is not None and variance_test["p_value"] < args.alpha
                             else "no evidence of unequal variances"),
                },
            }
        # secondary outcomes, same mask, Holm-corrected.  When the dictionary
        # marks outcome columns, only those are compared; otherwise every other
        # numeric column is an exploratory candidate (clearly labelled as such).
        role_by_column = {column["header"]: str((column.get("dictionary") or {}).get("role") or "").lower()
                          for column in explore.get("columns", [])}
        declared_outcomes = [column for column in selection["numeric"]
                             if role_by_column.get(column) in ("outcome", "target", "dependent",
                                                               "response", "secondary_outcome")]
        secondary_pairs = []
        for column in selection["numeric"]:
            if column == value_column:
                continue
            if declared_outcomes and column not in declared_outcomes:
                continue
            pairs_other = values_by_group(records, mask, group_column, column)
            result = run_group_test(pairs_other, args.alpha)
            if result.get("ok"):
                secondary_pairs.append((column, result))
        if secondary_pairs:
            adjusted = C.holm([item[1]["p_value"] for item in secondary_pairs])
            for (column, result), p_adj in zip(secondary_pairs, adjusted):
                secondary.append({
                    "column": column,
                    "test": result["test"],
                    "statistic": result["statistic"],
                    "p_value": result["p_value"],
                    "p_adjusted": p_adj,
                    "decision": "reject_h0" if p_adj < args.alpha else "fail_to_reject_h0",
                    "groups": result.get("groups"),
                })
    elif test_kind == "correlation":
        xcol, ycol = selection.get("x"), selection.get("y")
        if xcol and ycol:
            xs = [records[i]["num"][xcol] for i in range(len(records)) if mask[i]]
            ys = [records[i]["num"][ycol] for i in range(len(records)) if mask[i]]
            keep = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
            xs = [item[0] for item in keep]
            ys = [item[1] for item in keep]
            correlations.append({"x": xcol, "y": ycol, "n": len(xs)})
            inference = C.pearson(xs, ys, alpha=args.alpha)
            inference["id"] = "I1"
            inference["x_column"] = xcol
            inference["y_column"] = ycol
            inference["value_column"] = ycol
            inference["group_column"] = None
            inference["test_choice"] = "两个连续变量使用 Pearson r；同时给出 Spearman rho 作为秩稳健的敏感性分析"
            if inference.get("ok"):
                inference["unit"] = ""
                inference["assumptions"] = {
                    "linearity": "visual check in figure.svg; Pearson r assumes a linear relationship",
                    "normality": "n=%d; skewness of y=%s" % (
                        len(xs), C.fmt_value(C.skewness(ys), 2)),
                    "outliers": "IQR flags are reported in cleaned.csv",
                }
                spearman = C.spearman(xs, ys, alpha=args.alpha)
                inference["sensitivity_spearman"] = {
                    "rho": spearman.get("statistic"), "p_value": spearman.get("p_value"),
                    "note": spearman.get("note"),
                } if spearman.get("ok") else {"ok": False, "reason": spearman.get("reason")}
            desc_y = C.describe(ys)
            desc_y.update({"group": "all", "column": ycol,
                           "unit": next((c["unit"] for c in explore["columns"] if c["header"] == ycol), "")})
            descriptives.append(desc_y)
            figure_svg, figure_spec = render_scatter(
                xs, ys, xcol, ycol,
                next((c["unit"] for c in explore["columns"] if c["header"] == xcol), ""),
                next((c["unit"] for c in explore["columns"] if c["header"] == ycol), ""),
                inference.get("statistic"), len(xs),
                "%s vs %s" % (ycol, xcol), "scatter with ordinary least squares fit; n = %d" % len(xs))
            figure_spec["rationale"] = ("散点图显示两个连续变量的联合分布与线性趋势，"
                                        "比柱状图更能暴露离群点与非线性；虚线为最小二乘拟合。")
    elif test_kind == "chi2":
        rowcol, colcol = selection.get("row"), selection.get("col")
        if rowcol and colcol:
            rows_labels = sorted({records[i]["raw"].get(rowcol, "") for i in range(len(records)) if mask[i]},
                                 key=natural_key)
            cols_labels = sorted({records[i]["raw"].get(colcol, "") for i in range(len(records)) if mask[i]},
                                 key=natural_key)
            table = [[0] * len(cols_labels) for _ in rows_labels]
            for index, record in enumerate(records):
                if not mask[index]:
                    continue
                row_value = record["raw"].get(rowcol, "")
                col_value = record["raw"].get(colcol, "")
                if row_value in rows_labels and col_value in cols_labels:
                    table[rows_labels.index(row_value)][cols_labels.index(col_value)] += 1
            inference = C.chi_square_independence(table, alpha=args.alpha)
            inference["id"] = "I1"
            inference["row_column"] = rowcol
            inference["col_column"] = colcol
            inference["table"] = table
            inference["row_labels"] = rows_labels
            inference["col_labels"] = cols_labels
            inference["test_choice"] = "两个分类变量使用 Pearson 卡方独立性检验；期望频数 <5 的格数会被报告"
            if inference.get("ok"):
                figure_svg, figure_spec = render_grouped_bar(
                    table, rows_labels, cols_labels,
                    "%s by %s" % (colcol, rowcol),
                    "observed counts; chi2 = %s, df = %s, p = %s" % (
                        C.fmt_value(inference["statistic"]), inference["df"],
                        C.fmt_p(inference["p_value"])))
                figure_spec["rationale"] = ("分组柱状图直接展示列联表的观测频数，"
                                            "与卡方检验的输入表格一一对应，避免百分比掩盖样本量。")
    else:
        if value_column:
            sample = [records[i]["num"][value_column] for i in range(len(records))
                      if mask[i] and records[i]["num"].get(value_column) is not None]
            desc = C.describe(sample)
            desc.update({"group": "all", "column": value_column, "unit": value_unit})
            descriptives.append(desc)
            figure_svg, figure_spec = render_histogram(
                sample, value_unit, value_name,
                "distribution of %s; n = %d" % (value_column, len(sample)))
            figure_spec["rationale"] = ("只有一个连续变量时用直方图展示分布形态（偏度、多峰、离群），"
                                        "不虚构组间比较。")
        inference = {"ok": False, "reason": "数据中没有可比较的分组或成对变量，仅做描述统计。",
                     "id": "I1", "test": "none", "value_column": value_column,
                     "group_column": None, "unit": value_unit}
        warnings.append(inference["reason"])

    # ---- statistical records (the single source of truth for numbers) --------
    descriptives_aligned = []
    for desc in descriptives:
        desc["unit"] = value_unit if desc.get("column") == value_column else desc.get("unit", "")
        descriptives_aligned.append(desc)
    statistics = []
    meta_by_header = {column["header"]: column for column in explore.get("columns", [])}
    for desc in descriptives_aligned:
        meta = meta_by_header.get(desc.get("column")) or {}
        column_meta = {"header": desc.get("column"), "name": meta.get("name", desc.get("column"))}
        statistics += statistics_from_descriptives(desc, column_meta, desc.get("unit", ""), "S5")
    if inference and inference.get("ok"):
        statistics += statistics_from_inference(inference, "S6")

    cleaning_block = {
        "rules": [
            {"id": "R1", "rule": "normalise_whitespace", "params": {"all string cells": True},
             "affected_rows": 0,
             "note": "cells are stripped and inner whitespace collapsed in the snapshot only"},
            {"id": "R2", "rule": "exact_duplicate_rows", "params": {"key": "all raw cells"},
             "affected_rows": duplicates_removed,
             "note": "first occurrence kept; removed rows listed by _row_id"},
            {"id": "R3", "rule": "missing_and_sentinel_values", "params": {"tokens": "blank, NA, ND, null, -999"},
             "affected_rows": counts["excluded_missing"],
             "note": "rows missing a group or the analysis value are excluded from inference, not imputed"},
            {"id": "R4", "rule": "dictionary_range", "params": cleaning_bounds_text(bounds),
             "affected_rows": counts["excluded_out_of_range"],
             "note": "values outside the case dictionary min/max are excluded (kept in cleaned.csv)"},
            {"id": "R5", "rule": "iqr_outlier", "params": {"factor": 1.5, "policy": args.outlier},
             "affected_rows": counts["excluded_outlier"],
             "note": "flag only by default; removal is recorded when --outlier remove is used"},
        ],
        "counts": counts,
        "bounds": bounds,
        "duplicates": duplicate_ids,
        "descriptives": [{"group": desc.get("group"), "n": desc.get("n")} for desc in descriptives_aligned],
        "columns": [
            {"header": column["header"], "unit": column["unit"],
             "observed_type": column["observed_type"], "missing": column["missing"] + column["sentinel"],
             "n_present": column["n_present"],
             "out_of_range": counts["excluded_out_of_range"] if column["header"] == value_column else 0}
            for column in explore["columns"]
        ],
    }
    method = {
        "tool": "multistep-sci-analysis",
        "version": C.VERSION,
        "language": "Python %d.%d standard library only" % sys.version_info[:2],
        "test_choice": (inference or {}).get("test_choice") or "descriptive only",
        "assumptions": (inference or {}).get("assumptions") or "no inference performed",
        "mask": "complete-case: every statistic uses rows with _used_in_analysis=true",
        "rounding": "values stored at 10 decimals; report formats to 4 decimals",
        "multiple_comparisons": "Holm-Bonferroni for exploratory secondary outcomes",
    }

    # ---- figure --------------------------------------------------------------
    if figure_svg is None:
        if descriptives_aligned and len(descriptives_aligned) > 1:
            pairs = [(desc["group"], [records[i]["num"][value_column] for i in range(len(records))
                                      if mask[i] and records[i]["raw"].get(group_column) == desc["group"]])
                     for desc in descriptives_aligned]
            figure_svg, figure_spec = render_boxplot(
                pairs, value_unit, value_name, "grouped by %s" % group_column,
                "box = quartiles; line = median; dots = individual observations")
            figure_spec["rationale"] = ("箱线图同时展示中位数、四分位距与离群点，"
                                        "比均值柱状图更不容易掩盖组内差异。")
        else:
            figure_spec = {"chart_type": "none", "rationale": "no numeric variable available for a chart"}
            figure_svg = '<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="760" height="120"><text x="20" y="60" font-family="Arial" font-size="14">no numeric variable available</text></svg>\n'

    if figure_spec and figure_spec.get("chart_type") not in (None, "none"):
        figure_spec["path"] = "figure.svg"
        figure_spec["encoding"] = "UTF-8 SVG 1.1"
        figure_spec["n"] = counts["rows_analyzed"]
        if inference and inference.get("ok"):
            figure_spec["inference_id"] = inference.get("id")
        if figure_spec["chart_type"] == "box":
            figure_spec["x"]["column"] = group_column if group_column else "all"
            figure_spec["y"] = {"column": value_column, "unit": value_unit}

    # ---- report + evidence + analysis.json -----------------------------------
    evidence_steps = build_steps(explore, cleaning_block, selection, inference, figure_spec, args.alpha, args)
    evidence = {
        "schema_version": C.SCHEMA_VERSION,
        "case_id": case_id,
        "principle": "每一行数字都能由 cleaned.csv + 记录下来的参数重算",
        "steps": evidence_steps,
        "inputs": [{"file": explore["chosen"]["rel"], "sha256": explore["chosen"]["sha256"],
                    "bytes": explore["chosen"]["bytes"]}],
        "limitations": uncertainties,
        "warnings": warnings,
    }
    analysis = {
        "schema_version": C.SCHEMA_VERSION,
        "case_id": case_id,
        "dataset": {
            "source_file": explore["chosen"]["rel"],
            "sha256": explore["chosen"]["sha256"],
            "table": explore["chosen"].get("table"),
            "query": explore["chosen"].get("query"),
            "rows_loaded": total_loaded,
            "columns": len(headers),
        },
        "cleaning": cleaning_block,
        "columns": explore["columns"],
        "selection": selection,
        "descriptives": descriptives_aligned,
        "inference": inference,
        "secondary": secondary,
        "correlations": correlations,
        "statistics": statistics,
        "method": method,
        "figure": figure_spec,
        "warnings": warnings,
        "uncertainties": uncertainties,
        "reproduce": [
            "python scripts/explore_data.py --input /input --work /app/work --output /app/output",
            "python scripts/analyze.py --input /input --work /app/work --output /app/output",
            "python scripts/check_analysis.py --input /input --work /app/work --output /app/output",
            "python scripts/assemble_result.py --input /input --work /app/work --output /app/output",
        ],
    }
    # claims need the evidence ids, which are stable by construction
    evidence_map = {"inference": "S6", "effect": "S7", "descriptives": "S5",
                    "cleaning": "S2", "figure": "S8"}
    if not (inference and inference.get("ok")):
        evidence_map["inference"] = "S3"
        evidence_map["effect"] = "S3"
    analysis["claims"] = build_claims(inference, selection, descriptives_aligned, cleaning_block,
                                      figure_spec, args.alpha, evidence_map)
    # public, contract-friendly summary
    if inference and inference.get("ok"):
        analysis["summary"] = analysis["claims"][0]["text"]
    else:
        analysis["summary"] = "仅完成描述统计：%s" % (inference or {}).get("reason", "数据不足")

    # ---- render report from analysis.json values ----------------------------
    report = build_report(analysis, args.alpha)
    for statistic in analysis["statistics"]:
        statistic["reported_text"] = C.fmt_value(statistic["value"], 4) \
            if statistic["name"] != "n" else str(statistic["value"])

    # ---- write deliverables --------------------------------------------------
    cleaned_rows = []
    for index, record in enumerate(records):
        row = dict(record["raw"])
        row.update({
            "_row_id": record["_row_id"],
            "_source_row": record["_source_row"],
            "_qc_status": "ok",
            "_qc_notes": "",
            "_used_in_analysis": "true" if mask[index] else "false",
        })
        if not mask[index]:
            if record.get("_outlier"):
                row["_qc_status"] = "outlier_removed"
            elif record["status"].get(value_column) in ("missing", "sentinel"):
                row["_qc_status"] = "missing_value"
            elif record["status"].get(value_column) == "unparseable":
                row["_qc_status"] = "unparseable_value"
            elif group_column and not C.norm_space(record["raw"].get(group_column, "")):
                row["_qc_status"] = "missing_group"
            else:
                row["_qc_status"] = "out_of_range"
            row["_qc_notes"] = "excluded from the analysis mask"
        elif record.get("_outlier"):
            row["_qc_status"] = "ok"
            row["_qc_notes"] = "iqr_outlier (flagged, retained)"
        cleaned_rows.append(row)
    cleaned_headers = list(headers) + ["_row_id", "_source_row", "_qc_status", "_qc_notes", "_used_in_analysis"]
    C.write_csv(os.path.join(args.output, "cleaned.csv"), cleaned_headers, cleaned_rows)
    analysis["cleaning"]["cleaned_rows"] = len(cleaned_rows)

    C.write_text(os.path.join(args.output, "figure.svg"), figure_svg)
    C.write_json(os.path.join(args.output, "figure_spec.json"), figure_spec or {"chart_type": "none"})
    C.write_json(os.path.join(args.work, "analysis_plan.json"), {
        "case_id": case_id, "test_kind": test_kind, "selection": selection,
        "mask": {"analyzed": analyzed, "excluded": exclusion},
    })
    C.write_json(os.path.join(args.output, "evidence.json"), evidence)
    C.write_json(os.path.join(args.output, "analysis.json"), analysis)
    C.write_text(os.path.join(args.output, "report.md"), report)

    if not args.quiet:
        print("analyze: case=%s rows_loaded=%d duplicates=%d analyzed=%d" % (
            case_id, total_loaded, duplicates_removed, analyzed))
        print("analyze: test=%s p=%s decision=%s" % (
            (inference or {}).get("test"), C.fmt_p((inference or {}).get("p_value")),
            (inference or {}).get("decision", "n/a")))
        print("analyze: wrote cleaned.csv analysis.json evidence.json figure.svg figure_spec.json report.md")
        for uncertainty in uncertainties:
            print("  uncertainty: %s" % uncertainty)

    return 0 if analyzed >= 2 else 1


def cleaning_bounds_text(bounds):
    if not bounds:
        return "no bounds in case dictionary"
    return "; ".join("%s: [%s, %s]" % (column, C.fmt_value(item.get("min")), C.fmt_value(item.get("max")))
                     for column, item in bounds.items())


if __name__ == "__main__":
    sys.exit(main())
