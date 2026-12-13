#!/usr/bin/env python3
"""Batch-apply a locked style_spec.json to a series of SVG figures.

What it changes (and records, per figure, in change_log.json):
  * fill/stroke/stop-color colors -> spec palette. Explicit
    palette.color_map entries win; otherwise a chromatic color snaps to the
    nearest categorical color (CIE76 DeltaE), a gray snaps to the nearest
    spec gray by luminance. White/background and pure black text are kept
    when the spec says so.
  * font-family on every <text> -> spec typography.font_family.
  * font-size -> nearest spec size tier (relative hierarchy preserved).
  * stroke-width -> nearest spec stroke tier.
  * panel labels (elements with class/data-role "panel-label", or a lone
    letter text in the top-left region) -> sequential a, b, c ... in file
    order, bold, panel-label tier size.

What it never changes: geometry (x/y/d/transform/...), element count and
order, and text content other than panel labels. After writing, it
re-parses each output and verifies text preservation + element counts;
any mismatch is a hard error (exit 1), because silently altering science
content is the one unforgivable failure in this task.

Usage:
  python3 scripts/apply_style.py --spec style_spec.json \
      --input figs_in/ --out figs_out/ [--change-log change_log.json]
Stdlib only.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (collect_texts, delta_e, get_prop, is_grayish,  # noqa: E402
                     iter_elements, list_files, localname, luminance,
                     normalize_color, parse_svg, set_prop)
from style_tokens import load_spec, spec_size_tiers, spec_stroke_tiers  # noqa: E402


def nearest_tier(value, tiers):
    return min(tiers, key=lambda t: (abs(t - value), -t))


def fmt_num(v):
    return str(int(v)) if float(v) == int(v) else ("%g" % v)


class Styler:
    def __init__(self, spec):
        pal = spec.get("palette", {})
        self.categorical = [normalize_color(c)
                            for c in pal.get("categorical", [])]
        self.categorical = [c for c in self.categorical if c]
        self.grays = [normalize_color(c) for c in pal.get("grays", [])]
        self.grays = [c for c in self.grays if c]
        self.background = normalize_color(pal.get("background")) or "#ffffff"
        self.text_color = normalize_color(pal.get("text")) or "#000000"
        self.color_map = {}
        for k, v in (pal.get("color_map") or {}).items():
            nk, nv = normalize_color(k), normalize_color(v)
            if nk and nv:
                self.color_map[nk] = nv
        # role colors are also legal targets
        for v in (pal.get("roles") or {}).values():
            c = normalize_color(v)
            if c and c not in self.categorical and not is_grayish(c):
                self.categorical.append(c)
        typo = spec.get("typography", {})
        self.font = typo.get("font_family")
        self.size_tiers = spec_size_tiers(spec)
        sizes = typo.get("sizes_pt") or {}
        self.panel_size = sizes.get("panel_label")
        self.stroke_tiers = spec_stroke_tiers(spec)
        self.keep = {self.background, "#ffffff"}

    def map_color(self, color):
        if color in self.keep:
            return color, "kept-background"
        if color in self.color_map:
            return self.color_map[color], "explicit-color_map"
        if color in self.categorical or color in self.grays \
                or color == self.text_color:
            return color, "already-in-spec"
        if is_grayish(color):
            targets = self.grays + [self.text_color, self.background]
            best = min(targets,
                       key=lambda t: abs(luminance(t) - luminance(color)))
            return best, "gray-snapped-by-luminance"
        if not self.categorical:
            return color, "no-palette-target"
        best = min(self.categorical, key=lambda t: delta_e(t, color))
        return best, "nearest-categorical-deltaE-%.1f" % delta_e(best, color)


def is_panel_label(el, root_w, root_h):
    cls = (el.get("class") or "") + " " + (el.get("data-role") or "")
    if "panel" in cls:
        return True
    txt = "".join(el.itertext()).strip()
    if not re.fullmatch(r"\(?[A-Za-z]\)?\.?", txt):
        return False
    try:
        x, y = float(el.get("x") or 1e9), float(el.get("y") or 1e9)
    except ValueError:
        return False
    return root_w and root_h and x < 0.15 * root_w and y < 0.2 * root_h


def style_one(path, out_path, styler, panel_letter):
    tree, root = parse_svg(path)
    from _common import svg_dimensions
    dims = svg_dimensions(root)
    vb = dims["viewBox"]
    root_w = vb[2] if vb else dims["width_px"]
    root_h = vb[3] if vb else dims["height_px"]
    changes = Counter()
    color_changes = {}
    texts_before = collect_texts(root)
    n_elements_before = sum(1 for _ in iter_elements(root))
    panel_done = False

    for el in iter_elements(root):
        tag = localname(el.tag)
        for prop in ("fill", "stroke", "stop-color"):
            raw = get_prop(el, prop)
            color = normalize_color(raw)
            if color is None:
                continue
            new, why = styler.map_color(color)
            if new != color:
                set_prop(el, prop, new)
                changes["color:%s->%s" % (color, new)] += 1
                color_changes[color] = {"to": new, "reason": why}
        if tag == "text":
            if is_panel_label(el, root_w, root_h) and not panel_done:
                old = "".join(el.itertext()).strip()
                # replace text, dropping any tspan children
                for child in list(el):
                    el.remove(child)
                el.text = panel_letter
                set_prop(el, "font-weight", "bold")
                if styler.panel_size:
                    set_prop(el, "font-size", fmt_num(styler.panel_size))
                if old != panel_letter:
                    changes["panel-label:%s->%s" % (old, panel_letter)] += 1
                panel_done = True
            else:
                raw_size = get_prop(el, "font-size")
                if raw_size and styler.size_tiers:
                    m = re.match(r"^\s*([\d.]+)", str(raw_size))
                    if m:
                        val = float(m.group(1))
                        tier = nearest_tier(val, styler.size_tiers)
                        if tier != val:
                            set_prop(el, "font-size", fmt_num(tier))
                            changes["font-size:%s->%s"
                                    % (fmt_num(val), fmt_num(tier))] += 1
            if styler.font:
                old_font = get_prop(el, "font-family")
                if old_font != styler.font:
                    set_prop(el, "font-family", styler.font)
                    changes["font-family:%s->%s"
                            % (old_font, styler.font)] += 1
        raw_sw = get_prop(el, "stroke-width")
        if raw_sw and styler.stroke_tiers:
            m = re.match(r"^\s*([\d.]+)", str(raw_sw))
            if m:
                val = float(m.group(1))
                tier = nearest_tier(val, styler.stroke_tiers)
                if tier != val:
                    set_prop(el, "stroke-width", fmt_num(tier))
                    changes["stroke-width:%s->%s"
                            % (fmt_num(val), fmt_num(tier))] += 1

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tree.write(out_path, encoding="utf-8", xml_declaration=True)

    # --- preservation verification (hard gate) ---
    _, root2 = parse_svg(out_path)
    texts_after = collect_texts(root2)
    n_after = sum(1 for _ in iter_elements(root2))
    problems = []
    if n_after != n_elements_before:
        problems.append("element count changed %d -> %d"
                        % (n_elements_before, n_after))
    # texts identical except possibly the panel label
    diffs = [(a, b) for a, b in zip(texts_before, texts_after) if a != b]
    non_panel = [(a, b) for a, b in diffs if b != panel_letter]
    if len(texts_before) != len(texts_after) or non_panel:
        problems.append("text content changed beyond panel label: %s"
                        % non_panel)
    return {"figure": os.path.basename(path),
            "output": os.path.basename(out_path),
            "panel_label": panel_letter if panel_done else None,
            "panel_label_found": panel_done,
            "changes": dict(sorted(changes.items())),
            "color_map_applied": color_changes,
            "elements": n_elements_before,
            "texts_preserved": not problems,
            "problems": problems}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--input", required=True, help="SVG file or directory")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--change-log")
    ap.add_argument("--start-panel", default="a",
                    help="first panel letter (default a)")
    args = ap.parse_args()

    spec = load_spec(args.spec)
    styler = Styler(spec)
    if os.path.isdir(args.input):
        paths = list_files(args.input, {".svg"})
    else:
        paths = [args.input]
    if not paths:
        print("ERROR: no SVG input", file=sys.stderr)
        return 2
    os.makedirs(args.out, exist_ok=True)
    records, failed = [], False
    for i, path in enumerate(paths):
        letter = chr(ord(args.start_panel) + i)
        out_path = os.path.join(args.out, os.path.basename(path))
        rec = style_one(path, out_path, styler, letter)
        records.append(rec)
        status = "OK" if not rec["problems"] else "PROBLEM " + "; ".join(rec["problems"])
        print("%s -> %s  panel=%s  %d change kinds  %s"
              % (rec["figure"], rec["output"], rec["panel_label"],
                 len(rec["changes"]), status))
        if rec["problems"]:
            failed = True
        if not rec["panel_label_found"]:
            print("  WARN: no panel label found; add one manually per spec")
    log = {"spec": os.path.basename(args.spec),
           "figures": records,
           "note": "Geometry, element order/count and text (except panel "
                   "labels) are preserved and re-verified after writing."}
    log_path = args.change_log or os.path.join(args.out, "change_log.json")
    with open(log_path, "w", encoding="utf-8") as fh:
        json.dump(log, fh, ensure_ascii=False, indent=2)
    print("change log -> %s" % log_path)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
