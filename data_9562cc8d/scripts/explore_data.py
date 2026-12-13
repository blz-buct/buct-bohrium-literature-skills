#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1/4 - explore the input data and decide what the figure should be.

Reads /input/case.json (plus /input/task.md when present), loads the declared
data table, profiles every column, applies explicit cleaning rules, recommends a
chart type with written rationale, and writes an analysis table that later
steps must reproduce exactly.

Outputs (in --out):
  profile.json         data profile, recommendation, warnings, assumptions
  cleaning_log.json    every rule applied, with row counts and rule ids
  analysis_data.csv    rows actually used, with __row_id traceability column
  explore_summary.md   human-readable summary

Exit codes: 0 success, 2 invalid input/argument, 3 data unusable.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

C.setup_stdout()

SKILL_ROOT = Path(__file__).resolve().parent.parent

ID_PATTERN = re.compile(r"^(id|index|idx|no\.?|number|编号|序号|行号)$", re.I)
GROUP_PATTERN = re.compile(
    r"(class|group|type|species|category|label|condition|treatment|cohort|batch|"
    r"组|类|类别|品种|分组|处理|条件|标签)", re.I)
TARGET_PATTERN = re.compile(
    r"(strength|response|outcome|target|yield|score|result|value|rate|concentration|"
    r"强度|结果|得分|响应|产量|浓度|数值)", re.I)
TIME_PATTERN = re.compile(
    r"(time|date|year|month|day|week|timestamp|时间|日期|年份|月份|年代|周)", re.I)

INTENTS = {
    "relationship": re.compile(
        r"(relationship|correlat|associat|regress|依赖|相关|关系|回归|散点|关联)", re.I),
    "distribution": re.compile(
        r"(distribution|histogram|spread|variab|分布|直方|离散|波动|离散程度)", re.I),
    "trend": re.compile(
        r"(trend|over time|time series|temporal|增长|趋势|时间序列|随时间|演变)", re.I),
    "comparison": re.compile(
        r"(compar|differ|contrast|between|比较|差异|对比|组间)", re.I),
    "composition": re.compile(
        r"(composition|proportion|share|percentage|构成|占比|比例|组成|份额)", re.I),
    "correlation": re.compile(
        r"(correlation matrix|heatmap|相关性矩阵|热力图|相关矩阵)", re.I),
}

UNIT_RE = re.compile(r"^(.*?)[\s_]*[\(\[]([^\(\)\[\]]{1,24})[\)\]]\s*$")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="explore_data.py",
        description="Profile the case data, clean it with explicit rules and "
                    "recommend a chart type (step 1/4).",
        epilog="Example: python scripts/explore_data.py --case examples/anscombe/case.json "
               "--out /app/work",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--case", help="path to case.json (or a directory containing it)")
    p.add_argument("--input", help="alias for --case (accepts /input directory)")
    p.add_argument("--data", help="override the data file declared in case.json")
    p.add_argument("--table", help="SQLite table name (default: largest table)")
    p.add_argument("--out", default="work", help="output directory")
    p.add_argument("--chart", choices=["auto", "scatter", "bar", "box", "line",
                                       "histogram", "heatmap"],
                   help="override the recommended chart type")
    p.add_argument("--x", help="override the x/category field")
    p.add_argument("--y", help="override the y/value field")
    p.add_argument("--group", help="override the grouping (series) field")
    p.add_argument("--intent", choices=sorted(INTENTS),
                   help="analysis intent used for chart selection")
    p.add_argument("--max-categories", type=int, default=12,
                   help="maximum category levels for a categorical axis")
    p.add_argument("--duplicates", choices=["first", "keep"], default="first",
                   help="duplicate row policy")
    p.add_argument("--outliers", choices=["flag", "keep", "drop"], default="flag",
                   help="outlier policy (IQR rule); default only flags them")
    p.add_argument("--lang", choices=["en", "zh"], help="caption language hint")
    p.add_argument("--task", help="task.md path; its text steers chart selection "
                                  "when the case does not pin a chart")
    p.add_argument("--quiet", action="store_true", help="suppress progress lines")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    out = C.ensure_dir(args.out)

    case_path_arg = args.case or args.input
    if not case_path_arg:
        for guess in ("/input/case.json", Path.cwd() / "case.json"):
            if Path(guess).exists():
                case_path_arg = str(guess)
                break
    if not case_path_arg:
        raise C.SkillError("no --case given and neither /input/case.json nor ./case.json exists")

    case, case_path = C.load_case(case_path_arg)
    data_path, table_name = C.data_file_from_case(case, case_path)
    if args.data:
        data_path = Path(args.data).resolve()
        C.require(data_path.exists(), f"--data file not found: {data_path}")
    table = C.load_table(data_path, args.table or table_name)

    task_text = collect_task_text(case, case_path)
    if args.task:
        task_path = Path(args.task).resolve()
        C.require(task_path.is_file(), f"--task file not found: {task_path}")
        extra_text, _ = C.read_text(task_path)
        task_text = (task_text + "\n" + extra_text).strip()
    request = normalize_request(case)
    lang = args.lang or detect_lang(task_text)
    intent, intent_source = detect_intent(task_text, request, table)

    if args.chart and args.chart != "auto":
        request["chart"] = args.chart
        request.setdefault("intent", intent)
        request["_forced_chart"] = True
    for key, attr in (("x", "x"), ("y", "y")):
        if getattr(args, attr):
            request[key] = getattr(args, attr)
    if args.group:
        request["group"] = args.group
    if args.intent:
        intent = args.intent
        intent_source = "cli"

    profile, clean, analysis = build_profile(
        case, case_path, data_path, table, task_text, request, intent, intent_source,
        lang, args.max_categories, args.duplicates, args.outliers,
    )

    C.write_table(out / "analysis_data.csv",
                  ["__row_id"] + [c.name for c in table.columns],
                  [[r["__row_id"]] + [r.get(c.name) for c in table.columns]
                   for r in analysis["rows"]])
    C.write_json(out / "cleaning_log.json", clean)
    C.write_json(out / "profile.json", profile)
    C.write_text(out / "explore_summary.md", render_summary_md(profile, clean))
    print_summary(profile, clean, out, quiet=args.quiet)
    return 0


