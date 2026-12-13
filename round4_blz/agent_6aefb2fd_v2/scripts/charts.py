#!/usr/bin/env python3
"""Deterministic SVG charts (text, no dependencies) + chart-data export.

Every chart is drawn from the same numbers that go into chart_data.csv and
the report, carries axis labels, the sample size, and a source note, and
never truncates a bar axis. SVG is plain text, so charts survive in any
review environment without image tooling.
"""
import html
import math

W, H = 680, 440
ML, MR, MT, MB = 78, 24, 46, 64
COLORS = ["#2f6f9f", "#c05621", "#2f855a", "#6b46c1", "#b7791f",
          "#285e61", "#97266d", "#4a5568"]


def _esc(s):
    return html.escape(str(s), quote=True)


def _fmt(v):
    if v is None:
        return "NA"
    if abs(v) >= 1000 or (v != 0 and abs(v) < 0.01):
        return "%.3g" % v
    return "%.2f" % v


def _scale(v, lo, hi, a, b):
    if hi == lo:
        return (a + b) / 2.0
    return a + (v - lo) / (hi - lo) * (b - a)


def _frame(title, xlabel, ylabel, note):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
             'viewBox="0 0 %d %d" role="img">' % (W, H, W, H),
             '<rect width="100%%" height="100%%" fill="white"/>',
             '<text x="%d" y="26" font-size="16" font-weight="bold" '
             'font-family="sans-serif">%s</text>' % (ML, _esc(title)),
             '<text x="%d" y="%d" font-size="12" text-anchor="middle" '
             'font-family="sans-serif">%s</text>'
             % ((ML + W - MR) // 2, H - 22, _esc(xlabel)),
             '<text x="20" y="%d" font-size="12" text-anchor="middle" '
             'font-family="sans-serif" transform="rotate(-90 20 %d)">%s</text>'
             % ((MT + H - MB) // 2, (MT + H - MB) // 2, _esc(ylabel)),
             '<text x="%d" y="%d" font-size="10" fill="#555" '
             'font-family="sans-serif">%s</text>' % (ML, H - 6, _esc(note))]
    return parts


def _axes(parts, xlo, xhi, ylo, yhi, xticks=None, yticks=5):
    x0, x1, y0, y1 = ML, W - MR, H - MB, MT
    for i in range(yticks + 1):
        v = ylo + (yhi - ylo) * i / yticks
        y = _scale(v, ylo, yhi, y0, y1)
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" '
                     'stroke="#e2e8f0"/>' % (x0, y, x1, y))
        parts.append('<text x="%d" y="%.1f" font-size="11" text-anchor="end" '
                     'font-family="sans-serif">%s</text>'
                     % (x0 - 6, y + 4, _fmt(v)))
    if xticks is None:
        xticks = [(xlo + (xhi - xlo) * i / 5.0, None) for i in range(6)]
    for v, label in xticks:
        x = _scale(v, xlo, xhi, x0, x1)
        parts.append('<text x="%.1f" y="%d" font-size="11" text-anchor="middle" '
                     'font-family="sans-serif">%s</text>'
                     % (x, y0 + 18, _esc(label if label is not None else _fmt(v))))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
                 % (x0, y0, x1, y0))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>'
                 % (x0, y0, x0, y1))
    return x0, x1, y0, y1


def histogram(values, column, unit=""):
    vals = sorted(float(v) for v in values if v is not None)
    n = len(vals)
    if n == 0:
        return None, []
    lo, hi = vals[0], vals[-1]
    if lo == hi:
        lo, hi = lo - 0.5, hi + 0.5
    bins = max(5, min(30, int(math.ceil(math.sqrt(n)))))
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in vals:
        idx = min(bins - 1, int((v - lo) / width)) if width else 0
        counts[idx] += 1
    data = [{"chart": "histogram_%s" % column, "bin_left": lo + i * width,
             "bin_right": lo + (i + 1) * width, "count": counts[i]}
            for i in range(bins)]
    parts = _frame("Distribution of %s (n=%d)" % (column, n),
                   "%s%s" % (column, " (%s)" % unit if unit else ""),
                   "count",
                   "Source: cleaned data; bins=%d (sqrt rule); "
                   "underlying counts in chart_data.csv" % bins)
    x0, x1, y0, y1 = _axes(parts, lo, hi, 0, max(counts) * 1.1)
    bw = (x1 - x0) / bins
    for i, c in enumerate(counts):
        y = _scale(c, 0, max(counts) * 1.1, y0, y1)
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
                     'fill="%s" stroke="white"/>'
                     % (x0 + i * bw, y, max(bw - 1, 1), y0 - y, COLORS[0]))
    parts.append("</svg>")
    return "\n".join(parts), data


