#!/usr/bin/env python3
"""make_charts.py — chart selection + dependency-free SVG rendering.

Chart-choice rules (also in resources/method-selection.md):
  * distribution of one numeric variable      -> histogram (+ median/mean marks)
  * numeric by group (2-8 groups)             -> box plot with jittered raw points
                                                 (points always shown when n<=200/group:
                                                 a box alone hides bimodality and n)
  * two numeric variables                     -> scatter (+ OLS line only if a linear
                                                 model was actually fitted)
  * proportions by group                      -> bar with Wilson CI whiskers
  * NEVER: pie charts for comparison, bar-of-means with truncated axis,
    dual axes, 3-D. Axes start at 0 for bars; box/scatter axes span the data
    and say so in the caption data.
SVG is text, so charts stay inspectable and diff-able; convert to PNG/PDF at
runtime only if the case asks for raster previews.

Usage:
  python3 make_charts.py --data cleaned.csv --plan plan.json --out-dir /app/output/charts
Reads the same plan as analyze.py and renders one chart per comparison /
correlation / proportion, plus histograms for descriptive columns.
"""
import argparse
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio
import statlib as S
from analyze import group_values, numeric_column

W, H, ML, MR, MT, MB = 720, 460, 70, 20, 44, 56
PALETTE = ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed", "#0891b2",
           "#db2777", "#65a30d"]


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _scale(v, lo, hi, a, b):
    if hi == lo:
        return (a + b) / 2
    return a + (v - lo) / (hi - lo) * (b - a)


def _ticks(lo, hi, n=6):
    if lo == hi:
        return [lo]
    step = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(step))
    step = min([1, 2, 2.5, 5, 10], key=lambda m: abs(m * mag - step)) * mag
    start = math.ceil(lo / step) * step
    out, v = [], start
    while v <= hi + 1e-9:
        out.append(round(v, 10))
        v += step
    return out


def _frame(title, xlabel, ylabel, ylo, yhi, xlo=None, xhi=None):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" font-family="sans-serif" font-size="13">',
             f'<rect width="{W}" height="{H}" fill="white"/>',
             f'<text x="{W/2}" y="24" text-anchor="middle" font-size="16" '
             f'font-weight="bold">{esc(title)}</text>']
    for t in _ticks(ylo, yhi):
        y = _scale(t, ylo, yhi, H - MB, MT)
        parts.append(f'<line x1="{ML}" y1="{y:.1f}" x2="{W-MR}" y2="{y:.1f}" '
                     f'stroke="#e5e7eb"/>'
                     f'<text x="{ML-6}" y="{y+4:.1f}" text-anchor="end">{t:g}</text>')
    if xlo is not None:
        for t in _ticks(xlo, xhi):
            x = _scale(t, xlo, xhi, ML, W - MR)
            parts.append(f'<text x="{x:.1f}" y="{H-MB+18}" text-anchor="middle">{t:g}</text>')
    parts.append(f'<line x1="{ML}" y1="{MT}" x2="{ML}" y2="{H-MB}" stroke="#374151"/>'
                 f'<line x1="{ML}" y1="{H-MB}" x2="{W-MR}" y2="{H-MB}" stroke="#374151"/>'
                 f'<text x="{W/2}" y="{H-10}" text-anchor="middle">{esc(xlabel)}</text>'
                 f'<text x="18" y="{H/2}" text-anchor="middle" '
                 f'transform="rotate(-90 18 {H/2})">{esc(ylabel)}</text>')
    return parts


