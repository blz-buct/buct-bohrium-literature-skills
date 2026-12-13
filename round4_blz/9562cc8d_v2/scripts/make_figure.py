#!/usr/bin/env python3
"""Build a publication-ready figure from a JSON spec, with the exact plotted
values, a self-contained caption and a resolved spec for verification.

Usage: make_figure.py --spec figure-spec.json --outdir /app/output/fig1

Spec fields: data (path), table/query (SQLite), chart
(scatter|line|bar|box|histogram|heatmap), x, y, group, columns (heatmap),
error (sd|sem|ci95, default ci95), xlabel, ylabel, title, panel (e.g. "A"),
width_mm (89 single / 183 double column), height_mm, log_y (bool),
show_points (bool, overlay raw points on bar/box), fit (bool, scatter line).

Outputs in outdir: figure.svg (+ figure.png 300dpi / figure.pdf when
matplotlib is available; otherwise a stdlib SVG renderer is used),
plot_data.csv (every plotted value), caption.md, figure_spec.json.
Bars always start at zero. Error bars are always defined in the caption.
"""
import argparse, csv, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vizlib import (OKABE_ITO, MARKERS, LINESTYLES, ERROR_LABEL, read_table,
                    to_float, is_missing, describe, error_value, welch_t,
                    pearson, fmt_p, unit_of, quantile)

CHARTS = ("scatter", "line", "bar", "box", "histogram", "heatmap")


def ordered_unique(vals):
    seen = []
    for v in vals:
        if v not in seen:
            seen.append(v)
    return seen


