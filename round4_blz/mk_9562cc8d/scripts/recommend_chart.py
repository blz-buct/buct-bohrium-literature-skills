#!/usr/bin/env python3
"""Recommend a chart type from data structure + analytical goal, with
explicit anti-recommendations. Usage:
  recommend_chart.py --profile profile.json --goal comparison \
      --x species --y sepal_length [--group species] [--out recommendation.json]
Goals: distribution | comparison | relationship | trend | composition | correlation
"""
import argparse, json, sys

RULES = {
    "distribution": [
        ("histogram", "One numeric variable: shape, spread, skew, multimodality."),
        ("box", "Compare distributions across groups; median/IQR robust to outliers."),
        ("violin/strip", "Small n per group: show every point, not only a summary.")],
    "comparison": [
        ("bar", "Group means with a defined error bar (SD/SEM/95% CI), baseline at zero."),
        ("box", "Preferred when distributions are skewed or n is small."),
        ("dot", "Many categories: sorted dot plot beats rotated bar labels.")],
    "relationship": [
        ("scatter", "Two numeric variables; add fitted line only with r and CI stated."),
        ("heatmap", "Many numeric variables: correlation matrix with annotated r.")],
    "trend": [
        ("line", "Ordered x (time/dose): connected points, markers at observations."),
        ("scatter", "Irregular sampling: points first, line only if interpolation is justified.")],
    "composition": [
        ("stacked-bar", "Parts of a whole across groups; shares labelled, order fixed."),
        ("bar", "Single composition: sorted bars read more accurately than angles.")],
    "correlation": [
        ("heatmap", "Pairwise r matrix, diverging scale centred at 0, values annotated."),
        ("scatter", "One focal pair: scatter shows form that r alone hides.")],
}
ANTI = [
    ("pie/donut", "Angle/area judgement is inaccurate; >4 slices unreadable. Use sorted bars."),
    ("3-D bars/charts", "Perspective distorts lengths; never encodes extra data."),
    ("dual y-axis", "Arbitrary scaling invents correlations; use two panels instead."),
    ("truncated bar baseline", "Bar length must start at 0 or differences are exaggerated."),
    ("rainbow/jet colormap", "Not perceptually uniform, fails colour-vision deficiency and grayscale."),
    ("line chart for unordered categories", "Implies continuity/order that does not exist."),
    ("mean-only bar for tiny n", "Hides every observation; overlay points or use box/strip."),
]


def recommend(profile, goal, x, y, group):
    cols = profile["columns"]
    for c in (x, y, group):
        if c and c not in cols:
            raise SystemExit(f"column not in profile: {c} (have: {list(cols)})")
    xt = cols[x]["type"] if x else None
    yt = cols[y]["type"] if y else None
    notes, chosen = [], None
    if goal == "relationship" and xt == "numeric" and yt == "numeric":
        chosen = "scatter"
    elif goal == "trend" and yt == "numeric":
        chosen = "line"
        if xt == "categorical":
            notes.append("x is categorical: line only valid if categories are ordered "
                         "(time/dose); otherwise use bar/box.")
    elif goal == "comparison" and yt == "numeric":
        n_groups = cols[x]["n_unique"] if x else 0
        stats = cols[y].get("stats") or {}
        # Skew heuristic: mean far from median relative to IQR -> box over bar.
        skew = (abs(stats.get("mean", 0) - stats.get("median", 0)) /
                stats["iqr"]) if stats.get("iqr") else 0
        chosen = "box" if skew > 0.25 else "bar"
        if skew > 0.25:
            notes.append(f"{y} is skewed (|mean-median|/IQR={skew:.2f}); "
                         "box plot preferred over mean bars.")
        if n_groups > 12:
            notes.append(f"{n_groups} categories: facet, sort, or aggregate; "
                         "do not cram into one panel.")
    elif goal == "distribution" and (xt == "numeric" or yt == "numeric"):
        chosen = "box" if group else "histogram"
    elif goal == "composition":
        chosen = "stacked-bar"
    elif goal == "correlation":
        chosen = "heatmap"
    if chosen is None:
        chosen = RULES[goal][0][0]
        notes.append("Column types did not match the canonical pattern for this "
                     "goal; defaulting to the first rule - verify manually.")
    return {"goal": goal, "x": x, "y": y, "group": group,
            "x_type": xt, "y_type": yt, "recommended": chosen,
            "alternatives": [{"chart": c, "reason": r} for c, r in RULES[goal]],
            "not_recommended": [{"chart": c, "reason": r} for c, r in ANTI],
            "notes": notes,
            "encoding": "Position/length first; colour (Okabe-Ito) + marker shape "
                        "for groups so the figure survives grayscale printing."}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--goal", required=True, choices=list(RULES))
    ap.add_argument("--x"); ap.add_argument("--y"); ap.add_argument("--group")
    ap.add_argument("--out", default="recommendation.json")
    a = ap.parse_args()
    with open(a.profile, encoding="utf-8") as f:
        profile = json.load(f)
    rec = recommend(profile, a.goal, a.x, a.y, a.group)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    print(f"goal={a.goal} -> {rec['recommended']} (see {a.out})")
    for n in rec["notes"]:
        print("  NOTE:", n)


if __name__ == "__main__":
    main()