# ---------------------------------------------------------------------------
# task text, request normalisation, intent
# ---------------------------------------------------------------------------

def collect_task_text(case: Dict[str, Any], case_path: Path) -> str:
    parts: List[str] = []
    for key in ("task", "task_text", "prompt", "instruction", "description", "question"):
        val = case.get(key)
        if isinstance(val, str):
            parts.append(val)
    for name in ("task.md", "README.md"):
        p = case_path.parent / name
        if p.exists():
            text, _ = C.read_text(p)
            parts.append(text)
    return "\n".join(parts).strip()


def detect_lang(text: str) -> str:
    if not text:
        return "en"
    cjk = sum(1 for ch in text if 0x4E00 <= ord(ch) <= 0x9FFF)
    return "zh" if cjk >= max(4, len(text) * 0.02) else "en"


def normalize_request(case: Dict[str, Any]) -> Dict[str, Any]:
    """Flatten the many plausible case.json shapes into one figure request."""
    raw: Dict[str, Any] = {}
    for key in ("figure", "visualization", "plot", "chart_spec", "requirements"):
        val = case.get(key)
        if isinstance(val, dict):
            raw.update(val)
        elif isinstance(val, str) and key == "plot":
            raw.setdefault("chart", val)
    out_spec = case.get("output")
    if isinstance(out_spec, dict):
        for key in ("figure", "visualization"):
            if isinstance(out_spec.get(key), dict):
                raw = {**out_spec[key], **raw}
    units = raw.get("units") if isinstance(raw.get("units"), dict) else {}

    def pick(*names, default=None):
        for n in names:
            if n in raw and raw[n] not in (None, ""):
                return raw[n]
            if n in case and isinstance(case[n], (str, int, float)) and n in (
                    "title", "x_unit", "y_unit"):
                return case[n]
        return default

    req: Dict[str, Any] = {
        "chart": str(pick("chart", "chart_type", "type", default="auto")).lower(),
        "x": pick("x", "x_field", "xvar", "x_var", "category", "field_x"),
        "y": pick("y", "y_field", "yvar", "y_var", "value", "measure", "field_y"),
        "group": pick("group", "group_by", "color", "series", "hue", "by"),
        "error": pick("error", "error_bar", "error_bars", default="ci95"),
        "fit": pick("fit", "regression", "trendline", default=None),
        "bins": pick("bins", "n_bins"),
        "normalize": pick("normalize", "percentage", "share", default=None),
        "scale_x": pick("scale_x", "x_scale", default="linear"),
        "scale_y": pick("scale_y", "y_scale", default="linear"),
        "width_mm": pick("width_mm", "width", default=89),
        "height_mm": pick("height_mm", "height", default=None),
        "title": pick("title", "figure_title"),
        "subtitle": pick("subtitle"),
        "note": pick("note", "footnote"),
        "source": pick("source", "data_source", "attribution"),
        "intent": pick("intent", "purpose", "goal"),
        "lang": pick("lang", "language"),
        "x_unit": pick("x_unit", "x_units", default=units.get("x")),
        "y_unit": pick("y_unit", "y_units", default=units.get("y")),
        "x_label": pick("x_label", "xlabel"),
        "y_label": pick("ylabel"),
        "theme": pick("theme", default="journal"),
        "panels": pick("panels"),
    }
    if req["chart"] in ("scatterplot", "scatter_plot", "points"):
        req["chart"] = "scatter"
    if req["chart"] in ("column", "barchart", "column_chart"):
        req["chart"] = "bar"
    if req["chart"] in ("boxplot", "box_plot"):
        req["chart"] = "box"
    if req["chart"] in ("line_chart", "timeseries", "time_series"):
        req["chart"] = "line"
    if req["chart"] in ("hist", "histogram_chart"):
        req["chart"] = "histogram"
    if req["chart"] in ("corr", "correlation", "correlation_matrix", "heat"):
        req["chart"] = "heatmap"
    if req["chart"] not in ("auto", "scatter", "bar", "box", "line", "histogram",
                            "heatmap"):
        req["_chart_alias"] = req["chart"]
        req["chart"] = "auto"
    return req