def prepare(spec):
    """Return (series, plot_rows, stats, meta). series: list of dicts."""
    cols, rows = read_table(spec["data"], table=spec.get("table"),
                            query=spec.get("query"))
    chart, x, y, group = spec["chart"], spec.get("x"), spec.get("y"), spec.get("group")
    for c in (x, y, group):
        if c and c not in cols:
            raise SystemExit(f"column '{c}' not in data (have: {cols})")
    dropped = {"missing_x_or_y": 0}
    series, plot_rows, stats = [], [], {}

    if chart == "heatmap":
        names = spec.get("columns") or [c for c in cols
                                        if all(to_float(r.get(c)) is not None
                                               for r in rows if not is_missing(r.get(c)))]
        if len(names) < 2:
            raise SystemExit("heatmap needs >=2 numeric columns")
        matrix = []
        for a in names:
            row = []
            for b in names:
                pairs = [(to_float(r.get(a)), to_float(r.get(b))) for r in rows]
                pairs = [(u, v) for u, v in pairs if u is not None and v is not None]
                if a == b:
                    row.append(1.0)
                else:
                    res = pearson([u for u, _ in pairs], [v for _, v in pairs])
                    row.append(res["r"] if res else float("nan"))
                plot_rows.append({"row": a, "column": b,
                                  "pearson_r": row[-1], "n": len(pairs)})
            matrix.append(row)
        series = [{"label": "correlation", "names": names, "matrix": matrix}]
        stats = {"method": "Pearson correlation, pairwise complete observations"}
        return series, plot_rows, stats, {"n_rows_source": len(rows), "dropped": dropped}

    if chart in ("scatter", "line"):
        groups = ordered_unique([str(r.get(group)) for r in rows
                                 if group and not is_missing(r.get(group))]) or [None]
        for gi, g in enumerate(groups):
            pts = []
            for r in rows:
                if group and str(r.get(group)) != g:
                    continue
                xv, yv = to_float(r.get(x)), to_float(r.get(y))
                if xv is None or yv is None:
                    if g == groups[0]:
                        dropped["missing_x_or_y"] += 1
                    continue
                pts.append((xv, yv))
            if chart == "line":
                pts.sort()
            label = g if g is not None else (y or "series")
            series.append({"label": label, "points": pts,
                           "color": OKABE_ITO[gi % len(OKABE_ITO)],
                           "marker": MARKERS[gi % len(MARKERS)],
                           "linestyle": LINESTYLES[gi % len(LINESTYLES)]})
            for xv, yv in pts:
                plot_rows.append({"series": label, "x": xv, "y": yv})
            if chart == "scatter" and len(pts) >= 3:
                stats[label] = pearson([p[0] for p in pts], [p[1] for p in pts])
        return series, plot_rows, stats, {"n_rows_source": len(rows), "dropped": dropped}

    if chart == "histogram":
        col = y or x
        groups = ordered_unique([str(r.get(group)) for r in rows
                                 if group and not is_missing(r.get(group))]) or [None]
        all_vals = [to_float(r.get(col)) for r in rows]
        all_vals = [v for v in all_vals if v is not None]
        dropped["missing_x_or_y"] = len(rows) - len(all_vals)
        bins = spec.get("bins") or max(5, min(30, int(math.sqrt(len(all_vals))) or 5))
        lo, hi = min(all_vals), max(all_vals)
        edges = [lo + (hi - lo) * i / bins for i in range(bins + 1)] if hi > lo else [lo, lo + 1]
        for gi, g in enumerate(groups):
            vals = [to_float(r.get(col)) for r in rows
                    if not group or str(r.get(group)) == g]
            vals = [v for v in vals if v is not None]
            counts = [0] * bins
            for v in vals:
                idx = min(int((v - lo) / (hi - lo) * bins), bins - 1) if hi > lo else 0
                counts[idx] += 1
            label = g if g is not None else col
            series.append({"label": label, "edges": edges, "counts": counts,
                           "color": OKABE_ITO[gi % len(OKABE_ITO)]})
            stats[label] = describe(vals)
            for i, c in enumerate(counts):
                plot_rows.append({"series": label, "bin_left": edges[i],
                                  "bin_right": edges[i + 1], "count": c})
        return series, plot_rows, stats, {"n_rows_source": len(rows), "dropped": dropped}

    # bar / box: x categorical, y numeric, optional group (dodged)
    cats = ordered_unique([str(r.get(x)) for r in rows if not is_missing(r.get(x))])
    if all(to_float(c) is not None for c in cats):
        cats.sort(key=lambda c: to_float(c))  # numeric categories in value order
    groups = ordered_unique([str(r.get(group)) for r in rows
                             if group and not is_missing(r.get(group))]) or [None]
    err_kind = spec.get("error", "ci95")
    grouped_vals = {}
    for g in groups:
        entries = []
        for cat in cats:
            vals = [to_float(r.get(y)) for r in rows
                    if str(r.get(x)) == cat and (not group or str(r.get(group)) == g)]
            raw = [r for r in rows if str(r.get(x)) == cat
                   and (not group or str(r.get(group)) == g)]
            vals_clean = [v for v in vals if v is not None]
            dropped["missing_x_or_y"] += len(raw) - len(vals_clean)
            desc = describe(vals_clean)
            entries.append({"category": cat, "values": vals_clean, "desc": desc,
                            "error": error_value(desc, err_kind) if desc["n"] else 0.0})
            grouped_vals[(g, cat)] = vals_clean
            plot_rows.append({"series": g or y, "category": cat, "n": desc["n"],
                              "mean": desc.get("mean"), "median": desc.get("median"),
                              "sd": desc.get("sd"), "sem": desc.get("sem"),
                              "q1": desc.get("q1"), "q3": desc.get("q3"),
                              "error_kind": err_kind,
                              "error_half_width": entries[-1]["error"]})
        gi = groups.index(g)
        series.append({"label": g if g is not None else y, "entries": entries,
                       "color": OKABE_ITO[gi % len(OKABE_ITO)]})
    # Two-category comparison (single series): Welch t-test for the caption.
    if len(groups) == 1 and len(cats) == 2:
        res = welch_t(grouped_vals[(None, cats[0])], grouped_vals[(None, cats[1])])
        if res:
            stats["comparison"] = {**res, "groups": cats}
    return series, plot_rows, stats, {"n_rows_source": len(rows), "dropped": dropped}


def axis_labels(spec):
    chart = spec["chart"]
    xlabel = spec.get("xlabel") or (spec.get("x") or "")
    ylabel = spec.get("ylabel") or (spec.get("y") or "")
    if chart == "histogram":
        xlabel = spec.get("xlabel") or spec.get("y") or spec.get("x") or ""
        ylabel = spec.get("ylabel") or "Count"
    if chart == "heatmap":
        xlabel, ylabel = "", ""
    return xlabel, ylabel


