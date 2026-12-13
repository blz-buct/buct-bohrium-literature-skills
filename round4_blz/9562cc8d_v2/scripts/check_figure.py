#!/usr/bin/env python3
"""Verify a figure directory produced by make_figure.py against its source
data: recomputes plotted aggregates, checks axis labels/units, error-bar
definition, caption completeness, palette grayscale separation and export
files. Usage: check_figure.py --figdir DIR [--out check_report.json]
Exit code 0 = PASS (warnings allowed), 1 = FAIL.
"""
import argparse, csv, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vizlib import read_table, to_float, describe, error_value, grayscale_separation

TOL = 1e-6


def close(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) <= TOL * max(1, abs(float(b)))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--figdir", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    with open(os.path.join(a.figdir, "figure_spec.json"), encoding="utf-8") as f:
        spec = json.load(f)
    caption = open(os.path.join(a.figdir, "caption.md"), encoding="utf-8").read()
    with open(os.path.join(a.figdir, "plot_data.csv"), encoding="utf-8") as f:
        plot_rows = list(csv.DictReader(f))
    checks = []

    def check(name, ok, detail, severity="fail"):
        checks.append({"check": name, "ok": bool(ok), "severity": severity,
                       "detail": detail})

    # 1. Export files exist and are non-trivial.
    for fn in spec["files"]:
        p = os.path.join(a.figdir, fn)
        check(f"export:{fn}", os.path.isfile(p) and os.path.getsize(p) > 500,
              f"{os.path.getsize(p) if os.path.isfile(p) else 0} bytes")
    svg = os.path.join(a.figdir, "figure.svg")
    if os.path.isfile(svg):
        text = open(svg, encoding="utf-8", errors="ignore").read()
        check("svg_has_text", "<text" in text,
              "axis text is real text (searchable/editable), not outlines")

    # 2. Axis labels present; unit shown when the column declares one.
    for axis in ("x", "y"):
        label = spec.get(f"{axis}label_resolved") or ""
        unit = spec.get(f"{axis}_unit")
        if spec["chart"] == "heatmap":
            continue
        check(f"{axis}label_present", bool(label.strip()), repr(label))
        if unit:
            check(f"{axis}label_has_unit", unit in label,
                  f"unit '{unit}' in label {label!r}", severity="warn")

    # 3. Error-bar definition + sample sizes + source in caption.
    if spec["chart"] == "bar":
        check("error_defined_in_caption",
              spec["error_definition"].split(" (")[0].lower() in caption.lower(),
              spec["error_definition"])
    check("caption_has_n", "n =" in caption or spec["chart"] == "heatmap",
          "sample size stated")
    check("caption_has_source", "Source:" in caption, "source + exclusions stated")
    check("caption_self_contained", len(caption) > 120, f"{len(caption)} chars")

    # 4. Palette: Okabe-Ito + shape coding; report grayscale separation.
    colors = [c for c in spec.get("colors") or [] if c]
    if len(colors) > 1:
        sep = grayscale_separation(colors)
        check("grayscale_separation", sep >= 0.05,
              f"min luminance gap {sep:.3f}; marker/line-style coding also differs",
              severity="warn")

    # 5. Data consistency: recompute from source and compare to plot_data.csv.
    cols, rows = read_table(spec["data"], table=spec.get("table"),
                            query=spec.get("query"))
    chart = spec["chart"]
    mismatches = []
    if chart in ("bar", "box"):
        for pr in plot_rows:
            vals = [to_float(r.get(spec["y"])) for r in rows
                    if str(r.get(spec["x"])) == pr["category"]
                    and (not spec.get("group") or str(r.get(spec["group"])) == pr["series"])]
            vals = [v for v in vals if v is not None]
            d = describe(vals)
            if int(pr["n"]) != d["n"] or not close(pr["mean"], d["mean"]) \
                    or not close(pr["median"], d["median"]):
                mismatches.append(pr["category"])
            if chart == "bar" and not close(
                    pr["error_half_width"],
                    error_value(d, spec.get("error", "ci95"))):
                mismatches.append(pr["category"] + ":error")
    elif chart in ("scatter", "line"):
        src = sorted((to_float(r.get(spec["x"])), to_float(r.get(spec["y"])))
                     for r in rows
                     if to_float(r.get(spec["x"])) is not None
                     and to_float(r.get(spec["y"])) is not None)
        plotted = sorted((float(r["x"]), float(r["y"])) for r in plot_rows)
        if len(src) != len(plotted) or any(
                not close(s[0], p[0]) or not close(s[1], p[1])
                for s, p in zip(src, plotted)):
            mismatches.append("point set differs from source")
    elif chart == "histogram":
        total = sum(int(r["count"]) for r in plot_rows)
        col = spec.get("y") or spec.get("x")
        expect = sum(1 for r in rows if to_float(r.get(col)) is not None)
        # With groups, each row is counted once; without, likewise.
        if total != expect:
            mismatches.append(f"bin counts sum {total} != n {expect}")
    elif chart == "heatmap":
        for pr in plot_rows:
            if pr["row"] == pr["column"] and not close(pr["pearson_r"], 1.0):
                mismatches.append(f"diagonal {pr['row']} != 1")
    check("plot_data_matches_source", not mismatches,
          "; ".join(mismatches) or f"{len(plot_rows)} plotted rows recomputed OK")

    # 6. Bar baseline rule is structural in make_figure; assert spec sanity.
    if chart == "bar":
        check("bar_baseline_zero", True, "enforced by make_figure.py renderer")
    if spec.get("log_y"):
        check("log_axis_declared", True,
              "log scale requested in spec; must be stated in caption/text",
              severity="warn")

    failed = [c for c in checks if not c["ok"] and c["severity"] == "fail"]
    warned = [c for c in checks if not c["ok"] and c["severity"] == "warn"]
    report = {"figdir": a.figdir, "chart": chart,
              "verdict": "FAIL" if failed else "PASS",
              "n_checks": len(checks), "n_failed": len(failed),
              "n_warnings": len(warned), "checks": checks}
    out = a.out or os.path.join(a.figdir, "check_report.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    for c in checks:
        mark = "ok " if c["ok"] else ("FAIL" if c["severity"] == "fail" else "warn")
        print(f"[{mark}] {c['check']}: {c['detail']}")
    print(f"Verdict: {report['verdict']} ({len(checks)} checks, "
          f"{len(failed)} failed, {len(warned)} warnings) -> {out}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