def detect_intent(text: str, request: Dict[str, Any], table: C.Table) -> Tuple[str, str]:
    if request.get("intent") in INTENTS:
        return str(request["intent"]), "case.json:figure.intent"
    if request.get("normalize"):
        return "composition", "case.json:figure.normalize"
    if request.get("chart") in ("histogram",):
        return "distribution", "case.json:figure.chart"
    if request.get("chart") == "heatmap":
        return "correlation", "case.json:figure.chart"
    if request.get("chart") == "line":
        return "trend", "case.json:figure.chart"
    if request.get("chart") == "bar":
        return "comparison", "case.json:figure.chart"
    for name, rx in INTENTS.items():
        if text and rx.search(text):
            return name, "task text keyword"
    has_group = bool(table.categorical_columns())
    n_num = len(table.numeric_columns())
    if n_num >= 2:
        return "relationship", "fallback: >=2 numeric columns"
    if has_group and n_num >= 1:
        return "comparison", "fallback: categorical + numeric column"
    return "distribution", "fallback: default"


# ---------------------------------------------------------------------------
# profiling
# ---------------------------------------------------------------------------

def split_unit(name: str) -> Tuple[str, Optional[str]]:
    m = UNIT_RE.match(name.strip())
    if m and m.group(2).strip() and not m.group(2).strip().isdigit():
        return m.group(1).strip(), m.group(2).strip()
    return name.strip(), None


def profile_column(col: C.Column, n_rows: int, max_cat: int) -> Dict[str, Any]:
    uniq_vals = {C.format_category(v) for v in col.values if v is not None}
    info: Dict[str, Any] = {
        "name": col.name,
        "kind": col.kind,
        "missing": col.missing,
        "present": col.present,
        "unique": len(uniq_vals),
        "invalid_numeric": col.invalid_numeric,
    }
    if col.is_numeric:
        xs = col.numbers()
        if xs:
            s = sorted(xs)
            info.update({
                "min": s[0], "max": s[-1],
                "mean": C.mean(xs), "sd": C.sd(xs),
                "median": C.quantile(s, 0.5),
                "q1": C.quantile(s, 0.25), "q3": C.quantile(s, 0.75),
            })
            fn = C.five_number(xs)
            info["outliers_iqr"] = len(fn["outliers"])
    elif col.kind == "date":
        ds = [v for v in col.values if v is not None]
        if ds:
            info["min"] = min(ds).isoformat()
            info["max"] = max(ds).isoformat()
    if not col.is_numeric:
        from collections import Counter
        counts = Counter(v for v in col.values if v is not None)
        info["top"] = [[C.format_category(k), n] for k, n in counts.most_common(8)]
    base, unit = split_unit(col.name)
    info["label"] = base
    info["unit_from_header"] = unit

    if col.kind == "empty":
        info["role"] = "empty"
    elif col.kind == "date":
        info["role"] = "datetime"
    elif col.is_numeric:
        if ID_PATTERN.match(base) and len(uniq_vals) >= max(1, n_rows * 0.9):
            info["role"] = "identifier"
        elif len(uniq_vals) == 1:
            info["role"] = "constant"
        else:
            info["role"] = "numeric"
    else:
        if ID_PATTERN.match(base) and len(uniq_vals) >= max(1, n_rows * 0.9):
            info["role"] = "identifier"
        elif len(uniq_vals) == 1:
            info["role"] = "constant"
        elif len(uniq_vals) <= max_cat:
            info["role"] = "categorical"
        else:
            info["role"] = "text"
    return info


