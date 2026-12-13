#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Design resolution and assumption-gated test selection.

This module is the decision layer: it turns a case specification (or the
data-driven fallback when the case gives no explicit comparison) into concrete
comparisons, computes the assumption checks those comparisons need, and picks a
method from a documented rule table.

The rule table (also shipped as ``resources/method-selection.md``):

    independent, 2 groups
        normal (all groups, testable) and min n >= 5    -> Welch t
        normal but min n < 5                            -> Mann-Whitney (exact p)
        normality rejected / skewness > 1.5             -> Mann-Whitney
    independent, 3+ groups
        normal + equal variances (Levene p >= alpha)    -> one-way ANOVA + eta^2
        normal + unequal variances                      -> Welch ANOVA
        otherwise                                       -> Kruskal-Wallis + epsilon^2
    paired, 2 conditions
        differences normal (n >= 8, not rejected)       -> paired t + dz
        otherwise                                       -> Wilcoxon signed-rank
    categorical association
        any expected cell < 5 and table is 2x2          -> Fisher exact
        otherwise                                       -> Pearson chi-square + Cramer's V
    two numeric variables
        both normal                                     -> Pearson r
        otherwise                                       -> Spearman rho

"normal" means: every group with n >= 8 passes D'Agostino-Pearson at alpha, no
group shows |skewness| > 1.5, and no group is too small to assess (n < 8 makes
normality *untestable*, which is not the same as normal).
"""

import os

import common
import stats_core as sc

MIN_GROUP_N = 3          # below this no inference is attempted at all
PREFERRED_GROUP_N = 5    # below this a parametric test is only a sensitivity check
NORMALITY_MIN_N = 8

METHOD_LABELS = {
    "welch_t": "Welch two-sample t test",
    "student_t": "Student two-sample t test",
    "mann_whitney": "Mann-Whitney U test (Wilcoxon rank-sum)",
    "one_way_anova": "one-way ANOVA",
    "welch_anova": "Welch ANOVA",
    "kruskal_wallis": "Kruskal-Wallis test",
    "paired_t": "paired t test",
    "wilcoxon_signed_rank": "Wilcoxon signed-rank test",
    "pearson": "Pearson correlation",
    "spearman": "Spearman rank correlation",
    "chi_square": "Pearson chi-square test",
    "fisher_exact": "Fisher exact test",
}


# ---------------------------------------------------------------------------
# comparison resolution
# ---------------------------------------------------------------------------

def _norm(name):
    return str(name).strip().lower()


def _find_column(table, name):
    if name is None:
        return None
    for col in table["columns"]:
        if _norm(col) == _norm(name):
            return col
    return None


def table_label(table):
    if table is None:
        return None
    base = os.path.basename(table["source"])
    if table.get("sqlite_table"):
        return "%s#%s" % (base, table["sqlite_table"])
    return base


def find_table(tables, columns, hint=None):
    """Pick the table that contains every requested column (hint wins ties)."""
    wanted = [_norm(c) for c in columns if c]
    best, best_score = None, -1
    for table in tables:
        label = _norm(table_label(table))
        score = 0
        if hint and (_norm(hint) in label or _norm(hint) in _norm(table["source"])):
            score += 5
        present = [_find_column(table, c) for c in wanted]
        obtained = sum(1 for c in present if c)
        if obtained < len(wanted):
            continue
        score += obtained * 10 + (1 if table["kind"] == "csv" else 0)
        if score > best_score:
            best, best_score = table, score
    if best is None and tables:
        best = tables[0]
    return best


def resolve_comparison(spec, tables, case, alpha, seed):
    """Normalise one comparison spec (explicit in case.json) into a work item."""
    comp = dict(spec)
    kind = str(comp.get("type") or comp.get("kind") or comp.get("design") or "").lower()
    if kind in ("paired", "paired_t", "repeated", "prepost"):
        kind = "paired"
    elif kind in ("correlation", "corr", "association_numeric"):
        kind = "correlation"
    elif kind in ("categorical", "chi_square", "contingency", "association"):
        kind = "categorical"
    elif kind in ("multi_group", "anova", "three_group", "multi", "independent_multi"):
        kind = "multi_group"
    elif not kind:
        kind = "two_group"
    comp["kind"] = kind
    comp["alpha"] = float(comp.get("alpha") or alpha)
    comp["seed"] = int(comp.get("seed") or seed)
    comp["id"] = comp.get("id") or ("cmp_%s" % (comp.get("outcome") or comp.get("x") or "x"))
    comp["requested_method"] = comp.get("method")
    comp["force"] = bool(comp.get("force_method"))
    comp["correction"] = comp.get("correction") or "holm"
    comp["source"] = comp.get("source", "case")

    if kind == "correlation":
        x_name = comp.get("x") or comp.get("x_col") or comp.get("outcome")
        y_name = comp.get("y") or comp.get("y_col") or comp.get("outcome2")
        table = find_table(tables, [x_name, y_name], comp.get("table"))
        if table is None:
            raise common.CliError("comparison %r: no table with %r and %r"
                                  % (comp["id"], x_name, y_name))
        comp["x"] = _find_column(table, x_name)
        comp["y"] = _find_column(table, y_name)
        if comp["x"] is None or comp["y"] is None:
            raise common.CliError("comparison %r: correlation columns not found in %s"
                                  % (comp["id"], table_label(table)))
        comp["x_name"], comp["y_name"] = comp["x"], comp["y"]
        comp["question"] = comp.get("question") or \
            "Are %s and %s associated?" % (comp["x"], comp["y"])

    elif kind == "paired":
        pre_name = comp.get("pre") or comp.get("outcome") or comp.get("before")
        post_name = comp.get("post") or comp.get("outcome2") or comp.get("after")
        unit_name = comp.get("unit") or comp.get("subject") or comp.get("id_column")
        if post_name:
            table = find_table(tables, [pre_name, post_name], comp.get("table"))
            if table is None:
                raise common.CliError("comparison %r: paired columns not found" % comp["id"])
            comp["pre"] = _find_column(table, pre_name)
            comp["post"] = _find_column(table, post_name)
            if comp["pre"] is None or comp["post"] is None:
                raise common.CliError("comparison %r: paired columns not found in %s"
                                      % (comp["id"], table_label(table)))
            comp["paired_mode"] = "wide"
            comp["outcome"] = comp["pre"]
        elif unit_name:
            condition_name = comp.get("group") or comp.get("condition")
            value_name = comp.get("outcome") or comp.get("value")
            table = find_table(tables, [unit_name, condition_name, value_name], comp.get("table"))
            if table is None:
                raise common.CliError("comparison %r: long-format paired columns not found"
                                      % comp["id"])
            comp["unit"] = _find_column(table, unit_name)
            comp["group"] = _find_column(table, condition_name)
            comp["outcome"] = _find_column(table, value_name)
            if not all(comp.get(k) for k in ("unit", "group", "outcome")):
                raise common.CliError("comparison %r: long-format paired columns not found" % comp["id"])
            comp["paired_mode"] = "long"
        else:
            raise common.CliError("comparison %r: paired design needs 'pre'/'post' columns "
                                  "or 'unit' + 'group' + 'outcome'" % comp["id"])
        comp["question"] = comp.get("question") or \
            "Does %s change between the two paired conditions?" % comp.get("outcome")

    else:
        outcome_name = comp.get("outcome") or comp.get("dependent") or comp.get("y")
        group_name = comp.get("group") or comp.get("factor") or comp.get("between")
        table = find_table(tables, [outcome_name, group_name], comp.get("table"))
        if table is None:
            raise common.CliError("comparison %r: no table with %r and %r"
                                  % (comp["id"], outcome_name, group_name))
        comp["outcome"] = _find_column(table, outcome_name)
        comp["group"] = _find_column(table, group_name)
        if comp["outcome"] is None or comp["group"] is None:
            raise common.CliError("comparison %r: columns not found in %s (outcome=%r group=%r)"
                                  % (comp["id"], table_label(table), outcome_name, group_name))
        levels = comp.get("groups") or comp.get("levels")
        if levels:
            comp["groups"] = [str(x) for x in levels]
        comp["question"] = comp.get("question") or (
            "Is %s associated with %s?" % (comp["outcome"], comp["group"])
            if kind == "categorical" else
            "Does %s differ between %s levels?" % (comp["outcome"], comp["group"]))

    comp["table"] = table_label(table)
    comp["_table"] = table
    return comp


def auto_comparisons(explore, case, max_outcomes=3):
    """Data-driven fallback: pair groups with outcomes, then correlate numerics."""
    cand = explore.get("candidates", {})
    groups = cand.get("group_columns", [])
    outcomes = cand.get("outcome_columns", [])
    specs = []
    if groups and outcomes:
        group = groups[0]
        for out in outcomes[:max_outcomes]:
            specs.append({
                "id": "auto_%s_by_%s" % (common.slugify(out["column"]), common.slugify(group["column"])),
                "type": "multi_group" if group["n_levels"] > 2 else "two_group",
                "outcome": out["column"], "group": group["column"],
                "table": out["table"],
                "question": "Does %s differ across %s?" % (out["column"], group["column"]),
                "reason": "auto-detected: numeric outcome with %d usable values, "
                          "categorical grouping with %d levels" % (out["n_present"], group["n_levels"]),
            })
    for pair in cand.get("paired_columns", [])[:2]:
        specs.append({
            "id": "auto_paired_%s_%s" % (common.slugify(pair["pre"]), common.slugify(pair["post"])),
            "type": "paired", "pre": pair["pre"], "post": pair["post"],
            "table": pair["table"],
            "question": "Does %s change from %s to %s?" % (pair["post"], pair["pre"], pair["post"]),
            "reason": "auto-detected paired columns by name",
        })
    for pair in cand.get("paired_long", [])[:1]:
        for out in outcomes[:1]:
            specs.append({
                "id": "auto_paired_long_%s_by_%s" % (common.slugify(out["column"]),
                                                     common.slugify(pair["condition"])),
                "type": "paired", "unit": pair["unit"], "group": pair["condition"],
                "outcome": out["column"], "table": pair["table"],
                "question": "Does %s change across %s within %s?" % (
                    out["column"], pair["condition"], pair["unit"]),
                "reason": "auto-detected long-format pairing (unit repeated per condition)",
            })
    if not specs and len(outcomes) >= 2:
        # All-numeric data with no natural grouping: fall back to associations
        # between the strongest outcome column and the next few numerics.
        base = outcomes[0]
        for other in outcomes[1:4]:
            if other["table"] != base["table"]:
                continue
            specs.append({
                "id": "auto_corr_%s_%s" % (common.slugify(base["column"]),
                                           common.slugify(other["column"])),
                "type": "correlation", "x": base["column"], "y": other["column"],
                "table": base["table"],
                "question": "Are %s and %s associated?" % (base["column"], other["column"]),
                "reason": "auto-detected numeric column pair (no categorical grouping available)",
            })
    return specs


def build_comparisons(case, explore):
    alpha = float(case.get("alpha") or 0.05)
    seed = int(case.get("seed") or 20240101)
    if case.get("comparisons"):
        return case["comparisons"], alpha, seed
    specs = auto_comparisons(explore, case)
    if not specs:
        raise common.CliError(
            "no comparison could be built: case.json has no 'comparisons' and the data "
            "offers neither a numeric outcome with a categorical grouping nor two "
            "numeric columns to correlate")
    return specs, alpha, seed


# ---------------------------------------------------------------------------
# analysis frame (dedupe + missing accounting + pairing)
# ---------------------------------------------------------------------------

def _dedupe_indices(table):
    return {d["row_index"] for d in common.duplicate_rows(table)}


def analysis_frame(comp, alpha):
    """Extract analysis rows with a full account of every excluded row."""
    table = comp["_table"]
    rows = table["rows"]
    dup_idx = _dedupe_indices(table)
    kind = comp["kind"]

    if kind == "correlation":
        xs, ys, used = [], [], []
        missing_x = missing_y = 0
        for idx, row in enumerate(rows):
            if idx in dup_idx:
                continue
            xv, _ = common.to_number(row.get(comp["x"]))
            yv, _ = common.to_number(row.get(comp["y"]))
            if xv is None:
                missing_x += 1
            if yv is None:
                missing_y += 1
            if xv is None or yv is None:
                continue
            xs.append(xv)
            ys.append(yv)
            used.append(idx)
        return {
            "kind": kind, "x": comp["x"], "y": comp["y"],
            "xs": xs, "ys": ys, "n_used": len(xs), "levels": None,
            "excluded": {"duplicate_rows": len(dup_idx), "missing_x": missing_x,
                         "missing_y": missing_y},
            "outliers": {"x": common.outlier_flags(xs), "y": common.outlier_flags(ys)},
            "row_indices": used,
        }

    if kind == "categorical":
        counts, used = {}, []
        missing_outcome = missing_group = 0
        for idx, row in enumerate(rows):
            if idx in dup_idx:
                continue
            g = str(row.get(comp["group"]) or "").strip()
            o = str(row.get(comp["outcome"]) or "").strip()
            if g == "":
                missing_group += 1
                continue
            if o == "" or common.is_missing(o):
                missing_outcome += 1
                continue
            counts.setdefault(g, {})
            counts[g][o] = counts[g].get(o, 0) + 1
            used.append(idx)
        if comp.get("groups"):
            ordered = [g for g in comp["groups"] if g in counts]
            counts = {g: counts[g] for g in ordered}
        return {
            "kind": kind, "outcome": comp["outcome"], "group": comp["group"],
            "cat_counts": counts, "values_by_group": {}, "levels": list(counts.keys()),
            "categories": sorted({c for v in counts.values() for c in v}),
            "n_used": sum(sum(v.values()) for v in counts.values()),
            "excluded": {"duplicate_rows": len(dup_idx), "missing_outcome": missing_outcome,
                         "missing_group": missing_group},
            "outliers": {}, "row_indices": used,
        }

    if kind == "paired":
        if comp.get("paired_mode") == "wide":
            a_vals, b_vals, used = [], [], []
            miss = {"missing_pre": 0, "missing_post": 0}
            for idx, row in enumerate(rows):
                if idx in dup_idx:
                    continue
                av, _ = common.to_number(row.get(comp["pre"]))
                bv, _ = common.to_number(row.get(comp["post"]))
                if av is None:
                    miss["missing_pre"] += 1
                if bv is None:
                    miss["missing_post"] += 1
                if av is None or bv is None:
                    continue
                a_vals.append(av)
                b_vals.append(bv)
                used.append(idx)
            labels = [comp["pre"], comp["post"]]
            unit = comp.get("unit")
        else:
            unit_col = comp["unit"]
            cond_col = comp["group"]
            val_col = comp["outcome"]
            by_unit, order, miss = {}, [], {"missing_value": 0, "missing_condition": 0,
                                            "missing_unit": 0}
            for idx, row in enumerate(rows):
                if idx in dup_idx:
                    continue
                u = str(row.get(unit_col) or "").strip()
                c = str(row.get(cond_col) or "").strip()
                v, _ = common.to_number(row.get(val_col))
                if u == "":
                    miss["missing_unit"] += 1
                    continue
                if c == "":
                    miss["missing_condition"] += 1
                    continue
                if v is None:
                    miss["missing_value"] += 1
                    continue
                if u not in by_unit:
                    by_unit[u] = {}
                    order.append(u)
                by_unit[u][c] = v
            conds = sorted({c for d in by_unit.values() for c in d})
            if len(conds) != 2:
                raise common.CliError("paired long format needs exactly 2 conditions, got %s" % conds)
            a_vals, b_vals = [], []
            for u in order:
                if conds[0] in by_unit[u] and conds[1] in by_unit[u]:
                    a_vals.append(by_unit[u][conds[0]])
                    b_vals.append(by_unit[u][conds[1]])
                    used.append(u)
            labels = conds
            unit = comp.get("unit")
        diffs = [a - b for a, b in zip(a_vals, b_vals)]
        return {
            "kind": kind, "outcome": comp.get("outcome"), "group": comp.get("group"),
            "values_by_group": {labels[0]: a_vals, labels[1]: b_vals},
            "pairs": list(zip(a_vals, b_vals)), "diffs": diffs,
            "labels": labels, "unit": unit, "levels": labels,
            "n_used": len(diffs),
            "excluded": {"duplicate_rows": len(dup_idx), **miss},
            "outliers": {labels[0]: common.outlier_flags(a_vals),
                         labels[1]: common.outlier_flags(b_vals),
                         "differences": common.outlier_flags(diffs)},
            "row_indices": used,
        }

    # independent groups
    values_by_group, used = {}, []
    missing_outcome = missing_group = 0
    for idx, row in enumerate(rows):
        if idx in dup_idx:
            continue
        g = str(row.get(comp["group"]) or "").strip()
        v, _ = common.to_number(row.get(comp["outcome"]))
        if g == "":
            missing_group += 1
            continue
        if v is None:
            missing_outcome += 1
            continue
        values_by_group.setdefault(g, []).append(v)
        used.append(idx)
    if comp.get("groups"):
        ordered = [g for g in comp["groups"] if g in values_by_group]
        for g in values_by_group:
            if g not in ordered:
                ordered.append(g)
        values_by_group = {g: values_by_group[g] for g in ordered}

    return {
        "kind": kind, "outcome": comp["outcome"], "group": comp["group"],
        "values_by_group": values_by_group,
        "levels": list(values_by_group.keys()),
        "n_used": sum(len(v) for v in values_by_group.values()),
        "excluded": {"duplicate_rows": len(dup_idx), "missing_outcome": missing_outcome,
                     "missing_group": missing_group},
        "outliers": {g: common.outlier_flags(v) for g, v in values_by_group.items()},
        "row_indices": used,
    }


# ---------------------------------------------------------------------------
# assumption gates
# ---------------------------------------------------------------------------

def _group_normality(values, alpha):
    res = sc.normality_dagostino(values, alpha=alpha)
    skew = sc.skewness(values) if len(values) >= 3 else None
    if res["p"] is None or res["verdict"] == "not_assessable":
        return {"test": res["test"], "statistic": None, "p": None,
                "verdict": "not_assessable", "n": len(values), "skewness": skew,
                "note": res.get("note", "n<8: normality not testable")}
    verdict = res["verdict"]
    out = {"test": res["test"], "statistic": res["statistic"], "p": res["p"],
           "verdict": verdict, "n": len(values), "skewness": skew}
    if skew is not None and abs(skew) > 1.5 and verdict == "not_rejected":
        out["verdict"] = "skewed"
        out["note"] = ("|skewness|=%.2f > 1.5: treated as non-normal despite a "
                       "non-significant omnibus test" % abs(skew))
    elif res.get("note"):
        out["note"] = res["note"]
    return out


def evaluate_gates(comp, frame, alpha):
    """Return (assumption record, gate verdict) for one comparison."""
    kind = comp["kind"]
    gates = {"alpha": alpha, "checks": [], "blocking": [], "notes": []}

    if kind == "correlation":
        nx = _group_normality(frame["xs"], alpha)
        ny = _group_normality(frame["ys"], alpha)
        gates["checks"].append({"name": "normality_x", **nx})
        gates["checks"].append({"name": "normality_y", **ny})
        n = frame["n_used"]
        gates["checks"].append({"name": "sample_size", "n": n, "min": 4,
                                "verdict": "ok" if n >= 4 else "too_small"})
        if n < 4:
            gates["blocking"].append({"code": "insufficient_sample",
                                      "detail": "correlation needs n>=4, got %d" % n})
        normal = nx["verdict"] in ("not_rejected", "not_assessable") and \
            ny["verdict"] in ("not_rejected", "not_assessable") and \
            nx["verdict"] != "skewed" and ny["verdict"] != "skewed"
        return gates, {"parametric_ok": normal, "variance_ok": None, "n_min": n}

    if kind == "categorical":
        table = _contingency(comp, frame)
        min_exp = table.get("min_expected")
        gates["checks"].append({"name": "expected_counts", "min_expected": min_exp,
                                "verdict": "ok" if (min_exp or 0) >= 5 else "sparse"})
        if min_exp is not None and min_exp < 1:
            gates["blocking"].append({"code": "sparse_table",
                                      "detail": "at least one expected count < 1"})
        return gates, {"parametric_ok": None, "variance_ok": None, "table": table,
                       "n_min": frame["n_used"]}

    if kind == "paired":
        n = len(frame["diffs"])
        norm = _group_normality(frame["diffs"], alpha)
        gates["checks"].append({"name": "normality_of_differences", **norm})
        gates["checks"].append({"name": "sample_size", "n_pairs": n, "min": 5,
                                "verdict": "ok" if n >= 5 else "too_small"})
        if n < 5:
            gates["blocking"].append({"code": "insufficient_sample",
                                      "detail": "paired test needs n>=5 pairs, got %d" % n})
        if n >= 5 and sc.sd(frame["diffs"]) == 0:
            gates["blocking"].append({"code": "zero_variance",
                                      "detail": "all within-pair differences are identical"})
        normal = norm["verdict"] in ("not_rejected", "not_assessable") and n >= NORMALITY_MIN_N
        return gates, {"parametric_ok": normal, "variance_ok": None, "n_min": n,
                       "n_pairs": n}

    levels = frame["levels"]
    n_per = {g: len(v) for g, v in frame["values_by_group"].items()}
    n_min = min(n_per.values()) if n_per else 0
    gates["checks"].append({"name": "sample_size", "n_per_group": n_per, "min": n_min,
                            "verdict": "ok" if n_min >= MIN_GROUP_N else "too_small"})
    for g in levels:
        if n_per[g] < MIN_GROUP_N:
            gates["blocking"].append({"code": "insufficient_sample",
                                      "detail": "group %r has n=%d, needs >=%d"
                                                % (g, n_per[g], MIN_GROUP_N)})
        elif n_per[g] >= 2 and sc.sd(frame["values_by_group"][g]) == 0:
            gates["blocking"].append({"code": "zero_variance",
                                      "detail": "group %r has zero variance" % g})
    if len(levels) > 8:
        gates["notes"].append("%d groups: check that the grouping is scientifically meaningful"
                              % len(levels))

    normal_all, assessable_all = True, True
    for g in levels:
        norm = _group_normality(frame["values_by_group"][g], alpha)
        gates["checks"].append({"name": "normality[%s]" % g, **norm})
        if norm["verdict"] in ("rejected", "skewed"):
            normal_all = False
        if norm["verdict"] == "not_assessable":
            assessable_all = False

    lev = sc.levene_bf([frame["values_by_group"][g] for g in levels], alpha=alpha)
    gates["checks"].append({"name": "variance_homogeneity", **lev})
    variance_ok = lev["verdict"] == "not_rejected"
    if lev["verdict"] == "not_assessable":
        variance_ok = None

    parametric_ok = normal_all and assessable_all and n_min >= PREFERRED_GROUP_N
    return gates, {"parametric_ok": parametric_ok, "variance_ok": variance_ok,
                   "n_min": n_min, "levels": levels}


def _contingency(comp, frame):
    counts = frame.get("cat_counts", {})
    levels = frame.get("levels", [])
    cats = frame.get("categories") or []
    if not levels or not cats:
        return {}
    rows = [[counts[g].get(c, 0) for c in cats] for g in levels]
    n = sum(sum(r) for r in rows)
    if n == 0:
        return {}
    row_tot = [sum(r) for r in rows]
    col_tot = [sum(rows[i][j] for i in range(len(rows))) for j in range(len(rows[0]))]
    expected = [[row_tot[i] * col_tot[j] / float(n) for j in range(len(rows[0]))]
                for i in range(len(rows))]
    return {"table": rows, "min_expected": min(min(r) for r in expected), "n": n,
            "levels": levels, "categories": cats, "expected": expected}


# ---------------------------------------------------------------------------
# method choice
# ---------------------------------------------------------------------------

def choose_method(comp, gates, gate_result):
    """Pick the primary method plus sensitivity checks, with written reasons."""
    kind = comp["kind"]
    if kind == "correlation":
        if gate_result["parametric_ok"]:
            method, label = "pearson", METHOD_LABELS["pearson"]
            reasons = ["both variables pass the normality gate; Pearson estimates the "
                       "linear association directly"]
            sensitivity = ["spearman"]
            effect = {"name": "pearson_r", "ci": "fisher_z"}
        else:
            method, label = "spearman", METHOD_LABELS["spearman"]
            reasons = ["normality gate not met: rank correlation avoids the normal "
                       "assumption and resists outliers"]
            sensitivity = []
            effect = {"name": "spearman_rho", "ci": "fisher_z"}
        return _method_record(method, label, reasons, sensitivity, effect, gates, comp)

    if kind == "categorical":
        table = gate_result.get("table") or {}
        min_exp = table.get("min_expected")
        two_by_two = bool(table) and len(table["table"]) == 2 and len(table["table"][0]) == 2
        if two_by_two and (min_exp is None or min_exp < 5):
            method, label = "fisher_exact", METHOD_LABELS["fisher_exact"]
            reasons = ["2x2 table with minimum expected count %.2f < 5: the chi-square "
                       "approximation is unreliable" % (min_exp or 0)]
            sensitivity = []
            effect = {"name": "odds_ratio", "ci": "woolf_logit"}
        else:
            method, label = "chi_square", METHOD_LABELS["chi_square"]
            if (min_exp or 0) >= 5:
                reasons = ["every expected count >= 5"]
            else:
                reasons = ["minimum expected count %.2f < 5: p-value is approximate, "
                           "reported with that caveat" % (min_exp or 0)]
            sensitivity = ["fisher_exact"] if two_by_two else []
            effect = {"name": "cramers_v", "ci": "bootstrap"}
        return _method_record(method, label, reasons, sensitivity, effect, gates, comp)

    if kind == "paired":
        n = gate_result.get("n_pairs", 0)
        if gate_result["parametric_ok"]:
            method, label = "paired_t", METHOD_LABELS["paired_t"]
            reasons = ["within-pair differences pass normality with n=%d" % n]
            sensitivity = ["wilcoxon_signed_rank"]
            effect = {"name": "cohen_dz", "ci": "t_interval"}
        else:
            method, label = "wilcoxon_signed_rank", METHOD_LABELS["wilcoxon_signed_rank"]
            reasons = ["difference distribution is skewed or n<%d: signed-rank test"
                       % NORMALITY_MIN_N]
            sensitivity = ["paired_t"] if n >= 5 else []
            effect = {"name": "matched_pairs_rank_biserial", "ci": "bootstrap"}
        return _method_record(method, label, reasons, sensitivity, effect, gates, comp)

    levels = gate_result.get("levels") or []
    n_min = gate_result.get("n_min") or 0
    if len(levels) == 2:
        if gate_result["parametric_ok"]:
            method, label = "welch_t", METHOD_LABELS["welch_t"]
            reasons = ["both groups normal with n>=%d; Welch is used even when Levene "
                       "does not reject, because it keeps type-I error near alpha and "
                       "loses almost nothing when variances are equal" % PREFERRED_GROUP_N]
            sensitivity = ["student_t", "mann_whitney"]
            effect = {"name": "cohens_d", "ci": "hedges_olkin"}
        else:
            method, label = "mann_whitney", METHOD_LABELS["mann_whitney"]
            if n_min < PREFERRED_GROUP_N:
                reasons = ["smallest group n=%d: normality is untestable and a t test "
                           "would rest on an unverified assumption" % n_min]
            else:
                reasons = ["normality rejected (or |skewness|>1.5): rank test"]
            sensitivity = ["welch_t"] if n_min >= PREFERRED_GROUP_N else []
            effect = {"name": "rank_biserial", "ci": "bootstrap"}
        return _method_record(method, label, reasons, sensitivity, effect, gates, comp)

    if gate_result["parametric_ok"]:
        if gate_result["variance_ok"] is False:
            method, label = "welch_anova", METHOD_LABELS["welch_anova"]
            reasons = ["groups normal but Levene rejects equal variances"]
            effect = {"name": "eta_squared", "ci": "none"}
        else:
            method, label = "one_way_anova", METHOD_LABELS["one_way_anova"]
            reasons = ["groups normal and variances homogeneous (Levene p>=alpha)"]
            effect = {"name": "eta_squared", "ci": "none"}
        sensitivity = ["kruskal_wallis"]
    else:
        method, label = "kruskal_wallis", METHOD_LABELS["kruskal_wallis"]
        reasons = ["normality or homogeneity gate failed: rank-based omnibus test"]
        sensitivity = ["welch_anova"] if n_min >= PREFERRED_GROUP_N else []
        effect = {"name": "epsilon_squared", "ci": "none"}
    return _method_record(method, label, reasons, sensitivity, effect, gates, comp)


def _method_record(method, label, reasons, sensitivity, effect, gates, comp):
    record = {
        "name": method, "label": label,
        "rationale": reasons,
        "assumption_basis": [c["name"] for c in gates["checks"]],
        "sensitivity": sensitivity,
        "effect_size": effect,
        "requested_method": comp.get("requested_method"),
        "forced": comp.get("force", False),
        "alpha": comp["alpha"],
    }
    requested = comp.get("requested_method")
    if requested and not _compatible(requested, method) and not comp.get("force"):
        record["override"] = {
            "requested": requested,
            "chosen": method,
            "reason": "the data contradict the requested method: " + "; ".join(reasons),
        }
    elif requested and comp.get("force") and not _compatible(requested, method):
        record["violation"] = {
            "requested": requested,
            "gate_failed": True,
            "note": "force_method=true keeps the requested method although the gate "
                    "failed; run_test --strict refuses this plan unless "
                    "--allow-violations is passed",
        }
    return record


def _compatible(requested, chosen):
    """Is the requested method equivalent to the chosen one for this design?"""
    r = _norm(requested)
    c = _norm(chosen)
    fam = {
        "welch_t": {"welch_t", "t_test", "t-test", "welch", "welch_t_test"},
        "student_t": {"student_t", "t_test", "t-test", "student"},
        "mann_whitney": {"mann_whitney", "mannwhitney", "u_test", "rank_sum",
                         "wilcoxon_rank_sum", "mann-whitney"},
        "one_way_anova": {"anova", "one_way_anova", "f_test", "oneway_anova"},
        "welch_anova": {"welch_anova", "anova_welch"},
        "kruskal_wallis": {"kruskal_wallis", "kruskal", "kruskal-wallis"},
        "paired_t": {"paired_t", "paired_t_test", "t_test_paired", "paired"},
        "wilcoxon_signed_rank": {"wilcoxon_signed_rank", "signed_rank", "wilcoxon"},
        "pearson": {"pearson", "pearson_r", "pearson_correlation"},
        "spearman": {"spearman", "spearman_rho", "spearman_correlation"},
        "chi_square": {"chi_square", "chi2", "pearson_chi_square", "chi-square"},
        "fisher_exact": {"fisher_exact", "fisher", "fisher_exact_test"},
    }
    return r in fam.get(c, {c})


def plan_comparison(comp, frame, gates, gate_result, method):
    rec = {
        "id": comp["id"],
        "question": comp["question"],
        "kind": comp["kind"],
        "table": comp["table"],
        "design": {
            "type": comp["kind"],
            "outcome": comp.get("outcome"),
            "group": comp.get("group"),
            "x": comp.get("x"),
            "y": comp.get("y"),
            "pre": comp.get("pre"),
            "post": comp.get("post"),
            "unit": comp.get("unit"),
            "levels": frame.get("levels"),
            "paired": comp["kind"] == "paired",
            "alpha": comp["alpha"],
            "seed": comp["seed"],
            "correction": comp.get("correction"),
        },
        "data": {
            "n_used": frame["n_used"],
            "n_per_group": {g: len(v) for g, v in frame.get("values_by_group", {}).items()},
            "excluded": frame["excluded"],
        },
        "assumptions": gates["checks"],
        "gate_result": {"parametric_ok": gate_result["parametric_ok"],
                        "variance_ok": gate_result.get("variance_ok"),
                        "n_min": gate_result.get("n_min")},
        "method": method,
        "blocked": bool(gates["blocking"]),
        "blocking": gates["blocking"],
        "notes": gates["notes"],
        "source": comp.get("source", "case"),
        "requested_method": comp.get("requested_method"),
        "force": comp.get("force", False),
    }
    if rec["blocked"]:
        rec["method"]["label"] = "not run"
        rec["method"]["rationale"] = ["blocked: " + b["detail"] for b in gates["blocking"]]
    return rec
