#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 3 - check: recompute every number from cleaned.csv and audit the report.

This script trusts *nothing* that analyze.py wrote except the analysis plan (which
variables, which test, alpha, tolerances).  Every statistic is recomputed from
the cleaned rows, every claim is re-derived, and every printed number is checked
against the artifact that contains it:

  * analysis.json statistics  -> recomputed values, units, rounding
  * report.md                 -> every claim text must appear verbatim
  * figure_spec.json          -> box statistics recomputed from cleaned.csv
  * figure.svg                -> must be well-formed XML (no binary)
  * raw_snapshot.csv + cleaned.csv -> duplicate / exclusion accounting
  * result.json (--draft-result)   -> contract fields, evidence, claims, units

Exit codes: 0 all checks pass, 1 at least one error, 2 bad arguments.
Warnings never fail the run unless --strict is given.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import xml.dom.minidom

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

CANONICAL_REQUIRED = ["case_id", "status", "summary", "results", "statistics",
                      "cleaning", "evidence", "figure", "report", "uncertainties",
                      "quality"]

PLACEHOLDER_PATTERN = re.compile(
    r"(?i)\b(todo|tbd|fixme|placeholder|lorem ipsum|xxx+)\b|待补|待填|尚未填写|示例结论")

META_COLUMNS = ("_row_id", "_source_row", "_source_file", "_qc_status", "_qc_notes",
                "_used_in_analysis")

STATUS_VOCABULARY = ("completed", "partial", "failed")


# ---------------------------------------------------------------------------
# result collector
# ---------------------------------------------------------------------------
class Audit:
    def __init__(self):
        self.items = []

    def _add(self, cid, name, ok, detail, severity="error"):
        self.items.append({"id": cid, "check": name, "ok": bool(ok),
                           "severity": severity if not ok else "ok", "detail": detail})
        return ok

    def ok(self, cid, name, detail=""):
        return self._add(cid, name, True, detail)

    def check(self, cid, name, ok, detail=""):
        return self._add(cid, name, ok, detail)

    def error(self, cid, name, detail=""):
        return self._add(cid, name, False, detail, "error")

    def warn(self, cid, name, detail=""):
        return self._add(cid, name, False, detail, "warning")

    @property
    def errors(self):
        return [item for item in self.items if not item["ok"] and item["severity"] == "error"]

    @property
    def warnings(self):
        return [item for item in self.items if not item["ok"] and item["severity"] == "warning"]

    def passed(self):
        return len(self.errors)


# ---------------------------------------------------------------------------
# numeric helpers
# ---------------------------------------------------------------------------
def approx(a, b, tol):
    if a is None or b is None:
        return False
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    try:
        a = float(a)
        b = float(b)
    except (TypeError, ValueError):
        return False
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def numbers_in(text):
    return [float(item) for item in re.findall(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(text))]


def fmt_present(stat, report_text):
    """The rounded value printed by the report must match the stored value."""
    reported = stat.get("reported_text")
    value = stat.get("value")
    if reported is None:
        return False, "statistic %r has no reported_text" % stat.get("id")
    if value is None:
        return reported.strip().upper() == "NA", "value is None but reported_text=%r" % reported
    text = str(reported).strip()
    if text.upper() == "NA":
        return False, "reported_text is NA but the value is %r" % value
    try:
        parsed = float(text)
    except ValueError:
        return False, "reported_text=%r is not a number" % text
    if "e" in text.lower():
        mantissa, exponent = text.lower().split("e")
        decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
        tolerance = max(abs(float(value)) * 0.5 * 10 ** (-decimals), 1e-300)
    else:
        decimals = len(text.split(".")[1]) if "." in text else 0
        tolerance = 0.5 * 10 ** (-decimals)
    if abs(parsed - float(value)) > tolerance + abs(float(value)) * 1e-12:
        return False, "reported_text=%r does not round to the value %r" % (text, value)
    return True, ""


# ---------------------------------------------------------------------------
# loading
# ---------------------------------------------------------------------------
def load_optional(path, label, audit):
    if not path or not os.path.isfile(path):
        audit.error("E_ARTIFACT", "%s is missing" % label, path or "(no path)")
        return None
    payload = C.read_json(path)
    if payload is None:
        audit.error("E_ARTIFACT", "%s is not valid JSON" % label, path)
    return payload


def read_table(path, label, audit):
    if not os.path.isfile(path):
        audit.error("E_ARTIFACT", "%s is missing" % label, path)
        return [], []
    try:
        headers, rows, encoding = C.read_csv_dicts(path)
    except (OSError, ValueError) as exc:
        audit.error("E_ARTIFACT", "%s unreadable" % label, "%s: %s" % (path, exc))
        return [], []
    audit.ok("A_TABLE", "%s loaded (%d rows, %d columns, %s)" % (label, len(rows), len(headers), encoding))
    return headers, rows


def data_columns(headers):
    return [header for header in headers if header not in META_COLUMNS]


def is_used(row):
    return C.norm_space(row.get("_used_in_analysis", "")).lower() in ("true", "1", "yes", "y")