def build_profile(case, case_path, data_path, table, task_text, request, intent,
                  intent_source, lang, max_cat, duplicates, outliers) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    n_rows = table.n_rows
    cols_info = [profile_column(c, n_rows, max_cat) for c in table.columns]
    by_name = {c["name"]: c for c in cols_info}

    # -- duplicates --------------------------------------------------------
    dup_ids: List[int] = []
    seen = {}
    for ri, row in enumerate(table.rows):
        key = tuple(_hashable(row.get(c.name)) for c in table.columns)
        if key in seen:
            dup_ids.append(ri)
        else:
            seen[key] = ri
    rules: List[Dict[str, Any]] = [{
        "id": "R0-input",
        "rule": "read table without modifying cell values",
        "rows_affected": 0,
        "action": "loaded",
        "detail": {"path": data_path.name, "encoding": table.encoding,
                   "delimiter": table.delimiter,
                   "sqlite_table": table.sqlite_table, "n_rows": n_rows,
                   "n_cols": table.n_cols},
    }]
    if dup_ids:
        rules.append({
            "id": "R1-duplicates",
            "rule": "identical rows (all columns) are duplicates",
            "rows_affected": len(dup_ids),
            "action": "keep first occurrence" if duplicates == "first" else "retained",
            "detail": {"row_ids": dup_ids[:50], "n_duplicate_rows": len(dup_ids)},
        })

    # -- numeric parse failures -------------------------------------------
    for c in table.columns:
        if c.invalid_numeric:
            rules.append({
                "id": f"R2-nonnumeric:{c.name}",
                "rule": "non-numeric cells in a numeric column are treated as missing",
                "rows_affected": c.invalid_numeric,
                "action": "set to missing",
                "detail": {"column": c.name},
            })

    # -- recommendation ----------------------------------------------------
    warnings: List[str] = []
    if n_rows < 10:
        warnings.append(f"small sample: only {n_rows} rows; inferential statistics may be unstable")
    empty_cols = [c["name"] for c in cols_info if c["role"] == "empty"]
    if empty_cols:
        warnings.append("columns with no values: " + ", ".join(empty_cols))
    const_cols = [c["name"] for c in cols_info if c["role"] == "constant"]
    if const_cols:
        warnings.append("constant columns (no variation): " + ", ".join(const_cols))
    text_cols = [c["name"] for c in cols_info if c["role"] == "text"]
    if text_cols:
        warnings.append("high-cardinality text columns were not used as categories: "
                        + ", ".join(text_cols))

    rec = recommend_chart(table, cols_info, request, intent, max_cat, warnings)
    chart = rec["chart"]

    # -- resolve required fields ------------------------------------------
    fields = dict(rec["fields"])
    xf = request.get("x") or fields.get("x")
    yf = request.get("y") or fields.get("y")
    gf = request.get("group") if "group" in request else fields.get("group")
    if xf and not table.has(xf):
        raise C.SkillError(f"requested x field {xf!r} not in data; columns: "
                           + ", ".join(c.name for c in table.columns))
    if yf and not table.has(yf):
        raise C.SkillError(f"requested y field {yf!r} not in data; columns: "
                           + ", ".join(c.name for c in table.columns))
    if gf and not table.has(gf):
        raise C.SkillError(f"requested group field {gf!r} not in data; columns: "
                           + ", ".join(c.name for c in table.columns))
    fields.update({"x": xf, "y": yf, "group": gf or None})
    if chart in ("histogram", "heatmap"):
        fields["group"] = None
    rec["fields"] = fields

    # attach resolved units (request > header annotation > unknown) so that the
    # figure and the result record can state them without inventing anything
    req_units = request.get("units") if isinstance(request.get("units"), dict) else {}
    for key in ("x", "y", "group"):
        name = fields.get(key)
        if name:
            fields[f"{key}_unit"] = (request.get(f"{key}_unit")
                                     or req_units.get(key)
                                     or column_unit(cols_info, name))
    if fields.get("fields"):
        fields["field_units"] = {f: column_unit(cols_info, f)
                                 for f in fields["fields"]}
    profile_units = {"x": fields.get("x_unit"), "y": fields.get("y_unit")}

    required = required_fields(chart, fields)
    for f in required:
        C.require(table.has(f), f"chart {chart} needs field {f!r}, not present")

    # -- row selection -----------------------------------------------------
    excluded = set(dup_ids) if duplicates == "first" else set()
    present_rows = [ri for ri in range(n_rows) if ri not in excluded]
    missing_rows = []
    for ri in present_rows:
        row = table.rows[ri]
        for f in required:
            if row.get(f) is None:
                missing_rows.append(ri)
                break
    if missing_rows:
        rules.append({
            "id": "R3-missing",
            "rule": "rows missing a value in any field used by the figure are excluded "
                    "from the analysis (listwise deletion, not imputation)",
            "rows_affected": len(missing_rows),
            "action": "excluded",
            "detail": {"fields": required, "row_ids": missing_rows[:50],
                       "n_excluded": len(missing_rows)},
        })
    keep = [ri for ri in present_rows if ri not in set(missing_rows)]

    # -- outliers ----------------------------------------------------------
    outlier_ids: List[int] = []
    if chart in ("scatter", "bar", "box", "line", "histogram") and fields.get("y") and table.has(fields["y"]):
        ycol = table.column(fields["y"])
        yvals = [ycol.values[ri] for ri in keep if isinstance(ycol.values[ri], (int, float))]
        if len(yvals) >= 8:
            fn = C.five_number(yvals)
            outlier_ids = [ri for ri in keep
                           if isinstance(ycol.values[ri], (int, float))
                           and (ycol.values[ri] < fn["q1"] - 1.5 * fn["iqr"]
                                or ycol.values[ri] > fn["q3"] + 1.5 * fn["iqr"])]
        if outlier_ids:
            action = {"flag": "flagged (retained)", "keep": "retained",
                      "drop": "excluded"}[outliers]
            rules.append({
                "id": "R4-outliers",
                "rule": "Tukey 1.5 x IQR fences on the y field",
                "rows_affected": len(outlier_ids),
                "action": action,
                "detail": {"field": fields.get("y"), "row_ids": outlier_ids[:50],
                           "n_outliers": len(outlier_ids),
                           "lower_fence": None, "upper_fence": None},
            })
            if outliers == "drop":
                keep = [ri for ri in keep if ri not in set(outlier_ids)]

    if len(keep) < 3:
        raise C.SkillError(
            f"only {len(keep)} usable rows remain after cleaning; at least 3 are "
            "needed. Inspect cleaning_log.json and the declared fields.")

    # -- analysis rows -----------------------------------------------------
    used_cols = [c.name for c in table.columns]
    analysis_rows = []
    for ri in keep:
        row = {"__row_id": ri}
        for name in used_cols:
            row[name] = table.rows[ri].get(name)
        analysis_rows.append(row)

    # -- profile output ----------------------------------------------------
    profile: Dict[str, Any] = {
        "skill": {"name": C.SKILL_NAME, "version": C.VERSION, "generated_by": "explore_data.py"},
        "case_id": str(case["case_id"]),
        "input": {
            "case_path": case_path.name,
            "data_path": data_path.name,
            "data_sha256": C.sha256_file(data_path),
            "data_bytes": data_path.stat().st_size,
            "encoding": table.encoding,
            "delimiter": table.delimiter,
            "sqlite_table": table.sqlite_table,
            "n_rows": n_rows,
            "n_cols": table.n_cols,
        },
        "columns": cols_info,
        "duplicates": {"n_duplicate_rows": len(dup_ids), "policy": duplicates,
                       "retained": len(dup_ids) if duplicates == "keep" else 0},
        "task": {"intent": intent, "intent_source": intent_source,
                 "lang": lang, "text_excerpt": task_text[:1200]},
        "recommendation": rec,
        "figure_request": request,
        "analysis": {
            "n_rows_in": n_rows,
            "n_rows_used": len(keep),
            "n_dropped_duplicates": len(dup_ids) if duplicates == "first" else 0,
            "n_dropped_missing": len(missing_rows),
            "n_dropped_outliers": len(outlier_ids) if outliers == "drop" else 0,
            "row_id_column": "__row_id",
            "required_fields": required,
            "row_ids": keep[:200],
        },
        "warnings": warnings,
        "assumptions": rec.get("assumptions", []),
        "units": profile_units,
    }
    clean = {
        "case_id": str(case["case_id"]),
        "generated_by": "explore_data.py",
        "skill_version": C.VERSION,
        "policy": {"duplicates": duplicates, "outliers": outliers,
                   "missing": "listwise deletion on figure fields"},
        "rules": rules,
        "summary": profile["analysis"],
    }
    analysis = {"rows": analysis_rows, "fields": fields, "chart": chart,
                "keep_ids": keep, "required": required}
    # fill outlier fences for the log
    if outlier_ids and fields.get("y") and table.has(fields["y"]):
        ycol = table.column(fields["y"])
        yvals = [ycol.values[ri] for ri in keep if isinstance(ycol.values[ri], (int, float))]
        if len(yvals) >= 8 and rules and rules[-1]["id"] == "R4-outliers":
            fn = C.five_number(yvals)
            rules[-1]["detail"]["lower_fence"] = fn["q1"] - 1.5 * fn["iqr"]
            rules[-1]["detail"]["upper_fence"] = fn["q3"] + 1.5 * fn["iqr"]
            rules[-1]["detail"]["definition"] = ("lower < Q1 - 1.5*IQR; upper > Q3 + 1.5*IQR; "
                                                 "Q1/Q3 use linear interpolation (type 7)")
    return profile, clean, analysis