def boxplot(groups, column, unit=""):
    """groups: dict label -> values. Quartiles use the linear method."""
    from stats import describe
    labels = [k for k in groups if any(v is not None for v in groups[k])]
    if not labels:
        return None, []
    summaries = {k: describe(groups[k]) for k in labels}
    all_vals = [float(v) for k in labels for v in groups[k] if v is not None]
    lo, hi = min(all_vals), max(all_vals)
    pad = (hi - lo) * 0.08 or 0.5
    lo, hi = lo - pad, hi + pad
    data = [{"chart": "boxplot_%s" % column, "group": k,
             "n": summaries[k]["n"], "q1": summaries[k]["q1"],
             "median": summaries[k]["median"], "q3": summaries[k]["q3"],
             "min": summaries[k]["min"], "max": summaries[k]["max"]}
            for k in labels]
    parts = _frame("%s by group (box: Q1-median-Q3, whiskers: min-max)"
                   % column, "group",
                   "%s%s" % (column, " (%s)" % unit if unit else ""),
                   "Source: cleaned data; per-group n under each label; "
                   "values in chart_data.csv")
    ticks = [(i + 0.5, "%s (n=%d)" % (k, summaries[k]["n"]))
             for i, k in enumerate(labels)]
    x0, x1, y0, y1 = _axes(parts, 0, len(labels), lo, hi, xticks=ticks)
    slot = (x1 - x0) / len(labels)
    bw = min(slot * 0.55, 90)
    for i, k in enumerate(labels):
        d = summaries[k]
        cx = x0 + slot * (i + 0.5)
        color = COLORS[i % len(COLORS)]
        yq1 = _scale(d["q1"], lo, hi, y0, y1)
        yq3 = _scale(d["q3"], lo, hi, y0, y1)
        ymed = _scale(d["median"], lo, hi, y0, y1)
        ymin = _scale(d["min"], lo, hi, y0, y1)
        ymax = _scale(d["max"], lo, hi, y0, y1)
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" '
                     'stroke="%s"/>' % (cx, ymax, cx, ymin, color))
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
                     'fill="%s" fill-opacity="0.35" stroke="%s"/>'
                     % (cx - bw / 2, yq3, bw, max(yq1 - yq3, 1), color, color))
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" '
                     'stroke="%s" stroke-width="2.5"/>'
                     % (cx - bw / 2, ymed, cx + bw / 2, ymed, color))
    parts.append("</svg>")
    return "\n".join(parts), data