def box_chart(groups, value_name, group_name, seed=20261211):
    names = sorted(groups)
    allv = [v for g in groups.values() for v in g]
    lo, hi = min(allv), max(allv)
    pad = (hi - lo) * 0.06 or 1
    ylo, yhi = lo - pad, hi + pad
    parts = _frame(f"{value_name} by {group_name} (box + raw points)",
                   group_name, value_name, ylo, yhi)
    rng = random.Random(seed)
    slot = (W - ML - MR) / len(names)
    for i, name in enumerate(names):
        vals = sorted(groups[name])
        cx = ML + slot * (i + 0.5)
        bw = min(slot * 0.45, 90)
        q1, med, q3 = S.quantile(vals, .25), S.quantile(vals, .5), S.quantile(vals, .75)
        iqr = q3 - q1
        whisk_lo = min([v for v in vals if v >= q1 - 1.5 * iqr], default=vals[0])
        whisk_hi = max([v for v in vals if v <= q3 + 1.5 * iqr], default=vals[-1])
        col = PALETTE[i % len(PALETTE)]
        y = lambda v: _scale(v, ylo, yhi, H - MB, MT)
        parts.append(
            f'<rect x="{cx-bw/2:.1f}" y="{y(q3):.1f}" width="{bw:.1f}" '
            f'height="{max(y(q1)-y(q3),1):.1f}" fill="{col}" fill-opacity="0.18" '
            f'stroke="{col}"/>'
            f'<line x1="{cx-bw/2:.1f}" y1="{y(med):.1f}" x2="{cx+bw/2:.1f}" '
            f'y2="{y(med):.1f}" stroke="{col}" stroke-width="2.5"/>'
            f'<line x1="{cx:.1f}" y1="{y(whisk_lo):.1f}" x2="{cx:.1f}" '
            f'y2="{y(whisk_hi):.1f}" stroke="{col}"/>'
            f'<text x="{cx:.1f}" y="{H-MB+18}" text-anchor="middle">'
            f'{esc(name)} (n={len(vals)})</text>')
        if len(vals) <= 200:
            for v in vals:
                jx = cx + rng.uniform(-bw / 2, bw / 2)
                parts.append(f'<circle cx="{jx:.1f}" cy="{y(v):.1f}" r="2.6" '
                             f'fill="{col}" fill-opacity="0.55"/>')
    parts.append(f'<text x="{ML}" y="{H-26}" font-size="11" fill="#4b5563">'
                 f'box = Q1/median/Q3, whiskers = 1.5 IQR fences; points = raw data '
                 f'(jittered horizontally only)</text></svg>')
    return "\n".join(parts)