# ---------------------------------------------------------------------------
# recomputation
# ---------------------------------------------------------------------------
def grouped_values(rows, group_column, value_column):
    groups = {}
    for row in rows:
        number, _status = C.parse_number(row.get(value_column, ""))
        if number is None:
            continue
        if group_column:
            label = C.norm_space(row.get(group_column, "")) or "(blank)"
        else:
            label = "all"
        groups.setdefault(label, []).append(number)
    return groups


def recompute_descriptives(rows, group_column, value_column):
    groups = grouped_values(rows, group_column, value_column)
    out = {}
    for label, values in groups.items():
        out[label] = C.describe(values) if values else {}
    return out


def rerun_inference(inference, rows):
    """Recompute the inferential test from the cleaned rows."""
    test = (inference or {}).get("test")
    alpha = (inference or {}).get("alpha", 0.05)
    if test == "welch_t":
        group_column = inference.get("group_column")
        value_column = inference.get("value_column")
        labels = list(inference.get("groups") or [])
        groups = grouped_values(rows, group_column, value_column)
        if len(labels) != 2 or any(label not in groups for label in labels):
            raise ValueError("cannot rebuild the two groups %r from cleaned.csv" % labels)
        return C.welch_ttest(groups[labels[0]], groups[labels[1]], alpha)
    if test in ("anova", "anova_oneway"):
        group_column = inference.get("group_column")
        value_column = inference.get("value_column")
        labels = list(inference.get("groups") or [])
        groups = grouped_values(rows, group_column, value_column)
        ordered = [groups[label] for label in labels if label in groups]
        if len(ordered) < 2:
            raise ValueError("cannot rebuild ANOVA groups from cleaned.csv")
        return C.anova_oneway(ordered, alpha)
    if test in ("pearson", "spearman", "pearson_r", "spearman_rho"):
        x_column = inference.get("x_column")
        y_column = inference.get("y_column")
        xs, ys = [], []
        for row in rows:
            x, _ = C.parse_number(row.get(x_column, ""))
            y, _ = C.parse_number(row.get(y_column, ""))
            if x is not None and y is not None:
                xs.append(x)
                ys.append(y)
        if len(xs) < 3:
            raise ValueError("fewer than 3 complete pairs for %s" % test)
        return (C.pearson(xs, ys, alpha) if test in ("pearson", "pearson_r")
                else C.spearman(xs, ys, alpha))
    if test in ("chi2", "chi_square", "chi_square_independence"):
        table = inference.get("table") or []
        if not table:
            raise ValueError("chi-square table is missing from analysis.json")
        return C.chi_square_independence(table, alpha)
    if test in (None, "none", "descriptive"):
        return None
    raise ValueError("unsupported test %r: cannot recompute" % test)


def inference_lookup(result, inference):
    """Map the statistic names emitted by analyze.py onto the recomputed result."""
    if result is None:
        return {}
    out = {
        "t": result.get("statistic"),
        "F": result.get("statistic"),
        "chi2": result.get("statistic"),
        "r": result.get("statistic"),
        "rho": result.get("statistic"),
        "p_value": result.get("p_value"),
        "mean_difference": result.get("mean_difference"),
        "se_difference": result.get("se_difference"),
        "r_squared": result.get("r_squared"),
        "n": result.get("n"),
    }
    df = result.get("df")
    if isinstance(df, list) and len(df) == 2:
        out["df_1"] = df[0]
        out["df_2"] = df[1]
        out["df"] = df[0]
    elif df is not None:
        out["df"] = df
    effect = result.get("effect_size") or {}
    for key in ("value", "hedges_g", "omega_squared"):
        if effect.get(key) is not None:
            out[{"value": effect.get("name", "effect"), "hedges_g": "hedges_g",
                 "omega_squared": "omega_squared"}[key]] = effect[key]
    ci = result.get("ci95_difference")
    if ci:
        out["ci95_low"] = ci[0]
        out["ci95_high"] = ci[1]
    ci_r = result.get("ci95_r")
    if ci_r:
        out["ci95_low"] = ci_r[0]
        out["ci95_high"] = ci_r[1]
    return out


def effect_name_map(result):
    effect = (result or {}).get("effect_size") or {}
    return effect.get("name"), effect