def group_means(groups, column, unit=""):
    """Bar chart of group means with 95% CI; axis always starts at 0
    unless means are negative, in which case it spans the data."""
    from stats import describe
    labels = [k for k in groups if any(v is not None for v in groups[k])]
    if not labels:
        return None, []
    summaries = {k: describe(groups[k]) for k in labels}
    his = [summaries[k]["ci95_mean"][1] or summaries[k]["mean"] for k in labels]
    los = [summaries[k]["ci95_mean"][0] or summaries[k]["mean"] for k in labels]
    yhi = max(his + [0]) * 1.12
    ylo = min(los + [0])
    if ylo < 0:
        ylo *= 1.12
    data = [{"chart": "group_means_%s" % column, "group": k,
             "n": summaries[k]["n"], "mean": summaries[k]["mean"],
             "ci95_low": summaries[k]["ci95_mean"][0],
             "ci95_high": summaries[k]["ci95_mean"][1]} for k in labels]
    parts = _frame("Mean %s by group (error bars: 95%% CI of the mean)"
                   % column, "group",
                   "%s%s" % (column, " (%s)" % unit if unit else ""),
                   "Source: cleaned data; axis not truncated; "
                   "values in chart_data.csv")
    ticks = [(i + 0.5, "%s (n=%d)" % (k, summaries[k]["n"]))
             for i, k in enumerate(labels)]
    x0, x1, y0, y1 = _axes(parts, 0, len(labels), ylo, yhi, xticks=ticks)
    slot = (x1 - x0) / len(labels)
    bw = min(slot * 0.55, 90)
    yzero = _scale(0, ylo, yhi, y0, y1)
    for i, k in enumerate(labels):
        d = summaries[k]
        cx = x0 + slot * (i + 0.5)
        ym = _scale(d["mean"], ylo, yhi, y0, y1)
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
                     'fill="%s"/>'
                     % (cx - bw / 2, min(ym, yzero), bw, abs(yzero - ym),
                        COLORS[i % len(COLORS)]))
        if d["ci95_mean"][0] is not None:
            ylo_px = _scale(d["ci95_mean"][0], ylo, yhi, y0, y1)
            yhi_px = _scale(d["ci95_mean"][1], ylo, yhi, y0, y1)
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" '
                         'stroke="#1a202c" stroke-width="1.6"/>'
                         % (cx, yhi_px, cx, ylo_px))
            for yy in (yhi_px, ylo_px):
                parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" '
                             'stroke="#1a202c" stroke-width="1.6"/>'
                             % (cx - 7, yy, cx + 7, yy))
        parts.append('<text x="%.1f" y="%.1f" font-size="11" '
                     'text-anchor="middle" font-family="sans-serif">%s</text>'
                     % (cx, ym - 8, _fmt(d["mean"])))
    parts.append("</svg>")
    return "\n".join(parts), data


def scatter(xs, ys, xcol, ycol, xunit="", yunit=""):
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys)
             if x is not None and y is not None]
    if len(pairs) < 3:
        return None, []
    from stats import pearson
    corr = pearson([p[0] for p in pairs], [p[1] for p in pairs])
    xlo, xhi = min(p[0] for p in pairs), max(p[0] for p in pairs)
    ylo, yhi = min(p[1] for p in pairs), max(p[1] for p in pairs)
    xpad, ypad = (xhi - xlo) * 0.06 or 0.5, (yhi - ylo) * 0.06 or 0.5
    xlo, xhi, ylo, yhi = xlo - xpad, xhi + xpad, ylo - ypad, yhi + ypad
    data = [{"chart": "scatter_%s_vs_%s" % (ycol, xcol), xcol: p[0],
             ycol: p[1]} for p in pairs]
    title = "%s vs %s (n=%d, Pearson r=%s)" % (
        ycol, xcol, len(pairs),
        _fmt(corr["r"]) if corr["r"] is not None else "NA")
    parts = _frame(title, "%s%s" % (xcol, " (%s)" % xunit if xunit else ""),
                   "%s%s" % (ycol, " (%s)" % yunit if yunit else ""),
                   "Source: cleaned data, pairwise-complete rows; "
                   "points in chart_data.csv")
    x0, x1, y0, y1 = _axes(parts, xlo, xhi, ylo, yhi)
    # least-squares line
    n = len(pairs)
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    if sxx > 0:
        slope = sum((p[0] - mx) * (p[1] - my) for p in pairs) / sxx
        for xa, xb in ((xlo, xhi),):
            ya, yb = my + slope * (xa - mx), my + slope * (xb - mx)
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" '
                         'stroke="%s" stroke-dasharray="5,4"/>'
                         % (_scale(xa, xlo, xhi, x0, x1),
                            _scale(ya, ylo, yhi, y0, y1),
                            _scale(xb, xlo, xhi, x0, x1),
                            _scale(yb, ylo, yhi, y0, y1), COLORS[1]))
    for px, py in pairs:
        parts.append('<circle cx="%.1f" cy="%.1f" r="3.2" fill="%s" '
                     'fill-opacity="0.65"/>'
                     % (_scale(px, xlo, xhi, x0, x1),
                        _scale(py, ylo, yhi, y0, y1), COLORS[0]))
    parts.append("</svg>")
    return "\n".join(parts), data