def _hashable(v: Any) -> Any:
    if isinstance(v, float) and v == int(v):
        return ("num", int(v))
    return (type(v).__name__, v)


def required_fields(chart: str, fields: Dict[str, Any]) -> List[str]:
    if chart == "scatter":
        req = [fields.get("x"), fields.get("y")]
    elif chart in ("bar", "box", "line"):
        req = [fields.get("x"), fields.get("y")]
    elif chart == "histogram":
        req = [fields.get("x") or fields.get("y")]
    elif chart == "heatmap":
        req = list(fields.get("fields") or [])
    else:
        raise C.SkillError(f"unknown chart type {chart!r}")
    if fields.get("group"):
        req.append(fields["group"])
    req = [f for f in req if f]
    C.require(len(req) >= 1, f"no usable fields resolved for chart {chart}")
    return req


# ---------------------------------------------------------------------------
# chart recommendation
# ---------------------------------------------------------------------------

def recommend_chart(table: C.Table, cols: List[Dict[str, Any]], request: Dict[str, Any],
                    intent: str, max_cat: int, warnings: List[str]) -> Dict[str, Any]:
    numeric = [c for c in cols if c["role"] == "numeric"]
    categorical = [c for c in cols if c["role"] in ("categorical",)
                   and 1 < c["unique"] <= max_cat]
    dates = [c for c in cols if c["role"] == "datetime"]
    explicit_xy = bool(request.get("x") and request.get("y"))
    requested = request.get("chart", "auto")

    def cat_score(c):
        s = 0
        if GROUP_PATTERN.search(c["name"]):
            s -= 10
        s += c["unique"]
        return s

    categorical.sort(key=cat_score)
    target = next((c for c in numeric if TARGET_PATTERN.search(c["name"])), None)
    time_col = next((c for c in dates), None) or next(
        (c for c in numeric if TIME_PATTERN.search(c["name"])), None)

    reasons = {
        "histogram": "one continuous variable, purpose is its distribution",
        "scatter": "two continuous variables, purpose is association (position on "
                   "two axes preserves both values exactly)",
        "bar": "one categorical axis and one continuous measure; length encodes the "
               "aggregate without exaggerating it",
        "box": "grouped continuous data; the box shows median/quartiles and points "
               "show outliers, which a bar of means would hide",
        "line": "ordered (time) x-axis; connecting adjacent observations is meaningful",
        "heatmap": "several continuous variables; a correlation matrix is a 2-D "
                   "categorical grid of one statistic",
    }
    rejected_default = {
        "pie": "angles and areas are harder to compare than lengths, and a pie cannot "
               "show uncertainty or n",
        "dual_axis": "two y axes invite spurious crossing patterns; use two panels instead",
        "3d": "perspective distortion makes values unreadable and bars overlap",
    }

    if requested == "auto":
        if intent == "trend" and time_col and numeric:
            chart = "line"
            y = target or next((c for c in numeric if c["name"] != time_col["name"]), None)
            fields = {"x": time_col["name"], "y": y["name"] if y else None}
        elif intent in ("correlation",) and len(numeric) >= 2:
            chart = "heatmap"
            fields = {"fields": [c["name"] for c in numeric[:8]]}
        elif explicit_xy:
            chart = "scatter"
            fields = {"x": request["x"], "y": request["y"]}
        elif len(numeric) >= 2 and intent in ("relationship", "distribution"):
            chart = "scatter"
            fields = pick_scatter_pair(table, numeric, target, request)
        elif numeric and categorical:
            chart = "box" if intent == "distribution" else "bar"
            fields = {"x": categorical[0]["name"],
                      "y": (target or numeric[0])["name"]}
        elif len(numeric) >= 2:
            chart = "scatter"
            fields = pick_scatter_pair(table, numeric, target, request)
        elif len(numeric) == 1:
            chart = "histogram"
            fields = {"x": numeric[0]["name"]}
        else:
            raise C.SkillError("no numeric column found; cannot build a quantitative figure")
    else:
        chart = requested
        if chart == "scatter":
            if len(numeric) < 2 and not explicit_xy:
                raise C.SkillError("scatter needs two numeric fields")
            fields = ({"x": request["x"], "y": request["y"]} if explicit_xy
                      else pick_scatter_pair(table, numeric, target, request))
        elif chart in ("bar", "box"):
            if not categorical:
                raise C.SkillError(f"{chart} needs a categorical field with 2..{max_cat} levels")
            if not numeric:
                raise C.SkillError(f"{chart} needs a numeric field")
            xf = request.get("x") if request.get("x") and table.has(request["x"]) else categorical[0]["name"]
            yf = request.get("y") if request.get("y") and table.has(request["y"]) else (target or numeric[0])["name"]
            fields = {"x": xf, "y": yf}
        elif chart == "line":
            xf = request.get("x")
            if not xf:
                if not time_col:
                    raise C.SkillError("line chart needs a date/time or ordered numeric x field; "
                                       "supply figure.x explicitly")
                xf = time_col["name"]
            yf = request.get("y") or (target or next((c for c in numeric if c["name"] != xf), None) or {}).get("name")
            C.require(yf, "line chart needs a numeric y field")
            fields = {"x": xf, "y": yf}
        elif chart == "histogram":
            xf = request.get("x") or request.get("y") or (target or (numeric[0] if numeric else {})).get("name")
            C.require(xf, "histogram needs a numeric field")
            fields = {"x": xf}
        elif chart == "heatmap":
            fields = {"fields": [c["name"] for c in numeric[:8]]}
            if len(fields["fields"]) < 2:
                raise C.SkillError("heatmap needs at least two numeric fields")
        else:
            raise C.SkillError(f"unsupported chart type {chart!r}")

    fields["group"] = request.get("group") or default_group(categorical, fields)
    fields["x"] = fields.get("x")
    fields["y"] = fields.get("y")
    if fields.get("group") and fields["group"] in (fields.get("x"), fields.get("y")):
        fields["group"] = None

    alternatives = []
    for alt in ("bar", "box", "line", "histogram", "pie"):
        if alt == chart:
            continue
        if alt == "pie":
            verdict = "rejected"
            why = rejected_default["pie"]
        else:
            verdict, why = alternative_verdict(alt, chart, table, fields, intent)
        alternatives.append({"chart": alt, "verdict": verdict, "reason": why})

    assumptions = []
    if not explicit_xy and chart != "heatmap":
        assumptions.append("x/y fields were selected heuristically from column types and "
                           "names; an explicit figure.x / figure.y in case.json overrides this")
    if not request.get("x_unit") and not (fields.get("x") and column_unit(cols, fields["x"])):
        assumptions.append("x-axis physical unit is not stated in the input; the axis is "
                           "labelled '(unit not specified)' instead of inventing one")
    if not request.get("y_unit") and not (fields.get("y") and column_unit(cols, fields["y"])):
        assumptions.append("y-axis physical unit is not stated in the input; the axis is "
                           "labelled '(unit not specified)' instead of inventing one")

    return {
        "chart": chart,
        "intent": intent,
        "fields": fields,
        "rationale": reasons.get(chart, ""),
        "alternatives": alternatives,
        "confidence": ("high" if explicit_xy or requested != "auto" else "medium"),
        "assumptions": assumptions,
    }