# ---------------------------------------------------------------------------
# statistics verification (shared by analysis.json and result.json)
# ---------------------------------------------------------------------------
def verify_statistics(stats, desc_recomputed, inf_result, inference, inf_lookup, unit_by_header,
                      unit_by_name, report_text, audit, tol, label):
    if not isinstance(stats, list) or not stats:
        audit.error("E_STATS", "%s has no statistics list" % label)
        return 0
    checked = 0
    for stat in stats:
        if not isinstance(stat, dict):
            audit.error("E_STATS", "%s statistic is not an object" % label, repr(stat)[:120])
            continue
        sid = stat.get("id") or "%s:%s" % (stat.get("name"), stat.get("group"))
        name = stat.get("name")
        kind = stat.get("kind")
        expected = None
        if kind == "descriptive" or (kind is None and name in desc_recomputed.get(stat.get("group") or "", {})):
            group = stat.get("group") or "all"
            desc = desc_recomputed.get(group) or {}
            if name in ("ci95_low", "ci95_high"):
                pair = desc.get("ci95_mean") or [None, None]
                expected = pair[0] if name == "ci95_low" else pair[1]
            else:
                expected = desc.get(name)
            source = "describe(%s, n=%d)" % (group, desc.get("n", 0) or 0)
        elif kind == "inference":
            expected = inf_lookup.get(name)
            source = "inference %s" % (inf_result or {}).get("test", "?")
        else:
            audit.error("E_STATS", "statistic %s has an unknown kind %r" % (sid, kind))
            continue

        if expected is None and stat.get("value") is not None:
            audit.error("E_STATS", "statistic %s (%s) has no recomputation path" % (sid, name))
            continue
        checked += 1

        if not approx(expected, stat.get("value"), tol):
            audit.error("E_STAT_VALUE", "statistic %s mismatch" % sid,
                        "stored=%r recomputed=%r (%s)" % (stat.get("value"), expected, source))
            continue

        good, detail = fmt_present(stat, report_text)
        audit.check("E_STAT_ROUNDING", "statistic %s rounding" % sid, good, detail)

        expected_unit = ""
        if not C.is_unitless(name or ""):
            if stat.get("inference_id"):
                if (inf_result or {}).get("test") in ("pearson_r", "spearman_rho"):
                    expected_unit = ""
                else:
                    expected_unit = str(unit_by_header.get(
                        (inference or {}).get("value_column") or "", "") or "")
            else:
                column = stat.get("column") or stat.get("column_name") or ""
                expected_unit = unit_by_header.get(column, unit_by_name.get(column, ""))
        stored_unit = str(stat.get("unit", "") or "")
        audit.check("E_UNIT", "statistic %s unit" % sid, stored_unit == expected_unit,
                    "stored unit=%r expected unit=%r" % (stored_unit, expected_unit))
    return checked


# ---------------------------------------------------------------------------
# claims verification
# ---------------------------------------------------------------------------
DIRECTION_WORDS = {
    "higher": ("高于", "高 ", "更高", "higher", "greater", "larger", "above"),
    "lower": ("低于", "低 ", "更低", "lower", "smaller", "less", "below"),
}


def text_direction(text, group_names):
    """Return (direction, group) found in the text, else (None, None)."""
    text = str(text)
    for name in group_names:
        if not name:
            continue
        position = text.find(name)
        if position < 0:
            continue
        window = text[position:position + len(name) + 24]
        for direction, words in DIRECTION_WORDS.items():
            if any(word in window for word in words):
                return direction, name
    for direction, words in DIRECTION_WORDS.items():
        if any(word in text for word in words):
            return direction, None
    return None, None