def histogram(vals, name):
    n = len(vals)
    lo, hi = min(vals), max(vals)
    if lo == hi:
        lo, hi = lo - 0.5, hi + 0.5
    bins = max(5, min(40, int(math.ceil(math.sqrt(n)))))
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in vals:
        idx = min(int((v - lo) / width), bins - 1)
        counts[idx] += 1
    ymax = max(counts) * 1.15
    parts = _frame(f"Distribution of {name} (n={n})", name, "count", 0, ymax, lo, hi)
    for i, c in enumerate(counts):
        x0 = _scale(lo + i * width, lo, hi, ML, W - MR)
        x1 = _scale(lo + (i + 1) * width, lo, hi, ML, W - MR)
        y0 = _scale(c, 0, ymax, H - MB, MT)
        parts.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{max(x1-x0-1,1):.1f}" '
                     f'height="{H-MB-y0:.1f}" fill="#2563eb" fill-opacity="0.75"/>')
    for v, label, col in [(S.median(vals), "median", "#dc2626"),
                          (S.mean(vals), "mean", "#059669")]:
        x = _scale(v, lo, hi, ML, W - MR)
        parts.append(f'<line x1="{x:.1f}" y1="{MT}" x2="{x:.1f}" y2="{H-MB}" '
                     f'stroke="{col}" stroke-width="2" stroke-dasharray="5,3"/>'
                     f'<text x="{x+4:.1f}" y="{MT+14}" fill="{col}">{label} {v:.4g}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def scatter(xs, ys, xname, yname, fit=None):
    xlo, xhi, ylo, yhi = min(xs), max(xs), min(ys), max(ys)
    xpad, ypad = (xhi - xlo) * 0.05 or 1, (yhi - ylo) * 0.05 or 1
    xlo, xhi, ylo, yhi = xlo - xpad, xhi + xpad, ylo - ypad, yhi + ypad
    parts = _frame(f"{yname} vs {xname} (n={len(xs)})", xname, yname, ylo, yhi, xlo, xhi)
    for x, y in zip(xs, ys):
        parts.append(f'<circle cx="{_scale(x,xlo,xhi,ML,W-MR):.1f}" '
                     f'cy="{_scale(y,ylo,yhi,H-MB,MT):.1f}" r="3" '
                     f'fill="#2563eb" fill-opacity="0.55"/>')
    if fit:
        intercept, slope = fit
        parts.append(
            f'<line x1="{_scale(xlo,xlo,xhi,ML,W-MR):.1f}" '
            f'y1="{_scale(intercept+slope*xlo,ylo,yhi,H-MB,MT):.1f}" '
            f'x2="{_scale(xhi,xlo,xhi,ML,W-MR):.1f}" '
            f'y2="{_scale(intercept+slope*xhi,ylo,yhi,H-MB,MT):.1f}" '
            f'stroke="#dc2626" stroke-width="2"/>'
            f'<text x="{ML+8}" y="{MT+16}" fill="#dc2626">OLS fit: '
            f'y = {intercept:.4g} + {slope:.4g} x</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def proportion_bars(by_group, title):
    names = sorted(by_group)
    parts = _frame(title, "group", "proportion (Wilson 95% CI)", 0, 1.0)
    slot = (W - ML - MR) / len(names)
    for i, name in enumerate(names):
        d = by_group[name]
        cx = ML + slot * (i + 0.5)
        bw = min(slot * 0.5, 110)
        col = PALETTE[i % len(PALETTE)]
        y = lambda v: _scale(v, 0, 1.0, H - MB, MT)
        parts.append(
            f'<rect x="{cx-bw/2:.1f}" y="{y(d["proportion"]):.1f}" width="{bw:.1f}" '
            f'height="{H-MB-y(d["proportion"]):.1f}" fill="{col}" fill-opacity="0.8"/>'
            f'<line x1="{cx:.1f}" y1="{y(d["wilson_ci"][0]):.1f}" x2="{cx:.1f}" '
            f'y2="{y(d["wilson_ci"][1]):.1f}" stroke="#111827" stroke-width="2"/>'
            f'<text x="{cx:.1f}" y="{y(d["proportion"])-8:.1f}" text-anchor="middle">'
            f'{d["proportion"]:.3f} ({d["k"]}/{d["n"]})</text>'
            f'<text x="{cx:.1f}" y="{H-MB+18}" text-anchor="middle">{esc(name)}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--analysis", default=None,
                    help="analysis.json (for proportion CIs); optional")
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    columns, rows, _ = dataio.load_table(args.data)
    with open(args.plan, encoding="utf-8") as f:
        plan = json.load(f)
    made = []

    def save(name, svg, choice_reason):
        path = os.path.join(args.out_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
        made.append({"file": name, "chart_choice_reason": choice_reason})

    for comp in plan.get("comparisons", []):
        if comp.get("group") and not comp.get("paired_id"):
            groups, _ = group_values(rows, comp["value"], comp["group"])
            if 2 <= len(groups) <= 8:
                save(f"box_{comp['value']}_by_{comp['group']}.svg",
                     box_chart(groups, comp["value"], comp["group"],
                               seed=plan.get("seed", 20261211)),
                     "numeric by group -> box + raw points (shows centre, spread, "
                     "skew, outliers and n; bar-of-means would hide all but the mean)")
    desc = plan.get("descriptives") or {}
    for col in (desc.get("columns") or []):
        if col == "all_numeric":
            continue
        vals, _, _ = numeric_column(rows, col)
        present = [v for v in vals if v is not None]
        if len(present) >= 5:
            save(f"hist_{col}.svg", histogram(present, col),
                 "single numeric distribution -> histogram with mean/median marks "
                 "(gap between them visualizes skew)")
    for corr in plan.get("correlations", []):
        xv, _, _ = numeric_column(rows, corr["x"])
        yv, _, _ = numeric_column(rows, corr["y"])
        pairs = [(a, b) for a, b in zip(xv, yv) if a is not None and b is not None]
        if len(pairs) >= 4:
            xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
            fit = None
            reg = S.ols_regression(ys, [xs], [corr["x"]])
            if reg.get("coefficients"):
                fit = (reg["coefficients"][0]["estimate"],
                       reg["coefficients"][1]["estimate"])
            save(f"scatter_{corr['y']}_vs_{corr['x']}.svg",
                 scatter(xs, ys, corr["x"], corr["y"], fit),
                 "two numeric variables -> scatter; OLS line shown because a linear "
                 "fit is reported, check curvature/outliers visually before trusting r")
    if args.analysis:
        with open(args.analysis, encoding="utf-8") as f:
            analysis = json.load(f)
        for prop in analysis.get("proportions", []):
            if prop.get("by_group"):
                save(f"prop_{prop['column']}.svg",
                     proportion_bars(prop["by_group"],
                                     f"P({prop['column']}={prop['success_value']}) by group"),
                     "proportions by group -> bars from 0 with Wilson CI whiskers "
                     "(never truncated axis, never pie)")
    with open(os.path.join(args.out_dir, "charts_index.json"), "w", encoding="utf-8") as f:
        json.dump({"charts": made}, f, ensure_ascii=False, indent=2)
    print(f"wrote {len(made)} chart(s) to {args.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
