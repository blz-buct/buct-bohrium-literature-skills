#!/usr/bin/env python3
"""Declared, reproducible scientific figures with an element-level audit map.

Input is local CSV/TSV or read-only SQLite. No network access and no implicit
imputation, de-duplication, sorting, log conversion, or category truncation.
"""
from __future__ import annotations

import argparse
import copy
import csv
import datetime as dt
import hashlib
import json
import logging
import math
import re
import shutil
import sqlite3
import sys
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ft2font import FT2Font
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
import numpy as np
import pandas as pd
from scipy import stats

VERSION = "1.0.0"
DEFAULT_COLORS = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#000000"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "<", ">", "h", "p", "*"]
LINESTYLES = ["-", "--", ":", "-."]


class VizError(ValueError):
    """An honest, user-actionable specification or data failure."""


def js(value):
    if value is None or value is pd.NA:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if not math.isfinite(float(value)) else float(value)
    if isinstance(value, (pd.Timestamp, dt.datetime, dt.date)):
        return pd.Timestamp(value).isoformat()
    if isinstance(value, np.ndarray):
        return [js(v) for v in value.tolist()]
    if isinstance(value, (list, tuple)):
        return [js(v) for v in value]
    if isinstance(value, dict):
        return {str(k): js(v) for k, v in value.items()}
    return value