def verify_claims(claims, desc_recomputed, inf_result, inf_lookup, cleaning_counts,
                  figure, evidence_ids, audit, tol, label):
    if not isinstance(claims, list) or not claims:
        audit.error("E_CLAIM", "%s has no claims list" % label)
        return 0
    groups = list((inf_result or {}).get("groups") or [])
    mean_a = (inf_result or {}).get("mean_a")
    mean_b = (inf_result or {}).get("mean_b")
    checked = 0
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        cid = claim.get("id") or "(no id)"
        text = claim.get("text") or ""
        kind = claim.get("kind") or ""
        checked += 1

        evidence = claim.get("evidence")
        if evidence is not None and evidence_ids:
            refs = evidence if isinstance(evidence, list) else [evidence]
            missing = [ref for ref in refs if ref not in evidence_ids]
            audit.check("E_CLAIM_EVIDENCE", "claim %s evidence resolves" % cid, not missing,
                        "unknown evidence ids: %s" % missing)
        elif not evidence:
            audit.error("E_CLAIM_EVIDENCE", "claim %s has no evidence reference" % cid, text[:80])

        if PLACEHOLDER_PATTERN.search(text):
            audit.error("E_PLACEHOLDER", "claim %s contains a placeholder" % cid, text[:80])

        if kind == "significance":
            expected_p = (inf_result or {}).get("p_value")
            alpha = (inf_result or {}).get("alpha", 0.05) or 0.05
            audit.check("E_CLAIM_P", "claim %s p-value matches the test" % cid,
                        approx(claim.get("p_value", claim.get("value")), expected_p, tol),
                        "claim p=%r recomputed p=%r" % (claim.get("p_value", claim.get("value")), expected_p))
            significant = bool(expected_p is not None and expected_p < alpha)
            audit.check("E_CLAIM_SIGNIFICANCE", "claim %s significance matches alpha" % cid,
                        bool(claim.get("significant")) == significant,
                        "claim significant=%r expected=%r (alpha=%r)" % (claim.get("significant"), significant, alpha))
            if expected_p is not None and C.fmt_p(expected_p) not in text:
                audit.error("E_CLAIM_TEXT", "claim %s text does not print p=%s" % (cid, C.fmt_p(expected_p)), text[:100])
        elif kind == "direction":
            expected_diff = (inf_result or {}).get("mean_difference")
            audit.check("E_CLAIM_VALUE", "claim %s value matches the mean difference" % cid,
                        approx(claim.get("value"), expected_diff, tol),
                        "claim value=%r recomputed=%r" % (claim.get("value"), expected_diff))
            expected_direction = None
            if mean_a is not None and mean_b is not None:
                expected_direction = "higher" if mean_a > mean_b else ("lower" if mean_a < mean_b else "equal")
            audit.check("E_CLAIM_DIRECTION", "claim %s direction matches the data" % cid,
                        claim.get("direction") == expected_direction,
                        "claim direction=%r recomputed=%r (mean_a=%r, mean_b=%r, %r)"
                        % (claim.get("direction"), expected_direction, mean_a, mean_b, groups))
            found, named_group = text_direction(text, groups)
            if found and expected_direction and found != expected_direction:
                audit.error("E_CLAIM_DIRECTION_TEXT", "claim %s text contradicts the data" % cid,
                            "text says %r but the recomputed difference is %r" % (found, expected_direction))
            if claim.get("value") is not None and C.fmt_value(claim.get("value")) not in text:
                audit.error("E_CLAIM_TEXT", "claim %s text does not print its value" % cid, text[:100])
        elif kind == "effect_size":
            effect_value = (inf_lookup or {}).get("cohens_d", (inf_lookup or {}).get("r_squared"))
            audit.check("E_CLAIM_VALUE", "claim %s effect size matches" % cid,
                        approx(claim.get("value"), effect_value, tol),
                        "claim value=%r recomputed=%r" % (claim.get("value"), effect_value))
        elif kind == "descriptive":
            group = (claim.get("groups") or [None])[0]
            mean = (desc_recomputed.get(group) or {}).get("mean")
            audit.check("E_CLAIM_VALUE", "claim %s group mean matches" % cid,
                        approx(claim.get("value"), mean, tol),
                        "claim value=%r recomputed mean=%r for group %r" % (claim.get("value"), mean, group))
        elif kind == "data_quality":
            value = claim.get("value")
            if isinstance(value, dict):
                for key, expected in (("rows_loaded", cleaning_counts.get("rows_loaded")),
                                      ("rows_analyzed", cleaning_counts.get("rows_analyzed")),
                                      ("duplicates_removed", cleaning_counts.get("duplicates_removed"))):
                    if key in value and value[key] != expected:
                        audit.error("E_CLAIM_VALUE", "claim %s count %s mismatch" % (cid, key),
                                    "claim=%r recomputed=%r" % (value[key], expected))
        elif kind == "figure":
            if figure:
                claim_chart = claim.get("chart", claim.get("value"))
                audit.check("E_CLAIM_VALUE", "claim %s figure type matches" % cid,
                            claim_chart == figure.get("chart_type"),
                            "claim=%r figure=%r" % (claim_chart, figure.get("chart_type")))
        else:
            audit.warn("E_CLAIM_KIND", "claim %s has an unrecognised kind %r" % (cid, kind), text[:80])
    return checked


