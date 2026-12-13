#!/usr/bin/env python3
"""Multistep scientific data-analysis pipeline (orchestrator).

Steps, each checkpointed and contract-checked before the next consumes it:

  ingest -> profile -> clean -> analyze -> charts -> report -> verify

Guarantees:
  * Step ledger (step_ledger.json): every step records its inputs (path +
    SHA-256), rules/parameters, rows in/out, output files, warnings and
    failure state. A failure names the step and classifies the cause as
    source_data / contract / step_logic, so you can tell a bad input file
    from a step that changed the result.
  * Idempotent + resumable: a step whose input hash and parameters match
    the ledger is skipped; re-running after a failure resumes at the
    failed step instead of starting over. --force re-runs everything.
  * No silent data changes: cleaning logs every rule with affected source
    row ids; outliers are flagged, not deleted, unless the plan says so.
  * Lineage: every headline number is a registered metric (formula,
    columns, n, filter, source hash) and the report cites it by marker;
    the verify step proves report and computation agree.

Inputs: CSV / TSV / JSON (list of objects) / SQLite database file /
.sql dump. Multiple --input files: the first is the analysis table, the
rest are profiled and recorded (join them first via --query on SQLite,
or declare the join in the plan question for the agent to prepare).

Plan JSON (all keys optional; see resources/analysis-plan-template.json):
  question, target, group_column, value_columns, feature_columns,
  data_dictionary {col: {role, unit, type}}, cleaning {...}, model {...}

CLI:
  python3 pipeline.py run --input data.csv [--input other.db] \
      --plan plan.json --work /app/work --output /app/output \
      [--case-json /input/case.json] [--case-id ID] [--force]
  python3 pipeline.py status --work /app/work

Exit codes: 0 complete; 2 a step failed (partial deliverables + ledger
still written); 3 bad invocation / unreadable plan.
Standard library only; Python >= 3.8.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import os
import sqlite3
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import charts as chartlib          # noqa: E402
import contracts                   # noqa: E402
import lineage as lineagelib       # noqa: E402
import report as reportlib         # noqa: E402
import stats                       # noqa: E402

VERSION = "1.0.0"
MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-", "--", "."}
ID_HINTS = ("id", "编号", "序号", "index")


class SourceDataError(Exception):
    """The input itself is the problem (empty, missing column, bad type)."""


class StepLogicError(Exception):
    """The step failed on data that passed its input contract."""


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)


def slug(text):
    out = "".join(c if c.isalnum() else "_" for c in str(text).lower())
    return "_".join(p for p in out.split("_") if p) or "col"


def is_missing(v):
    return v is None or (isinstance(v, str)
                         and v.strip().lower() in MISSING_TOKENS)


def to_number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if not (isinstance(v, float) and math.isnan(v)) else None
    if isinstance(v, str):
        s = v.strip().replace(",", "").replace("%", "")
        try:
            return float(s)
        except ValueError:
            return None
    return None


# --------------------------------------------------------------------------
# Ingest
# --------------------------------------------------------------------------

def read_table(path, query=None, table=None):
    """Return (columns, rows-as-dicts, source-info). Raises SourceDataError."""
    ext = os.path.splitext(path)[1].lower()
    if path.lower().endswith(".sql.txt"):
        ext = ".sql"  # text-packaged SQL dump
    info = {"file": os.path.basename(path), "path": path,
            "sha256": sha256_file(path)}
    if ext in (".csv", ".tsv", ".txt"):
        raw = open(path, "rb").read()
        text, encoding = None, None
        for enc in ("utf-8-sig", "gb18030", "latin-1"):
            try:
                text, encoding = raw.decode(enc), enc
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise SourceDataError("cannot decode %s as utf-8/gb18030/latin-1"
                                  % path)
        info.update(kind="csv", encoding=encoding)
        sample = text[:8192]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = "\t" if ext == ".tsv" else ","
        info["delimiter"] = delimiter
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        rows_raw = [r for r in reader if any(c.strip() for c in r)]
        if not rows_raw:
            raise SourceDataError("%s is empty (no rows)" % path)
        header = [h.strip() or "column_%d" % (i + 1)
                  for i, h in enumerate(rows_raw[0])]
        if len(set(header)) != len(header):
            seen, dedup = Counter(), []
            for h in header:
                seen[h] += 1
                dedup.append(h if seen[h] == 1 else "%s_%d" % (h, seen[h]))
            info["duplicate_headers_renamed"] = {
                h: n for h, n in seen.items() if n > 1}
            header = dedup
        rows = []
        for r in rows_raw[1:]:
            if len(r) < len(header):
                r = r + [""] * (len(header) - len(r))
            rows.append({header[i]: r[i] for i in range(len(header))})
        return header, rows, info
    if ext == ".json":
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            for key in ("data", "rows", "records", "items"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
        if not isinstance(data, list) or not data or \
                not isinstance(data[0], dict):
            raise SourceDataError(
                "%s: expected a JSON list of objects (or {data: [...]})"
                % path)
        columns = []
        for row in data:
            for k in row:
                if k not in columns:
                    columns.append(k)
        info.update(kind="json")
        return columns, [{c: row.get(c) for c in columns} for row in data], info
    if ext in (".db", ".sqlite", ".sqlite3", ".sql"):
        conn = sqlite3.connect(":memory:") if ext == ".sql" else None
        try:
            if ext == ".sql":
                with open(path, encoding="utf-8") as fh:
                    conn.executescript(fh.read())
                info.update(kind="sql_dump")
            else:
                conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
                info.update(kind="sqlite")
            tables = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            info["tables"] = {}
            for t in tables:
                info["tables"][t] = conn.execute(
                    'SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
            if query:
                sql = query
            else:
                chosen = table or (max(info["tables"],
                                       key=lambda t: info["tables"][t])
                                   if tables else None)
                if not chosen:
                    raise SourceDataError("%s contains no tables" % path)
                if chosen not in tables:
                    raise SourceDataError(
                        "table %r not in %s (tables: %s)"
                        % (chosen, path, ", ".join(tables)))
                sql = 'SELECT * FROM "%s"' % chosen
                info["table"] = chosen
            info["query"] = sql
            cur = conn.execute(sql)
            columns = [d[0] for d in cur.description]
            rows = [dict(zip(columns, r)) for r in cur.fetchall()]
            return columns, rows, info
        except sqlite3.Error as exc:
            raise SourceDataError("database read failed for %s: %s"
                                  % (path, exc))
        finally:
            if conn is not None:
                conn.close()
    raise SourceDataError(
        "unsupported input type %r (%s). Supported: .csv .tsv .txt .json "
        ".db .sqlite .sql. Convert spreadsheets to CSV first and record "
        "the conversion in the case notes." % (ext, path))


# --------------------------------------------------------------------------
# Profile / type inference
# --------------------------------------------------------------------------

def infer_type(values, declared=None):
    if declared:
        return declared
    present = [v for v in values if not is_missing(v)]
    if not present:
        return "empty"
    numeric = sum(1 for v in present if to_number(v) is not None)
    if numeric == len(present):
        uniq = len(set(present))
        if uniq <= 12 and all(float(to_number(v)).is_integer()
                              for v in present) and len(present) >= 24:
            return "categorical_numeric"
        return "numeric"
    if numeric >= 0.9 * len(present):
        return "numeric_with_errors"
    uniq = len(set(str(v) for v in present))
    if uniq <= 30 and uniq < len(present):
        return "categorical"
    return "text"


def profile_table(columns, rows, dictionary):
    profile = {}
    for col in columns:
        values = [r.get(col) for r in rows]
        missing = sum(1 for v in values if is_missing(v))
        declared = (dictionary.get(col) or {}).get("type")
        ctype = infer_type(values, declared)
        info = {"type": ctype, "missing": missing,
                "missing_pct": round(100.0 * missing / len(rows), 2)
                if rows else 0.0,
                "unique": len(set(str(v) for v in values
                                  if not is_missing(v)))}
        if ctype in ("numeric", "numeric_with_errors", "categorical_numeric"):
            nums = [to_number(v) for v in values if not is_missing(v)]
            bad = [v for v, n in zip(values, nums) if n is None]
            info["non_numeric_values"] = [str(b) for b in bad[:10]]
            info["describe"] = stats.describe(
                [n for n in nums if n is not None])
        if ctype in ("categorical", "categorical_numeric"):
            counts = Counter(str(v) for v in values if not is_missing(v))
            info["value_counts"] = dict(counts.most_common(30))
        profile[col] = info
    return {"columns": profile, "row_count": len(rows),
            "column_count": len(columns)}


# --------------------------------------------------------------------------
# Cleaning (every change logged with source row ids)
# --------------------------------------------------------------------------

def clean_table(columns, rows, profile, plan):
    cfg = plan.get("cleaning", {}) or {}
    dictionary = plan.get("data_dictionary", {}) or {}
    log, anomalies = [], []
    work = [dict(r) for r in rows]

    # 1. trim whitespace / normalise missing tokens
    trimmed, normalised = [], []
    for r in work:
        for col in columns:
            v = r.get(col)
            if isinstance(v, str):
                if v != v.strip():
                    trimmed.append(r["_row_id"])
                    v = v.strip()
                if v.lower() in MISSING_TOKENS:
                    if v != "":
                        normalised.append(r["_row_id"])
                    v = None
                r[col] = v
    if trimmed:
        log.append({"rule": "trim_whitespace", "action": "strip cell text",
                    "rows_affected": len(set(trimmed)),
                    "row_ids_sample": sorted(set(trimmed))[:20],
                    "detail": "leading/trailing whitespace removed"})
    if normalised:
        log.append({"rule": "missing_token_normalisation",
                    "action": "map NA/null/-/etc. to missing",
                    "rows_affected": len(set(normalised)),
                    "row_ids_sample": sorted(set(normalised))[:20],
                    "detail": "tokens treated as missing: %s"
                              % ", ".join(sorted(MISSING_TOKENS - {""}))})

    # 2. numeric coercion (failures become missing, never silently dropped)
    for col in columns:
        ctype = profile["columns"][col]["type"]
        if ctype not in ("numeric", "numeric_with_errors",
                         "categorical_numeric"):
            continue
        failures = []
        for r in work:
            v = r.get(col)
            if v is None:
                continue
            num = to_number(v)
            if num is None:
                failures.append({"row_id": r["_row_id"], "value": str(v)})
                r[col] = None
            else:
                r[col] = int(num) if float(num).is_integer() and \
                    ctype == "categorical_numeric" else num
        if failures:
            log.append({"rule": "numeric_coercion:%s" % col,
                        "action": "non-numeric cells set to missing",
                        "rows_affected": len(failures),
                        "row_ids_sample": [f["row_id"] for f in failures[:20]],
                        "detail": "examples: %s" % failures[:5]})
            anomalies.append({
                "severity": "warning",
                "message": "column %r: %d non-numeric value(s) set to "
                           "missing (source row ids %s); check whether "
                           "these are units, codes or data-entry errors"
                           % (col, len(failures),
                              [f["row_id"] for f in failures[:10]])})

    # 3. unit conversion declared in the data dictionary
    for col, spec in dictionary.items():
        factor = (spec or {}).get("convert_factor")
        if factor and col in columns:
            changed = [r["_row_id"] for r in work
                       if isinstance(r.get(col), (int, float))]
            for r in work:
                if isinstance(r.get(col), (int, float)):
                    r[col] = r[col] * factor
            log.append({"rule": "unit_conversion:%s" % col,
                        "action": "multiply by %s (%s -> %s)"
                                  % (factor, spec.get("from_unit", "?"),
                                     spec.get("unit", "?")),
                        "rows_affected": len(changed),
                        "row_ids_sample": changed[:20],
                        "detail": "declared in plan data_dictionary"})

    # 4. exact duplicate removal (keep first, log removed row ids)
    rows_before_dedup = len(work)
    if cfg.get("drop_exact_duplicates", True):
        seen, kept, removed = {}, [], []
        for r in work:
            key = tuple(str(r.get(c)) for c in columns)
            if key in seen:
                removed.append({"row_id": r["_row_id"],
                                "duplicate_of": seen[key]})
            else:
                seen[key] = r["_row_id"]
                kept.append(r)
        work = kept
        if removed:
            log.append({"rule": "exact_duplicates",
                        "action": "drop exact duplicate rows, keep first",
                        "rows_affected": len(removed),
                        "row_ids_sample": [d["row_id"] for d in removed[:20]],
                        "detail": "removed -> kept mapping (first 20): %s"
                                  % removed[:20]})

    # 5. rows missing a required column (target / group) are excluded from
    #    analysis but counted; never dropped without a log entry.
    required = [c for c in (plan.get("target"), plan.get("group_column"))
                if c and c in columns]
    dropped_required = []
    if required and cfg.get("drop_rows_missing_required", True):
        kept = []
        for r in work:
            if any(is_missing(r.get(c)) for c in required):
                dropped_required.append(r["_row_id"])
            else:
                kept.append(r)
        work = kept
        if dropped_required:
            log.append({"rule": "missing_required:%s" % ",".join(required),
                        "action": "exclude rows missing target/group",
                        "rows_affected": len(dropped_required),
                        "row_ids_sample": dropped_required[:20],
                        "detail": "rows cannot enter grouped/target "
                                  "analysis; kept in raw snapshot"})

    # 6. missing-value policy for remaining columns
    policy = cfg.get("missing_policy", "keep")  # keep | median_mode
    imputed = {}
    if policy == "median_mode":
        for col in columns:
            missing_rows = [r for r in work if is_missing(r.get(col))]
            if not missing_rows or len(missing_rows) == len(work):
                continue
            ctype = profile["columns"][col]["type"]
            if ctype in ("numeric", "numeric_with_errors"):
                fill = stats.describe(
                    [r[col] for r in work
                     if isinstance(r.get(col), (int, float))])["median"]
            else:
                counts = Counter(str(r[col]) for r in work
                                 if not is_missing(r.get(col)))
                fill = counts.most_common(1)[0][0] if counts else None
            if fill is None:
                continue
            for r in missing_rows:
                r[col] = fill
            imputed[col] = {"fill_value": fill, "cells": len(missing_rows)}
            log.append({"rule": "impute:%s" % col,
                        "action": "fill missing with %s"
                                  % ("median" if isinstance(fill, float)
                                     else "mode"),
                        "rows_affected": len(missing_rows),
                        "row_ids_sample": [r["_row_id"]
                                           for r in missing_rows[:20]],
                        "detail": "fill value = %r (plan missing_policy="
                                  "median_mode)" % (fill,)})
    missing_summary = ("imputed with column median/mode where the plan "
                       "requested it (%s); see cleaning log"
                       % (", ".join(imputed) or "no columns needed it")
                       if policy == "median_mode" else
                       "kept as missing and handled pairwise / per-group; "
                       "counts are in the profile table")

    # 7. outlier flagging (1.5xIQR); deletion only if the plan insists
    outlier_action = cfg.get("outlier_action", "flag")  # flag | drop
    outlier_rows = set()
    for col in columns:
        if profile["columns"][col]["type"] not in (
                "numeric", "numeric_with_errors"):
            continue
        vals = [r[col] for r in work if isinstance(r.get(col), (int, float))]
        d = stats.describe(vals)
        if d["iqr"] in (None, 0):
            continue
        lo, hi = d["q1"] - 1.5 * d["iqr"], d["q3"] + 1.5 * d["iqr"]
        flagged = [r["_row_id"] for r in work
                   if isinstance(r.get(col), (int, float))
                   and (r[col] < lo or r[col] > hi)]
        if flagged:
            outlier_rows.update(flagged)
            log.append({"rule": "outlier_iqr:%s" % col,
                        "action": "flag values outside [%.4g, %.4g] "
                                  "(Q1-1.5IQR, Q3+1.5IQR)" % (lo, hi),
                        "rows_affected": len(flagged),
                        "row_ids_sample": flagged[:20],
                        "detail": "flagged only; values retained"
                                  if outlier_action == "flag" else
                                  "rows dropped per plan outlier_action=drop"})
    outlier_summary = ("kept in the data (flagged in the cleaning log); "
                       "rank-based tests are reported alongside parametric "
                       "ones so their influence is visible"
                       if outlier_action == "flag" else
                       "dropped per explicit plan instruction; row ids in "
                       "the cleaning log")
    if outlier_action == "drop" and outlier_rows:
        work = [r for r in work if r["_row_id"] not in outlier_rows]

    rows_removed = len(rows) - len(work)
    payload = {"columns": columns, "rows": work, "row_count": len(work),
               "cleaning_log": log, "rows_removed": rows_removed,
               "rows_before_dedup": rows_before_dedup,
               "missing_policy_summary": missing_summary,
               "outlier_policy_summary": outlier_summary,
               "outlier_row_ids": sorted(outlier_rows)}
    return payload, anomalies


# --------------------------------------------------------------------------
# Analysis
# --------------------------------------------------------------------------

def column_values(rows, col):
    return [r.get(col) for r in rows]


def numeric_columns(columns, profile, plan):
    declared = plan.get("value_columns")
    if declared:
        return [c for c in declared if c in columns]
    out = []
    for c in columns:
        info = profile["columns"][c]
        if info["type"] in ("numeric", "numeric_with_errors",
                            "categorical_numeric"):
            if any(h in c.lower() for h in ID_HINTS) and \
                    info["unique"] >= 0.95 * profile["row_count"]:
                continue  # identifier, not a measurement
            out.append(c)
    return out


def categorical_columns(columns, profile, plan):
    out = []
    for c in columns:
        info = profile["columns"][c]
        if info["type"] in ("categorical", "categorical_numeric") \
                and 2 <= info["unique"] <= 20:
            out.append(c)
    return out


def choose_group(columns, profile, plan, target):
    if plan.get("group_column") in columns:
        return plan["group_column"]
    if target and profile["columns"].get(target, {}).get("type") in (
            "categorical", "categorical_numeric"):
        return target
    # Auto-pick only a true text categorical; a low-cardinality numeric
    # (e.g. curing age) is usually a feature, not a grouping factor.
    # The plan can always declare group_column explicitly.
    cats = [c for c in categorical_columns(columns, profile, plan)
            if profile["columns"][c]["type"] == "categorical"]
    return cats[0] if cats else None


def analyze(columns, rows, profile, plan, source):
    dictionary = plan.get("data_dictionary", {}) or {}
    target = plan.get("target") if plan.get("target") in columns else None
    if plan.get("target") and not target:
        raise SourceDataError(
            "plan target %r is not a column (columns: %s). Fix the plan or "
            "the data dictionary; do not guess a substitute target."
            % (plan["target"], ", ".join(columns)))
    num_cols = numeric_columns(columns, profile, plan)
    group_col = choose_group(columns, profile, plan, target)
    metrics, anomalies = [], []

    def metric(mid, label, value, formula, cols, n, filt, unit=None,
               note=None, row_ids=None):
        metrics.append({
            "metric_id": mid, "label": label, "value": value,
            "unit": unit, "step": "analyze", "formula": formula,
            "columns": cols, "n": n, "filter": filt,
            "row_ids_sample": (row_ids or [r["_row_id"] for r in rows])[:10],
            "source_file": source.get("file"),
            "source_sha256": source.get("sha256"),
            "cleaning_rules": "see 03_clean.json cleaning_log",
            "note": note})

    descriptive = {}
    for col in num_cols:
        vals = [r[col] for r in rows if isinstance(r.get(col), (int, float))]
        d = stats.describe(vals)
        descriptive[col] = d
        unit = (dictionary.get(col) or {}).get("unit")
        col_ids = [r["_row_id"] for r in rows
                   if isinstance(r.get(col), (int, float))]
        metric("mean_%s" % slug(col), "Mean of %s" % col, d["mean"],
               "arithmetic mean of non-missing cleaned values", [col],
               d["n"], "cleaned rows, %s non-missing" % col, unit,
               row_ids=col_ids)
        metric("median_%s" % slug(col), "Median of %s" % col, d["median"],
               "median of non-missing cleaned values", [col], d["n"],
               "cleaned rows, %s non-missing" % col, unit, row_ids=col_ids)
        if d["n"] == 0:
            anomalies.append({"severity": "error",
                              "message": "column %r has no numeric values "
                                         "after cleaning" % col})
    cat_counts = {}
    for col in categorical_columns(columns, profile, plan):
        counts = Counter(str(r[col]) for r in rows
                         if not is_missing(r.get(col)))
        cat_counts[col] = dict(counts.most_common(30))

    # group comparisons: group column x each numeric value column (target
    # first, cap the count so the report stays readable)
    comparisons = []
    value_cols = [c for c in num_cols if c != group_col]
    if target in value_cols:
        value_cols = [target] + [c for c in value_cols if c != target]
    if group_col:
        labels = sorted({str(r[group_col]) for r in rows
                         if not is_missing(r.get(group_col))}, key=str)
        if 2 <= len(labels) <= 20:
            for col in value_cols[:6]:
                groups = {lab: [r[col] for r in rows
                                if str(r.get(group_col)) == lab
                                and isinstance(r.get(col), (int, float))]
                          for lab in labels}
                groups = {k: v for k, v in groups.items() if v}
                if len(groups) < 2:
                    continue
                assumptions = stats.assumption_notes(groups)
                tests = []
                if len(groups) == 2:
                    a, b = list(groups.values())
                    for res, eff in (
                            (stats.welch_t(a, b), "cohens_d"),
                            (stats.mann_whitney(a, b), "rank_biserial_r")):
                        res = dict(res)
                        if res.get(eff) is not None:
                            res["effect_name"] = eff
                            res["effect_value"] = res[eff]
                        tests.append(res)
                else:
                    for res, eff in (
                            (stats.anova(groups), "eta_squared"),
                            (stats.kruskal_wallis(groups), None)):
                        res = dict(res)
                        if eff and res.get(eff) is not None:
                            res["effect_name"] = eff
                            res["effect_value"] = res[eff]
                        tests.append(res)
                # headline metrics for the first (target) comparison
                if col == value_cols[0]:
                    for lab, vals in groups.items():
                        d = stats.describe(vals)
                        metric("mean_%s_%s" % (slug(col), slug(lab)),
                               "Mean %s in group %s" % (col, lab),
                               d["mean"],
                               "group mean of cleaned values",
                               [col, group_col], d["n"],
                               "%s = %s" % (group_col, lab),
                               (dictionary.get(col) or {}).get("unit"),
                               row_ids=[r["_row_id"] for r in rows
                                        if str(r.get(group_col)) == lab
                                        and isinstance(r.get(col),
                                                       (int, float))])
                    primary = tests[1] if assumptions[
                        "recommended_family"] == "rank" else tests[0]
                    metric("group_test_p_%s" % slug(col),
                           "%s p-value for %s by %s"
                           % (primary["test"], col, group_col),
                           primary.get("p_value"),
                           "primary test chosen by assumption checks "
                           "(%s family)" % assumptions["recommended_family"],
                           [col, group_col],
                           sum(len(v) for v in groups.values()),
                           "cleaned rows with group and value present")
                interp = interpret_comparison(col, group_col, groups, tests,
                                              assumptions)
                comparisons.append({
                    "value_column": col, "group_column": group_col,
                    "groups": {lab: stats.describe(vals)
                               for lab, vals in groups.items()},
                    "assumptions": assumptions, "tests": tests,
                    "interpretation": interp})

    # correlations among numeric columns (cap pairs, strongest first in
    # the report by |r|; all computed pairs kept in the JSON)
    correlations = []
    pair_cols = num_cols[:12]
    for i in range(len(pair_cols)):
        for j in range(i + 1, len(pair_cols)):
            x, y = pair_cols[i], pair_cols[j]
            xs = [r[x] if isinstance(r.get(x), (int, float)) else None
                  for r in rows]
            ys = [r[y] if isinstance(r.get(y), (int, float)) else None
                  for r in rows]
            pr, sp = stats.pearson(xs, ys), stats.spearman(xs, ys)
            correlations.append({"x": x, "y": y, "pearson": pr,
                                 "spearman": sp})
    correlations.sort(key=lambda c: -abs(c["pearson"]["r"] or 0))
    if correlations and correlations[0]["pearson"]["r"] is not None:
        top = correlations[0]
        metric("strongest_correlation_r",
               "Pearson r for %s vs %s" % (top["x"], top["y"]),
               top["pearson"]["r"],
               "Pearson product-moment correlation, pairwise-complete",
               [top["x"], top["y"]], top["pearson"]["n"],
               "cleaned rows with both values present")
    if len(correlations) > 1:
        anomalies.append({
            "severity": "note",
            "message": "%d correlation pairs computed; p-values are "
                       "unadjusted. With this many pairs, treat isolated "
                       "p<0.05 results cautiously (multiple comparisons)."
                       % len(correlations)})

    # baseline model when a target is declared or clearly implied
    model = None
    model_cfg = plan.get("model", {}) or {}
    if target and model_cfg.get("enabled", True):
        features = [c for c in (plan.get("feature_columns") or num_cols)
                    if c in columns and c != target and c != group_col]
        target_type = profile["columns"][target]["type"]
        usable = [r for r in rows
                  if not is_missing(r.get(target))
                  and all(isinstance(r.get(c), (int, float))
                          for c in features)]
        if features and len(usable) >= 20:
            X = [[float(r[c]) for c in features] for r in usable]
            if target_type in ("numeric", "numeric_with_errors"):
                y = [float(r[target]) for r in usable]
                model = stats.ols(X, y, features,
                                  ridge=float(model_cfg.get("ridge", 0.0)))
                model["target"] = target
                if not model.get("error"):
                    metric("model_r_squared", "OLS R-squared for %s" % target,
                           model["r_squared"],
                           "1 - SSE/SST on cleaned complete-case rows",
                           [target] + features, model["n"],
                           "complete cases for target + features")
                    metric("model_rmse", "OLS RMSE for %s" % target,
                           model["rmse"], "sqrt(mean squared residual)",
                           [target] + features, model["n"],
                           "complete cases for target + features",
                           (dictionary.get(target) or {}).get("unit"))
            else:
                y = [str(r[target]) for r in usable]
                model = stats.knn_cv(X, y, k=int(model_cfg.get("knn_k", 5)))
                model["target"] = target
                model["features"] = features
                if not model.get("error"):
                    metric("model_cv_accuracy",
                           "kNN CV accuracy for %s" % target,
                           model["cv_accuracy"],
                           "stratified 5-fold CV, standardised features",
                           [target] + features, model["n"],
                           "complete cases for target + features")
        elif target:
            anomalies.append({
                "severity": "note",
                "message": "baseline model skipped: %d complete-case rows "
                           "for target %r with numeric features %s "
                           "(need >=20)" % (len(usable), target, features)})

    if model and group_col and group_col not in (model.get("features")
                                                 or []):
        model["note"] = ("categorical column %r is analysed by group "
                         "comparison, not as a model feature" % group_col)
    methods = [
        "Descriptive statistics on cleaned data (mean, SD with n-1, "
        "median, quartiles by linear interpolation, skewness).",
        "Group comparisons report a parametric test (Welch t / one-way "
        "ANOVA) and a rank test (Mann-Whitney U / Kruskal-Wallis) with "
        "effect sizes; the primary test is chosen by recorded assumption "
        "checks (group size, skewness, variance ratio).",
        "Pearson and Spearman correlations on pairwise-complete rows.",
    ]
    if model and not model.get("error"):
        methods.append("Baseline model: %s (see report section 6)."
                       % model.get("model"))
    limitations = [
        "Observational data: group differences and correlations are "
        "associational, not causal.",
        "Cleaning choices (missing policy, outlier handling) are recorded "
        "in the cleaning log; different defensible choices would move "
        "the numbers, which is why each rule's row impact is quantified.",
    ]
    summary_bits = []
    if comparisons:
        summary_bits.append(comparisons[0]["interpretation"])
    if correlations and correlations[0]["pearson"]["r"] is not None:
        top = correlations[0]
        summary_bits.append(
            "Strongest linear association: %s vs %s, Pearson r = %.3f "
            "(n=%d)." % (top["x"], top["y"], top["pearson"]["r"],
                         top["pearson"]["n"]))
    payload = {"descriptive": descriptive, "categorical_counts": cat_counts,
               "group_comparisons": comparisons,
               "correlations": correlations[:30],
               "correlations_total_pairs": len(correlations),
               "model": model, "metrics": metrics, "methods": methods,
               "limitations": limitations,
               "uncertainty": [a["message"] for a in anomalies],
               "summary": " ".join(summary_bits),
               "target": target, "group_column": group_col,
               "numeric_columns": num_cols}
    return payload, anomalies


def interpret_comparison(col, group_col, groups, tests, assumptions):
    means = {lab: stats.describe(vals)["mean"]
             for lab, vals in groups.items()}
    ordered = sorted(means, key=lambda k: means[k])
    primary = tests[1] if assumptions["recommended_family"] == "rank" \
        else tests[0]
    p = primary.get("p_value")
    if p is None:
        verdict = "the primary test (%s) could not be computed" \
                  % primary["test"]
    elif p < 0.05:
        verdict = ("the primary test (%s) rejects equal group distributions "
                   "at the 5%% level (%s); check the effect size before "
                   "calling the difference practically important"
                   % (primary["test"], reportlib.p_fmt(p)))
    else:
        verdict = ("the primary test (%s) does not reject equal group "
                   "distributions at the 5%% level (%s); absence of "
                   "evidence is not evidence of no difference, especially "
                   "with small groups" % (primary["test"],
                                          reportlib.p_fmt(p)))
    return ("Mean %s ranges from %.3g (%s) to %.3g (%s) across %s groups; "
            "%s. Both parametric and rank tests are reported so the "
            "conclusion does not hinge on one set of assumptions."
            % (col, means[ordered[0]], ordered[0], means[ordered[-1]],
               ordered[-1], group_col, verdict))


# --------------------------------------------------------------------------
# Charts step
# --------------------------------------------------------------------------

def make_charts(columns, rows, profile, plan, analysis, work):
    dictionary = plan.get("data_dictionary", {}) or {}
    charts, data_rows = [], []

    def unit(col):
        return (dictionary.get(col) or {}).get("unit", "")

    def add(name, svg, rows_data, chart_type, cols, why):
        if svg is None:
            return
        fname = "%s.svg" % name
        with open(os.path.join(work, fname), "w", encoding="utf-8") as fh:
            fh.write(svg)
        charts.append({"name": name, "file": fname, "chart_type": chart_type,
                       "columns": cols,
                       "n": sum(1 for r in rows
                                if all(not is_missing(r.get(c))
                                       for c in cols)),
                       "why": why})
        data_rows.extend(rows_data)

    group_col = analysis.get("group_column")
    num_cols = analysis.get("numeric_columns", [])
    target = analysis.get("target")
    focus = target if target in num_cols else (num_cols[0] if num_cols else None)
    if group_col and focus and focus != group_col:
        labels = sorted({str(r[group_col]) for r in rows
                         if not is_missing(r.get(group_col))}, key=str)
        groups = {lab: [r[focus] for r in rows
                        if str(r.get(group_col)) == lab
                        and isinstance(r.get(focus), (int, float))]
                  for lab in labels}
        groups = {k: v for k, v in groups.items() if v}
        if len(groups) >= 2:
            svg, data = chartlib.boxplot(groups, focus, unit(focus))
            add("boxplot_%s_by_%s" % (slug(focus), slug(group_col)), svg,
                data, "boxplot", [focus, group_col],
                "shows spread, median and outliers per group, not just "
                "the mean")
            svg, data = chartlib.group_means(groups, focus, unit(focus))
            add("group_means_%s_by_%s" % (slug(focus), slug(group_col)),
                svg, data, "bar_mean_ci", [focus, group_col],
                "mean with 95% CI; axis starts at zero so differences are "
                "not exaggerated")
    if focus:
        vals = [r[focus] for r in rows
                if isinstance(r.get(focus), (int, float))]
        svg, data = chartlib.histogram(vals, focus, unit(focus))
        add("histogram_%s" % slug(focus), svg, data, "histogram", [focus],
            "distribution shape behind the mean/median and the normality "
            "assumption checks")
    corrs = [c for c in analysis.get("correlations", [])
             if c["pearson"]["r"] is not None]
    if corrs:
        top = corrs[0]
        xs = [r[top["x"]] if isinstance(r.get(top["x"]), (int, float))
              else None for r in rows]
        ys = [r[top["y"]] if isinstance(r.get(top["y"]), (int, float))
              else None for r in rows]
        svg, data = chartlib.scatter(xs, ys, top["x"], top["y"],
                                     unit(top["x"]), unit(top["y"]))
        add("scatter_%s_vs_%s" % (slug(top["y"]), slug(top["x"])), svg,
            data, "scatter", [top["x"], top["y"]],
            "strongest correlation pair; the plot shows whether r is "
            "driven by a few points")
    return {"charts": charts, "chart_data_rows": len(data_rows)}, data_rows


# --------------------------------------------------------------------------
# Orchestrator with ledger, checkpoints, resume
# --------------------------------------------------------------------------

class Pipeline:
    def __init__(self, inputs, plan, work, output, case_json=None,
                 case_id=None, force=False, query=None, table=None):
        self.inputs, self.plan = inputs, plan
        self.work, self.output = work, output
        self.case_json, self.case_id = case_json, case_id
        self.force, self.query, self.table = force, query, table
        self.anomalies = []
        os.makedirs(work, exist_ok=True)
        _anom_path = os.path.join(work, "anomalies.json")
        if os.path.exists(_anom_path) and not force:
            try:
                self.anomalies = json.load(open(_anom_path,
                                                encoding="utf-8"))
            except (ValueError, OSError):
                self.anomalies = []
        os.makedirs(output, exist_ok=True)
        self.ledger_path = os.path.join(work, "step_ledger.json")
        self.ledger = {"skill": "multistep-data-analysis",
                       "version": VERSION, "steps": []}
        if os.path.exists(self.ledger_path) and not force:
            try:
                with open(self.ledger_path, encoding="utf-8") as fh:
                    self.ledger = json.load(fh)
            except (ValueError, OSError):
                self.ledger = {"skill": "multistep-data-analysis",
                               "version": VERSION, "steps": []}
        self.plan_hash = sha256_bytes(json.dumps(
            plan, sort_keys=True, ensure_ascii=False).encode("utf-8"))

    def dedup_anomalies(self):
        seen, out = set(), []
        for a in self.anomalies:
            key = (a.get("step"), a.get("message"))
            if key not in seen:
                seen.add(key)
                out.append(a)
        self.anomalies = out
        return out

    def save_ledger(self):
        write_json(self.ledger_path, self.ledger)

    def step_record(self, name):
        for s in self.ledger["steps"]:
            if s["step"] == name:
                return s
        rec = {"step": name, "status": "pending"}
        self.ledger["steps"].append(rec)
        return rec

    def run_step(self, name, input_hash, fn, output_files, rows_in=None):
        """Run fn unless an identical checkpoint exists. Returns payload."""
        rec = self.step_record(name)
        checkpoint = os.path.join(self.work, output_files[0])
        fingerprint = sha256_bytes(
            ("%s|%s|%s|%s" % (name, input_hash, self.plan_hash,
                               VERSION)).encode())
        if (not self.force and rec.get("status") == "ok"
                and rec.get("fingerprint") == fingerprint
                and os.path.exists(checkpoint)):
            rec["status"] = "ok"
            rec["skipped_as_unchanged"] = True
            self.save_ledger()
            with open(checkpoint, encoding="utf-8") as fh:
                return json.load(fh)
        rec.update(status="running", fingerprint=fingerprint,
                   input_sha256=input_hash, rows_in=rows_in,
                   output_files=output_files, warnings=[],
                   started_unix=round(time.time(), 3))
        self.anomalies = [a for a in self.anomalies
                          if a.get("step") != name]
        self._current_step = name
        rec.pop("error", None)
        rec.pop("skipped_as_unchanged", None)
        self.save_ledger()
        try:
            payload = fn()
            contracts.check_or_raise(
                name if name in contracts.CONTRACTS else "report", payload) \
                if name in contracts.CONTRACTS else None
        except contracts.ContractError as exc:
            rec.update(status="failed", error_class="contract",
                       error=str(exc),
                       hint="a step produced output that violates its "
                            "declared contract; the fault is in the step, "
                            "not necessarily the source data")
            self.save_ledger()
            raise
        except SourceDataError as exc:
            rec.update(status="failed", error_class="source_data",
                       error=str(exc),
                       hint="the input data/plan is the problem; fix the "
                            "source or plan, then re-run (completed steps "
                            "are reused)")
            self.save_ledger()
            raise
        except Exception as exc:  # step logic failure, still recorded
            rec.update(status="failed", error_class="step_logic",
                       error="%s: %s" % (type(exc).__name__, exc),
                       hint="data passed its input contract but the step "
                            "failed; inspect the step, not the source")
            self.save_ledger()
            raise StepLogicError(str(exc))
        rec.update(status="ok", finished_unix=round(time.time(), 3),
                   rows_out=payload.get("row_count", rows_in)
                   if isinstance(payload, dict) else rows_in)
        self.save_ledger()
        return payload

    def run(self):
        question = self.plan.get("question", "")
        dictionary = self.plan.get("data_dictionary", {}) or {}
        primary = self.inputs[0]
        primary_hash = sha256_file(primary)

        def do_ingest():
            columns, rows, info = read_table(primary, self.query, self.table)
            if not rows:
                raise SourceDataError(
                    "%s produced 0 data rows; nothing to analyse" % primary)
            for i, r in enumerate(rows, start=1):
                r["_row_id"] = i
            extras = []
            for extra in self.inputs[1:]:
                try:
                    ec, er, ei = read_table(extra)
                    extras.append({"file": ei["file"], "kind": ei["kind"],
                                   "sha256": ei["sha256"],
                                   "columns": ec, "row_count": len(er)})
                except SourceDataError as exc:
                    extras.append({"file": os.path.basename(extra),
                                   "error": str(exc)})
                    self.anomalies.append({
                        "severity": "warning",
                        "message": "secondary input %s could not be read: "
                                   "%s" % (extra, exc)})
            payload = {"columns": columns, "rows": rows, "source": info,
                       "row_count": len(rows),
                       "data_dictionary": dictionary,
                       "secondary_inputs": extras}
            write_json(os.path.join(self.work, "01_ingest.json"), payload)
            self._write_csv(os.path.join(self.work, "raw_snapshot.csv"),
                            columns, rows)
            return payload

        ingest = self.run_step("ingest", primary_hash, do_ingest,
                               ["01_ingest.json", "raw_snapshot.csv"])
        columns, rows, source = (ingest["columns"], ingest["rows"],
                                 ingest["source"])
        if dictionary:
            unknown = [c for c in dictionary if c not in columns]
            if unknown:
                self.anomalies.append({
                    "severity": "warning",
                    "message": "data dictionary names columns not in the "
                               "data: %s (field-name mismatch between "
                               "dictionary and table)" % ", ".join(unknown)})

        def do_profile():
            payload = profile_table(columns, rows, dictionary)
            write_json(os.path.join(self.work, "02_profile.json"), payload)
            return payload

        profile = self.run_step("profile", primary_hash, do_profile,
                                ["02_profile.json"], rows_in=len(rows))

        def do_clean():
            payload, anomalies = clean_table(columns, rows, profile,
                                             self.plan)
            self.anomalies.extend(dict(a, step="clean") for a in anomalies)
            write_json(os.path.join(self.work, "03_clean.json"), payload)
            self._write_csv(os.path.join(self.work, "cleaned.csv"),
                            columns, payload["rows"])
            return payload

        clean = self.run_step("clean", primary_hash, do_clean,
                              ["03_clean.json", "cleaned.csv"],
                              rows_in=len(rows))
        if clean["row_count"] == 0:
            raise SourceDataError(
                "cleaning removed every row (see cleaning log); check the "
                "required-column and duplicate rules against the source")

        def do_analyze():
            payload, anomalies = analyze(columns, clean["rows"], profile,
                                         self.plan, source)
            self.anomalies.extend(dict(a, step="analyze")
                                  for a in anomalies)
            # row-count metrics live with the others for lineage
            base = {"step": "analyze", "columns": columns,
                    "source_file": source.get("file"),
                    "source_sha256": source.get("sha256"),
                    "cleaning_rules": "see 03_clean.json cleaning_log",
                    "row_ids_sample": [r["_row_id"]
                                       for r in clean["rows"][:10]],
                    "unit": None, "note": None}
            payload["metrics"] = [
                dict(base, metric_id="rows_raw", label="Raw rows",
                     value=ingest["row_count"], n=ingest["row_count"],
                     formula="data rows in source snapshot",
                     filter="all source rows"),
                dict(base, metric_id="rows_cleaned", label="Cleaned rows",
                     value=clean["row_count"], n=clean["row_count"],
                     formula="rows after cleaning rules",
                     filter="cleaned table"),
                dict(base, metric_id="rows_removed", label="Rows removed",
                     value=clean["rows_removed"], n=ingest["row_count"],
                     formula="rows_raw - rows_cleaned",
                     filter="see cleaning log for per-rule counts"),
            ] + payload["metrics"]
            write_json(os.path.join(self.work, "04_statistics.json"),
                       payload)
            write_json(os.path.join(self.work, "04_metrics.json"),
                       {"metrics": payload["metrics"]})
            return payload

        analysis = self.run_step("analyze", primary_hash, do_analyze,
                                 ["04_statistics.json", "04_metrics.json"],
                                 rows_in=clean["row_count"])

        def do_charts():
            payload, data_rows = make_charts(columns, clean["rows"],
                                             profile, self.plan, analysis,
                                             self.work)
            write_json(os.path.join(self.work, "05_charts.json"), payload)
            self._write_chart_data(data_rows)
            return payload

        charts_payload = self.run_step(
            "charts", primary_hash, do_charts,
            ["05_charts.json", "chart_data.csv"],
            rows_in=clean["row_count"])

        write_json(os.path.join(self.work, "anomalies.json"),
                   self.dedup_anomalies())

        def do_report():
            text, cited = reportlib.build_report(self.work, question)
            with open(os.path.join(self.output, "report.md"), "w",
                      encoding="utf-8") as fh:
                fh.write(text)
            with open(os.path.join(self.work, "06_report.md"), "w",
                      encoding="utf-8") as fh:
                fh.write(text)
            payload = {"report_path": "report.md", "metrics_cited": cited}
            write_json(os.path.join(self.work, "06_report.json"), payload)
            return payload

        self.run_step("report", primary_hash, do_report,
                      ["06_report.json", "06_report.md"],
                      rows_in=clean["row_count"])

        def do_verify():
            metrics = {m["metric_id"]: m for m in analysis["metrics"]}
            with open(os.path.join(self.output, "report.md"),
                      encoding="utf-8") as fh:
                check = lineagelib.verify_report(metrics, fh.read())
            row_check = {
                "rows_raw": ingest["row_count"],
                "rows_cleaned": clean["row_count"],
                "rows_removed": clean["rows_removed"],
                "arithmetic_ok": ingest["row_count"]
                - clean["rows_removed"] == clean["row_count"]}
            payload = {"report_numbers_ok": check["ok"],
                       "report_check": check, "row_count_check": row_check,
                       "contracts_checked": ["ingest", "profile", "clean",
                                             "analyze", "charts", "report"],
                       "ok": check["ok"] and row_check["arithmetic_ok"]}
            write_json(os.path.join(self.work, "07_verification.json"),
                       payload)
            if not payload["ok"]:
                raise StepLogicError(
                    "verification failed: %s" % json.dumps(payload)[:500])
            return payload

        verification = self.run_step("verify", primary_hash, do_verify,
                                     ["07_verification.json"],
                                     rows_in=clean["row_count"])

        # deliverables into output/
        result = reportlib.build_result(self.work, self.output,
                                        self.case_id, self.case_json,
                                        question, status="complete")
        write_json(os.path.join(self.output, "result.json"), result)
        self._copy_deliverables(charts_payload)
        return {"status": "complete", "rows_raw": ingest["row_count"],
                "rows_cleaned": clean["row_count"],
                "charts": [c["file"] for c in charts_payload["charts"]],
                "verification_ok": verification["ok"],
                "anomalies": len(self.anomalies)}

    def _write_csv(self, path, columns, rows):
        with open(path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["_row_id"] + columns)
            for r in rows:
                writer.writerow([r.get("_row_id")]
                                + ["" if r.get(c) is None else r.get(c)
                                   for c in columns])

    def _write_chart_data(self, data_rows):
        path = os.path.join(self.work, "chart_data.csv")
        keys = []
        for r in data_rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(keys or ["chart"])
            for r in data_rows:
                writer.writerow([r.get(k, "") for k in keys])

    def _copy_deliverables(self, charts_payload):
        import shutil
        mapping = {"cleaned.csv": "cleaned.csv",
                   "raw_snapshot.csv": "raw_snapshot.csv",
                   "chart_data.csv": "chart_data.csv",
                   "step_ledger.json": "step_ledger.json",
                   "02_profile.json": "profile.json",
                   "04_statistics.json": "statistics.json",
                   "04_metrics.json": "metrics.json",
                   "07_verification.json": "verification.json"}
        for src_name, dst_name in mapping.items():
            src = os.path.join(self.work, src_name)
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(self.output, dst_name))
        clean = json.load(open(os.path.join(self.work, "03_clean.json"),
                               encoding="utf-8"))
        write_json(os.path.join(self.output, "cleaning_log.json"),
                   {"cleaning_log": clean["cleaning_log"],
                    "rows_removed": clean["rows_removed"],
                    "missing_policy_summary":
                        clean["missing_policy_summary"],
                    "outlier_policy_summary":
                        clean["outlier_policy_summary"]})
        for c in charts_payload.get("charts", []):
            src = os.path.join(self.work, c["file"])
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(self.output, c["file"]))

    def write_partial(self, exc):
        """Honest partial deliverables after a step failure."""
        write_json(os.path.join(self.work, "anomalies.json"),
                   self.dedup_anomalies())
        failed = [s for s in self.ledger["steps"]
                  if s.get("status") == "failed"]
        result = {
            "case_id": self.case_id, "status": "partial",
            "question": self.plan.get("question", ""),
            "summary": "Pipeline stopped at step %s (%s): %s"
                       % (failed[-1]["step"] if failed else "?",
                          failed[-1].get("error_class") if failed else "?",
                          exc),
            "main_results": {}, "metrics": [], "artifacts": {},
            "sources": [{"file": os.path.basename(self.inputs[0])}],
            "methods": [], "quality_checks": {},
            "anomalies": self.anomalies,
            "uncertainty": ["results are partial; see step_ledger.json"],
            "limitations": ["fix the failed step cause and re-run; "
                            "completed steps are reused from checkpoints"],
            "change_records": [],
            "step_ledger": self.ledger["steps"]}
        if self.case_json and os.path.exists(self.case_json):
            try:
                case = json.load(open(self.case_json, encoding="utf-8"))
                result["case_id"] = result["case_id"] or \
                    case.get("case_id") or case.get("id")
                for key in reportlib.contract_fields_of(
                        case.get("output_contract")):
                    result.setdefault(key, None)
            except ValueError:
                pass
        write_json(os.path.join(self.output, "result.json"), result)
        write_json(os.path.join(self.output, "step_ledger.json"),
                   self.ledger)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--input", action="append", required=True,
                     help="data file; repeat for secondary inputs")
    run.add_argument("--plan", help="analysis plan JSON (optional)")
    run.add_argument("--work", default="/app/work")
    run.add_argument("--output", default="/app/output")
    run.add_argument("--case-json")
    run.add_argument("--case-id")
    run.add_argument("--query", help="SQL query for SQLite/.sql inputs")
    run.add_argument("--table", help="SQLite table name")
    run.add_argument("--force", action="store_true",
                     help="ignore checkpoints and re-run every step")
    status = sub.add_parser("status")
    status.add_argument("--work", default="/app/work")
    args = ap.parse_args(argv)

    if args.cmd == "status":
        path = os.path.join(args.work, "step_ledger.json")
        if not os.path.exists(path):
            print(json.dumps({"status": "no run found", "work": args.work}))
            return 1
        print(open(path, encoding="utf-8").read())
        return 0

    plan = {}
    if args.plan:
        try:
            with open(args.plan, encoding="utf-8") as fh:
                plan = json.load(fh)
        except (OSError, ValueError) as exc:
            print(json.dumps({"status": "bad_plan", "error": str(exc)}))
            return 3
    for path in args.input:
        if not os.path.exists(path):
            print(json.dumps({"status": "missing_input", "file": path}))
            return 3
    pipe = Pipeline(args.input, plan, args.work, args.output,
                    case_json=args.case_json, case_id=args.case_id,
                    force=args.force, query=args.query, table=args.table)
    try:
        summary = pipe.run()
    except (SourceDataError, StepLogicError,
            contracts.ContractError) as exc:
        pipe.write_partial(exc)
        print(json.dumps({"status": "partial", "error": str(exc),
                          "ledger": os.path.join(args.work,
                                                 "step_ledger.json")},
                         ensure_ascii=False))
        return 2
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