def build_caption(spec, series, stats, meta):
    chart, panel = spec["chart"], spec.get("panel", "")
    title = spec.get("title") or f"{spec.get('y','')} by {spec.get('x','')}".strip()
    head = f"**Figure{(' ' + panel) if panel else ''}. {title}.**"
    parts = [head]
    if chart in ("bar", "box"):
        ns = "; ".join(f"{e['category']}: n = {e['desc']['n']}"
                       for s in series for e in s["entries"]
                       if len(series) == 1 or True)
        if chart == "bar":
            parts.append(f"Bars show the mean of {spec['y']}; error bars show the "
                         f"{ERROR_LABEL[spec.get('error','ci95')]}.")
        else:
            parts.append("Boxes show the median and interquartile range; whiskers "
                         "extend to 1.5 x IQR; points beyond are outliers.")
        parts.append(f"Sample sizes — {ns}.")
        comp = stats.get("comparison")
        if comp:
            parts.append(f"{comp['groups'][0]} vs {comp['groups'][1]}: "
                         f"{comp['test']}, t({comp['df']:.1f}) = {comp['t']:.2f}, "
                         f"{fmt_p(comp['p'])}, Cohen's d = {comp['cohens_d']:.2f}.")
    elif chart == "scatter":
        for s in series:
            st = stats.get(s["label"])
            if st:
                ci = (f", 95% CI [{st['ci95'][0]:.2f}, {st['ci95'][1]:.2f}]"
                      if st.get("ci95") else "")
                parts.append(f"{s['label']}: n = {st['n']}, Pearson r = {st['r']:.2f}"
                             f"{ci}, {fmt_p(st['p'])}.")
        if spec.get("fit"):
            parts.append("Lines are ordinary least-squares fits per series.")
    elif chart == "line":
        parts.append("Points are observations; lines connect them in x order "
                     "(no smoothing or interpolation). "
                     + "; ".join(f"{s['label']}: n = {len(s['points'])}" for s in series) + ".")
    elif chart == "histogram":
        for s in series:
            d = stats[s["label"]]
            parts.append(f"{s['label']}: n = {d['n']}, mean = {d['mean']:.3g}, "
                         f"SD = {d['sd']:.3g}, median = {d['median']:.3g}.")
    elif chart == "heatmap":
        parts.append("Cell values are Pearson correlation coefficients "
                     "(pairwise complete observations), colour scale fixed to [-1, 1].")
    dropped = meta["dropped"]["missing_x_or_y"]
    parts.append(f"Source: {os.path.basename(spec['data'])} "
                 f"({meta['n_rows_source']} rows; {dropped} row(s) excluded for "
                 "missing plotted values; no values imputed or deleted as outliers).")
    return " ".join(parts) + "\n"