# ---------------------------------------------------------------------------
# cleaning / accounting
# ---------------------------------------------------------------------------
def verify_cleaning(analysis, cleaned_headers, cleaned_rows, raw_headers, raw_rows, audit, tol):
    cleaning = analysis.get("cleaning") or {}
    counts = cleaning.get("counts") or {}
    if not counts:
        audit.error("E_CLEANING", "analysis.json has no cleaning counts")
        return

    loaded = as_float(counts.get("rows_loaded"))
    duplicates = as_float(counts.get("duplicates_removed")) or 0
    after = as_float(counts.get("rows_after_dedupe"))
    analyzed = as_float(counts.get("rows_analyzed"))
    excluded = as_float(counts.get("excluded_total")) or 0

    used_rows = [row for row in cleaned_rows if is_used(row)]
    audit.check("E_COUNT_APPLIED", "rows_analyzed equals the used rows in cleaned.csv",
                analyzed == len(used_rows),
                "counts=%r used_rows=%d" % (analyzed, len(used_rows)))
    audit.check("E_COUNT_CLEANED", "cleaned.csv row count equals rows_after_dedupe",
                after == len(cleaned_rows), "counts=%r cleaned=%d" % (after, len(cleaned_rows)))
    if loaded is not None:
        audit.check("E_COUNT_LOADED", "rows_loaded equals the raw snapshot",
                    loaded == len(raw_rows), "counts=%r snapshot=%d" % (loaded, len(raw_rows)))
        audit.check("E_COUNT_CONSERVATION", "loaded = analyzed + excluded",
                    approx(loaded, (analyzed or 0) + excluded, tol),
                    "%r = %r + %r" % (loaded, analyzed, excluded))
    if after is not None:
        audit.check("E_COUNT_DEDUPE", "loaded - duplicates = rows_after_dedupe",
                    approx((loaded or 0) - duplicates, after, tol),
                    "%r - %r != %r" % (loaded, duplicates, after))

    parts = [as_float(counts.get(key)) or 0 for key in
             ("duplicates_removed", "excluded_missing", "excluded_unparseable",
              "excluded_out_of_range", "excluded_outlier")]
    audit.check("E_COUNT_PARTS", "excluded_total is the sum of its parts",
                approx(sum(parts), excluded, tol), "parts=%r sum=%r total=%r" % (parts, sum(parts), excluded))

    # independent duplicate count from the raw snapshot
    columns = data_columns(raw_headers)
    if columns and raw_rows:
        seen = set()
        duplicate_rows = 0
        keys = []
        for row in raw_rows:
            key = tuple(C.norm_space(row.get(column, "")) for column in columns)
            keys.append(key)
            if key in seen:
                duplicate_rows += 1
            seen.add(key)
        audit.check("E_DUPLICATE_RECOUNT", "duplicate rows recomputed from raw_snapshot",
                    duplicates == duplicate_rows,
                    "analysis says %r, snapshot shows %d" % (duplicates, duplicate_rows))
        cleaned_keys = {tuple(C.norm_space(row.get(column, "")) for column in columns)
                        for row in cleaned_rows}
        audit.check("E_DUPLICATE_SET", "cleaned.csv keeps exactly one row per unique raw row",
                    cleaned_keys == seen,
                    "missing=%d extra=%d" % (len(seen - cleaned_keys), len(cleaned_keys - seen)))

    # every used value is numeric and inside the dictionary bounds declared by case.json
    bounds = cleaning.get("bounds") or {}
    selection = analysis.get("selection") or {}
    value_column = (selection.get("value") or {}).get("column")
    used_values = [C.parse_number(row.get(value_column, ""))[0] for row in used_rows] if value_column else []
    if value_column:
        bad = 0
        for number in used_values:
            if number is None:
                bad += 1
        audit.check("E_USED_VALUES", "every analysed row has a numeric value", bad == 0,
                    "%d non-numeric rows among the analysed rows" % bad)
        spec = bounds.get(value_column) or {}
        low, high = as_float(spec.get("min")), as_float(spec.get("max"))
        if low is not None or high is not None:
            violations = [number for number in used_values
                          if number is not None and ((low is not None and number < low) or
                                                     (high is not None and number > high))]
            audit.check("E_BOUNDS", "no analysed value violates the dictionary bounds", not violations,
                        "bounds=(%r, %r) violations=%r" % (low, high, violations[:5]))

    # the exclusion reasons in cleaned.csv must add up to the counts
    status_counts = {}
    for row in cleaned_rows:
        status_counts[C.norm_space(row.get("_qc_status", ""))] = status_counts.get(
            C.norm_space(row.get("_qc_status", "")), 0) + 1
    ok_rows = status_counts.get("ok", 0)
    excluded_rows = len(cleaned_rows) - len(used_rows)
    audit.check("E_STATUS_COUNTS", "qc status 'ok' marks exactly the analysed rows",
                ok_rows == len(used_rows),
                "ok=%d used=%d status=%r" % (ok_rows, len(used_rows), status_counts))
    audit.check("E_STATUS_COUNTS", "qc status rows add up to the excluded rows",
                excluded_rows == len(cleaned_rows) - ok_rows,
                "excluded=%d status=%r" % (excluded_rows, status_counts))


# ---------------------------------------------------------------------------
# report / figure
# ---------------------------------------------------------------------------
def verify_report(report_text, claims, figure, audit):
    if not report_text:
        audit.error("E_REPORT", "report.md is empty or missing")
        return
    audit.ok("A_REPORT", "report.md loaded (%d chars)" % len(report_text))
    for claim in claims or []:
        text = (claim or {}).get("text")
        if text and text not in report_text:
            audit.error("E_REPORT_CLAIM", "claim %r is missing from report.md" % (claim.get("id")), text[:80])
    if figure and figure.get("path") and os.path.basename(figure["path"]) not in report_text:
        audit.warn("E_REPORT_FIGURE", "report.md does not embed the figure", figure.get("path"))
    found = PLACEHOLDER_PATTERN.search(report_text)
    audit.check("E_PLACEHOLDER", "report.md has no placeholder text", not found,
                "placeholder %r at char %d" % (found.group(0), found.start()) if found else "")
    for heading in ("不确定性", "复现"):
        audit.check("E_REPORT_SECTION", "report.md has a %s section" % heading, heading in report_text)


def recompute_box_series(rows, group_column, value_column, labels):
    groups = grouped_values(rows, group_column, value_column)
    out = {}
    for label in labels:
        values = groups.get(label) or []
        out[label] = C.describe(values) if values else {}
    return out


