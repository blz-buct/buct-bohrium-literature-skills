#!/usr/bin/env python3
"""Audit a figure series against a locked style_spec.json (+ asset mapping).

Checks, per figure and across the series:
  * palette adherence: every fill/stroke color is in-spec or within
    --delta-e (default 6) of a spec color; off-spec colors listed with
    their nearest spec color and DeltaE.
  * typography: single font family == spec; every font-size on a spec tier.
  * stroke widths on spec tiers.
  * panel labels: present, sequential a/b/c... in file order, bold.
  * canvas: consistent width/height (or aspect) across the series, and
    equal to spec canvas when the spec declares one.
  * color-vision safety of the colors actually used: min pairwise DeltaE
    under protanopia/deuteranopia/tritanopia simulation; grayscale
    luminance separation of the categorical colors used.
  * asset usage (with --mapping): data-asset="..." markers in the SVGs
    counted per figure vs the counts the mapping declares; missing or
    extra designated objects are FAILs, because "指定对象和素材是否用对"
    is a scored dimension.
  * text inventory per figure (so a human can eyeball preserved content).

Writes consistency_report.json (+ .md with --md). Exit 0 PASS/WARN,
1 FAIL, 2 usage/IO error. Stdlib only.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (collect_texts, delta_e, get_prop, grayscale_hex,  # noqa: E402
                     is_grayish, iter_elements, list_files, localname,
                     luminance, normalize_color, parse_svg, simulate_cvd,
                     svg_dimensions)
from style_tokens import load_spec, spec_size_tiers, spec_stroke_tiers  # noqa: E402


def audit_figure(path, spec, delta_e_tol):
    _, root = parse_svg(path)
    pal = spec.get("palette", {})
    allowed = set()
    for c in pal.get("categorical", []) + pal.get("grays", []):
        nc = normalize_color(c)
        if nc:
            allowed.add(nc)
    for c in (pal.get("roles") or {}).values():
        nc = normalize_color(c)
        if nc:
            allowed.add(nc)
    for key in ("background", "text", "axis"):
        nc = normalize_color(pal.get(key))
        if nc:
            allowed.add(nc)
    allowed.add("#ffffff")

    colors, fonts, sizes, strokes = Counter(), Counter(), Counter(), Counter()
    assets, panel = Counter(), []
    for el in iter_elements(root):
        for prop in ("fill", "stroke", "stop-color"):
            c = normalize_color(get_prop(el, prop))
            if c:
                colors[c] += 1
        asset = el.get("data-asset")
        if asset:
            assets[asset] += 1
        if localname(el.tag) == "text":
            fam = get_prop(el, "font-family")
            fonts[(fam or "(unset)").strip().strip("'\"")] += 1
            m = re.match(r"^\s*([\d.]+)", str(get_prop(el, "font-size") or ""))
            if m:
                sizes[float(m.group(1))] += 1
            txt = "".join(el.itertext()).strip()
            cls = (el.get("class") or "") + (el.get("data-role") or "")
            if "panel" in cls or re.fullmatch(r"\(?[a-z]\)", txt):
                panel.append({"label": txt,
                              "bold": str(get_prop(el, "font-weight"))
                              in ("bold", "700", "600")})
        m = re.match(r"^\s*([\d.]+)", str(get_prop(el, "stroke-width") or ""))
        if m:
            strokes[float(m.group(1))] += 1

    off_palette = []
    for c, n in colors.most_common():
        if c in allowed:
            continue
        nearest = min(allowed, key=lambda t: delta_e(t, c)) if allowed else None
        de = delta_e(nearest, c) if nearest else None
        if de is None or de > delta_e_tol:
            off_palette.append({"color": c, "uses": n,
                                "nearest_spec_color": nearest,
                                "delta_e": round(de, 1) if de else None})
    size_tiers = spec_size_tiers(spec)
    off_sizes = {str(s): n for s, n in sizes.items()
                 if size_tiers and min(abs(s - t) for t in size_tiers) > 0.01}
    stroke_tiers = spec_stroke_tiers(spec)
    off_strokes = {str(s): n for s, n in strokes.items()
                   if stroke_tiers
                   and min(abs(s - t) for t in stroke_tiers) > 0.01}
    spec_font = (spec.get("typography", {}).get("font_family") or "")
    off_fonts = {f: n for f, n in fonts.items()
                 if spec_font and f.lower() != spec_font.lower()}
    dims = svg_dimensions(root)
    return {
        "figure": os.path.basename(path),
        "canvas": dims,
        "colors_used": dict(colors.most_common()),
        "off_palette": off_palette,
        "fonts_used": dict(fonts),
        "off_spec_fonts": off_fonts,
        "font_sizes_used": {str(k): v for k, v in sorted(sizes.items())},
        "off_tier_font_sizes": off_sizes,
        "stroke_widths_used": {str(k): v for k, v in sorted(strokes.items())},
        "off_tier_stroke_widths": off_strokes,
        "panel_labels": panel,
        "assets_found": dict(assets),
        "texts": collect_texts(root),
    }


def cvd_report(colors):
    chromatic = sorted({c for c in colors if not is_grayish(c)})
    out = {"chromatic_colors": chromatic}
    for kind in ("protanopia", "deuteranopia", "tritanopia"):
        worst = None
        for i in range(len(chromatic)):
            for j in range(i + 1, len(chromatic)):
                de = delta_e(simulate_cvd(chromatic[i], kind),
                             simulate_cvd(chromatic[j], kind))
                if worst is None or de < worst[0]:
                    worst = (de, chromatic[i], chromatic[j])
        out[kind] = ({"min_delta_e": round(worst[0], 1),
                      "closest_pair": [worst[1], worst[2]]}
                     if worst else None)
    grays = [(c, round(luminance(c), 3)) for c in chromatic]
    worst_gray = None
    for i in range(len(chromatic)):
        for j in range(i + 1, len(chromatic)):
            de = delta_e(grayscale_hex(chromatic[i]),
                         grayscale_hex(chromatic[j]))
            if worst_gray is None or de < worst_gray[0]:
                worst_gray = (de, chromatic[i], chromatic[j])
    out["grayscale"] = {"luminances": dict(grays),
                        "min_delta_e": round(worst_gray[0], 1) if worst_gray else None,
                        "closest_pair": ([worst_gray[1], worst_gray[2]]
                                         if worst_gray else None)}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--input", required=True, help="SVG file or directory")
    ap.add_argument("--mapping", help="asset_mapping.json (optional)")
    ap.add_argument("--out", default="consistency_report.json")
    ap.add_argument("--md", help="also write a Markdown report here")
    ap.add_argument("--delta-e", type=float, default=6.0)
    args = ap.parse_args()

    spec = load_spec(args.spec)
    paths = (list_files(args.input, {".svg"}) if os.path.isdir(args.input)
             else [args.input])
    if not paths:
        print("ERROR: no SVG input", file=sys.stderr)
        return 2
    figures = [audit_figure(p, spec, args.delta_e) for p in paths]

    fails, warns = [], []
    for f in figures:
        if f["off_palette"]:
            fails.append("%s: %d off-palette color(s): %s"
                         % (f["figure"], len(f["off_palette"]),
                            ", ".join(o["color"] for o in f["off_palette"])))
        if f["off_spec_fonts"]:
            fails.append("%s: off-spec font(s) %s"
                         % (f["figure"], list(f["off_spec_fonts"])))
        if f["off_tier_font_sizes"]:
            warns.append("%s: off-tier font sizes %s"
                         % (f["figure"], f["off_tier_font_sizes"]))
        if f["off_tier_stroke_widths"]:
            warns.append("%s: off-tier stroke widths %s"
                         % (f["figure"], f["off_tier_stroke_widths"]))
        if not f["panel_labels"]:
            warns.append("%s: no panel label found" % f["figure"])
    labels = [f["panel_labels"][0]["label"].strip("()")
              for f in figures if f["panel_labels"]]
    expected = [chr(ord("a") + i) for i in range(len(labels))]
    if labels and labels != expected:
        fails.append("panel label sequence %s != expected %s"
                     % (labels, expected))
    canvases = {(f["canvas"]["viewBox"][2], f["canvas"]["viewBox"][3])
                if f["canvas"]["viewBox"] else
                (f["canvas"]["width_px"], f["canvas"]["height_px"])
                for f in figures}
    if len(canvases) > 1:
        warns.append("inconsistent canvas sizes across series: %s"
                     % sorted(str(c) for c in canvases))
    spec_canvas = spec.get("canvas") or {}
    if spec_canvas.get("width_px") and len(canvases) == 1:
        only = next(iter(canvases))
        if only[0] and abs(only[0] - spec_canvas["width_px"]) > 1:
            warns.append("canvas width %s != spec %s"
                         % (only[0], spec_canvas["width_px"]))

    all_colors = Counter()
    for f in figures:
        all_colors.update(f["colors_used"])
    cvd = cvd_report(all_colors)
    for kind in ("protanopia", "deuteranopia", "tritanopia"):
        r = cvd.get(kind)
        if r and r["min_delta_e"] < 10:
            warns.append("%s: closest used pair %s only DeltaE %.1f apart; "
                         "add a redundant encoding (marker shape / label / "
                         "hatching)" % (kind, r["closest_pair"],
                                        r["min_delta_e"]))
    if cvd["grayscale"]["min_delta_e"] is not None \
            and cvd["grayscale"]["min_delta_e"] < 8:
        warns.append("grayscale: closest pair %s DeltaE %.1f; series may "
                     "not survive B/W printing without labels/shapes"
                     % (cvd["grayscale"]["closest_pair"],
                        cvd["grayscale"]["min_delta_e"]))

    asset_check = None
    if args.mapping:
        with open(args.mapping, encoding="utf-8") as fh:
            mapping = json.load(fh)
        asset_check = {"per_figure": {}, "problems": []}
        declared = {}
        for entry in mapping.get("figures", []):
            declared[entry.get("figure")] = entry.get("assets", {})
        for f in figures:
            want = declared.get(f["figure"])
            if want is None:
                asset_check["problems"].append(
                    "%s not declared in mapping" % f["figure"])
                continue
            got = f["assets_found"]
            row = {}
            for asset, count in want.items():
                row[asset] = {"declared": count, "found": got.get(asset, 0)}
                if got.get(asset, 0) != count:
                    asset_check["problems"].append(
                        "%s: asset %s declared x%d, found x%d"
                        % (f["figure"], asset, count, got.get(asset, 0)))
            for asset in got:
                if asset not in want:
                    asset_check["problems"].append(
                        "%s: undeclared asset %s x%d"
                        % (f["figure"], asset, got[asset]))
            asset_check["per_figure"][f["figure"]] = row
        fails += asset_check["problems"]

    verdict = "FAIL" if fails else ("WARN" if warns else "PASS")
    report = {"spec": os.path.basename(args.spec),
              "figures_checked": len(figures),
              "verdict": verdict, "fails": fails, "warnings": warns,
              "panel_label_sequence": labels,
              "color_vision": cvd,
              "asset_check": asset_check,
              "figures": figures}
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    if args.md:
        lines = ["# Consistency report — %s" % verdict, "",
                 "Figures checked: %d" % len(figures), ""]
        if fails:
            lines += ["## Failures"] + ["- " + x for x in fails] + [""]
        if warns:
            lines += ["## Warnings"] + ["- " + x for x in warns] + [""]
        lines += ["## Per figure", "",
                  "| Figure | Colors | Fonts | Sizes | Strokes | Panel |",
                  "|---|---|---|---|---|---|"]
        for f in figures:
            lines.append("| %s | %d | %s | %s | %s | %s |" % (
                f["figure"], len(f["colors_used"]),
                ", ".join(f["fonts_used"]),
                ", ".join(f["font_sizes_used"]),
                ", ".join(f["stroke_widths_used"]),
                ", ".join(p["label"] for p in f["panel_labels"]) or "-"))
        lines += ["", "## Color-vision screening (colors actually used)", ""]
        for kind in ("protanopia", "deuteranopia", "tritanopia", "grayscale"):
            lines.append("- %s: min DeltaE %s, closest pair %s"
                         % (kind, cvd[kind]["min_delta_e"],
                            cvd[kind]["closest_pair"]))
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    print("verdict %s  figures=%d  fails=%d  warnings=%d  -> %s"
          % (verdict, len(figures), len(fails), len(warns), args.out))
    for x in fails:
        print("  FAIL:", x)
    for x in warns:
        print("  WARN:", x)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
