#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 3: execute the plan and record every number.

``run_test.py`` is the only script allowed to produce a p-value.  For each
comparison in ``plan.json`` it computes the descriptive statistics, re-runs the
assumption gates on the *analysis rows actually used*, executes the chosen test
from the standard-library ``stats_core`` implementation, attaches an effect size
with a confidence interval, runs the pre-declared sensitivity checks (alternative
test, permutation check, leave-outliers run), applies the Holm correction across
the family of primary tests, and writes a conclusion *with its basis*.

Nothing is inferred from a p-value alone: the record keeps the statistic, the
degrees of freedom, the exact n per group, the excluded-row accounting and the
reason each method was chosen, so ``check_analysis.py`` can independently
re-derive all of it.

Outputs (under ``--output``):
    analysis.json          full machine-readable record
    analysis.md            human-readable report
    tables/<id>_descriptives.csv
    figures/<id>.svg
"""

import csv
import io
import os
import sys

import common
import design
import stats_core as sc

MAGNITUDE = {
    "cohens_d": [(0.2, "negligible"), (0.5, "small"), (0.8, "medium"), (1e9, "large")],
    "hedges_g": [(0.2, "negligible"), (0.5, "small"), (0.8, "medium"), (1e9, "large")],
    "rank_biserial": [(0.1, "negligible"), (0.3, "small"), (0.5, "medium"), (1e9, "large")],
    "pearson_r": [(0.1, "negligible"), (0.3, "small"), (0.5, "medium"), (1e9, "large")],
    "spearman_rho": [(0.1, "negligible"), (0.3, "small"), (0.5, "medium"), (1e9, "large")],
    "eta_squared": [(0.01, "negligible"), (0.06, "small"), (0.14, "medium"), (1e9, "large")],
    "epsilon_squared": [(0.01, "negligible"), (0.06, "small"), (0.14, "medium"), (1e9, "large")],
    "cramers_v": [(0.1, "negligible"), (0.3, "small"), (0.5, "medium"), (1e9, "large")],
    "odds_ratio": [(1.5, "negligible"), (2.5, "small"), (4.0, "medium"), (1e9, "large")],
    "cohen_dz": [(0.2, "negligible"), (0.5, "small"), (0.8, "medium"), (1e9, "large")],
}


def _parse_args(argv):
    parser = common.build_parser(
        description="Execute the analysis plan, compute statistics and write analysis.json.",
        epilog="Example: python run_test.py --input ./examples/01_two_group "
               "--work ./examples/work --output ./examples/out --case ./examples/01_two_group/case.json")
    parser.add_argument("--plan", default=None,
                        help="plan.json produced by choose_test.py (default: <work>/plan.json)")
    parser.add_argument("--allow-blocked", action="store_true",
                        help="finish with exit 0 even when a comparison is blocked by the data")
    parser.add_argument("--no-figures", action="store_true", help="skip SVG figure generation")
    parser.add_argument("--bootstrap", type=int, default=2000,
                        help="bootstrap resamples for effect-size intervals (default: 2000)")
    return parser.parse_args(argv)


def _load_plan(path):
    if not os.path.isfile(path):
        raise common.CliError("analysis plan not found: %s -- run choose_test.py first" % path)
    import json
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except ValueError as exc:
        raise common.CliError("plan.json is not valid JSON: %s" % exc)


def _magnitude(name, value):
    if value is None:
        return None
    table = MAGNITUDE.get(name)
    if not table:
        return None
    v = abs(value)
    if name == "odds_ratio":
        v = value if value >= 1 else 1.0 / value
    for cutoff, label in table:
        if v < cutoff:
            return label
    return "large"


def _effect(name, value, ci=None, definition="", extra=None):
    rec = {"name": name, "value": value, "magnitude": _magnitude(name, value),
           "definition": definition, "ci": ci}
    if extra:
        rec.update(extra)
    return rec


# ---------------------------------------------------------------------------
# execution per design
# ---------------------------------------------------------------------------

def _describe_groups(frame):
    out = {}
    for g, vals in frame["values_by_group"].items():
        out[g] = sc.describe(vals)
        out[g]["n_non_missing"] = len(vals)
    return out


def _bootstrap_rb(pairs, seed):
    return sc.bootstrap_ci(
        lambda ps: sc.rank_biserial([p[0] for p in ps], [p[1] for p in ps]),
        pairs, n_boot=BOOT, seed=seed)


def _two_group(comp, frame, method, alpha, seed):
    a = frame["values_by_group"][frame["levels"][0]]
    b = frame["values_by_group"][frame["levels"][1]]
    alternatives = []
    if method in ("welch_t", "student_t"):
        res = sc.t_test_two_sample(a, b, welch=(method == "welch_t"), alpha=alpha)
        d = sc.cohen_d(a, b)
        effect = _effect("cohens_d", d, sc.ci_for_d(a, b),
                         "mean difference / pooled SD; positive = first group larger")
        if method == "welch_t":
            alt = sc.t_test_two_sample(a, b, welch=False, alpha=alpha)
            alternatives.append({"method": "student_t", "p": alt["p"],
                                 "statistic": alt["statistic"],
                                 "note": "pooled-variance check; reported for sensitivity only"})
        else:
            alt = sc.t_test_two_sample(a, b, welch=True, alpha=alpha)
            alternatives.append({"method": "welch_t", "p": alt["p"],
                                 "statistic": alt["statistic"], "note": "Welch sensitivity"})
        alt = sc.mann_whitney(a, b, alpha=alpha)
        alternatives.append({"method": "mann_whitney", "p": alt["p"],
                             "statistic": alt["statistic"], "note": "rank sensitivity"})
        return res, effect, alternatives
    if method == "mann_whitney":
        res = sc.mann_whitney(a, b, alpha=alpha)
        rb = sc.rank_biserial(a, b)
        effect = _effect("rank_biserial", rb, _bootstrap_rb(list(zip(a, b)), seed),
                         "P(X>Y)-P(X<Y); positive = first group stochastically larger")
        alt = sc.t_test_two_sample(a, b, welch=True, alpha=alpha)
        alternatives.append({"method": "welch_t", "p": alt["p"], "statistic": alt["statistic"],
                             "note": "parametric sensitivity"})
        alt = sc.permutation_mean_diff(a, b, n_perm=10000, seed=seed, alpha=alpha)
        alternatives.append({"method": "permutation_mean_diff", "p": alt["p"],
                             "statistic": alt["statistic"], "note": "exact/permutation check",
                             "exact": alt["exact"]})
        return res, effect, alternatives
    raise ValueError("two-group method not supported: %s" % method)


def _multi_group(comp, frame, method, alpha, seed):
    groups = [frame["values_by_group"][g] for g in frame["levels"]]
    alternatives = []
    if method in ("one_way_anova", "welch_anova"):
        res = sc.one_way_anova(groups, alpha=alpha) if method == "one_way_anova" \
            else sc.welch_anova(groups, alpha=alpha)
        eff = res.get("effect") or {}
        effect = _effect(eff.get("name", "eta_squared"), eff.get("value"),
                         definition=eff.get("definition", ""))
        alt = sc.kruskal_wallis(groups, alpha=alpha)
        alternatives.append({"method": "kruskal_wallis", "p": alt["p"],
                             "statistic": alt["statistic"], "note": "rank sensitivity"})
    elif method == "kruskal_wallis":
        res = sc.kruskal_wallis(groups, alpha=alpha)
        eff = res.get("effect") or {}
        effect = _effect(eff.get("name", "epsilon_squared"), eff.get("value"),
                         definition=eff.get("definition", ""))
        alt = sc.welch_anova(groups, alpha=alpha) if len(groups) >= 3 else None
        if alt:
            alternatives.append({"method": "welch_anova", "p": alt["p"],
                                 "statistic": alt["statistic"], "note": "parametric sensitivity"})
        alt = sc.one_way_anova(groups, alpha=alpha) if len(groups) >= 2 else None
        if alt:
            alternatives.append({"method": "one_way_anova", "p": alt["p"],
                                 "statistic": alt["statistic"],
                                 "note": "classic ANOVA sensitivity"})
    else:
        raise ValueError("multi-group method not supported: %s" % method)
    posthoc = None
    if len(groups) >= 3:
        try:
            posthoc = sc.dunn_posthoc(groups, alpha=alpha)
            posthoc["pairs"] = [{"groups": p["groups"], "z": p["z"], "p_raw": p["p_raw"],
                                 "p_adjusted": p["p_adjusted"],
                                 "significant": p["significant"]}
                                for p in posthoc["pairs"]]
        except Exception as exc:  # noqa: BLE001 - post-hoc is optional
            posthoc = {"error": str(exc)}
    return res, effect, alternatives, posthoc


def _paired(comp, frame, method, alpha, seed):
    a = frame["values_by_group"][frame["labels"][0]]
    b = frame["values_by_group"][frame["labels"][1]]
    # Positive change means the second (post) condition is larger.
    diffs = [y - x for x, y in zip(a, b)]
    alternatives = []
    if method == "paired_t":
        res = sc.t_test_paired(b, a, alpha=alpha)
        dz = res["mean_diff"] / res["sd_diff"] if res["sd_diff"] else None
        try:
            ci = sc.bootstrap_ci(lambda d: (sc.mean(d) / sc.sd(d)) if sc.sd(d) else 0.0,
                                 diffs, n_boot=BOOT, seed=seed)
        except Exception:  # noqa: BLE001 - interval is optional
            ci = None
        effect = _effect("cohen_dz", dz, ci, "mean within-pair difference / SD of differences")
        alt = sc.wilcoxon_signed_rank(diffs, alpha=alpha)
        alternatives.append({"method": "wilcoxon_signed_rank", "p": alt["p"],
                             "statistic": alt["statistic"], "note": "rank sensitivity"})
    elif method == "wilcoxon_signed_rank":
        res = sc.wilcoxon_signed_rank(diffs, alpha=alpha)
        effect = _effect("rank_biserial", res["rank_biserial"], None,
                         "(W+ - W-)/(n(n+1)/2); positive = post condition larger")
        alt = sc.t_test_paired(b, a, alpha=alpha)
        alternatives.append({"method": "paired_t", "p": alt["p"], "statistic": alt["statistic"],
                             "note": "parametric sensitivity"})
    else:
        raise ValueError("paired method not supported: %s" % method)
    return res, effect, alternatives


def _correlation(comp, frame, method, alpha, seed):
    xs, ys = frame["xs"], frame["ys"]
    alternatives = []
    if method == "pearson":
        res = sc.pearson(xs, ys, alpha=alpha)
        alt = sc.spearman(xs, ys, alpha=alpha)
        alternatives.append({"method": "spearman", "p": alt["p"],
                             "statistic": alt["statistic"], "note": "rank sensitivity"})
        effect = _effect("pearson_r", res["statistic"], res.get("ci95"),
                         "cov(x,y)/(sd_x*sd_y)")
    elif method == "spearman":
        res = sc.spearman(xs, ys, alpha=alpha)
        alt = sc.pearson(xs, ys, alpha=alpha)
        alternatives.append({"method": "pearson", "p": alt["p"],
                             "statistic": alt["statistic"], "note": "linear sensitivity"})
        effect = _effect("spearman_rho", res["statistic"], res.get("ci95"),
                         "Pearson correlation of midranks")
    else:
        raise ValueError("correlation method not supported: %s" % method)
    return res, effect, alternatives


def _categorical(comp, frame, method, alpha, seed):
    table = _contingency(frame)
    alternatives = []
    if method == "chi_square":
        res = sc.chi_square(table, yates=True, alpha=alpha)
        v = sc.cramers_v(table)
        ci = _bootstrap_v(frame, seed)
        effect = _effect("cramers_v", v, ci, "sqrt(chi2/(n*(min(r,c)-1)))")
        alt = sc.fisher_exact(table, alpha=alpha)
        alternatives.append({"method": "fisher_exact", "p": alt["p"],
                             "note": "exact sensitivity"})
    elif method == "fisher_exact":
        res = sc.fisher_exact(table, alpha=alpha)
        orat = sc.odds_ratio(table)
        effect = _effect("odds_ratio", orat["estimate"],
                         {k: orat[k] for k in ("estimate", "low", "high", "conf", "method")},
                         "odds of the outcome in row 1 vs row 2")
        alt = sc.chi_square(table, yates=True, alpha=alpha)
        alternatives.append({"method": "chi_square", "p": alt["p"],
                             "statistic": alt["statistic"], "note": "asymptotic sensitivity"})
    else:
        raise ValueError("categorical method not supported: %s" % method)
    return res, effect, alternatives, table


def _contingency(frame):
    counts = frame["cat_counts"]
    levels, cats = frame["levels"], frame["categories"]
    return [[counts[g].get(c, 0) for c in cats] for g in levels]


def _bootstrap_v(frame, seed):
    levels, cats = frame["levels"], frame["categories"]
    records = [(g, c) for g, d in frame["cat_counts"].items() for c, n in d.items()
               for _ in range(n)]
    if len(records) < 4:
        return None

    def stat(recs):
        t = [[0] * len(cats) for _ in levels]
        for g, c in recs:
            t[levels.index(g)][cats.index(c)] += 1
        return sc.cramers_v(t)

    return sc.bootstrap_ci(stat, records, n_boot=BOOT, seed=seed)


# ---------------------------------------------------------------------------
# outlier sensitivity (leave extreme values out, same primary test)
# ---------------------------------------------------------------------------

def _outlier_sensitivity(comp, frame, method, alpha, seed):
    if comp["kind"] not in ("two_group", "multi_group"):
        return None
    keep = {g: [] for g in frame["levels"]}
    dropped = 0
    for label, vals in frame["values_by_group"].items():
        flags = common.outlier_flags(vals)
        bad = {f["row_index"] for f in flags.get("flagged", []) if "extreme" in " ".join(f["reasons"])}
        for i, v in enumerate(vals):
            if i in bad:
                dropped += 1
            else:
                keep[label].append(v)
    if dropped == 0:
        return {"ran": False, "reason": "no extreme (>3*IQR) values flagged"}
    groups = [keep[g] for g in frame["levels"]]
    if any(len(g) < 3 for g in groups):
        return {"ran": False, "reason": "leave-out would leave a group with n<3",
                "dropped": dropped}
    try:
        if len(groups) == 2:
            if method in ("welch_t", "student_t", "mann_whitney"):
                alt = sc.mann_whitney(groups[0], groups[1], alpha=alpha) \
                    if method == "mann_whitney" else \
                    sc.t_test_two_sample(groups[0], groups[1], welch=(method == "welch_t"),
                                         alpha=alpha)
                eff = sc.rank_biserial(groups[0], groups[1]) if method == "mann_whitney" \
                    else sc.cohen_d(groups[0], groups[1])
                return {"ran": True, "dropped": dropped, "p": alt["p"],
                        "statistic": alt["statistic"], "effect": eff,
                        "note": "same method re-run without extreme values"}
            return {"ran": False, "dropped": dropped,
                    "reason": "no leave-out variant for method %s" % method}
        alt = sc.one_way_anova(groups, alpha=alpha) if method == "one_way_anova" \
            else sc.kruskal_wallis(groups, alpha=alpha)
        return {"ran": True, "dropped": dropped, "p": alt["p"],
                "statistic": alt["statistic"],
                "note": "same method re-run without extreme values"}
    except Exception as exc:  # noqa: BLE001
        return {"ran": False, "dropped": dropped, "reason": str(exc)}


# ---------------------------------------------------------------------------
# figures and tables
# ---------------------------------------------------------------------------

def _svg_escape(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _bar_svg(entry):
    groups = entry["data"]["groups"]
    labels = list(groups.keys())
    means = [groups[g]["mean"] for g in labels]
    cis = [groups[g].get("mean_ci95") or {} for g in labels]
    n = entry["data"]["n_used"]
    W, H, pad_l, pad_b, pad_t, pad_r = 520, 320, 70, 60, 40, 24
    vals = []
    for m, c in zip(means, cis):
        vals.extend([m] + ([c.get("low"), c.get("high")] if c.get("low") is not None else []))
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi, lo = hi + 1, lo - 1
    span = hi - lo
    lo -= 0.1 * span
    hi += 0.1 * span
    plot_w, plot_h = W - pad_l - pad_r, H - pad_t - pad_b

    def ypos(v):
        return pad_t + plot_h * (1 - (v - lo) / (hi - lo))

    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
           'viewBox="0 0 %d %d" role="img" font-family="Helvetica, Arial, sans-serif">'
           % (W, H, W, H),
           '<title>%s</title>' % _svg_escape("Group means for %s" % entry["id"]),
           '<desc>%s</desc>' % _svg_escape(
               "Bar chart of group means with 95%% confidence intervals; n=%d." % n),
           '<rect width="%d" height="%d" fill="#ffffff"/>' % (W, H),
           '<text x="%d" y="24" font-size="14" fill="#111">%s</text>'
           % (pad_l, _svg_escape(entry["question"][:90])),
           '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
           % (pad_l, pad_t + plot_h, W - pad_r, pad_t + plot_h),
           '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
           % (pad_l, pad_t, pad_l, pad_t + plot_h)]
    for k in range(5):
        v = lo + (hi - lo) * k / 4.0
        y = ypos(v)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e5e5e5"/>'
                   % (pad_l, y, W - pad_r, y))
        out.append('<text x="%d" y="%.1f" font-size="10" fill="#555" text-anchor="end">%s</text>'
                   % (pad_l - 6, y + 3, _svg_escape(common.fmt_num(v, 4))))
    bw = plot_w / max(len(labels), 1) * 0.55
    for i, (label, m) in enumerate(zip(labels, means)):
        cx = pad_l + plot_w * (i + 0.5) / len(labels)
        y = ypos(m)
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#4c72b0"/>'
                   % (cx - bw / 2, y, bw, pad_t + plot_h - y))
        ci = cis[i]
        if ci.get("low") is not None:
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#222"/>'
                       % (cx, ypos(ci["low"]), cx, ypos(ci["high"])))
            for v in (ci["low"], ci["high"]):
                out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#222"/>'
                           % (cx - bw / 4, ypos(v), cx + bw / 4, ypos(v)))
        out.append('<text x="%.1f" y="%.1f" font-size="11" fill="#111" text-anchor="middle">%s</text>'
                   % (cx, pad_t + plot_h + 18, _svg_escape(str(label))))
        out.append('<text x="%.1f" y="%.1f" font-size="10" fill="#333" text-anchor="middle">n=%d</text>'
                   % (cx, pad_t + plot_h + 34, groups[label]["n"]))
    caption = entry.get("outcome_label") or "outcome"
    out.append('<text x="%d" y="%d" font-size="11" fill="#333">%s</text>'
               % (pad_l, H - 6,
                  _svg_escape("bar = mean of %s; whisker = 95%% CI of the mean" % caption)))
    out.append("</svg>")
    return "\n".join(out)


def _categorical_svg(entry):
    cont = entry["data"]["contingency"]
    levels, cats = cont["levels"], cont["categories"]
    counts = cont["counts"]
    W, H, pad_l, pad_b, pad_t = 560, 340, 70, 70, 40
    plot_w, plot_h = W - pad_l - 30, H - pad_t - pad_b
    total = sum(sum(r) for r in counts) or 1
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
           'viewBox="0 0 %d %d" role="img" font-family="Helvetica, Arial, sans-serif">'
           % (W, H, W, H),
           '<title>%s</title>' % _svg_escape("Contingency counts for %s" % entry["id"]),
           '<rect width="%d" height="%d" fill="#ffffff"/>' % (W, H),
           '<text x="%d" y="24" font-size="14" fill="#111">%s</text>'
           % (pad_l, _svg_escape(entry["question"][:90])),
           '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
           % (pad_l, pad_t + plot_h, W - 30, pad_t + plot_h),
           '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
           % (pad_l, pad_t, pad_l, pad_t + plot_h)]
    colors = ["#4c72b0", "#dd8452", "#55a868", "#c44e52", "#8172b3", "#937860"]
    bar_w = plot_w / max(len(cats) * len(levels), 1) * 0.8
    max_c = max(max(r) for r in counts) or 1
    for ci, cat in enumerate(cats):
        for li, lv in enumerate(levels):
            c = counts[li][ci]
            x = pad_l + (ci * len(levels) + li + 0.5) * (plot_w / (len(cats) * len(levels)))
            h = plot_h * c / float(max_c)
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>'
                       % (x - bar_w / 2, pad_t + plot_h - h, bar_w, h,
                          colors[li % len(colors)]))
            out.append('<text x="%.1f" y="%.1f" font-size="9" text-anchor="middle">%d</text>'
                       % (x, pad_t + plot_h - h - 3, c))
        out.append('<text x="%.1f" y="%.1f" font-size="10" text-anchor="middle">%s</text>'
                   % (pad_l + (ci + 0.5) * (plot_w / len(cats)),
                      pad_t + plot_h + 16, _svg_escape(str(cat))))
    legend_y = pad_t + plot_h + 38
    for li, lv in enumerate(levels):
        out.append('<rect x="%d" y="%d" width="10" height="10" fill="%s"/>'
                   % (pad_l + li * 120, legend_y - 9, colors[li % len(colors)]))
        out.append('<text x="%d" y="%d" font-size="10">%s</text>'
                   % (pad_l + li * 120 + 14, legend_y, _svg_escape(str(lv))))
    out.append("</svg>")
    return "\n".join(out)


def _line_svg(entry, a, b, labels):
    W, H, pad = 520, 340, 60
    n = min(len(a), len(b))
    step = max(1, n // 40)
    if not n:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d"/>' % (W, H)
    vals = list(a) + list(b)
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi, lo = hi + 1, lo - 1
    pad_v = 0.08 * (hi - lo)
    lo, hi = lo - pad_v, hi + pad_v

    def ypos(v):
        return pad + (H - 2 * pad) * (1 - (v - lo) / (hi - lo))

    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
           'viewBox="0 0 %d %d" role="img" font-family="Helvetica, Arial, sans-serif">'
           % (W, H, W, H),
           '<title>%s</title>' % _svg_escape("Paired change for %s" % entry["id"]),
           '<rect width="%d" height="%d" fill="#ffffff"/>' % (W, H),
           '<text x="%d" y="24" font-size="14" fill="#111">%s</text>'
           % (pad, _svg_escape(entry["question"][:90])),
           '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
           % (pad, pad, pad, H - pad),
           '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
           % (pad, H - pad, W - pad, H - pad)]
    xa, xb = pad + 0.3 * (W - 2 * pad), pad + 0.7 * (W - 2 * pad)
    out.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="middle">%s</text>'
               % (xa, H - pad + 18, _svg_escape(str(labels[0]))))
    out.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="middle">%s</text>'
               % (xb, H - pad + 18, _svg_escape(str(labels[1]))))
    for i in range(0, n, step):
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#b0b0b0" '
                   'stroke-width="0.8"/>' % (xa, ypos(a[i]), xb, ypos(b[i])))
    out.append('<circle cx="%.1f" cy="%.1f" r="3" fill="#4c72b0"/>' % (xa, ypos(sc.mean(a))))
    out.append('<circle cx="%.1f" cy="%.1f" r="3" fill="#dd8452"/>' % (xb, ypos(sc.mean(b))))
    out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#222" stroke-width="2"/>'
               % (xa, ypos(sc.mean(a)), xb, ypos(sc.mean(b))))
    out.append("</svg>")
    return "\n".join(out)


def _scatter_svg(entry, xs, ys):
    W, H, pad = 480, 360, 60
    lo_x, hi_x = min(xs), max(xs)
    lo_y, hi_y = min(ys), max(ys)
    if hi_x == lo_x:
        hi_x = lo_x + 1
    if hi_y == lo_y:
        hi_y = lo_y + 1

    def px(v):
        return pad + (W - 2 * pad) * (v - lo_x) / (hi_x - lo_x)

    def py(v):
        return H - pad - (H - 2 * pad) * (v - lo_y) / (hi_y - lo_y)

    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
           'viewBox="0 0 %d %d" role="img" font-family="Helvetica, Arial, sans-serif">'
           % (W, H, W, H),
           '<title>%s</title>' % _svg_escape("Scatter plot for %s" % entry["id"]),
           '<rect width="%d" height="%d" fill="#ffffff"/>' % (W, H),
           '<text x="%d" y="24" font-size="14" fill="#111">%s</text>'
           % (pad, _svg_escape(entry["question"][:80])),
           '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
           % (pad, pad, pad, H - pad),
           '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
           % (pad, H - pad, W - pad, H - pad),
           '<text x="%d" y="%d" font-size="11" text-anchor="middle">%s</text>'
           % ((pad + W - pad) / 2, H - 12, _svg_escape(entry.get("x_label") or "x")),
           '<text x="14" y="%d" font-size="11" transform="rotate(-90 14 %d)" text-anchor="middle">%s</text>'
           % ((pad + H - pad) / 2, (pad + H - pad) / 2, _svg_escape(entry.get("y_label") or "y"))]
    for x, y in zip(xs, ys):
        out.append('<circle cx="%.1f" cy="%.1f" r="2.5" fill="#4c72b0" opacity="0.75"/>'
                   % (px(x), py(y)))
    out.append("</svg>")
    return "\n".join(out)


def _descriptives_rows(frame, entry):
    rows = [["group", "n", "mean", "sd", "median", "q1", "q3", "min", "max", "skewness"]]
    for label, desc in entry["data"]["groups"].items():
        rows.append([label, desc["n"], desc["mean"], desc["sd"], desc["median"],
                     desc["q1"], desc["q3"], desc["min"], desc["max"], desc["skewness"]])
    return rows


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

BOOT = 2000


def main(argv=None):
    global BOOT
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    BOOT = max(200, int(args.bootstrap))
    inp, work, out_dir = common.prepare(args)
    plan_path = args.plan or os.path.join(work, "plan.json")
    plan = _load_plan(plan_path)
    case = common.load_case(inp, args.case)
    common.log(args, "running %d comparison(s) from %s"
               % (len(plan["comparisons"]), os.path.basename(plan_path)))

    files = plan["inputs"]["data_files"]
    tables, read_errors = common.read_tables(files)
    if not tables:
        raise common.CliError("data files could not be parsed: %s"
                              % "; ".join("%s: %s" % (os.path.basename(e["file"]), e["error"])
                                          for e in read_errors))

    alpha = plan.get("alpha", 0.05)
    seed = int(plan.get("seed") or 20240101)
    records, errors, skipped = [], [], []
    for entry in plan["comparisons"]:
        spec = _spec_from_plan(entry)
        try:
            comp = design.resolve_comparison(spec, tables, case, alpha, seed)
            frame = design.analysis_frame(comp, comp["alpha"])
            gates, gate_result = design.evaluate_gates(comp, frame, comp["alpha"])
            method = design.choose_method(comp, gates, gate_result)
            if entry.get("blocked") or gates["blocking"]:
                records.append(_blocked_record(entry, comp, frame, gates, method))
                skipped.append(entry["id"])
                continue
            record = _run_one(entry, comp, frame, gates, method, alpha, seed, out_dir, args)
            records.append(record)
        except Exception as exc:  # noqa: BLE001 - record, then exit non-zero below
            errors.append({"id": entry.get("id"), "error": "%s: %s" % (type(exc).__name__, exc)})
            records.append({"id": entry.get("id"), "status": "error",
                            "error": "%s: %s" % (type(exc).__name__, exc)})

    _family_correction(records, alpha)

    plan_violations = [r for r in plan["comparisons"] if r["method"].get("violation")]
    violations = [{"id": r["id"], "detail": r["method"]["violation"]} for r in plan_violations
                  if not any(x.get("id") == r["id"] and x.get("status") == "blocked"
                             for x in records)]
    blocked = [r for r in records if r.get("status") == "blocked"]
    status = "ok"
    exit_code = 0
    if errors:
        status, exit_code = "error", 5
    elif violations and args.strict:
        status, exit_code = "method_violation", 4
    elif blocked and not args.allow_blocked:
        status, exit_code = "blocked", 3

    analysis = {
        "schema_version": "analysis.v1",
        "generated_at": common.now_iso(),
        "challenge_id": plan.get("challenge_id"),
        "title": plan.get("title"),
        "question": plan.get("question"),
        "status": status,
        "inputs": {"plan": plan_path, "case_path": case.get("path"),
                   "case_sha256": case.get("sha256"),
                   "data_files": files, "read_errors": read_errors},
        "seed": seed, "alpha": alpha,
        "options": {"figures": not args.no_figures, "bootstrap": BOOT},
        "correction": {"method": "holm", "family": [r["id"] for r in records
                                                    if r.get("p_value") is not None]},
        "backend": sc.backend_info(),
        "comparisons": records,
        "errors": errors,
        "blocked": [r["id"] for r in blocked],
        "violations": violations,
        "warnings": plan.get("warnings", []) + [
            "comparison %s produced no result: %s" % (e["id"], e["error"]) for e in errors],
        "summary": _summary(records, analysis=None),
    }
    common.write_json(os.path.join(out_dir, "analysis.json"), analysis)
    common.write_text(os.path.join(out_dir, "analysis.md"), _memo(analysis))

    common.log(args, "analysis status: %s (%d comparison(s), %d blocked, %d error(s))"
               % (status, len(records), len(blocked), len(errors)))
    if not args.quiet:
        print(common.relpath(os.path.join(out_dir, "analysis.json"), os.getcwd()))
    return exit_code


def _spec_from_plan(entry):
    design_block = entry.get("design") or {}
    spec = {
        "id": entry["id"], "type": entry["kind"],
        "outcome": design_block.get("outcome"), "group": design_block.get("group"),
        "pre": design_block.get("pre"), "post": design_block.get("post"),
        "unit": design_block.get("unit"),
        "table": entry.get("table"),
        "alpha": design_block.get("alpha"),
        "seed": design_block.get("seed"),
        "method": entry.get("requested_method"),
        "force_method": entry.get("force", False),
    }
    if entry["kind"] == "correlation":
        spec["x"] = entry["data"].get("x") or design_block.get("x")
        spec["y"] = entry["data"].get("y") or design_block.get("y")
    if entry["kind"] == "paired" and not spec.get("post"):
        spec["paired_mode"] = "long"
    return spec


def _blocked_record(entry, comp, frame, gates, method):
    return {
        "id": entry["id"], "status": "blocked",
        "question": comp.get("question"), "kind": comp["kind"],
        "table": comp["table"],
        "data": {"n_used": frame["n_used"],
                 "excluded": frame["excluded"],
                 "n_per_group": {g: len(v) for g, v in frame.get("values_by_group", {}).items()}},
        "assumptions": gates["checks"],
        "method": method,
        "blocking": gates["blocking"],
        "p_value": None,
        "conclusion": "not analysed: " + "; ".join(b["detail"] for b in gates["blocking"]),
        "basis": ["blocked by data quality gate: " + b["code"] for b in gates["blocking"]],
    }


def _run_one(entry, comp, frame, gates, method, alpha, seed, out_dir, args):
    mname = method["name"]
    kind = comp["kind"]
    labels = frame.get("levels") or []
    record = {
        "id": entry["id"], "status": "ok",
        "question": comp.get("question"), "kind": kind,
        "table": comp["table"],
        "outcome_label": comp.get("outcome"),
        "x_label": comp.get("x") or comp.get("pre"),
        "y_label": comp.get("y") or comp.get("post"),
        "data": {
            "n_used": frame["n_used"],
            "n_per_group": {g: len(v) for g, v in frame.get("values_by_group", {}).items()},
            "excluded": frame["excluded"],
            "groups": _describe_groups(frame) if frame.get("values_by_group") else {},
            "levels": labels,
        },
        "assumptions": gates["checks"],
        "method": method,
        "p_value": None,
        "p_value_source": "scipy" if sc.backend_info().get("scipy") else "stats_core stdlib",
        "alternatives": [],
        "records": [],
    }
    if kind == "two_group":
        res, effect, alternatives = _two_group(comp, frame, mname, alpha, seed)
        posthoc = None
        fig_kind = "bar"
    elif kind == "multi_group":
        res, effect, alternatives, posthoc = _multi_group(comp, frame, mname, alpha, seed)
        fig_kind = "bar"
    elif kind == "paired":
        res, effect, alternatives = _paired(comp, frame, mname, alpha, seed)
        posthoc = None
        fig_kind = "paired"
    elif kind == "correlation":
        res, effect, alternatives = _correlation(comp, frame, mname, alpha, seed)
        posthoc = None
        fig_kind = "scatter"
    else:
        res, effect, alternatives, table = _categorical(comp, frame, mname, alpha, seed)
        posthoc = None
        record["data"]["contingency"] = {
            "levels": frame["levels"], "categories": frame["categories"],
            "counts": table,
        }
        fig_kind = "cat"

    record["result"] = {
        "test": res.get("test"), "method": res.get("method"),
        "statistic": res.get("statistic"), "df": res.get("df"),
        "p": res.get("p"), "n": res.get("n") or res.get("n_pairs") or frame["n_used"],
        "null": res.get("null"),
        "estimate": res.get("estimate") if res.get("estimate") is not None
        else res.get("mean_diff"),
        "ci": res.get("ci95"),
        "extra": {k: v for k, v in res.items()
                  if not k.startswith("_") and k not in (
                      "test", "method", "statistic", "df", "p", "n", "null",
                      "estimate", "ci95", "effect", "expected", "alpha")},
    }
    record["p_value"] = res.get("p")
    record["effect"] = effect
    record["alternatives"] = alternatives
    if posthoc:
        record["posthoc"] = posthoc
    sens = _outlier_sensitivity(comp, frame, mname, alpha, seed)
    record["outlier_sensitivity"] = sens
    if sens and sens.get("ran") and sens.get("p") is not None and record["p_value"] is not None:
        record["assumptions"].append({
            "name": "outlier_leave_out", "verdict": "reported",
            "p_without_extremes": sens["p"],
            "conclusion_changed": (sens["p"] < alpha) != (record["p_value"] < alpha)})

    record["decision"] = _decide(record, alpha, seed)
    record["conclusion"] = record["decision"]["conclusion"]
    record["basis"] = record["decision"]["basis"]

    _write_table(out_dir, record)
    if not args.no_figures:
        _write_figure(out_dir, record, frame, fig_kind)
    return record


def _fmt_effect(effect):
    if not effect or effect.get("value") is None:
        return "effect not estimable"
    ci = effect.get("ci") or {}
    if ci.get("low") is not None:
        return "%s = %.4g (95%% CI %.4g to %.4g)" % (
            effect["name"], effect["value"], ci["low"], ci["high"])
    return "%s = %.4g" % (effect["name"], effect["value"])


def _ci_text(ci):
    if not ci or ci.get("low") is None:
        return "not estimable"
    return "%.4g to %.4g" % (ci["low"], ci["high"])


def _fmt_stat(record):
    res = record["result"]
    df = res.get("df")
    df_txt = ""
    if isinstance(df, list):
        df_txt = " (df = %s, %s)" % (common.fmt_num(df[0]), common.fmt_num(df[1]))
    elif df is not None:
        df_txt = " (df = %s)" % common.fmt_num(df)
    stat = "NA" if res.get("statistic") is None else common.fmt_num(res["statistic"])
    return "%s = %s%s, %s" % (res.get("test"), stat, df_txt, common.fmt_p(res.get("p")))


def _decide(record, alpha, seed):
    res = record["result"]
    p = res.get("p")
    effect = record.get("effect") or {}
    kind = record["kind"]
    labels = record["data"].get("levels") or []
    reject = p is not None and p < alpha
    direction = None
    est = res.get("estimate")
    if kind == "correlation":
        direction = "positive" if (effect.get("value") or 0) > 0 else "negative"
    elif kind == "categorical":
        direction = None
    elif kind == "paired":
        if est is None:
            direction = "unknown"
        elif est > 0:
            direction = "increase"
        elif est < 0:
            direction = "decrease"
        else:
            direction = "no change"
    elif est is not None:
        direction = "higher in %s" % labels[0] if est > 0 else "higher in %s" % labels[-1]
    elif effect.get("value") is not None:
        direction = ("higher in %s" % labels[0] if effect["value"] > 0
                     else "higher in %s" % labels[-1])

    basis = []
    for c in record["assumptions"]:
        if c.get("name", "").startswith("normality") and c.get("verdict") in ("rejected", "skewed"):
            basis.append("%s %s (p=%s)" % (c["name"], c["verdict"], common.fmt_p(c.get("p"))))
        if c.get("name") == "variance_homogeneity" and c.get("verdict") == "rejected":
            basis.append("Levene rejected equal variances (p=%s)" % common.fmt_p(c["p"]))
        if c.get("name") == "expected_counts" and c.get("verdict") == "sparse":
            basis.append("minimum expected count %.2f < 5" % (c.get("min_expected") or 0))
    basis.append("decision rule: reject H0 when the two-sided p < alpha=%g" % alpha)
    if effect.get("magnitude"):
        basis.append("effect size %s -> %s" % (effect.get("name"), effect["magnitude"]))
    if reject:
        verdict = "reject H0 (two-sided p below alpha=%g)" % alpha
    else:
        verdict = ("do not reject H0 (two-sided p not below alpha=%g); absence of evidence "
                   "is not evidence of absence" % alpha)

    if kind == "correlation":
        verdict_txt = "significant" if reject else "not significant"
        conclusion = ("%s and %s showed a %s association that was %s (%s); %s. %s"
                      % (record.get("x_label"), record.get("y_label"), direction,
                         verdict_txt, _fmt_stat(record), _fmt_effect(effect), verdict))
    elif kind == "paired":
        conclusion = ("%s -> %s: mean within-pair change (post - pre) = %.4g "
                      "(95%% CI %s); direction: %s; %s; %s. %s"
                      % (labels[0], labels[-1], res.get("estimate") or 0.0,
                         _ci_text(res.get("ci")), direction, _fmt_stat(record),
                         _fmt_effect(effect), verdict))
    elif kind == "categorical":
        cont = record["data"].get("contingency") or {}
        conclusion = ("The distribution of the outcome categories across %s differed%s "
                      "(%s); %s. %s"
                      % (" vs ".join(str(x) for x in (cont.get("levels") or [])),
                         "" if reject else " but not significantly",
                         _fmt_stat(record), _fmt_effect(effect), verdict))
    else:
        if len(labels) == 2:
            extra = res.get("extra") or {}
            if est is not None and res.get("ci") is not None:
                conclusion = ("%s: mean(%s) minus mean(%s) = %.4g (95%% CI %s); "
                              "difference direction: %s; %s; %s. %s"
                              % (record.get("outcome_label"), labels[0], labels[1], est,
                                 _ci_text(res.get("ci")), direction,
                                 _fmt_stat(record), _fmt_effect(effect), verdict))
            else:
                conclusion = ("%s: median(%s) = %s and median(%s) = %s; %s; %s; %s. %s"
                              % (record.get("outcome_label"), labels[0],
                                 common.fmt_num(extra.get("median1")), labels[1],
                                 common.fmt_num(extra.get("median2")), direction,
                                 _fmt_stat(record), _fmt_effect(effect), verdict))
        else:
            conclusion = ("%s differed across %s (%s); %s. %s"
                          % (record.get("outcome_label"), ", ".join(str(x) for x in labels),
                             _fmt_stat(record), _fmt_effect(effect), verdict))
    return {"alpha": alpha, "reject": reject, "direction": direction,
            "conclusion": conclusion, "basis": basis,
            "p_adjusted": None, "reject_adjusted": None}


def _write_table(out_dir, record):
    path = os.path.join(out_dir, "tables", "%s_descriptives.csv" % record["id"])
    groups = record["data"].get("groups") or {}
    rows = [["group", "n", "mean", "sd", "median", "q1", "q3", "min", "max", "skewness"]]
    for label, desc in groups.items():
        rows.append([label, desc.get("n"), desc.get("mean"), desc.get("sd"),
                     desc.get("median"), desc.get("q1"), desc.get("q3"),
                     desc.get("min"), desc.get("max"), desc.get("skewness")])
    common.write_csv(path, rows[0], rows[1:])
    record.setdefault("files", {})["table"] = common.relpath(path, out_dir)


def _write_figure(out_dir, record, frame, fig_kind):
    path = os.path.join(out_dir, "figures", "%s.svg" % record["id"])
    if fig_kind == "bar":
        svg = _bar_svg(record)
    elif fig_kind == "cat":
        svg = _categorical_svg(record)
    elif fig_kind == "paired":
        labels = record["data"]["levels"]
        a = frame["values_by_group"][labels[0]]
        b = frame["values_by_group"][labels[1]]
        svg = _line_svg(record, a, b, labels)
    else:
        svg = _scatter_svg(record, frame["xs"], frame["ys"])
    common.write_text(path, svg)
    record.setdefault("files", {})["figure"] = common.relpath(path, out_dir)


def _family_correction(records, alpha):
    family = [r for r in records if r.get("p_value") is not None]
    if not family:
        return
    ps = [r["p_value"] for r in family]
    adj = sc.holm(ps)["adjusted"]
    for rec, p_adj in zip(family, adj):
        rec["decision"]["p_adjusted"] = p_adj
        rec["decision"]["reject_adjusted"] = p_adj < alpha
        rec["decision"]["basis"].append(
            "Holm-adjusted %s across %d primary tests" % (common.fmt_p(p_adj), len(family)))


def _summary(records, analysis=None):
    return {
        "n_comparisons": len(records),
        "n_run": sum(1 for r in records if r.get("status") == "ok"),
        "n_blocked": sum(1 for r in records if r.get("status") == "blocked"),
        "n_significant": sum(1 for r in records
                             if r.get("decision", {}).get("reject")),
        "methods": [{"id": r.get("id"), "method": r.get("method", {}).get("name"),
                     "p": r.get("p_value")} for r in records],
    }


def _memo(analysis):
    lines = ["# Analysis report", ""]
    if analysis.get("question"):
        lines += ["**Question.** %s" % analysis["question"], ""]
    lines += ["Status: **%s**; alpha = %g; correction = Holm across %d primary tests; "
              "backend = %s."
              % (analysis["status"], analysis["alpha"],
                 len([r for r in analysis["comparisons"] if r.get("p_value") is not None]),
                 (analysis.get("backend") or {}).get("python")), ""]
    for rec in analysis["comparisons"]:
        lines += ["", "## %s -- %s" % (rec["id"], rec.get("question")), ""]
        if rec.get("status") == "blocked":
            lines.append("**Blocked.** " + "; ".join(b["detail"] for b in rec["blocking"]))
            continue
        if rec.get("status") == "error":
            lines.append("**Error.** %s" % rec.get("error"))
            continue
        lines.append("- data: %d observations used; excluded %s"
                     % (rec["data"]["n_used"], rec["data"]["excluded"]))
        for label, desc in rec["data"].get("groups", {}).items():
            lines.append("- %s: n=%d, mean=%.4g, sd=%.4g, median=%.4g (95%% CI of mean %s)"
                         % (label, desc["n"], desc["mean"], desc["sd"], desc["median"],
                            common.fmt_ci(desc.get("mean_ci95"))))
        lines.append("- method: **%s** -- %s"
                     % (rec["method"]["label"], "; ".join(rec["method"]["rationale"])))
        lines.append("- assumptions: " + "; ".join(
            "%s=%s" % (c.get("name"), c.get("verdict")) for c in rec["assumptions"][:8]))
        lines.append("- test: %s; statistic %s = %.4g; %s"
                     % (rec["result"]["method"], rec["result"]["test"],
                        rec["result"]["statistic"] or 0.0,
                        "df %s" % rec["result"]["df"]))
        lines.append("- p = %s%s" % (common.fmt_p(rec["p_value"]),
                                     "" if rec["decision"]["p_adjusted"] is None
                                     else "; Holm-adjusted p = %s"
                                     % common.fmt_p(rec["decision"]["p_adjusted"])))
        lines.append("- effect: %s (%s)" % (_fmt_effect(rec.get("effect")),
                                            (rec.get("effect") or {}).get("magnitude")))
        for alt in rec.get("alternatives", []):
            lines.append("- sensitivity %s: p = %s (statistic %s)"
                         % (alt["method"], common.fmt_p(alt.get("p")),
                            common.fmt_num(alt.get("statistic"))))
        sens = rec.get("outlier_sensitivity") or {}
        if sens:
            lines.append("- outliers: %s" % (sens.get("reason") or
                                             "p without extreme values = %s"
                                             % common.fmt_p(sens.get("p"))))
        lines.append("- **conclusion**: %s" % rec["conclusion"])
        lines.append("- basis: " + "; ".join(rec["basis"]))
    if analysis.get("errors"):
        lines += ["", "## Errors"] + ["- %s: %s" % (e["id"], e["error"]) for e in analysis["errors"]]
    lines += ["", "_Next: check_analysis.py re-derives every number independently._", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(common.run_main(main))