def dump_json(path, obj):
    Path(path).write_text(json.dumps(js(obj), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def numeric(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise VizError(f"{name} must be a finite number")
    return float(value)


def safe_identifier(name):
    if not isinstance(name, str) or not name or "\x00" in name:
        raise VizError("SQLite table name must be a nonempty identifier")
    return '"' + name.replace('"', '""') + '"'


def read_sqlite(path, source):
    query = source.get("query")
    table = source.get("table")
    if query is None:
        if not table:
            raise VizError("SQLite source requires a read-only SELECT query or table")
        if source.get("operation", "select") == "schema":
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
                raise VizError("Schema inspection accepts a simple SQLite table identifier")
            query = f"PRAGMA table_info({safe_identifier(table)})"
        else:
            query = f"SELECT * FROM {safe_identifier(table)}"
    if not isinstance(query, str) or not query.strip():
        raise VizError("SQLite query must be nonempty text")
    q = query.strip()
    if q.endswith(";"):
        q = q[:-1].rstrip()
    if ";" in q or "\x00" in q:
        raise VizError("Exactly one SQLite SELECT/schema statement is allowed")
    if "--" in q or "/*" in q:
        raise VizError("SQL comments are not accepted; provide an explicit SELECT")
    is_schema = bool(re.fullmatch(r"PRAGMA\s+(?:main\.)?(?:table_info|table_xinfo)\s*\([^)]*\)", q, re.I))
    if not re.match(r"^(?:SELECT|WITH)\b", q, re.I) and not is_schema:
        raise VizError("SQLite is restricted to SELECT/WITH SELECT or table schema inspection")
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        connection.execute("PRAGMA query_only=ON")
        connection.enable_load_extension(False)
        forbidden = {
            sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
            sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_ALTER_TABLE,
            sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_CREATE_TABLE,
            sqlite3.SQLITE_CREATE_TEMP_INDEX, sqlite3.SQLITE_CREATE_TEMP_TABLE,
            sqlite3.SQLITE_CREATE_TEMP_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_VIEW,
            sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_VIEW,
            sqlite3.SQLITE_DROP_INDEX, sqlite3.SQLITE_DROP_TABLE,
            sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_DROP_VIEW,
            sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_SAVEPOINT,
        }
        def authorize(action, arg1, arg2, database, trigger):
            return sqlite3.SQLITE_DENY if action in forbidden else sqlite3.SQLITE_OK
        connection.set_authorizer(authorize)
        frame = pd.read_sql_query(q, connection)
    except Exception as exc:
        raise VizError(f"Read-only SQLite query failed: {exc}") from exc
    finally:
        connection.close()
    return frame, q


def read_sources(spec, spec_dir):
    sources = spec.get("sources")
    if not isinstance(sources, dict) or not sources:
        raise VizError("sources must be a nonempty object")
    loaded = {}
    for name, source in sources.items():
        if not isinstance(source, dict) or not isinstance(source.get("path"), str):
            raise VizError(f"Source {name!r} requires a local path")
        raw_path = source["path"]
        if re.match(r"^[a-z]+://", raw_path, re.I) or raw_path.startswith("file:"):
            raise VizError("Remote/URI inputs are forbidden; use an authorized local file")
        path = Path(raw_path)
        if not path.is_absolute():
            path = spec_dir / path
        path = path.resolve()
        if not path.is_file():
            raise VizError(f"Input does not exist or is not a file: {raw_path}")
        fmt = source.get("format") or path.suffix.lower().lstrip(".")
        fmt = {"db": "sqlite", "sqlite3": "sqlite", "txt": "csv"}.get(fmt, fmt)
        if fmt not in {"csv", "tsv", "sqlite"}:
            raise VizError(f"Unsupported source format {fmt!r}; only CSV/TSV/SQLite are allowed")
        if fmt == "sqlite":
            frame, query = read_sqlite(path, source)
        else:
            delimiter = "\t" if fmt == "tsv" else ","
            try:
                frame = pd.read_csv(path, sep=delimiter, encoding=source.get("encoding", "utf-8-sig"))
            except Exception as exc:
                raise VizError(f"Could not read {raw_path}: {exc}") from exc
            query = None
        if frame.columns.has_duplicates:
            raise VizError(f"Source {name!r} has duplicate column names")
        quality = {"initial_rows": int(len(frame))}
        policy = spec.get("data_policy", {})
        duplicate_policy = policy.get("duplicates", "fail")
        if duplicate_policy not in {"keep", "fail", "exclude_exact"}:
            raise VizError("data_policy.duplicates must be keep, fail, or exclude_exact")
        work = frame.copy()
        work.insert(0, "__source_row__", np.arange(len(work), dtype=int))
        duplicated = frame.duplicated(keep="first")
        quality.update({"duplicate_policy": duplicate_policy, "exact_duplicate_rows": int(duplicated.sum())})
        if duplicate_policy == "fail" and duplicated.any():
            rows = (np.flatnonzero(duplicated.to_numpy())).tolist()[:20]
            raise VizError(f"Exact duplicate rows found in {name}; zero-based later-row indices include {rows}. Declare keep or exclude_exact explicitly.")
        if duplicate_policy == "exclude_exact":
            work = work.loc[~duplicated].copy()
        quality["rows_after_duplicate_policy"] = int(len(work))
        loaded[name] = {"data": work, "raw": frame, "path": path, "sha256": sha256(path), "format": fmt, "query": query, "quality": quality}
    return loaded


def require_fields(spec):
    fields = spec.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise VizError("fields must declare every plotted field, role, type and unit (or unitless)")
    for name, declaration in fields.items():
        if not isinstance(declaration, dict):
            raise VizError(f"Field {name} lacks a declaration")
        if declaration.get("role") not in {"continuous", "category", "datetime", "sequence", "identifier"}:
            raise VizError(f"Field {name} has invalid/missing role")
        if "unit" not in declaration:
            raise VizError(f"Field {name} must declare unit; use an empty string for unitless")
    return fields


def required_for_figure(figure):
    names = []
    for key in ("x", "y", "group", "facet"):
        if figure.get(key):
            names.append(figure[key])
    for name in figure.get("fields", []):
        names.append(name)
    for rule in figure.get("filters", []):
        names.append(rule.get("field"))
    return list(dict.fromkeys(n for n in names if n))


def convert_columns(frame, names, fields):
    out = frame.copy()
    for name in names:
        if name not in fields:
            raise VizError(f"Field {name!r} is used but undeclared")
        if name not in out.columns:
            raise VizError(f"Field {name!r} is absent from the source")
        declaration = fields[name]
        kind = declaration.get("role")
        if kind in {"continuous", "sequence"}:
            try:
                out[name] = pd.to_numeric(out[name], errors="raise")
            except Exception as exc:
                raise VizError(f"Field {name} is declared numeric but contains invalid values: {exc}") from exc
        elif kind == "datetime":
            if pd.api.types.is_datetime64_any_dtype(out[name]):
                continue
            try:
                out[name] = pd.to_datetime(out[name], format=declaration.get("datetime_format"), errors="raise")
            except Exception as exc:
                raise VizError(f"Datetime parsing failed for {name}; declare datetime_format if needed: {exc}") from exc
        elif kind in {"category", "identifier"}:
            out[name] = out[name].map(lambda v: v if pd.isna(v) else str(v))
    return out


def apply_filters(frame, filters):
    out = frame
    records = []
    for rule in filters:
        field = rule.get("field")
        op = rule.get("op")
        before = len(out)
        values = rule.get("values", rule.get("value"))
        series = out[field]
        if op in {"eq", "ne", "gt", "ge", "lt", "le"}:
            if "value" not in rule:
                raise VizError(f"Filter {op} on {field} requires value")
            value = rule["value"]
            operations = {"eq": series == value, "ne": series != value, "gt": series > value,
                          "ge": series >= value, "lt": series < value, "le": series <= value}
            mask = operations[op]
        elif op == "in":
            if not isinstance(values, list):
                raise VizError(f"Filter in on {field} requires a values list")
            mask = series.isin(values)
        elif op == "between":
            if not isinstance(values, list) or len(values) != 2:
                raise VizError(f"Filter between on {field} requires [lower, upper]")
            mask = series.between(values[0], values[1], inclusive=rule.get("inclusive", "both"))
        elif op in {"is_null", "not_null"}:
            mask = series.isna() if op == "is_null" else series.notna()
        else:
            raise VizError(f"Unsupported filter operation {op!r}")
        mask = mask.fillna(False)
        out = out.loc[mask].copy()
        records.append({"rule": rule, "before": before, "after": int(len(out)), "excluded": int(before - len(out))})
    return out, records


def prepare_figure(spec, figure, loaded, fields):
    source_name = figure.get("source", next(iter(loaded)))
    if source_name not in loaded:
        raise VizError(f"Figure {figure.get('id')} refers to unknown source {source_name}")
    names = required_for_figure(figure)
    work = convert_columns(loaded[source_name]["data"], names, fields)
    work, filter_records = apply_filters(work, figure.get("filters", []))
    missing_counts = {name: int(work[name].isna().sum()) for name in names}
    missing_policy = figure.get("missing", spec.get("data_policy", {}).get("missing", "fail"))
    if missing_policy not in {"fail", "exclude"}:
        raise VizError("missing policy must be explicit fail or exclude; imputation/zero filling is not supported")
    bad = work[names].isna().any(axis=1) if names else pd.Series(False, index=work.index)
    if missing_policy == "fail" and bad.any():
        raise VizError(f"Figure {figure.get('id')} has missing required values {missing_counts}; declare exclude or correct the source")
    before = len(work)
    work = work.loc[~bad].copy() if missing_policy == "exclude" else work
    numeric_required = [n for n in names if fields[n]["role"] in {"continuous", "sequence"}]
    for n in numeric_required:
        infinite = np.isinf(work[n].to_numpy(dtype=float, na_value=np.nan))
        if infinite.any():
            rows = work.loc[infinite, "__source_row__"].tolist()[:20]
            raise VizError(f"Infinite values in {n}, source rows {rows}; no implicit clipping/removal is allowed")
    quality = {"source": source_name, "source_rows_after_duplicate_policy": int(len(loaded[source_name]["data"])),
               "rows_before_figure_filters_and_missing": int(len(loaded[source_name]["data"])), "filters": filter_records,
               "missing_policy": missing_policy, "missing_required_values": missing_counts,
               "rows_excluded_for_missing": int(before - len(work)), "plotted_rows": int(len(work))}
    return source_name, work, quality


def categories(frame, field, figure, cap, role_name):
    if field is None:
        return []
    values = list(dict.fromkeys(frame[field].tolist()))
    order = figure.get("category_orders", {}).get(field)
    if order is not None:
        if not isinstance(order, list) or len(order) != len(set(order)) or set(order) != set(values):
            raise VizError(f"category_orders[{field!r}] must list every observed category exactly once; no implicit category dropping")
        values = order
    if len(values) > cap:
        raise VizError(f"{len(values)} {role_name} categories exceed declared max_categories={cap}; use a declared filter or facet, never silent truncation")
    return values


def panel_label(index):
    label = ""
    n = index
    while True:
        label = chr(97 + n % 26) + label
        n = n // 26 - 1
        if n < 0:
            return label


def finite_lim(values, pad=0.05):
    values = np.asarray(values, dtype=float)
    lo, hi = float(np.nanmin(values)), float(np.nanmax(values))
    if lo == hi:
        delta = max(abs(lo) * 0.05, 0.5)
        return lo - delta, hi + delta
    delta = (hi - lo) * pad
    return lo - delta, hi + delta


def color_info(spec):
    palette = spec.get("palette")
    if not isinstance(palette, dict) or not isinstance(palette.get("colors"), list) or not palette["colors"]:
        raise VizError("palette must explicitly declare a name and a list of color-blind-safe hex colors")
    colors = palette["colors"]
    for color in colors:
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            raise VizError("Palette colors must be #RRGGBB values")
    if palette.get("name") == "Okabe-Ito" and [c.upper() for c in colors[:7]] != DEFAULT_COLORS:
        raise VizError("Okabe-Ito palette must retain the canonical first seven colors")
    return palette


def export_settings(spec, figure):
    base = dict(spec.get("export", {}))
    base.update(figure.get("export", {}))
    width = numeric(base.get("width_mm"), "export.width_mm")
    height = numeric(base.get("height_mm"), "export.height_mm")
    dpi = numeric(base.get("dpi"), "export.dpi")
    if not 40 <= width <= 500 or not 35 <= height <= 500:
        raise VizError("Physical figure size must be within 40–500 mm width and 35–500 mm height")
    if dpi < 300:
        raise VizError("PNG export requires dpi >= 300")
    return {"width_mm": width, "height_mm": height, "dpi": int(dpi) if dpi.is_integer() else dpi}


def axis_label(name, fields, figure, axis):
    custom = figure.get(f"{axis}_label")
    declaration = fields[name]
    label = custom if custom is not None else declaration.get("label", name)
    unit = declaration.get("unit", "")
    return f"{label} ({unit})" if unit else str(label)


def assert_log_values(frame, names, scales):
    for name, scale in zip(names, scales):
        if scale == "log":
            vals = frame[name].to_numpy(dtype=float)
            if np.any(vals <= 0):
                rows = frame.loc[vals <= 0, "__source_row__"].tolist()[:20]
                raise VizError(f"Log axis for {name} requires strictly positive values; source rows {rows} violate this. No silent filtering was performed.")
        elif scale != "linear":
            raise VizError("Axis scale must be linear or log and explicitly declared")


def error_summary(values, error):
    values = np.asarray(values, dtype=float)
    n = len(values)
    center = float(np.mean(values)) if n else None
    if n == 0:
        return {"center": None, "n": 0, "sd": None, "sem": None, "low": None, "high": None}
    sd = float(np.std(values, ddof=1)) if n >= 2 else None
    sem = sd / math.sqrt(n) if sd is not None else None
    kind = error["kind"]
    low = high = None
    if kind in {"sd", "sem"} and n >= 2:
        amount = sd if kind == "sd" else sem
        low, high = center - amount, center + amount
    elif kind == "ci95" and n >= 2:
        half = float(stats.t.ppf(0.975, n - 1)) * sem
        low, high = center - half, center + half
    return {"center": center, "n": n, "sd": sd, "sem": sem, "low": low, "high": high}


def validate_error(figure):
    error = figure.get("error")
    if not isinstance(error, dict) or error.get("kind") not in {"none", "sd", "sem", "ci95"}:
        raise VizError("grouped_bar requires error.kind = none, sd, sem, or ci95 (CI is two-sided 95% t interval)")
    if error.get("ddof", 1) != 1:
        raise VizError("This implementation uses sample SD/SEM with ddof=1; declare that semantics")
    error = dict(error)
    error["ddof"] = 1
    return error


def style_for(index, colors):
    return {"color": colors[index % len(colors)], "marker": MARKERS[index % len(MARKERS)],
            "linestyle": LINESTYLES[index % len(LINESTYLES)]}


def data_number(value, declaration):
    if declaration["role"] == "datetime":
        return float(mdates.date2num(pd.Timestamp(value).to_pydatetime()))
    return float(value)


def project(value, limits, scale):
    value = float(value)
    lo, hi = map(float, limits)
    if scale == "log":
        value, lo, hi = math.log10(value), math.log10(lo), math.log10(hi)
    return (value - lo) / (hi - lo)


def svg_point(x, y, panel):
    left, top, right, bottom = panel["axes_bbox_svg"]
    xp = project(x, panel["x"]["limits"], panel["x"]["scale"])
    yp = project(y, panel["y"]["limits"], panel["y"]["scale"])
    return [left + xp * (right - left), bottom - yp * (bottom - top)]


def set_path_gid(obj, gid):
    obj.set_gid(gid)


def comparison_statistics(work, figure, xcats, gvals):
    comparisons = figure.get("significance", [])
    if not comparisons:
        return []
    if not isinstance(comparisons, list):
        raise VizError("significance must be a list of declared pairwise tests")
    results = []
    for item in comparisons:
        pair = item.get("groups")
        test = item.get("test", "welch_ttest")
        alternative = item.get("alternative", "two-sided")
        if not isinstance(pair, list) or len(pair) != 2:
            raise VizError("Each significance comparison requires exactly two categories in groups")
        if test not in {"welch_ttest", "mannwhitney"} or alternative not in {"two-sided", "less", "greater"}:
            raise VizError("Unsupported significance test/alternative")
        if figure.get("group") is None:
            subset_a = work.loc[work[figure["x"]] == pair[0], figure["y"]].to_numpy(float)
            subset_b = work.loc[work[figure["x"]] == pair[1], figure["y"]].to_numpy(float)
        else:
            if pair[0] not in gvals or pair[1] not in gvals:
                raise VizError("With a group field, significance.groups refers to series within the same x category; also set x_category")
            xc = item.get("x_category")
            if xc not in xcats:
                raise VizError("Grouped significance requires valid x_category")
            sub = work.loc[work[figure["x"]] == xc]
            subset_a = sub.loc[sub[figure["group"]] == pair[0], figure["y"]].to_numpy(float)
            subset_b = sub.loc[sub[figure["group"]] == pair[1], figure["y"]].to_numpy(float)
        warning = None
        if len(subset_a) < 2 or len(subset_b) < 2:
            statistic = pvalue = None
            warning = "Significance not estimable with fewer than two observations in a compared group"
        elif test == "welch_ttest":
            result = stats.ttest_ind(subset_a, subset_b, equal_var=False, alternative=alternative)
            statistic, pvalue = float(result.statistic), float(result.pvalue)
        else:
            result = stats.mannwhitneyu(subset_a, subset_b, alternative=alternative)
            statistic, pvalue = float(result.statistic), float(result.pvalue)
        results.append({"groups": pair, "x_category": item.get("x_category"), "test": test, "alternative": alternative,
                        "n": [len(subset_a), len(subset_b)], "statistic": js(statistic), "p_value": js(pvalue),
                        "p_adjusted": js(pvalue), "warning": warning})
    method = figure.get("p_adjust", "none")
    if method not in {"none", "holm"}:
        raise VizError("p_adjust must be none or holm")
    if method == "holm":
        valid = [(i, r["p_value"]) for i, r in enumerate(results) if r["p_value"] is not None]
        ordered = sorted(valid, key=lambda z: z[1])
        running = 0.0
        for rank, (idx, pval) in enumerate(ordered):
            adjusted = min(1.0, (len(valid) - rank) * pval)
            running = max(running, adjusted)
            results[idx]["p_adjusted"] = running
    return results


def draw_figure(spec, figure, loaded, fields, index, warnings_out):
    kind = figure.get("type")
    supported = {"scatter", "line", "histogram", "box", "violin", "grouped_bar", "correlation_heatmap"}
    if kind not in supported:
        if kind == "pie":
            raise VizError("Pie charts for unordered categories are intentionally unsupported; use grouped_bar")
        raise VizError(f"Unsupported figure type {kind!r}; choose {sorted(supported)}")
    if "secondary_y" in figure:
        raise VizError("Dual-axis plots are not rendered by this minimal workflow; use facets. Any dual-axis request requires an explicit scientific reason and a separate reviewed implementation.")
    if figure.get("significance") and kind != "grouped_bar":
        raise VizError("Significance annotations are implemented for grouped_bar only; do not silently drop declared tests on other figure types")
    allowed_keys = {"id", "type", "source", "title", "x", "y", "group", "facet", "fields", "filters", "missing",
                    "category_orders", "panel_labels", "x_label", "y_label", "x_scale", "y_scale", "export", "n_labels",
                    "line_order", "bins", "show_points", "quartile_method", "whis", "statistic", "error", "significance",
                    "p_adjust", "method", "color_limits", "colormap", "min_periods", "scale_bar", "secondary_y"}
    unknown = sorted(set(figure) - allowed_keys)
    if unknown:
        raise VizError(f"Unsupported/undeclared figure specification keys {unknown}; refusing to ignore a requested transformation")
    fid = figure.get("id") or f"figure_{index + 1:02d}"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", fid):
        raise VizError("Figure id may contain only letters, digits, underscore and hyphen")
    source_name, work, quality = prepare_figure(spec, figure, loaded, fields)
    palette = color_info(spec)
    cap = int(spec.get("data_policy", {}).get("max_categories", 12))
    max_facets = int(spec.get("data_policy", {}).get("max_facets", 6))
    group_field = figure.get("group")
    facet_field = figure.get("facet")
    gvals = categories(work, group_field, figure, cap, "group") if group_field else ["__all__"]
    facets = categories(work, facet_field, figure, max_facets, "facet") if facet_field else ["__all__"]
    if not work.empty and not facets:
        raise VizError("No facet values available")
    xcats = categories(work, figure.get("x"), figure, cap, "x-axis") if kind in {"box", "violin", "grouped_bar"} else []
    if not xcats and kind in {"box", "violin", "grouped_bar"}:
        raise VizError(f"{kind} requires a declared categorical x field")
    if kind == "line" and fields[figure["x"]]["role"] not in {"datetime", "sequence", "continuous"}:
        raise VizError("line requires a real datetime or ordered numeric/sequence x; unordered categories must not be connected")
    if kind == "correlation_heatmap":
        correlation_fields = figure.get("fields")
        if not isinstance(correlation_fields, list) or len(correlation_fields) < 2 or len(set(correlation_fields)) != len(correlation_fields):
            raise VizError("correlation_heatmap requires at least two distinct fields")
        if any(fields[n]["role"] != "continuous" for n in correlation_fields):
            raise VizError("Correlation fields must be declared continuous")
        if group_field or facet_field:
            raise VizError("This minimal heatmap uses one pairwise-complete matrix; split groups into separate declared figures")
    xscale = figure.get("x_scale", "linear")
    yscale = figure.get("y_scale", "linear")
    if kind in {"scatter", "line", "box", "violin"}:
        names = [figure["x"], figure["y"]]
        assert_log_values(work, names, [xscale, yscale])
    if kind == "grouped_bar" and (xscale != "linear" or yscale != "linear"):
        raise VizError("Bar charts require linear axes and a zero baseline; use points for ratio/log comparisons")
    error = validate_error(figure) if kind == "grouped_bar" else {"kind": "none", "ddof": 1}
    if kind == "grouped_bar" and figure.get("statistic", "mean") not in {"mean", "raw"}:
        raise VizError("grouped_bar statistic must be mean or raw")
    if kind == "grouped_bar" and figure.get("statistic", "mean") == "raw" and group_field:
        raise VizError("Raw grouped bars are ambiguous with a group field; use scatter or declare mean with error semantics")
    settings = export_settings(spec, figure)
    if settings["width_mm"] / max(1, len(facets)) < 42:
        warnings_out.append({"figure_id": fid, "code": "narrow_panels", "message": "Panel width is below 42 mm; labels may require a wider export or fewer facets"})
    if len(gvals) > len(palette["colors"]):
        warnings_out.append({"figure_id": fid, "code": "palette_reused", "message": "Colors repeat beyond the declared palette; marker/line style remains distinct but consider facets"})
    # Scientific style must come from this specification, never from whatever a
    # previous notebook/test/framework happened to leave in global rcParams.
    plt.rcdefaults()
    fig, axes = plt.subplots(1, len(facets), figsize=(settings["width_mm"] / 25.4, settings["height_mm"] / 25.4),
                             dpi=100, squeeze=False, layout="constrained")
    font = spec.get("font", {})
    family = font.get("family", ["DejaVu Sans"])
    if isinstance(family, str):
        family = [family]
    size = numeric(font.get("size_pt", 8), "font.size_pt")
    if size < 6:
        raise VizError("font.size_pt below 6 is not publication-readable")
    # Missing fonts/glyphs are audited explicitly below; avoid thousands of
    # repetitive backend findfont messages obscuring that actionable warning.
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    plt.rcParams.update({"font.family": family, "font.size": size, "axes.linewidth": 0.7,
                         "svg.fonttype": "none", "svg.hashsalt": "declared-scientific-visualization-v1",
                         "pdf.fonttype": 42, "ps.fonttype": 42,
                         "axes.unicode_minus": False})
    if figure.get("title"):
        fig.suptitle(figure["title"])
    mapping = {"id": fid, "type": kind, "title": figure.get("title", ""), "source": {"name": source_name,
               "path": None, "sha256": loaded[source_name]["sha256"]}, "export": settings, "quality": quality,
               "data_policy": {"duplicates": spec.get("data_policy", {}).get("duplicates", "fail"),
                               "missing": quality["missing_policy"], "filters": figure.get("filters", [])},
               "font": {"family": family, "size_pt": size}, "panels": [], "series": [], "warnings": []}
    if kind in {"scatter", "line", "histogram", "box", "violin", "grouped_bar"}:
        for gi, value in enumerate(gvals):
            style = style_for(gi, palette["colors"])
            mapping["series"].append({"index": gi, "value": None if value == "__all__" else js(value),
                                      "label": "All observations" if value == "__all__" else str(value), **style})
    primitives = []
    panel_contexts = []
    for pi, facet in enumerate(facets):
        ax = axes[0][pi]
        sub = work if facet == "__all__" else work.loc[work[facet_field] == facet].copy()
        plabel = figure.get("panel_labels", [panel_label(i) for i in range(len(facets))])[pi]
        ax.text(-0.12, 1.03, plabel, transform=ax.transAxes, fontweight="bold", va="top", ha="left")
        if facet != "__all__":
            ax.set_title(f"{facet_field} = {facet}", fontsize=size)
        panel = {"index": pi, "label": plabel, "facet": None if facet == "__all__" else {"field": facet_field, "value": js(facet)},
                 "rows": int(len(sub)), "x": {"scale": xscale}, "y": {"scale": yscale}, "elements": {}}
        if kind != "correlation_heatmap":
            xfield, yfield = figure.get("x"), figure.get("y")
            panel["x"].update({"field": xfield, "label": axis_label(xfield, fields, figure, "x"), "unit": fields[xfield]["unit"],
                               "role": fields[xfield]["role"]})
            if yfield is not None:
                panel["y"].update({"field": yfield, "label": axis_label(yfield, fields, figure, "y"), "unit": fields[yfield]["unit"],
                                   "role": fields[yfield]["role"]})
                ax.set_ylabel(panel["y"]["label"])
            ax.set_xlabel(panel["x"]["label"])
        ax.grid(True, color="#D9D9D9", linewidth=0.45, alpha=0.75, zorder=0)
        ax.set_axisbelow(True)
        if kind in {"scatter", "line"}:
            panel["y"]["field"] = figure["y"]
            points_map = []
            line_map = []
            for gi, gv in enumerate(gvals):
                series = sub if gv == "__all__" else sub.loc[sub[group_field] == gv].copy()
                if kind == "line":
                    order = figure.get("line_order", "input")
                    if order == "sort_x":
                        series = series.sort_values(figure["x"], kind="stable")
                    elif order != "input":
                        raise VizError("line_order must be explicit input or sort_x")
                    x_numeric = [data_number(v, fields[figure["x"]]) for v in series[figure["x"]]]
                    if order == "input" and any(x_numeric[i] > x_numeric[i + 1] for i in range(len(x_numeric) - 1)):
                        raise VizError("line input x is not monotonic; declare line_order=sort_x to declare stable sorting")
                if series.empty:
                    warnings_out.append({"figure_id": fid, "code": "empty_series", "message": f"Panel {plabel}, series {gv}: no observations"})
                    continue
                xnums = np.array([data_number(v, fields[figure["x"]]) for v in series[figure["x"]]], dtype=float)
                ynums = series[figure["y"]].to_numpy(float)
                style = style_for(gi, palette["colors"])
                label = f"{mapping['series'][gi]['label']} (n={len(series)})"
                if kind == "line":
                    lid = f"{fid}:p{pi:03d}:line:s{gi:03d}"
                    line = ax.plot(xnums, ynums, linestyle=style["linestyle"], marker=None, color=style["color"], linewidth=1.35, label=label)[0]
                    set_path_gid(line, lid)
                    line_map.append({"id": lid, "series": gi, "source_rows": series["__source_row__"].astype(int).tolist()})
                else:
                    label = f"{label}"
                gid = f"{fid}:p{pi:03d}:points:s{gi:03d}"
                collection = ax.scatter(xnums, ynums, s=24, marker=style["marker"], facecolor=style["color"],
                                        edgecolor="black", linewidth=0.35, alpha=0.88, label=label if kind == "scatter" else None, zorder=3)
                set_path_gid(collection, gid)
                for row, xv, yv, xp, yp in zip(series["__source_row__"], series[figure["x"]], series[figure["y"]], xnums, ynums):
                    points_map.append({"series": gi, "collection_id": gid, "source_row": int(row), "x": js(xv), "y": js(yv),
                                       "x_plot": float(xp), "y_plot": float(yp), "x_svg": None, "y_svg": None})
            panel["elements"]["points"] = points_map
            if line_map:
                panel["elements"]["lines"] = line_map
            if group_field:
                ax.legend(frameon=False, fontsize=max(6, size - 0.5), loc="best")
            else:
                ax.text(0.99, 0.02, f"n={len(sub)}", transform=ax.transAxes, ha="right", va="bottom", fontsize=max(6, size - 0.5))
            if xscale == "log":
                ax.set_xscale("log")
            if yscale == "log":
                ax.set_yscale("log")
        elif kind == "histogram":
            count_label = str(figure.get("y_label", "Count"))
            if "(observations)" not in count_label:
                count_label += " (observations)"
            panel["y"] = {"field": "count", "label": count_label, "unit": "observations", "scale": "linear", "role": "count"}
            ax.set_ylabel(panel["y"]["label"])
            xfield = figure["x"]
            vals_all = sub[xfield].to_numpy(float)
            if not len(vals_all):
                raise VizError("Histogram has no positive-length input")
            binspec = figure.get("bins")
            if not isinstance(binspec, dict):
                raise VizError("histogram requires explicit bins: edges=[...] or count=N with optional range")
            if "edges" in binspec:
                edges = np.asarray(binspec["edges"], dtype=float)
                if len(edges) < 2 or not np.all(np.diff(edges) > 0):
                    raise VizError("Histogram edges must be strictly increasing")
            else:
                count = binspec.get("count")
                if not isinstance(count, int) or count < 1:
                    raise VizError("Histogram bins.count must be a positive integer")
                limits = binspec.get("range")
                if limits is not None and (not isinstance(limits, list) or len(limits) != 2 or not limits[0] < limits[1]):
                    raise VizError("Histogram bins.range must be [lower, upper]")
                edges = np.histogram_bin_edges(vals_all, bins=count, range=limits)
            hist_map = []
            for gi, gv in enumerate(gvals):
                series = sub if gv == "__all__" else sub.loc[sub[group_field] == gv]
                vals = series[xfield].to_numpy(float)
                counts, edges = np.histogram(vals, bins=edges)
                style = style_for(gi, palette["colors"])
                bars = ax.bar(edges[:-1], counts, width=np.diff(edges), align="edge", edgecolor=style["color"],
                              facecolor=style["color"] if not group_field else "none", linewidth=1.1,
                              alpha=0.65, label=f"{mapping['series'][gi]['label']} (n={len(vals)})")
                for bi, (patch, count) in enumerate(zip(bars.patches, counts)):
                    gid = f"{fid}:p{pi:03d}:hist:s{gi:03d}:b{bi:03d}"
                    set_path_gid(patch, gid)
                    hist_map.append({"id": gid, "series": gi, "bin": bi, "left": float(edges[bi]), "right": float(edges[bi + 1]),
                                     "count": int(count), "n": int(len(vals)), "included_source_rows": series.loc[(series[xfield] >= edges[bi]) & ((series[xfield] < edges[bi + 1]) if bi + 2 < len(edges) else (series[xfield] <= edges[bi + 1])), "__source_row__"].astype(int).tolist()})
                outside = int(np.sum((vals < edges[0]) | (vals > edges[-1])))
                if outside:
                    warnings_out.append({"figure_id": fid, "code": "bins_outside", "message": f"{outside} values lie outside histogram edges and are not counted"})
            panel["elements"]["histogram"] = hist_map
            panel["bins"] = {"edges": edges.tolist(), "convention": "left-closed/right-open; final bin right-closed"}
            ax.set_ylim(bottom=0)
            if group_field:
                ax.legend(frameon=False, fontsize=max(6, size - 0.5))
            else:
                ax.text(0.99, 0.96, f"n={len(sub)}", transform=ax.transAxes, ha="right", va="top")
        elif kind in {"box", "violin"}:
            show_points = bool(figure.get("show_points", True))
            box_map, point_map = [], []
            width = 0.8 / len(gvals)
            for xi, xc in enumerate(xcats):
                for gi, gv in enumerate(gvals):
                    selection = sub.loc[sub[figure["x"]] == xc]
                    if gv != "__all__":
                        selection = selection.loc[selection[group_field] == gv]
                    vals = selection[figure["y"]].to_numpy(float)
                    pos = xi - 0.4 + width * (gi + 0.5)
                    style = style_for(gi, palette["colors"])
                    if len(vals) < 2 and kind == "violin":
                        warnings_out.append({"figure_id": fid, "code": "insufficient_violin", "message": f"{xc}/{gv}: n<2; violin density omitted, raw data retained"})
                    if kind == "violin" and len(vals) >= 2 and np.ptp(vals) > 0:
                        body = ax.violinplot(vals, positions=[pos], widths=width * 0.9, showextrema=False)
                        body["bodies"][0].set_facecolor(style["color"])
                        body["bodies"][0].set_edgecolor("black")
                        body["bodies"][0].set_alpha(0.45)
                        set_path_gid(body["bodies"][0], f"{fid}:p{pi:03d}:violin:x{xi:03d}:s{gi:03d}")
                    q1, median, q3 = np.percentile(vals, [25, 50, 75], method=figure.get("quartile_method", "linear")) if len(vals) else (None, None, None)
                    if kind == "box" and len(vals):
                        bp = ax.boxplot([vals], positions=[pos], widths=width * 0.9, patch_artist=True, showfliers=False,
                                        whis=numeric(figure.get("whis", 1.5), "whis"), boxprops={"facecolor": style["color"], "alpha": 0.4},
                                        medianprops={"color": "black", "linewidth": 1.2}, whiskerprops={"color": style["color"]},
                                        capprops={"color": style["color"]})
                        for component, objects in bp.items():
                            for oi, obj in enumerate(objects):
                                set_path_gid(obj, f"{fid}:p{pi:03d}:box:x{xi:03d}:s{gi:03d}:{component}:{oi}")
                    if show_points:
                        # Fixed, symmetric jitter is a display encoding only; source x/y values are unchanged.
                        offsets = np.zeros(len(vals)) if len(vals) < 2 else np.linspace(-0.12 * width, 0.12 * width, len(vals))
                        gid = f"{fid}:p{pi:03d}:boxpoints:x{xi:03d}:s{gi:03d}"
                        collection = ax.scatter(np.full(len(vals), pos) + offsets, vals, s=13, marker=style["marker"],
                                                facecolor=style["color"], edgecolor="black", linewidth=0.25, alpha=0.8, zorder=4)
                        set_path_gid(collection, gid)
                        for row, val, xp in zip(selection["__source_row__"], vals, np.full(len(vals), pos) + offsets):
                            point_map.append({"collection_id": gid, "source_row": int(row), "category": xc, "series": gi,
                                              "x_pos": float(xp), "y": float(val), "x_svg": None, "y_svg": None})
                    box_map.append({"category": xc, "series": gi, "x_pos": pos, "n": int(len(vals)),
                                    "source_rows": selection["__source_row__"].astype(int).tolist(),
                                    "q1": js(q1), "median": js(median), "q3": js(q3), "quartile_method": figure.get("quartile_method", "linear"),
                                    "min": js(np.min(vals)) if len(vals) else None, "max": js(np.max(vals)) if len(vals) else None})
                    if len(vals) < 3:
                        warnings_out.append({"figure_id": fid, "code": "small_sample", "message": f"{xc}/{gv}: n={len(vals)}; distributional summaries are fragile"})
            panel["elements"]["boxes"] = box_map
            panel["elements"]["points"] = point_map
            panel["whis"] = numeric(figure.get("whis", 1.5), "whis")
            ax.set_xticks(range(len(xcats)), xcats)
            ax.set_xlim(-0.6, len(xcats) - 0.4)
            if yscale == "log":
                ax.set_yscale("log")
            handles = [Line2D([0], [0], color=m["color"], marker=m["marker"], linestyle="None", label=m["label"]) for m in mapping["series"]]
            if group_field:
                ax.legend(handles=handles, frameon=False, fontsize=max(6, size - 0.5))
            ax.text(0.99, 0.98, "n: " + ", ".join(f"{b['category']}/{mapping['series'][b['series']]['label']}={b['n']}" for b in box_map),
                    transform=ax.transAxes, ha="right", va="top", fontsize=max(6, size - 1))
        elif kind == "grouped_bar":
            statistic = figure.get("statistic", "mean")
            bar_map = []
            width = 0.8 / len(gvals)
            for xi, xc in enumerate(xcats):
                for gi, gv in enumerate(gvals):
                    selection = sub.loc[sub[figure["x"]] == xc]
                    if gv != "__all__":
                        selection = selection.loc[selection[group_field] == gv]
                    vals = selection[figure["y"]].to_numpy(float)
                    style = style_for(gi, palette["colors"])
                    if statistic == "raw":
                        positions = np.linspace(xi - 0.35, xi + 0.35, len(vals)).tolist() if len(vals) else []
                        centers = vals.tolist()
                        summaries = [{"center": float(v), "n": 1, "sd": None, "sem": None, "low": None, "high": None} for v in vals]
                    else:
                        positions = [xi - 0.4 + width * (gi + 0.5)]
                        summaries = [error_summary(vals, error)]
                        centers = [summaries[0]["center"]]
                    for ri, (pos, center, summ) in enumerate(zip(positions, centers, summaries)):
                        if center is None:
                            warnings_out.append({"figure_id": fid, "code": "empty_group", "message": f"{xc}/{gv}: no observations; no bar drawn"})
                            continue
                        gid = f"{fid}:p{pi:03d}:bar:x{xi:03d}:s{gi:03d}:r{ri:03d}"
                        draw_width = (0.7 / max(1, len(vals))) if statistic == "raw" else width * 0.9
                        patch = ax.bar([pos], [center], width=draw_width, bottom=0, color=style["color"], edgecolor="black",
                                       linewidth=0.45, alpha=0.82, label=mapping["series"][gi]["label"] if xi == 0 and ri == 0 else None)[0]
                        set_path_gid(patch, gid)
                        eid = None
                        if summ["low"] is not None:
                            eid = gid + ":error"
                            error_line = ax.plot([pos, pos], [summ["low"], summ["high"]], color="black", linewidth=0.85, zorder=5)[0]
                            set_path_gid(error_line, eid)
                            capw = width * 0.23
                            for side, yy in (("low", summ["low"]), ("high", summ["high"])):
                                capline = ax.plot([pos - capw, pos + capw], [yy, yy], color="black", linewidth=0.85)[0]
                                set_path_gid(capline, eid + ":" + side)
                        elif error["kind"] != "none" and statistic == "mean":
                            warnings_out.append({"figure_id": fid, "code": "error_not_estimable", "message": f"{xc}/{gv}: n<2; {error['kind'].upper()} is not estimable and no zero-length substitute was drawn"})
                        ax.text(pos, max(0, center) + (summ["high"] - center if summ["high"] is not None and center >= 0 else 0),
                                f"n={summ['n']}", ha="center", va="bottom", fontsize=max(6, size - 1))
                        bar_map.append({"id": gid, "error_id": eid, "category": xc, "series": gi, "raw_index": ri, "x_pos": pos,
                                        "width": draw_width, "baseline": 0.0, "statistic": statistic, "value": js(center),
                                        "n": summ["n"], "sd": js(summ["sd"]), "sem": js(summ["sem"]),
                                        "error": {"kind": error["kind"], "ddof": 1, "low": js(summ["low"]), "high": js(summ["high"]),
                                                  "definition": "none" if error["kind"] == "none" else ("two-sided 95% Student-t confidence interval of the mean" if error["kind"] == "ci95" else ("sample standard deviation, ddof=1" if error["kind"] == "sd" else "standard error of the mean, SD/sqrt(n), ddof=1"))},
                                        "source_rows": selection["__source_row__"].astype(int).tolist() if statistic == "mean" else [int(selection["__source_row__"].iloc[ri])]})
            comparisons = comparison_statistics(sub, figure, xcats, gvals)
            panel["elements"]["bars"] = bar_map
            panel["elements"]["comparisons"] = comparisons
            panel["statistic"] = statistic
            panel["error"] = bar_map[0]["error"] if bar_map else {"kind": error["kind"], "ddof": 1}
            ax.set_xticks(range(len(xcats)), xcats)
            ax.set_xlim(-0.6, len(xcats) - 0.4)
            # Matplotlib bars autoscale from the declared zero baseline, including
            # negative means and asymmetric errors; never force a truncated axis.
            ax.margins(y=0.12)
            if group_field:
                ax.legend(frameon=False, fontsize=max(6, size - 0.5))
            # Brackets annotate actual tests and numeric adjusted p values, never invented stars.
            if comparisons:
                ymax = max([max(b["value"], b["error"]["high"] or b["value"]) for b in bar_map] + [1.0])
                for ci, comp in enumerate(comparisons):
                    if comp["p_adjusted"] is None:
                        warnings_out.append({"figure_id": fid, "code": "significance_not_estimable", "message": comp["warning"]})
                        continue
                    if group_field:
                        xc = comp["x_category"]
                        xi = xcats.index(xc)
                        x1 = xi - 0.4 + width * (gvals.index(comp["groups"][0]) + 0.5)
                        x2 = xi - 0.4 + width * (gvals.index(comp["groups"][1]) + 0.5)
                    else:
                        x1, x2 = xcats.index(comp["groups"][0]), xcats.index(comp["groups"][1])
                    y = ymax * (1.10 + ci * 0.09)
                    ax.plot([x1, x1, x2, x2], [y - ymax * 0.025, y, y, y - ymax * 0.025], color="black", linewidth=0.7, clip_on=False)
                    ax.text((x1 + x2) / 2, y, f"p={comp['p_adjusted']:.3g}", ha="center", va="bottom", fontsize=max(6, size - 1))
                ax.set_ylim(top=ymax * (1.25 + len(comparisons) * 0.09))
        elif kind == "correlation_heatmap":
            cfields = figure["fields"]
            method = figure.get("method", "pearson")
            if method not in {"pearson", "spearman"}:
                raise VizError("Correlation method must be pearson or spearman")
            matrix = sub[cfields].astype(float)
            corr = matrix.corr(method=method, min_periods=int(figure.get("min_periods", 2)))
            counts = matrix.notna().astype(int).T.dot(matrix.notna().astype(int))
            limits = figure.get("color_limits", [-1.0, 1.0])
            if not isinstance(limits, list) or len(limits) != 2 or not -1 <= limits[0] < limits[1] <= 1:
                raise VizError("Correlation color_limits must be increasing and within [-1,1]")
            cmap_name = figure.get("colormap", "viridis")
            try:
                cmap = matplotlib.colormaps[cmap_name]
            except KeyError as exc:
                raise VizError(f"Unknown colormap {cmap_name}") from exc
            cells = []
            positions = np.arange(len(cfields) + 1)
            for ri, rf in enumerate(cfields):
                for ci, cf in enumerate(cfields):
                    value = float(corr.iloc[ri, ci]) if pd.notna(corr.iloc[ri, ci]) else None
                    normalized = 0.0 if value is None else (value - limits[0]) / (limits[1] - limits[0])
                    if value is not None and not 0 <= normalized <= 1:
                        raise VizError("Correlation value outside declared color_limits; expand limits explicitly rather than clipping")
                    rgba = cmap(0.0 if value is None else normalized)
                    gid = f"{fid}:p{pi:03d}:corr:r{ri:03d}:c{ci:03d}"
                    patch = Rectangle((ci, len(cfields) - 1 - ri), 1, 1, facecolor=rgba, edgecolor="white", linewidth=0.5)
                    ax.add_patch(patch)
                    set_path_gid(patch, gid)
                    display = "NA" if value is None else f"{value:.3f}\nn={int(counts.iloc[ri, ci])}"
                    ax.text(ci + 0.5, len(cfields) - 1 - ri + 0.5, display, ha="center", va="center", fontsize=max(6, size - 0.5))
                    cells.append({"id": gid, "row": ri, "column": ci, "row_field": rf, "column_field": cf,
                                  "value": js(value), "n": int(counts.iloc[ri, ci]), "normalized": normalized,
                                  "fill_rgba": [float(v) for v in rgba]})
            ax.set_xlim(0, len(cfields)); ax.set_ylim(0, len(cfields)); ax.set_aspect("equal")
            labels = [fields[n].get("label", n) + (f" ({fields[n]['unit']})" if fields[n]["unit"] else "") for n in cfields]
            ax.set_xticks(np.arange(len(cfields)) + 0.5, labels, rotation=35, ha="right")
            ax.set_yticks(np.arange(len(cfields)) + 0.5, list(reversed(labels)))
            ax.grid(False)
            scalar = matplotlib.cm.ScalarMappable(norm=matplotlib.colors.Normalize(vmin=limits[0], vmax=limits[1]), cmap=cmap)
            colorbar = fig.colorbar(scalar, ax=ax, fraction=0.046, pad=0.04)
            colorbar.set_label(f"{method.capitalize()} correlation (unitless)")
            panel.update({"x": {"scale": "linear", "label": "", "unit": ""}, "y": {"scale": "linear", "label": "", "unit": ""},
                          "fields": cfields, "method": method, "min_periods": int(figure.get("min_periods", 2)),
                          "colorbar": {"limits": limits, "colormap": cmap_name, "label": f"{method.capitalize()} correlation (unitless)"},
                          "color_limits": limits})
            panel["elements"]["correlation_cells"] = cells
        scale_bar = figure.get("scale_bar")
        if scale_bar is not None:
            if kind not in {"scatter", "line"}:
                raise VizError("Scale bars are supported only for physical coordinate scatter/line plots")
            if not isinstance(scale_bar, dict) or not scale_bar.get("physical_meaning") or not scale_bar.get("justification"):
                raise VizError("scale_bar requires task-provided physical_meaning and justification; decorative scale bars are forbidden")
            if fields[figure["x"]]["unit"] != fields[figure["y"]]["unit"] or not fields[figure["x"]]["unit"]:
                raise VizError("Physical scale bar requires identical nonempty x/y units")
            if xscale != "linear" or yscale != "linear":
                raise VizError("Physical scale bar on a log axis is unsupported")
            length = numeric(scale_bar.get("length"), "scale_bar.length")
            if length <= 0:
                raise VizError("scale_bar.length must be positive")
            ax.set_aspect("equal", adjustable="box")
            xlim, ylim = ax.get_xlim(), ax.get_ylim()
            x0 = xlim[0] + 0.08 * (xlim[1] - xlim[0]); y0 = ylim[0] + 0.08 * (ylim[1] - ylim[0])
            if x0 + length > xlim[1]:
                raise VizError("Declared scale bar does not fit the data coordinate range")
            ax.plot([x0, x0 + length], [y0, y0], color="black", linewidth=1.6, solid_capstyle="butt")
            ax.text(x0 + length / 2, y0, f"{length:g} {scale_bar.get('unit', fields[figure['x']]['unit'])}", ha="center", va="bottom")
            panel["scale_bar"] = {**scale_bar, "x0": x0, "x1": x0 + length, "y": y0}
            mapping["scale_bar_note"] = (f"Scale bar: {length:g} {scale_bar.get('unit', fields[figure['x']]['unit'])}; "
                                         f"physical meaning: {scale_bar['physical_meaning']}; justification: {scale_bar['justification']}.")
        panel_contexts.append((ax, panel, sub))
    # Freeze the solved layout. Otherwise SVG's 72-dpi renderer can run the
    # constrained-layout solver again and shift coordinates relative to this map.
    fig.canvas.draw()
    fig.set_layout_engine("none")
    if kind in {"scatter", "line"} and fields[figure["x"]]["role"] == "datetime":
        for ax, _, _ in panel_contexts:
            ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(ax.xaxis.get_major_locator()))
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for ax, panel, sub in panel_contexts:
        panel["x"]["limits"] = [float(v) for v in ax.get_xlim()]
        panel["y"]["limits"] = [float(v) for v in ax.get_ylim()]
        bbox = ax.get_window_extent(renderer)
        sx = 72.0 / fig.dpi
        left, right = bbox.x0 * sx, bbox.x1 * sx
        top, bottom = (fig.bbox.height - bbox.y1) * sx, (fig.bbox.height - bbox.y0) * sx
        panel["axes_bbox_svg"] = [left, top, right, bottom]
        for element in panel["elements"].get("points", []):
            xval = element.get("x_plot", element.get("x_pos"))
            element["x_svg"], element["y_svg"] = svg_point(xval, element.get("y_plot", element.get("y")), panel)
        for bar in panel["elements"].get("bars", []):
            p1 = svg_point(bar["x_pos"] - bar["width"] / 2, bar["value"], panel)
            p2 = svg_point(bar["x_pos"] + bar["width"] / 2, bar["baseline"], panel)
            bar["rect_svg"] = [min(p1[0], p2[0]), min(p1[1], p2[1]), max(p1[0], p2[0]), max(p1[1], p2[1])]
            if bar["error"]["low"] is not None:
                _, bar["error"]["low_svg"] = svg_point(bar["x_pos"], bar["error"]["low"], panel)
                _, bar["error"]["high_svg"] = svg_point(bar["x_pos"], bar["error"]["high"], panel)
                bar["error"]["x_svg"] = svg_point(bar["x_pos"], bar["value"], panel)[0]
        for bar in panel["elements"].get("histogram", []):
            p1 = svg_point(bar["left"], bar["count"], panel)
            p2 = svg_point(bar["right"], 0, panel)
            bar["rect_svg"] = [min(p1[0], p2[0]), min(p1[1], p2[1]), max(p1[0], p2[0]), max(p1[1], p2[1])]
        for line in panel["elements"].get("lines", []):
            line["points_svg"] = []
            by_row = {point["source_row"]: point for point in panel["elements"].get("points", [])
                      if point["collection_id"].endswith(f"s{line['series']:03d}")}
            for source_row in line["source_rows"]:
                point = by_row[source_row]
                line["points_svg"] = line.get("points_svg", []) + [[point["x_svg"], point["y_svg"]]]
    mapping["panels"] = [p for _, p, _ in panel_contexts]
    caption = make_caption(mapping, figure, fields)
    mapping["caption"] = caption
    mapping["work"] = work  # internal only, removed after source CSV export
    mapping["figure_object"] = fig
    mapping["source_path"] = loaded[source_name]["path"]
    return mapping


def make_caption(mapping, figure, fields):
    kind = mapping["type"]
    title = mapping["title"] or mapping["id"]
    panel_n = [f"{p['label']}: n={p['rows']}" for p in mapping["panels"]]
    parts = [f"{title}. Source SHA-256 {mapping['source']['sha256']}. Panels: " + "; ".join(panel_n) + "."]
    if kind in {"scatter", "line"}:
        p = mapping["panels"][0]
        parts.append(f"{kind.capitalize()} of {p['y']['label']} versus {p['x']['label']}; each marker is one retained source row.")
        if kind == "line":
            parts.append(f"Lines follow declared {figure.get('line_order', 'input')} order; x is a real datetime/sequence/numeric variable.")
        parts.append(f"Axis scales: x={p['x']['scale']}, y={p['y']['scale']}; log means a base-10 display transform and nonpositive values are rejected.")
        parts.append("Series sample sizes are printed in the legend; colors are paired with distinct markers/line styles for grayscale recognition.")
    elif kind == "histogram":
        parts.append(f"Histogram of {mapping['panels'][0]['x']['label']}. Bins are left-closed/right-open except the final right-closed bin; heights are exact observation counts, not density. Sample sizes and any values outside the declared edges are reported.")
    elif kind in {"box", "violin"}:
        parts.append(f"{kind.capitalize()} of {mapping['panels'][0]['y']['label']} by {mapping['panels'][0]['x']['label']}. Box center is median; hinges are Q1/Q3 (linear quantile interpolation); whiskers use {mapping['panels'][0]['whis']}×IQR. Raw observations are superimposed when enabled; violin density is not shown for n<2 or zero-range data. All category/series sample sizes are listed on the panel.")
    elif kind == "grouped_bar":
        p = mapping["panels"][0]
        if p["statistic"] == "raw":
            parts.append("Bars show declared raw observations from a zero baseline; no aggregate error bars are used. Each n=1 label identifies one raw value.")
        else:
            definition = p["error"]["definition"]
            parts.append(f"Bars show arithmetic group means from a zero baseline. Error bars: {definition}. n is the number of nonmissing source rows contributing to each mean. Error bars are omitted—not set to zero—when n<2.")
        comps = p["elements"].get("comparisons", [])
        if comps:
            tests = sorted(set(c["test"] for c in comps))
            parts.append(f"Significance: {', '.join(tests)} with declared alternatives; numeric p values are shown and adjustment is {figure.get('p_adjust', 'none')}. Tests are exploratory unless preregistered; no causality is implied.")
    elif kind == "correlation_heatmap":
        p = mapping["panels"][0]
        parts.append(f"{p['method'].capitalize()} correlations on pairwise-complete declared numeric fields. Every cell reports r and pairwise n; the colorbar is fixed to [{p['colorbar']['limits'][0]}, {p['colorbar']['limits'][1]}] using {p['colorbar']['colormap']}. Correlation does not imply causation.")
    quality = mapping["quality"]
    parts.append(f"Missing policy: {quality['missing_policy']} ({quality['rows_excluded_for_missing']} required-value rows excluded); duplicate policy: {mapping['data_policy']['duplicates']}. Filters and excluded-row counts are in figure_map.json; retained source-row IDs are in the figure CSV.")
    if mapping.get("scale_bar_note"):
        parts.append(mapping["scale_bar_note"])
    return " ".join(parts)


def installed_fonts(family):
    paths, issues = [], []
    for name in family:
        try:
            paths.append((name, font_manager.findfont(font_manager.FontProperties(family=name), fallback_to_default=False)))
        except Exception:
            issues.append(f"Requested font {name!r} is not installed")
    if not paths:
        paths = [("fallback", font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans")))]
    return paths, issues


def text_audit(fig, family):
    paths, issues = installed_fonts(family)
    fts = []
    for name, path in paths:
        try:
            fts.append((name, FT2Font(path)))
        except Exception:
            issues.append(f"Could not inspect font {name!r}")
    texts = []
    for ax in fig.axes:
        texts.extend([ax.title, ax.xaxis.label, ax.yaxis.label])
        texts.extend(ax.texts)
        # Ignore locator candidates outside the final limits; Matplotlib keeps
        # these invisible tick objects around even though they are not exported.
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        tick_texts = []
        for label, location in zip(ax.get_xticklabels(), ax.get_xticks()):
            if min(xlim) - 1e-9 <= location <= max(xlim) + 1e-9:
                tick_texts.append(label)
        for label, location in zip(ax.get_yticklabels(), ax.get_yticks()):
            if min(ylim) - 1e-9 <= location <= max(ylim) + 1e-9:
                tick_texts.append(label)
        texts.extend(tick_texts)
        legend = ax.get_legend()
        if legend:
            texts.extend(legend.get_texts())
    texts.extend(fig.texts)
    missing = set()
    for text in texts:
        for char in text.get_text():
            if char.isspace() or ord(char) < 32:
                continue
            if fts and not any(ft.get_char_index(ord(char)) != 0 for _, ft in fts):
                missing.add(char)
    if missing:
        issues.append("Missing glyphs in requested font chain: " + ", ".join(f"{c}(U+{ord(c):04X})" for c in sorted(missing)))
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    width, height = fig.bbox.width, fig.bbox.height
    overflow = []
    for text in texts:
        if not text.get_visible() or not text.get_text():
            continue
        try:
            box = text.get_window_extent(renderer)
            if box.x0 < -1 or box.y0 < -1 or box.x1 > width + 1 or box.y1 > height + 1:
                overflow.append(text.get_text()[:80])
        except Exception:
            continue
    if overflow:
        issues.append("Text extends beyond the canvas: " + repr(overflow[:8]))
    return issues


def snapshot_inputs(runtime_spec, original_loaded, output_dir):
    input_dir = output_dir / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    for index, (name, record) in enumerate(original_loaded.items()):
        suffix = record["path"].suffix or ".txt"
        target = input_dir / f"{index:02d}_{name}{suffix}"
        if record["path"].resolve() != target.resolve():
            shutil.copyfile(record["path"], target)
        if sha256(target) != record["sha256"]:
            raise VizError("Input snapshot hash mismatch")
        runtime_spec["sources"][name]["path"] = target.relative_to(output_dir).as_posix()
        runtime_spec["sources"][name]["format"] = record["format"]


def write_reproduce(output_dir):
    source = Path(__file__).resolve()
    shutil.copyfile(source, output_dir / "visualize.py")
    content = '''#!/usr/bin/env python3
"""Re-run the frozen viz_spec.json against its immutable local input snapshot."""
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent
out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else root / "reproduced"
subprocess.run([sys.executable, str(root / "visualize.py"), "--spec", str(root / "viz_spec.json"), "--output-dir", str(out)], check=True)
print(out)
'''
    (output_dir / "reproduce.py").write_text(content, encoding="utf-8")
    (output_dir / "reproduce.py").chmod(0o644)


def artifact_record(path, output_dir, settings):
    return {"path": path.relative_to(output_dir).as_posix(), "sha256": sha256(path), "bytes": path.stat().st_size,
            "width_mm": settings["width_mm"], "height_mm": settings["height_mm"], "dpi": settings["dpi"]}


def run_spec(spec_path, output_dir):
    spec_path = Path(spec_path).resolve()
    output_dir = Path(output_dir).resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    if spec.get("spec_version") != "1.0":
        raise VizError("spec_version must be '1.0'")
    if not spec.get("case_id"):
        raise VizError("case_id is required")
    fields = require_fields(spec)
    figures = spec.get("figures")
    if not isinstance(figures, list) or not figures:
        raise VizError("figures must be a nonempty list; do not use examples as formal answers")
    if "missing" not in spec.get("data_policy", {}) or "duplicates" not in spec.get("data_policy", {}):
        raise VizError("data_policy must explicitly declare missing and duplicates; neither implicit zero filling nor deletion is allowed")
    loaded = read_sources(spec, spec_path.parent)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "figures").mkdir(exist_ok=True)
    (output_dir / "data").mkdir(exist_ok=True)
    runtime_spec = copy.deepcopy(spec)
    snapshot_inputs(runtime_spec, loaded, output_dir)
    dump_json(output_dir / "viz_spec.json", runtime_spec)
    # Re-open frozen snapshots so the same verifier sees exactly the same bytes.
    frozen = read_sources(runtime_spec, output_dir)
    maps, warnings_out, captions = [], [], []
    original_hashes = {name: rec["sha256"] for name, rec in loaded.items()}
    seen_ids = set()
    for index, figure in enumerate(figures):
        mapping = draw_figure(runtime_spec, figure, frozen, fields, index, warnings_out)
        if mapping["id"] in seen_ids:
            raise VizError(f"Duplicate figure id {mapping['id']}")
        seen_ids.add(mapping["id"])
        maps.append(mapping)
    for index, mapping in enumerate(maps):
        fig = mapping.pop("figure_object")
        work = mapping.pop("work")
        settings = mapping["export"]
        font_issues = text_audit(fig, mapping["font"]["family"])
        for issue in font_issues:
            warnings_out.append({"figure_id": mapping["id"], "code": "font_or_overflow", "message": issue})
        stem = f"figure_{index + 1:02d}_{mapping['id']}"
        png = output_dir / "figures" / f"{stem}.png"
        svg = output_dir / "figures" / f"{stem}.svg"
        pdf = output_dir / "figures" / f"{stem}.pdf"
        fixed_pdf_date = dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            fig.savefig(png, dpi=settings["dpi"], facecolor="white", metadata={"Software": "declared-scientific-visualization"})
            fig.savefig(svg, facecolor="white", metadata={"Date": None})
            fig.savefig(pdf, facecolor="white", metadata={"CreationDate": fixed_pdf_date, "ModDate": fixed_pdf_date})
        for item in caught:
            message = str(item.message)
            if message and "Glyph" not in message:  # missing glyphs are already audited by codepoint
                warnings_out.append({"figure_id": mapping["id"], "code": "matplotlib_warning", "message": message})
        # Use physical units in SVG without changing its viewBox or vector geometry.
        text = svg.read_text(encoding="utf-8")
        text, replacements = re.subn(r'width="[0-9.]+pt" height="[0-9.]+pt"', f'width="{settings["width_mm"]}mm" height="{settings["height_mm"]}mm"', text, count=1)
        if replacements != 1:
            raise VizError("Could not normalize SVG physical dimensions")
        svg.write_text(text, encoding="utf-8")
        plt.close(fig)
        plt.rcParams["font.family"] = ["DejaVu Sans"]
        data_path = output_dir / "data" / f"{stem}.csv"
        work.to_csv(data_path, index=False, float_format="%.17g", date_format="%Y-%m-%dT%H:%M:%S.%f%z", quoting=csv.QUOTE_MINIMAL)
        mapping["source"]["path"] = runtime_spec["sources"][mapping["source"]["name"]]["path"]
        mapping["source"]["original_sha256"] = original_hashes[mapping["source"]["name"]]
        mapping["data_csv"] = {"path": data_path.relative_to(output_dir).as_posix(), "sha256": sha256(data_path), "rows": int(len(work))}
        mapping["artifacts"] = {ext: artifact_record(path, output_dir, settings) for ext, path in (("svg", svg), ("pdf", pdf), ("png", png))}
        mapping.pop("source_path", None)
        mapping["warnings"] = [w for w in warnings_out if w.get("figure_id") == mapping["id"]]
        captions.append(f"## Figure {index + 1}: {mapping['title'] or mapping['id']}\n\n{mapping['caption']}\n\nFiles: `{mapping['artifacts']['svg']['path']}`, `{mapping['artifacts']['pdf']['path']}`, `{mapping['artifacts']['png']['path']}`. Source data: `{mapping['data_csv']['path']}`.\n")
    manifest = {"schema_version": "1.0", "case_id": runtime_spec["case_id"], "spec_sha256": sha256(output_dir / "viz_spec.json"),
                "code_sha256": sha256(Path(__file__).resolve()), "figures": maps,
                "inputs": [{"name": name, "path": runtime_spec["sources"][name]["path"], "sha256": original_hashes[name],
                            "format": frozen[name]["format"], "query": frozen[name]["query"], "quality": frozen[name]["quality"]}
                           for name in frozen]}
    manifest_path = output_dir / "figure_map.json"
    dump_json(manifest_path, manifest)
    (output_dir / "caption.md").write_text("# Figure captions (synthetic or case-derived, per case_id)\n\n" + "\n".join(captions), encoding="utf-8")
    write_reproduce(output_dir)
    status = "partial" if warnings_out else "passed"
    uncertainty = [f"{w.get('figure_id', 'run')}: {w['message']}" for w in warnings_out]
    result = {"case_id": runtime_spec["case_id"], "status": status, "pipeline_status": "figures and element map generated" if maps else "no figures",
              "summary": {"figure_count": len(maps), "warning_count": len(warnings_out), "verification": "run verify_visualization.py before submission"},
              "figures": [{"figure_id": m["id"], "type": m["type"], "svg": m["artifacts"]["svg"]["path"], "pdf": m["artifacts"]["pdf"]["path"],
                           "png": m["artifacts"]["png"]["path"], "source_csv": m["data_csv"]["path"], "status": "partial" if m["warnings"] else "passed"} for m in maps],
              "sources": [{"name": name, "path": runtime_spec["sources"][name]["path"], "sha256": original_hashes[name]} for name in frozen],
              "uncertainty": uncertainty, "changes": [{"data_policy": runtime_spec["data_policy"], "details": "Only declared filters, missing exclusions, duplicate policy and line ordering were applied; retained original row IDs are exported."}],
              "artifacts": ["figure_map.json", "caption.md", "viz_spec.json", "reproduce.py", "visualize.py"]}
    dump_json(output_dir / "result.json", result)
    run_record = {"tool_version": VERSION, "python": sys.version.split()[0], "platform": sys.platform,
                  "libraries": {"numpy": np.__version__, "pandas": pd.__version__, "matplotlib": matplotlib.__version__},
                  "case_id": runtime_spec["case_id"], "status": status, "command": "python visualize.py --spec viz_spec.json --output-dir <output>",
                  "spec_sha256": manifest["spec_sha256"], "figure_map_sha256": sha256(manifest_path), "inputs": manifest["inputs"],
                  "figure_count": len(maps), "warnings": warnings_out, "reproduce": "python reproduce.py [new-output-directory]",
                  "no_network": True, "sqlite_mode": "read-only URI mode=ro + query_only + authorizer"}
    dump_json(output_dir / "run.json", run_record)
    return {"status": status, "figures": len(maps), "warnings": warnings_out, "output_dir": str(output_dir)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, help="Agent-authored viz_spec.json")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    try:
        summary = run_spec(args.spec, args.output_dir)
    except Exception as exc:
        out = Path(args.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        case_id = None
        try:
            case_id = json.loads(Path(args.spec).read_text(encoding="utf-8-sig")).get("case_id")
        except Exception:
            pass
        failure = {"case_id": case_id, "status": "failed", "pipeline_status": "rejected before trusted figure generation",
                   "error": str(exc), "uncertainty": [str(exc)], "figures": [], "artifacts": []}
        dump_json(out / "result.json", failure)
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