def verify_report_table(report_text, desc_recomputed, audit, tol):
    """Parse the descriptive table out of report.md and compare it cell by cell."""
    match = re.search(r"(?ms)^##\s*3[^\n]*\n(.*?)(?=^##\s)", report_text or "")
    if not match:
        audit.warn("E_REPORT_TABLE", "report.md has no descriptive table section")
        return
    seen = set()
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 8:
            continue
        group = cells[0]
        if group in ("组", "分组", "Group", "group") or set(group) <= set("-: "):
            continue
        stats = desc_recomputed.get(group)
        if not stats:
            audit.error("E_REPORT_GROUP", "report table has a row for %r that is not in the data" % group)
            continue
        seen.add(group)
        for name, cell in (("n", cells[1]), ("mean", cells[2]), ("sd", cells[3]),
                           ("median", cells[4]), ("q1", cells[5]), ("q3", cells[6])):
            expected = stats.get(name)
            audit.check("E_REPORT_TABLE", "%s %s in the report table" % (group, name),
                        approx(as_float(cell), expected, max(tol, 1e-4)),
                        "cell=%r recomputed=%r" % (cell, expected))
        ci_values = re.findall(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", cells[7])
        pair = stats.get("ci95_mean") or [None, None]
        if len(ci_values) >= 2:
            good = approx(float(ci_values[0]), pair[0], max(tol, 1e-4)) and \
                approx(float(ci_values[1]), pair[1], max(tol, 1e-4))
            audit.check("E_REPORT_TABLE", "%s 95%% CI in the report table" % group, good,
                        "cell=%r recomputed=%r" % (cells[7], pair))
    missing = set(desc_recomputed) - seen
    audit.check("E_REPORT_TABLE", "the report table covers every analysed group", not missing,
                "missing groups: %s" % sorted(missing))


def verify_figure(figure, figure_spec, rows, inference, output_dir, audit, tol):
    path = (figure or {}).get("path")
    if not path:
        audit.error("E_FIGURE", "figure has no path")
        return
    full = path if os.path.isabs(path) else os.path.join(output_dir, path)
    if not os.path.isfile(full):
        audit.error("E_FIGURE", "figure file is missing", full)
        return
    try:
        xml.dom.minidom.parse(full)
        audit.ok("A_FIGURE", "figure.svg parses as XML (%d bytes)" % os.path.getsize(full))
    except Exception as exc:  # noqa: BLE001
        audit.error("E_FIGURE_XML", "figure.svg is not well-formed XML", "%s: %s" % (full, exc))
    if figure_spec is None:
        audit.error("E_FIGURE_SPEC", "figure_spec.json is missing")
        return
    audit.check("E_FIGURE_SPEC", "figure_spec matches analysis.json", 
                figure_spec.get("chart_type") == (figure or {}).get("chart_type"),
                "spec=%r analysis=%r" % (figure_spec.get("chart_type"), (figure or {}).get("chart_type")))
    chart = figure.get("chart_type")
    if chart == "box":
        group_column = (inference or {}).get("group_column")
        value_column = (inference or {}).get("value_column")
        series = figure_spec.get("series") or []
        labels = [item.get("label") for item in series if isinstance(item, dict)]
        recomputed = recompute_box_series(rows, group_column, value_column, labels)
        total = 0
        for item in series:
            if not isinstance(item, dict):
                continue
            label = item.get("label")
            box = item.get("box") or {}
            stats = recomputed.get(label) or {}
            for name in ("q1", "median", "q3", "min", "max"):
                total += 1
                audit.check("E_BOX", "%s %s box %s" % (figure.get("y", {}).get("column", "value"), label, name),
                            approx(box.get(name), stats.get(name), tol),
                            "spec=%r recomputed=%r" % (box.get(name), stats.get(name)))
        audit.check("E_FIGURE_N", "boxplot covers every analysed row",
                    figure_spec.get("n") == sum((item.get("n") or 0) for item in series if isinstance(item, dict)),
                    "n=%r series n=%r" % (figure_spec.get("n"),
                                          [item.get("n") for item in series if isinstance(item, dict)]))
    if figure.get("inference_id") and (inference or {}).get("id") and \
            figure.get("inference_id") != inference.get("id"):
        audit.error("E_FIGURE_LINK", "figure points at a different inference id",
                    "%r != %r" % (figure.get("inference_id"), inference.get("id")))


# ---------------------------------------------------------------------------
# draft result.json audit
# ---------------------------------------------------------------------------
def contract_fields(case):
    entries, fields, contract = C.parse_contract(case)
    return fields or CANONICAL_REQUIRED


NEGATIVE_CLAIM_WORDS = ("不显著", "无显著", "未发现显著", "不存在显著", "未达显著",
                        "no significant", "not significant", "failed to reach")
POSITIVE_CLAIM_WORDS = ("具有统计学意义", "显著", "significant")


def summary_contradicts_data(summary, inference_result):
    """A one-line summary must agree with the test it cites."""
    if not inference_result or inference_result.get("p_value") is None:
        return False
    text = str(summary).lower()
    negative = any(word in text for word in NEGATIVE_CLAIM_WORDS)
    positive = any(word in text for word in POSITIVE_CLAIM_WORDS)
    alpha = inference_result.get("alpha") or 0.05
    if inference_result["p_value"] < alpha:
        return negative
    return positive and not negative


def verify_draft_result(result, case, desc_recomputed, inf_result, inference, inf_lookup, unit_by_header,
                        unit_by_name, evidence_ids, report_text, audit, tol, result_dir):
    if not isinstance(result, dict):
        audit.error("E_RESULT", "result.json is not a JSON object", repr(result)[:80])
        return
    required = contract_fields(case)
    for field in required:
        value = result.get(field)
        empty = value is None or value == "" or value == [] or value == {}
        audit.check("E_MISSING_FIELD", "result.json field %r is filled" % field, not empty,
                    "missing/empty required field" if empty else "")
    status = result.get("status")
    audit.check("E_STATUS", "result.json status is a known value", status in STATUS_VOCABULARY,
                "status=%r allowed=%r" % (status, STATUS_VOCABULARY))
    if status == "completed":
        audit.check("E_STATUS_COMPLETE", "a completed result has an inference",
                    bool((inf_result or {}).get("ok")), "inference not ok but status=completed")
    audit.check("E_CASE_ID", "result.json case_id matches case.json",
                str(result.get("case_id")) == str(C.case_id_of(case)),
                "result=%r case=%r" % (result.get("case_id"), C.case_id_of(case)))

    summary = str(result.get("summary") or "")
    audit.check("E_SUMMARY", "summary states the p-value", "p = " in summary or "p=" in summary,
                summary[:120])
    found = PLACEHOLDER_PATTERN.search(summary)
    audit.check("E_PLACEHOLDER", "summary has no placeholder text", not found,
                found.group(0) if found else "")
    audit.check("E_SUMMARY_CONTRADICTION", "summary agrees with the recomputed test",
                not summary_contradicts_data(summary, inf_result),
                "summary claims significance that the recomputed p-value does not support: %r"
                % summary[:140])

    evidence = result.get("evidence")
    steps = evidence.get("steps") if isinstance(evidence, dict) else evidence
    if not isinstance(steps, list) or len(steps) < 3:
        audit.error("E_EVIDENCE", "evidence must carry at least 3 calculation steps",
                    "got %r" % (type(steps).__name__))
    else:
        for step in steps:
            if not isinstance(step, dict):
                audit.error("E_EVIDENCE", "evidence step is not an object", repr(step)[:80])
                continue
            missing = [key for key in ("id", "action", "inputs", "params", "output", "recompute")
                       if key not in step]
            audit.check("E_EVIDENCE", "evidence step %r is complete" % step.get("id"), not missing,
                        "missing keys: %s" % missing)

    verify_statistics(result.get("statistics"), desc_recomputed, inf_result, inference, inf_lookup,
                      unit_by_header, unit_by_name, report_text, audit, tol, "result.json")
    verify_claims(result.get("claims"), desc_recomputed, inf_result, inf_lookup,
                  (result.get("cleaning") or {}).get("counts") or {}, result.get("figure"),
                  evidence_ids, audit, tol, "result.json")

    figure = result.get("figure")
    if isinstance(figure, dict):
        path = figure.get("path")
        if path:
            full = path if os.path.isabs(path) else os.path.join(result_dir, os.path.basename(path))
            audit.check("E_RESULT_FIGURE", "result.figure path exists", os.path.isfile(full), full)
    report = result.get("report")
    if isinstance(report, dict) and report.get("path"):
        full = report["path"] if os.path.isabs(report["path"]) else os.path.join(result_dir, os.path.basename(report["path"]))
        audit.check("E_RESULT_REPORT", "result.report path exists", os.path.isfile(full), full)
    quality = result.get("quality")
    if isinstance(quality, dict):
        audit.check("E_RESULT_QUALITY", "result.quality.status is passed",
                    quality.get("status") == "passed", "quality=%r" % (quality.get("status"),))


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def build_parser():
    parser = argparse.ArgumentParser(
        prog="check_analysis.py",
        description="Independently recompute the analysis from cleaned.csv, audit units, claims, "
                    "figure and (optionally) a drafted result.json.",
        epilog="Exit codes: 0 pass, 1 verification failure, 2 bad arguments.",
    )
    parser.add_argument("--input", default="/input", help="directory with case.json and task.md")
    parser.add_argument("--work", default="/app/work", help="scratch directory with analysis.json")
    parser.add_argument("--output", default="/app/output", help="deliverable directory to audit")
    parser.add_argument("--draft-result", default=None,
                        help="also verify this result.json (default: <output>/result.json if present)")
    parser.add_argument("--no-result", action="store_true",
                        help="skip the result.json audit even when the file exists")
    parser.add_argument("--tolerance", type=float, default=1e-6,
                        help="relative tolerance for recomputed values (default 1e-6)")
    parser.add_argument("--strict", action="store_true", help="treat warnings as errors")
    parser.add_argument("--quiet", action="store_true", help="only print the summary line")
    return parser


def main(argv=None):
    C.setup_stdout()
    args = build_parser().parse_args(argv)
    if args.tolerance <= 0:
        print("error: --tolerance must be > 0", file=sys.stderr)
        return 2
    audit = Audit()

    case, task_text, case_warnings = C.load_case(args.input)
    analysis = load_optional(os.path.join(args.output, "analysis.json"), "analysis.json", audit) or {}
    explore = load_optional(os.path.join(args.work, "explore.json"), "explore.json", audit) or {}
    evidence = load_optional(os.path.join(args.output, "evidence.json"), "evidence.json", audit) or {}
    figure_spec = load_optional(os.path.join(args.output, "figure_spec.json"), "figure_spec.json", audit) or {}

    cleaned_headers, cleaned_rows = read_table(os.path.join(args.output, "cleaned.csv"), "cleaned.csv", audit)
    raw_headers, raw_rows = read_table(os.path.join(args.output, "raw_snapshot.csv"), "raw_snapshot.csv", audit)
    report_path = os.path.join(args.output, "report.md")
    report_text = ""
    if os.path.isfile(report_path):
        try:
            with open(report_path, encoding="utf-8", errors="replace") as handle:
                report_text = handle.read()
        except OSError as exc:
            audit.error("E_REPORT", "report.md unreadable", str(exc))

    selection = analysis.get("selection") or {}
    inference = analysis.get("inference") or {}
    group_column = (selection.get("group") or {}).get("column")
    value_column = (selection.get("value") or {}).get("column")
    if not value_column:
        value_column = inference.get("value_column")

    unit_by_header = {column["header"]: column.get("unit", "") for column in explore.get("columns", [])}
    unit_by_name = {column.get("name") or column["header"]: column.get("unit", "")
                    for column in explore.get("columns", [])}

    used_rows = [row for row in cleaned_rows if is_used(row)]
    desc_recomputed = recompute_descriptives(used_rows, group_column, value_column)
    try:
        inf_result = rerun_inference(inference, used_rows)
        inf_lookup = inference_lookup(inf_result, inference)
    except Exception as exc:  # noqa: BLE001
        audit.error("E_INFERENCE", "cannot recompute the inferential test", "%s: %s" % (type(exc).__name__, exc))
        inf_result, inf_lookup = None, {}

    if not evidence or not evidence.get("steps"):
        audit.error("E_EVIDENCE", "evidence.json has no steps")
    evidence_ids = {str(step.get("id")) for step in (evidence.get("steps") or [])
                    if isinstance(step, dict)}

    stats_checked = verify_statistics(analysis.get("statistics"), desc_recomputed, inf_result,
                                      inference,
                                      inf_lookup, unit_by_header, unit_by_name, report_text,
                                      audit, args.tolerance, "analysis.json")
    claims_checked = verify_claims(analysis.get("claims"), desc_recomputed, inf_result, inf_lookup,
                                   (analysis.get("cleaning") or {}).get("counts") or {},
                                   analysis.get("figure"), evidence_ids, audit, args.tolerance,
                                   "analysis.json")
    verify_cleaning(analysis, cleaned_headers, cleaned_rows, raw_headers, raw_rows, audit, args.tolerance)
    verify_report(report_text, analysis.get("claims"), analysis.get("figure"), audit)
    verify_report_table(report_text, desc_recomputed, audit, args.tolerance)
    verify_figure(analysis.get("figure"), figure_spec, used_rows, inference, args.output, audit,
                  args.tolerance)

    draft_path = args.draft_result or os.path.join(args.output, "result.json")
    if not args.no_result and os.path.isfile(draft_path):
        result = C.read_json(draft_path)
        verify_draft_result(result, case, desc_recomputed, inf_result, inference, inf_lookup,
                            unit_by_header, unit_by_name, evidence_ids, report_text, audit,
                            args.tolerance, os.path.dirname(os.path.abspath(draft_path)))
        audit.ok("A_RESULT", "result.json audited", draft_path)

    failed = audit.passed()
    quality = {
        "schema_version": C.SCHEMA_VERSION,
        "case_id": C.case_id_of(case),
        "generated_by": "check_analysis.py",
        "status": "failed" if failed else "passed",
        "errors": len(audit.errors),
        "warnings": len(audit.warnings),
        "checks_total": len(audit.items),
        "counts": {"statistics_checked": stats_checked, "claims_checked": claims_checked,
                   "rows_used": len(used_rows), "rows_cleaned": len(cleaned_rows)},
        "tolerance": args.tolerance,
        "recomputed": {
            "test": (inf_result or {}).get("test"),
            "statistic": (inf_result or {}).get("statistic"),
            "p_value": (inf_result or {}).get("p_value"),
            "mean_difference": (inf_result or {}).get("mean_difference"),
            "descriptives": {label: {key: desc.get(key) for key in
                                     ("n", "mean", "sd", "median", "q1", "q3")}
                             for label, desc in desc_recomputed.items()},
        },
        "checks": audit.items,
        "artifacts": {},
        "case_warnings": case_warnings,
    }
    for name in ("analysis.json", "cleaned.csv", "raw_snapshot.csv", "report.md",
                 "figure.svg", "figure_spec.json", "evidence.json", "result.json"):
        path = os.path.join(args.output, name)
        if os.path.isfile(path):
            quality["artifacts"][name] = {"bytes": C.file_bytes(path),
                                          "sha256": C.sha256_file(path)}
    quality_path = os.path.join(args.output, "quality.json")
    C.write_json(quality_path, quality)

    if not args.quiet:
        for item in audit.items:
            if item["ok"]:
                continue
            stream = sys.stderr if item["severity"] == "error" else sys.stdout
            print("  %s %s: %s" % (item["severity"], item["id"], item["detail"] or item["check"]),
                  file=stream)
        print("check_analysis: %d checks, %d errors, %d warnings; statistics=%d claims=%d"
              % (len(audit.items), len(audit.errors), len(audit.warnings),
                 stats_checked, claims_checked))
    if failed:
        print("check_analysis: FAIL (quality.json written)", file=sys.stderr)
        return 1
    if args.strict and audit.warnings:
        print("check_analysis: FAIL under --strict (%d warnings)" % len(audit.warnings), file=sys.stderr)
        return 1
    print("check_analysis: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