def render_matplotlib(spec, series, outdir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    width_mm = spec.get("width_mm", 89)
    height_mm = spec.get("height_mm", round(width_mm * 0.75))
    plt.rcParams.update({"font.size": 8, "axes.labelsize": 9, "xtick.labelsize": 8,
                         "ytick.labelsize": 8, "legend.fontsize": 8,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "svg.fonttype": "none", "pdf.fonttype": 42})
    fig, ax = plt.subplots(figsize=(width_mm / 25.4, height_mm / 25.4))
    chart = spec["chart"]
    xlabel, ylabel = axis_labels(spec)
    if chart in ("scatter", "line"):
        for s in series:
            xs = [p[0] for p in s["points"]]; ys = [p[1] for p in s["points"]]
            if chart == "scatter":
                ax.scatter(xs, ys, s=18, color=s["color"], marker=s["marker"],
                           edgecolors="black", linewidths=0.4, label=s["label"], zorder=3)
                if spec.get("fit") and len(xs) >= 3:
                    from vizlib import pearson
                    st = pearson(xs, ys)
                    if st:
                        xr = [min(xs), max(xs)]
                        ax.plot(xr, [st["intercept"] + st["slope"] * v for v in xr],
                                color=s["color"], linestyle=s["linestyle"], lw=1.2)
            else:
                ax.plot(xs, ys, color=s["color"], marker=s["marker"], ms=4,
                        linestyle=s["linestyle"], lw=1.4, label=s["label"])
        ax.grid(True, axis="y", lw=0.4, alpha=0.4)
    elif chart in ("bar", "box"):
        cats = [e["category"] for e in series[0]["entries"]]
        nser = len(series); w = 0.8 / nser
        for si, s in enumerate(series):
            pos = [i + (si - (nser - 1) / 2) * w for i in range(len(cats))]
            if chart == "bar":
                means = [e["desc"].get("mean", 0) for e in s["entries"]]
                errs = [e["error"] for e in s["entries"]]
                ax.bar(pos, means, width=w, color=s["color"], edgecolor="black",
                       linewidth=0.6, label=s["label"], zorder=3)
                ax.errorbar(pos, means, yerr=errs, fmt="none", ecolor="black",
                            elinewidth=0.9, capsize=3, zorder=4)
            else:
                bp = ax.boxplot([e["values"] for e in s["entries"]], positions=pos,
                                widths=w * 0.9, patch_artist=True,
                                medianprops={"color": "black"})
                for patch in bp["boxes"]:
                    patch.set_facecolor(s["color"]); patch.set_edgecolor("black")
            if spec.get("show_points", chart == "bar"):
                for p, e in zip(pos, s["entries"]):
                    jitter = [p + ((i % 5) - 2) * w * 0.08 for i in range(len(e["values"]))]
                    ax.scatter(jitter, e["values"], s=10, color="white",
                               edgecolors="black", linewidths=0.5, zorder=5)
        ax.set_xticks(range(len(cats)))
        ax.set_xticklabels(cats, rotation=30 if max(len(c) for c in cats) > 10 else 0,
                           ha="right" if max(len(c) for c in cats) > 10 else "center")
        if chart == "bar":
            ax.set_ylim(bottom=min(0, ax.get_ylim()[0]))
        ax.grid(True, axis="y", lw=0.4, alpha=0.4)
    elif chart == "histogram":
        for s in series:
            edges, counts = s["edges"], s["counts"]
            centers = [(edges[i] + edges[i + 1]) / 2 for i in range(len(counts))]
            ax.bar(centers, counts, width=(edges[1] - edges[0]) * 0.92,
                   color=s["color"], edgecolor="black", linewidth=0.5,
                   alpha=0.85, label=s["label"])
        ax.grid(True, axis="y", lw=0.4, alpha=0.4)
    elif chart == "heatmap":
        s = series[0]
        im = ax.imshow(s["matrix"], cmap="RdBu_r", vmin=-1, vmax=1)
        ax.set_xticks(range(len(s["names"])))
        ax.set_xticklabels(s["names"], rotation=45, ha="right")
        ax.set_yticks(range(len(s["names"]))); ax.set_yticklabels(s["names"])
        for i, row in enumerate(s["matrix"]):
            for j, v in enumerate(row):
                if v == v:
                    ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=7,
                            color="white" if abs(v) > 0.6 else "black")
        fig.colorbar(im, ax=ax, shrink=0.85, label="Pearson r")
    if spec.get("log_y"):
        ax.set_yscale("log")
    ax.set_xlabel(xlabel); ax.set_ylabel(ylabel)
    if spec.get("title"):
        ax.set_title((f"{spec['panel']}  " if spec.get("panel") else "") + spec["title"],
                     loc="left", fontsize=9)
    if len(series) > 1 and chart != "heatmap":
        ax.legend(frameon=False)
    fig.tight_layout()
    written = []
    for ext, kw in (("svg", {}), ("png", {"dpi": 300}), ("pdf", {})):
        path = os.path.join(outdir, f"figure.{ext}")
        fig.savefig(path, **kw)
        written.append(path)
    plt.close(fig)
    return written