def default_group(categorical: List[Dict[str, Any]], fields: Dict[str, Any]) -> Optional[str]:
    if not categorical:
        return None
    for c in categorical:
        if GROUP_PATTERN.search(c["name"]) and c["name"] not in (fields.get("x"), fields.get("y")):
            return c["name"]
    return None


def column_unit(cols: List[Dict[str, Any]], name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    for c in cols:
        if c["name"] == name:
            return c.get("unit_from_header")
    return None


def pick_scatter_pair(table: C.Table, numeric: List[Dict[str, Any]], target, request) -> Dict[str, Any]:
    y = target or numeric[-1]
    best, best_r = None, -1.0
    ycol = table.column(y["name"])
    for c in numeric:
        if c["name"] == y["name"]:
            continue
        col = table.column(c["name"])
        pairs = [(float(a), float(b)) for a, b in zip(col.values, ycol.values)
                 if isinstance(a, (int, float)) and isinstance(b, (int, float))]
        if len(pairs) < 3:
            continue
        r = C.pearson([p[0] for p in pairs], [p[1] for p in pairs])
        if r is None:
            continue
        if abs(r) > best_r:
            best, best_r = c, abs(r)
    x = best or next((c for c in numeric if c["name"] != y["name"]), numeric[0])
    return {"x": x["name"], "y": y["name"]}


def alternative_verdict(alt: str, chosen: str, table: C.Table, fields: Dict[str, Any],
                        intent: str) -> Tuple[str, str]:
    if alt == "bar" and chosen == "box":
        return ("rejected", "a bar of means would hide the spread and outliers that the "
                            "task's grouped distribution question needs; bars also imply "
                            "a zero baseline that may compress the differences")
    if alt == "box" and chosen == "bar":
        return ("rejected", "the question asks for an aggregate comparison, and boxes of "
                            "only 2-3 groups are harder to read than a mean with CI")
    if alt == "scatter" and chosen in ("bar", "box"):
        return ("rejected", "x is categorical, so a scatter would imply an ordering that "
                            "does not exist")
    if alt == "line" and chosen in ("bar", "box", "scatter"):
        return ("rejected", "x is not ordered in time, so connecting points would suggest "
                            "a trend that is not in the data")
    if alt == "histogram" and chosen == "scatter":
        return ("rejected", "the question is about association between two variables, not "
                            "the marginal distribution of one")
    if alt == "bar" and chosen == "heatmap":
        return ("rejected", "a bar chart cannot show a full variable-by-variable matrix")
    if alt == "line":
        return ("rejected", "no ordered/time axis was identified")
    if alt == "histogram":
        return ("rejected", "would discard the second variable and the association")
    return ("not selected", "does not match the data shape / question")


# ---------------------------------------------------------------------------
# summaries
# ---------------------------------------------------------------------------

def render_summary_md(profile: Dict[str, Any], clean: Dict[str, Any]) -> str:
    inp = profile["input"]
    rec = profile["recommendation"]
    a = profile["analysis"]
    lines = [
        f"# Data exploration - {profile['case_id']}",
        "",
        f"- Input: `{inp['data_path']}` ({inp['n_rows']} rows x {inp['n_cols']} cols, "
        f"encoding `{inp['encoding']}`, delimiter `{inp['delimiter']!r}`)",
        f"- SHA256: `{inp['data_sha256']}`",
        f"- Intent: **{profile['task']['intent']}** ({profile['task']['intent_source']})",
        f"- Recommended chart: **{rec['chart']}** - {rec['rationale']}",
        f"- Fields: `{json.dumps(rec['fields'], ensure_ascii=False)}`",
        f"- Rows used: {a['n_rows_used']} / {a['n_rows_in']} "
        f"(duplicates dropped {a['n_dropped_duplicates']}, missing dropped "
        f"{a['n_dropped_missing']}, outliers dropped {a['n_dropped_outliers']})",
        "",
        "## Alternatives considered",
        "",
        "| chart | verdict | reason |",
        "|---|---|---|",
    ]
    for alt in rec["alternatives"]:
        lines.append(f"| {alt['chart']} | {alt['verdict']} | {alt['reason']} |")
    lines += ["", "## Columns", "",
              "| column | kind | role | missing | unique | summary |",
              "|---|---|---|---|---|---|"]
    for c in profile["columns"]:
        if c["kind"] == "date":
            summary = f"{c.get('min')} .. {c.get('max')}"
        elif c.get("role") in ("numeric",) or c["kind"] in ("int", "float"):
            summary = (f"median {C.format_number(c.get('median'))}, "
                       f"range {C.format_number(c.get('min'))}..{C.format_number(c.get('max'))}") \
                if "median" in c else ""
        else:
            top = ", ".join(f"{k} ({n})" for k, n in c.get("top", [])[:3])
            summary = top
        lines.append(f"| {c['name']} | {c['kind']} | {c['role']} | {c['missing']} | "
                     f"{c['unique']} | {summary} |")
    if profile["warnings"]:
        lines += ["", "## Warnings", ""] + [f"- {w}" for w in profile["warnings"]]
    if profile["assumptions"]:
        lines += ["", "## Assumptions", ""] + [f"- {s}" for s in profile["assumptions"]]
    lines += ["", "## Cleaning rules", ""]
    for r in clean["rules"]:
        lines.append(f"- **{r['id']}** {r['rule']} -> {r['action']} "
                     f"({r['rows_affected']} row(s))")
    lines.append("")
    return "\n".join(lines)


def print_summary(profile: Dict[str, Any], clean: Dict[str, Any], out: Path, quiet: bool) -> None:
    rec = profile["recommendation"]
    summary = {
        "case_id": profile["case_id"],
        "chart": rec["chart"],
        "intent": profile["task"]["intent"],
        "fields": rec["fields"],
        "rows_used": profile["analysis"]["n_rows_used"],
        "rows_in": profile["analysis"]["n_rows_in"],
        "warnings": profile["warnings"],
        "outputs": [str(out / "profile.json"), str(out / "cleaning_log.json"),
                    str(out / "analysis_data.csv"), str(out / "explore_summary.md")],
    }
    if not quiet:
        print(f"[explore] {profile['input']['n_rows']} rows x {profile['input']['n_cols']} cols "
              f"-> {summary['rows_used']} usable rows")
        print(f"[explore] intent={summary['intent']} chart={rec['chart']} "
              f"fields={json.dumps(rec['fields'], ensure_ascii=False)}")
        for w in profile["warnings"]:
            print(f"[explore] WARN {w}")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except C.SkillError as exc:
        C.setup_stdout()
        print(f"[explore] ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    except BrokenPipeError:
        sys.exit(0)
