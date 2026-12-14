#!/usr/bin/env python3
"""Baseline series inspector: outputs compact plain-text diagnostics for a text-only harness.

Reads discovered series SVGs, style.json, assets_map.json, terms.csv, and asset SVGs.
Reports per-figure viewBox, logical node/edge counts, layout axis, text list, colours,
fonts, CSS <style>/<use>/<marker>/gradient/<mask> features, and input parse errors.

Usage: inspect_series.py --input-dir /input [--case /input/case.json] [--out-dir /app/output]
"""
import argparse
import os
import sys
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
import roles as R_
import styleir as S_
from geom import viewbox, center, font_size_of
from apply_terms import load_terms
from apply_assets import load_assets, parse_assets_map


def inspect_svg(path):
    """Inspect a single SVG file -> dict with baseline diagnostics."""
    name = os.path.basename(path)
    info = OrderedDict([
        ("file", name),
        ("path", path),
        ("ok", True),
        ("error", None),
    ])
    try:
        root = load_svg(path)
    except Exception as ex:
        info["ok"] = False
        info["error"] = str(ex)
        return info, None

    casc = Cascade(root)
    sc = R_.scan(root, casc)
    vb = viewbox(root)
    nodes = R_.logical_nodes(sc)
    edges = R_.edges(sc)
    centroids = [center(l.bbox) for l in sc.leaves if l.role in ("node", "badge") and l.bbox]
    if len(centroids) >= 2:
        xs = [c[0] for c in centroids]
        ys = [c[1] for c in centroids]
        axis = "LR" if (max(xs) - min(xs)) >= (max(ys) - min(ys)) else "TB"
    else:
        axis = "n/a"

    texts = all_texts(root)
    colors = Counter()
    for l in sc.leaves:
        for _prop, old, _b in S_.leaf_colors(l, casc):
            if old and old.startswith("#"):
                colors[old] += 1
    for e in walk(root):
        if ln(e.tag) == "stop":
            v = get_local(e, "stop-color")
            if v and color_value_kind(v) == "color":
                colors[norm_hex(v)] += 1

    fonts = Counter()
    font_sizes = Counter()
    for l in sc.leaves:
        if l.tag == "text" and text_of(l.el):
            fk = S_.family_key(casc.computed(l.el, "font-family")) or "(default)"
            fonts[fk] += 1
            font_sizes[round(font_size_of(l.el, casc), 1)] += 1

    tag_counts = Counter(ln(e.tag) for e in walk(root))
    features = OrderedDict([
        ("style_blocks", len(casc.style_els)),
        ("css_rules", len(casc.rules)),
        ("use_elements", tag_counts.get("use", 0)),
        ("markers", tag_counts.get("marker", 0)),
        ("gradients", tag_counts.get("linearGradient", 0) + tag_counts.get("radialGradient", 0)),
        ("masks", tag_counts.get("mask", 0)),
        ("images", tag_counts.get("image", 0)),
        ("placeholders", len(sc.placeholders)),
    ])

    info.update(OrderedDict([
        ("viewBox", [round(v, 2) for v in vb]),
        ("logical_nodes", len(nodes)),
        ("edges", len(edges)),
        ("axis", axis),
        ("text_count", len(texts)),
        ("texts", texts),
        ("colors", [c for c, _ in colors.most_common()]),
        ("color_count", len(colors)),
        ("fonts", dict(fonts)),
        ("font_sizes", sorted(font_sizes)),
        ("features", features),
    ]))
    return info, root


