#!/usr/bin/env python3
"""Style-token extraction / validation / prompt & matplotlib emission.

Subcommands
  extract   Read reference SVG(s) (or a whole series) and emit a draft
            style_spec.json: palette with usage counts, fonts, font-size
            tiers, stroke-width tiers, panel-label convention, canvas size.
  validate  Check a style_spec.json for completeness and internal sanity
            (palette distinctness incl. color-vision-deficiency screening).
  prompt    Emit the verbatim STYLE BLOCK to paste into every image-model
            prompt of the series (so all figures share identical wording).
  mpl       Emit matplotlib rcParams (JSON) equivalent to the spec, for
            figures that are plotted rather than generated.

Stdlib only. Exit 0 = ok, 1 = validation problems, 2 = usage/IO error.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (delta_e, get_prop, is_grayish, iter_elements,  # noqa: E402
                     list_files, localname, normalize_color, parse_svg,
                     simulate_cvd, svg_dimensions)


def _num(v):
    if v is None:
        return None
    m = re.match(r"^\s*([\d.]+)", str(v))
    return float(m.group(1)) if m else None


def extract_from_svg(path, agg):
    _, root = parse_svg(path)
    agg["files"].append(os.path.basename(path))
    dims = svg_dimensions(root)
    if dims["viewBox"]:
        agg["canvases"].append(dims["viewBox"][2:])
    for el in iter_elements(root):
        tag = localname(el.tag)
        for prop in ("fill", "stroke", "stop-color"):
            c = normalize_color(get_prop(el, prop))
            if c:
                agg["colors"][c] += 1
                agg["color_roles"].setdefault(c, Counter())[prop] += 1
        if tag == "text":
            fam = get_prop(el, "font-family")
            if fam:
                agg["fonts"][fam.strip().strip("'\"")] += 1
            size = _num(get_prop(el, "font-size"))
            if size:
                agg["font_sizes"][size] += 1
            weight = get_prop(el, "font-weight")
            if weight:
                agg["font_weights"][str(weight)] += 1
            txt = "".join(el.itertext()).strip()
            if re.fullmatch(r"\(?[a-zA-Z]\)?\.?", txt):
                agg["panel_labels"].append(txt)
        sw = _num(get_prop(el, "stroke-width"))
        if sw:
            agg["stroke_widths"][sw] += 1
        marker = get_prop(el, "marker-end") or get_prop(el, "marker-start")
        if marker:
            agg["markers"][marker] += 1


def cluster_sizes(counter, tol=0.6):
    """Cluster near-equal numeric values; return tier list sorted desc."""
    tiers = []
    for val, cnt in sorted(counter.items(), reverse=True):
        placed = False
        for t in tiers:
            if abs(t["value"] - val) <= tol:
                t["count"] += cnt
                placed = True
                break
        if not placed:
            tiers.append({"value": val, "count": cnt})
    return tiers


def cmd_extract(args):
    paths = []
    for p in args.input:
        if os.path.isdir(p):
            paths += list_files(p, {".svg"})
        elif p.lower().endswith(".svg"):
            paths.append(p)
    if not paths:
        print("ERROR: no SVG input found", file=sys.stderr)
        return 2
    agg = {"files": [], "canvases": [], "colors": Counter(),
           "color_roles": {}, "fonts": Counter(), "font_sizes": Counter(),
           "font_weights": Counter(), "stroke_widths": Counter(),
           "markers": Counter(), "panel_labels": []}
    for p in paths:
        try:
            extract_from_svg(p, agg)
        except Exception as exc:  # keep going, report at end
            print("WARN: could not parse %s: %s" % (p, exc), file=sys.stderr)

    chromatic = [(c, n) for c, n in agg["colors"].most_common()
                 if not is_grayish(c)]
    grays = [(c, n) for c, n in agg["colors"].most_common() if is_grayish(c)]
    size_tiers = cluster_sizes(agg["font_sizes"])
    stroke_tiers = cluster_sizes(agg["stroke_widths"], tol=0.15)
    canvas = None
    if agg["canvases"]:
        canvas = Counter(tuple(c) for c in agg["canvases"]).most_common(1)[0][0]

    spec = {
        "spec_version": 1,
        "name": args.name or "extracted-style",
        "source": {"extracted_from": agg["files"],
                   "note": "Draft extracted mechanically; review role names "
                           "and tiers before locking."},
        "canvas": ({"width_px": canvas[0], "height_px": canvas[1]}
                   if canvas else {}),
        "palette": {
            "categorical": [c for c, _ in chromatic[:10]],
            "categorical_usage": {c: n for c, n in chromatic[:10]},
            "grays": [c for c, _ in grays[:8]],
            "background": "#ffffff",
            "text": grays[0][0] if grays else "#000000",
        },
        "typography": {
            "font_family": (agg["fonts"].most_common(1)[0][0]
                            if agg["fonts"] else None),
            "fonts_seen": dict(agg["fonts"]),
            "size_tiers_pt": [t["value"] for t in size_tiers],
            "size_tier_usage": {str(t["value"]): t["count"]
                                for t in size_tiers},
            "weights_seen": dict(agg["font_weights"]),
        },
        "strokes": {
            "width_tiers": [t["value"] for t in stroke_tiers],
            "width_tier_usage": {str(t["value"]): t["count"]
                                 for t in stroke_tiers},
            "markers_seen": dict(agg["markers"]),
        },
        "panel_labels": {"seen": agg["panel_labels"],
                         "convention": "lowercase-letter"},
        "color_roles_seen": {c: dict(r) for c, r in
                             list(agg["color_roles"].items())[:20]},
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=2)
    print("extracted from %d file(s) -> %s" % (len(agg["files"]), args.out))
    print("  categorical palette: %s" % ", ".join(spec["palette"]["categorical"]))
    print("  font: %s  size tiers: %s  stroke tiers: %s"
          % (spec["typography"]["font_family"],
             spec["typography"]["size_tiers_pt"],
             spec["strokes"]["width_tiers"]))
    return 0


def load_spec(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def cmd_validate(args):
    spec = load_spec(args.spec)
    problems, warnings = [], []
    pal = spec.get("palette", {})
    cats = [normalize_color(c) for c in pal.get("categorical", [])]
    cats = [c for c in cats if c]
    if len(cats) < 2:
        problems.append("palette.categorical has fewer than 2 colors")
    if len(set(cats)) != len(cats):
        problems.append("palette.categorical contains duplicates")
    typo = spec.get("typography", {})
    if not typo.get("font_family"):
        problems.append("typography.font_family missing")
    tiers = typo.get("size_tiers_pt") or [
        v for v in (typo.get("sizes_pt") or {}).values() if v]
    if not tiers:
        problems.append("no font size tiers (size_tiers_pt or sizes_pt)")
    if not (spec.get("strokes", {}).get("width_tiers")
            or spec.get("strokes", {}).get("widths")):
        warnings.append("no stroke width tiers defined")
    # pairwise distinguishability, normal + CVD-simulated
    min_de = {}
    for kind in (None, "protanopia", "deuteranopia", "tritanopia"):
        worst = None
        for i in range(len(cats)):
            for j in range(i + 1, len(cats)):
                a, b = cats[i], cats[j]
                if kind:
                    a, b = simulate_cvd(a, kind), simulate_cvd(b, kind)
                de = delta_e(a, b)
                if worst is None or de < worst[0]:
                    worst = (de, cats[i], cats[j])
        if worst:
            min_de[kind or "normal"] = {"min_delta_e": round(worst[0], 1),
                                        "pair": [worst[1], worst[2]]}
            if worst[0] < 12:
                warnings.append(
                    "%s: palette pair %s/%s only DeltaE %.1f apart"
                    % (kind or "normal", worst[1], worst[2], worst[0]))
    report = {"spec": args.spec, "problems": problems,
              "warnings": warnings, "palette_distinctness": min_de,
              "verdict": "FAIL" if problems else ("WARN" if warnings else "PASS")}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if problems else 0


def spec_size_tiers(spec):
    typo = spec.get("typography", {})
    if typo.get("size_tiers_pt"):
        return sorted((float(v) for v in typo["size_tiers_pt"]), reverse=True)
    sizes = typo.get("sizes_pt") or {}
    return sorted({float(v) for v in sizes.values() if v}, reverse=True)


def spec_stroke_tiers(spec):
    st = spec.get("strokes", {})
    if st.get("width_tiers"):
        return sorted((float(v) for v in st["width_tiers"]), reverse=True)
    widths = st.get("widths") or {}
    return sorted({float(v) for v in widths.values() if v}, reverse=True)


def cmd_prompt(args):
    spec = load_spec(args.spec)
    pal = spec.get("palette", {})
    typo = spec.get("typography", {})
    roles = pal.get("roles") or {}
    lines = ["STYLE BLOCK (paste verbatim into every figure prompt; "
             "do not paraphrase between figures):"]
    lines.append("- Flat vector scientific illustration, clean white "
                 "background (%s), no gradients, no drop shadows, no 3D "
                 "rendering, no photorealism." % pal.get("background", "#ffffff"))
    if roles:
        lines.append("- Exact palette by role: " + "; ".join(
            "%s = %s" % (k, v) for k, v in roles.items()) + ".")
    cats = pal.get("categorical", [])
    if cats:
        lines.append("- Categorical colors, in this order only: %s. "
                     "Do not introduce any other hue."
                     % ", ".join(cats))
    lines.append("- Typography: %s everywhere; size hierarchy %s pt "
                 "(title > panel label > axis/section label > tick/annotation); "
                 "text color %s; no other typeface, no italic body text."
                 % (typo.get("font_family", "sans-serif"),
                    " / ".join(str(int(t)) if t == int(t) else str(t)
                               for t in spec_size_tiers(spec)),
                    pal.get("text", "#000000")))
    lines.append("- Line work: stroke widths only %s; round line joins; "
                 "arrowheads identical in shape and size on every arrow."
                 % " / ".join(str(t) for t in spec_stroke_tiers(spec)))
    pl = spec.get("panel_labels", {})
    lines.append("- Panel label: bold lowercase letter (%s) at the "
                 "top-left inside each panel, same position and size in "
                 "every figure." % pl.get("convention", "a, b, c, ..."))
    icons = spec.get("iconography") or {}
    if icons:
        lines.append("- Iconography (same drawing of the same object in "
                     "every figure): " + "; ".join(
                         "%s: %s" % (k, v) for k, v in icons.items()) + ".")
    lines.append("- Margins and alignment: identical outer margin, "
                 "left-aligned labels, legend (if any) in the same corner "
                 "with the same swatch size and order.")
    text = "\n".join(lines) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    sys.stdout.write(text)
    return 0


def cmd_mpl(args):
    spec = load_spec(args.spec)
    pal = spec.get("palette", {})
    typo = spec.get("typography", {})
    sizes = typo.get("sizes_pt") or {}
    tiers = spec_size_tiers(spec)
    def tier(i, default):
        return tiers[i] if i < len(tiers) else default
    rc = {
        "font.family": "sans-serif",
        "font.sans-serif": [typo.get("font_family", "DejaVu Sans"),
                            "DejaVu Sans"],
        "font.size": sizes.get("tick", tier(-1, 10)),
        "axes.titlesize": sizes.get("title", tier(0, 14)),
        "axes.labelsize": sizes.get("axis_label", tier(1, 12)),
        "xtick.labelsize": sizes.get("tick", tier(-1, 10)),
        "ytick.labelsize": sizes.get("tick", tier(-1, 10)),
        "legend.fontsize": sizes.get("legend", tier(-1, 10)),
        "axes.edgecolor": pal.get("axis", pal.get("text", "#333333")),
        "text.color": pal.get("text", "#000000"),
        "axes.labelcolor": pal.get("text", "#000000"),
        "xtick.color": pal.get("text", "#000000"),
        "ytick.color": pal.get("text", "#000000"),
        "axes.prop_cycle": pal.get("categorical", []),
        "lines.linewidth": (spec_stroke_tiers(spec) or [1.5])[0],
        "svg.fonttype": "none",
        "figure.facecolor": pal.get("background", "#ffffff"),
        "axes.facecolor": pal.get("background", "#ffffff"),
    }
    text = json.dumps(rc, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract")
    p.add_argument("--input", nargs="+", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--name")
    p.set_defaults(fn=cmd_extract)
    p = sub.add_parser("validate")
    p.add_argument("--spec", required=True)
    p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("prompt")
    p.add_argument("--spec", required=True)
    p.add_argument("--out")
    p.set_defaults(fn=cmd_prompt)
    p = sub.add_parser("mpl")
    p.add_argument("--spec", required=True)
    p.add_argument("--out")
    p.set_defaults(fn=cmd_mpl)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