def render_svg_fallback(spec, series, outdir):
    """Minimal stdlib SVG renderer (used only when matplotlib is absent).
    Covers scatter/line/bar/box/histogram/heatmap with labelled axes."""
    W, H, L, B, T, R = 640, 480, 80, 70, 40, 30
    pw, ph = W - L - R, H - T - B
    chart = spec["chart"]
    xlabel, ylabel = axis_labels(spec)
    el = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
          f'font-family="sans-serif" font-size="13">',
          f'<rect width="{W}" height="{H}" fill="white"/>']
    def esc(t):
        return str(t).replace("&", "&amp;").replace("<", "&lt;")
    if spec.get("title"):
        el.append(f'<text x="{L}" y="22" font-size="15">{esc(spec["title"])}</text>')
    el.append(f'<text x="{L + pw/2}" y="{H-12}" text-anchor="middle">{esc(xlabel)}</text>')
    el.append(f'<text x="18" y="{T + ph/2}" text-anchor="middle" '
              f'transform="rotate(-90 18 {T + ph/2})">{esc(ylabel)}</text>')
    el.append(f'<line x1="{L}" y1="{T+ph}" x2="{L+pw}" y2="{T+ph}" stroke="black"/>')
    el.append(f'<line x1="{L}" y1="{T}" x2="{L}" y2="{T+ph}" stroke="black"/>')

    def scaler(vals, lo_pad=0.05):
        lo, hi = min(vals), max(vals)
        if lo == hi:
            lo, hi = lo - 1, hi + 1
        pad = (hi - lo) * lo_pad
        return lo - pad, hi + pad

    if chart in ("scatter", "line"):
        xs = [p[0] for s in series for p in s["points"]]
        ys = [p[1] for s in series for p in s["points"]]
        x0, x1 = scaler(xs); y0, y1 = scaler(ys)
        X = lambda v: L + (v - x0) / (x1 - x0) * pw
        Y = lambda v: T + ph - (v - y0) / (y1 - y0) * ph
        for s in series:
            if chart == "line":
                pts = " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in s["points"])
                el.append(f'<polyline points="{pts}" fill="none" stroke="{s["color"]}" stroke-width="2"/>')
            for a, b in s["points"]:
                el.append(f'<circle cx="{X(a):.1f}" cy="{Y(b):.1f}" r="3.5" '
                          f'fill="{s["color"]}" stroke="black" stroke-width="0.5"/>')
    elif chart in ("bar", "box", "histogram"):
        if chart == "histogram":
            cats = [f"{series[0]['edges'][i]:.3g}" for i in range(len(series[0]["counts"]))]
            vals = [max(s["counts"][i] for s in series) for i in range(len(cats))]
            y1 = max(vals) * 1.1 or 1
            bw = pw / len(cats)
            for s in series:
                for i, c in enumerate(s["counts"]):
                    h = c / y1 * ph
                    el.append(f'<rect x="{L+i*bw+1:.1f}" y="{T+ph-h:.1f}" width="{bw-2:.1f}" '
                              f'height="{h:.1f}" fill="{s["color"]}" stroke="black"/>')
        else:
            cats = [e["category"] for e in series[0]["entries"]]
            tops = [e["desc"].get("max", 0) for s in series for e in s["entries"]]
            y1 = (max(tops) * 1.15) if tops else 1
            bw = pw / len(cats) / len(series)
            for si, s in enumerate(series):
                for i, e in enumerate(s["entries"]):
                    cx = L + i * (pw / len(cats)) + si * bw
                    if chart == "bar":
                        mean = e["desc"].get("mean", 0)
                        h = mean / y1 * ph
                        el.append(f'<rect x="{cx+2:.1f}" y="{T+ph-h:.1f}" width="{bw-4:.1f}" '
                                  f'height="{h:.1f}" fill="{s["color"]}" stroke="black"/>')
                        ey = T + ph - (mean + e["error"]) / y1 * ph
                        ey2 = T + ph - (mean - e["error"]) / y1 * ph
                        mx = cx + bw / 2
                        el.append(f'<line x1="{mx:.1f}" y1="{ey:.1f}" x2="{mx:.1f}" y2="{ey2:.1f}" stroke="black"/>')
                    else:
                        d = e["desc"]
                        Yv = lambda v: T + ph - v / y1 * ph
                        el.append(f'<rect x="{cx+2:.1f}" y="{Yv(d["q3"]):.1f}" width="{bw-4:.1f}" '
                                  f'height="{Yv(d["q1"])-Yv(d["q3"]):.1f}" fill="{s["color"]}" stroke="black"/>')
                        el.append(f'<line x1="{cx+2:.1f}" y1="{Yv(d["median"]):.1f}" x2="{cx+bw-2:.1f}" '
                                  f'y2="{Yv(d["median"]):.1f}" stroke="black" stroke-width="2"/>')
        step = pw / len(cats)
        for i, c in enumerate(cats):
            el.append(f'<text x="{L + i*step + step/2:.1f}" y="{T+ph+18}" '
                      f'text-anchor="middle" font-size="11">{esc(c)}</text>')
    elif chart == "heatmap":
        s = series[0]; n = len(s["names"]); cell = min(pw, ph) / n
        for i, row in enumerate(s["matrix"]):
            for j, v in enumerate(row):
                inten = int(255 - abs(v) * 200) if v == v else 255
                fill = (f"rgb({inten},60,60)" if v > 0 else f"rgb(60,60,{inten})") if v == v else "#eee"
                el.append(f'<rect x="{L+j*cell:.1f}" y="{T+i*cell:.1f}" width="{cell:.1f}" '
                          f'height="{cell:.1f}" fill="{fill}" stroke="white"/>')
                el.append(f'<text x="{L+(j+.5)*cell:.1f}" y="{T+(i+.5)*cell+4:.1f}" '
                          f'text-anchor="middle" font-size="11">{v:.2f}</text>')
        for i, name in enumerate(s["names"]):
            el.append(f'<text x="{L-6}" y="{T+(i+.5)*cell+4:.1f}" text-anchor="end" '
                      f'font-size="11">{esc(name)}</text>')
    if len(series) > 1 and chart != "heatmap":
        for i, s in enumerate(series):
            el.append(f'<rect x="{L+pw-150}" y="{T+i*18}" width="12" height="12" fill="{s["color"]}"/>')
            el.append(f'<text x="{L+pw-134}" y="{T+i*18+11}" font-size="12">{esc(s["label"])}</text>')
    el.append("</svg>")
    path = os.path.join(outdir, "figure.svg")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(el))
    return [path]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    with open(a.spec, encoding="utf-8") as f:
        spec = json.load(f)
    if spec.get("chart") not in CHARTS:
        raise SystemExit(f"chart must be one of {CHARTS}")
    os.makedirs(a.outdir, exist_ok=True)
    series, plot_rows, stats, meta = prepare(spec)
    try:
        written = render_matplotlib(spec, series, a.outdir)
        renderer = "matplotlib"
    except ImportError:
        written = render_svg_fallback(spec, series, a.outdir)
        renderer = "stdlib-svg-fallback (matplotlib not installed)"
    with open(os.path.join(a.outdir, "plot_data.csv"), "w", newline="",
              encoding="utf-8") as f:
        if plot_rows:
            w = csv.DictWriter(f, fieldnames=list(plot_rows[0].keys()))
            w.writeheader(); w.writerows(plot_rows)
    caption = build_caption(spec, series, stats, meta)
    with open(os.path.join(a.outdir, "caption.md"), "w", encoding="utf-8") as f:
        f.write(caption)
    xlabel, ylabel = axis_labels(spec)
    resolved = {**spec, "renderer": renderer, "xlabel_resolved": xlabel,
                "ylabel_resolved": ylabel,
                "x_unit": unit_of(spec.get("x") or ""), "y_unit": unit_of(spec.get("y") or ""),
                "error_definition": (ERROR_LABEL[spec.get("error", "ci95")]
                                     if spec["chart"] == "bar" else None),
                "series_labels": [s["label"] for s in series],
                "colors": [s.get("color") for s in series],
                "stats": stats, "meta": meta,
                "files": [os.path.basename(p) for p in written]}
    with open(os.path.join(a.outdir, "figure_spec.json"), "w", encoding="utf-8") as f:
        json.dump(resolved, f, ensure_ascii=False, indent=2, default=str)
    print(f"{spec['chart']} figure -> {a.outdir} via {renderer}: "
          f"{', '.join(resolved['files'])}, plot_data.csv, caption.md, figure_spec.json")
    print("Caption:", caption.strip())


if __name__ == "__main__":
    main()