def inspect_series(input_dir=None, case_path=None, out_dir=None):
    """Discover and inspect all inputs -> structured baseline report dict."""
    found = discover_inputs(input_dir, case_path, out_dir)
    rep = OrderedDict([
        ("case_id", found["case"].get("case_id") or found["case"].get("id") or ""),
        ("case_path", found["case_path"]),
        ("roots", found["roots"]),
        ("discovered", OrderedDict([
            ("series", [os.path.basename(p) for p in found["series"]]),
            ("assets", [os.path.basename(p) for p in found["assets"]]),
            ("style", os.path.basename(found["style"]) if found["style"] else None),
            ("assets_map", os.path.basename(found["assets_map"]) if found["assets_map"] else None),
            ("terms", os.path.basename(found["terms"]) if found["terms"] else None),
        ])),
        ("figures", []),
        ("style_summary", None),
        ("assets_summary", None),
        ("terms_summary", None),
        ("notes", list(found["notes"])),
    ])

    for p in found["series"]:
        info, _ = inspect_svg(p)
        rep["figures"].append(info)
        if not info["ok"]:
            rep["notes"].append("unreadable SVG %s: %s" % (info["file"], info["error"]))

    if found["style"]:
        try:
            raw_style = read_json(found["style"])
            ir = S_.parse_style(raw_style, found["style"])
            rep["style_summary"] = OrderedDict([
                ("ok", True),
                ("explicit_fields", ir.get("explicit", [])),
                ("palette_count", len(ir.get("palette") or {})),
                ("roles", dict(ir.get("roles") or {})),
                ("typography", dict(ir.get("typography") or {})),
                ("stroke", dict(ir.get("stroke") or {})),
            ])
        except Exception as ex:
            rep["style_summary"] = OrderedDict([("ok", False), ("error", str(ex))])
            rep["notes"].append("unreadable style.json: %s" % ex)
    else:
        rep["notes"].append("no style.json found; style will be inferred or loaded from --prior-config")

    if found["assets_map"] or found["assets"]:
        assets_ok = {}
        try:
            assets_ok, asset_errs = load_assets(found["assets"])
            for ae in asset_errs:
                rep["notes"].append("asset load error: %s" % ae)
        except Exception as ex:
            rep["notes"].append("asset load error: %s" % ex)
        bindings = []
        if found["assets_map"]:
            try:
                raw_am = read_json(found["assets_map"])
                ser_stems = [os.path.splitext(os.path.basename(p))[0] for p in found["series"]]
                bindings = parse_assets_map(raw_am, list(assets_ok.keys()), ser_stems)
            except Exception as ex:
                rep["notes"].append("unreadable assets_map.json: %s" % ex)
        rep["assets_summary"] = OrderedDict([
            ("asset_files", list(assets_ok.keys())),
            ("binding_count", len(bindings)),
            ("bindings", [{"target": b.get("target"), "asset": b.get("asset"),
                           "count": b.get("count"), "figure": b.get("figure")} for b in bindings]),
        ])

    if found["terms"]:
        try:
            terms = load_terms(found["terms"])
            rep["terms_summary"] = OrderedDict([
                ("ok", True),
                ("rule_count", len(terms)),
                ("sample", [{"source": t["source"], "target": t["target"]} for t in terms[:8]]),
            ])
        except Exception as ex:
            rep["terms_summary"] = OrderedDict([("ok", False), ("error", str(ex))])
            rep["notes"].append("unreadable terms.csv: %s" % ex)

    return rep


def print_report(rep):
    log("== INSPECT SERIES (case_id=%s) ==" % (rep.get("case_id") or "(none)"))
    log("discovered:", rep["discovered"])
    rows = []
    for f in rep["figures"]:
        if not f["ok"]:
            rows.append([f["file"], "ERROR", "-", "-", "-", "-", f["error"][:60]])
            continue
        feat = f["features"]
        fstr = "css=%d use=%d mkr=%d grad=%d mask=%d img=%d" % (
            feat["css_rules"], feat["use_elements"], feat["markers"],
            feat["gradients"], feat["masks"], feat["images"])
        rows.append([
            f["file"],
            "%.0fx%.0f" % (f["viewBox"][2], f["viewBox"][3]),
            "%d/%d" % (f["logical_nodes"], f["edges"]),
            f["axis"],
            str(f["color_count"]),
            ",".join(sorted(f["fonts"].keys()))[:28],
            fstr,
        ])
    if rows:
        log(table(rows, ["figure", "viewBox", "nodes/edges", "axis", "colors", "fonts", "features"]))
    for f in rep["figures"]:
        if f["ok"]:
            preview = "; ".join(f["texts"][:8])
            if len(f["texts"]) > 8:
                preview += " ... (+%d)" % (len(f["texts"]) - 8)
            log("  texts[%s] (%d): %s" % (f["file"], f["text_count"], preview))
            log("  colors[%s]: %s" % (f["file"], " ".join(f["colors"][:12])))
    if rep["style_summary"]:
        ss = rep["style_summary"]
        log("style.json:", "ok=%s explicit=%d roles=%s" % (
            ss.get("ok"), len(ss.get("explicit_fields") or []), ss.get("roles")))
    if rep["assets_summary"]:
        asum = rep["assets_summary"]
        log("assets:", "files=%s bindings=%d" % (asum["asset_files"], asum["binding_count"]))
    if rep["terms_summary"]:
        ts = rep["terms_summary"]
        log("terms.csv:", "ok=%s rules=%d" % (ts.get("ok"), ts.get("rule_count", 0)))
    for n in rep["notes"]:
        log("NOTE:", n)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case")
    ap.add_argument("--out-dir")
    a = ap.parse_args(argv)
    rep = inspect_series(a.input_dir, a.case, a.out_dir)
    print_report(rep)
    if a.out_dir:
        jdump(rep, os.path.join(a.out_dir, "reports", "inspect_report.json"))
    return 0 if any(f["ok"] for f in rep["figures"]) else 1


if __name__ == "__main__":
    sys.exit(main())
