#!/usr/bin/env python3
"""Verify invariants + style convergence of unified figures (text report for a harness that cannot see images).

Checks per figure: XML valid, no <image>/external href, unique ids, logical node/edge counts, text multiset
(terms-aware), layout axis + node centroid drift, colours in palette, fonts, stroke widths, text overflow,
viewBox bounds, asset instance counts.  Then cross-figure consistency.  FAIL/WARN lines carry element ids.
Usage: verify_series.py --input-dir /input --out-dir /app/output [--style-config style_config.json]
"""
import argparse
import os
import re
import sys
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
import roles as R_
import styleir as S_
from geom import num, viewbox, area, center, bbox_union, numbers
import apply_terms as T_


def analyze(root):
    casc = Cascade(root)
    sc = R_.scan(root, casc)
    a = {"casc": casc, "scan": sc}
    a["images"] = [e.get("id") or "image@%d" % i for i, e in enumerate(walk(root)) if ln(e.tag) == "image"]
    ext = []
    for e in walk(root):
        h = href_of(e)
        if h and not h.startswith("#") and ln(e.tag) in ("use", "image", "a") and ln(e.tag) != "a":
            ext.append(e.get("id") or "%s@%d" % (ln(e.tag), sc.index.get(e, -1)))
    a["external_refs"] = ext
    ids = Counter(e.get("id") for e in walk(root) if e.get("id"))
    a["dup_ids"] = sorted(k for k, v in ids.items() if v > 1)
    nodes = R_.logical_nodes(sc)
    a["nodes"] = len(nodes)
    a["nodes_nonasset"] = len([l for l in sc.leaves if l.role in ("node", "badge")])
    a["node_centroids"] = [tuple(round(v, 1) for v in center(l.bbox)) for l in sc.leaves if l.role in ("node", "badge") and l.bbox]
    a["edges"] = len(R_.edges(sc))
    a["arrowheads"] = len(sc.by_role("arrowhead")) + len(sc.by_role("marker"))
    a["texts"] = []
    a["asset_texts"] = []
    a["text_els"] = []
    defs_set = set()
    for e in walk(root):
        if ln(e.tag) in ("defs", "symbol", "marker", "clipPath", "mask", "pattern"):
            defs_set.update(walk(e))
    asset_inst_set = set()
    for e in walk(root):
        if e.get("data-asset-instance"):
            asset_inst_set.update(walk(e))
    for e in text_elements(root):
        if e in defs_set:
            continue
        t = text_of(e)
        if not t:
            continue
        if e in asset_inst_set:
            a["asset_texts"].append(t)
        else:
            a["texts"].append(t)
            a["text_els"].append((t, e.get("id") or "text@%d" % sc.index.get(e, -1)))
    a["instances"] = Counter(i.get("data-asset") for i in sc.instances)
    a["placeholders"] = len(sc.placeholders)
    xs = [c[0] for c in a["node_centroids"]]
    ys = [c[1] for c in a["node_centroids"]]
    a["axis"] = ("LR" if (max(xs) - min(xs)) >= (max(ys) - min(ys)) else "TB") if len(xs) >= 2 else "n/a"
    seq = xs if a["axis"] == "LR" else ys
    a["inversions"] = sum(1 for i in range(len(seq)) for j in range(i + 1, len(seq)) if seq[i] > seq[j])
    # colours / fonts / strokes
    cols, offenders = Counter(), []
    for l in sc.leaves:
        for prop, old, b in S_.leaf_colors(l, casc):
            if old and old.startswith("#"):
                cols[old] += 1
                offenders.append((old, l.label, prop, b))
    a["leaf_colors"] = offenders
    a["colors_by_bucket"] = {}
    for old, lab, prop, b in offenders:
        a["colors_by_bucket"].setdefault(b, Counter())[old] += 1
    declared = []
    mask_nodes = set()
    for m in walk(root):
        if ln(m.tag) == "mask":
            mask_nodes.update(walk(m))
    for e in walk(root):
        if e in mask_nodes:
            continue
        for prop in ("fill", "stroke", "color", "stop-color", "flood-color"):
            v = get_local(e, prop)
            if v and color_value_kind(v) == "color":
                declared.append((norm_hex(v), e.get("id") or "%s@%d" % (ln(e.tag), sc.index.get(e, -1)), prop))
    a["declared_colors"] = declared
    fams, sizes, fam_by = Counter(), OrderedDict(), []
    for l in sc.leaves:
        if l.tag == "text" and text_of(l.el):
            f = casc.computed(l.el, "font-family")
            fams[S_.family_key(f) or "(default)"] += 1
            fam_by.append((S_.family_key(f) or "(default)", l.label))
            sizes.setdefault(l.level or "label", Counter())[round(font_size(casc, l.el), 1)] += 1
    for e in walk(root):
        if ln(e.tag) == "tspan" and e not in defs_set:
            f = casc.computed(e, "font-family")
            if f:
                fams[S_.family_key(f)] += 1
                fam_by.append((S_.family_key(f), e.get("id") or "tspan@%d" % sc.index.get(e, -1)))
    # Also inspect visible <use> -> <symbol> text fonts
    for u in walk(root):
        if ln(u.tag) == "use" and u not in defs_set:
            href = href_of(u)
            if href and href.startswith("#"):
                ref = casc.idmap.get(href[1:])
                if ref is not None and ln(ref.tag) == "symbol":
                    for te in walk(ref):
                        if ln(te.tag) == "text" and text_of(te):
                            f = casc.computed(te, "font-family") or casc.computed(u, "font-family")
                            fams[S_.family_key(f) or "(default)"] += 1
                            fam_by.append((S_.family_key(f) or "(default)", te.get("id") or "use-text@%d" % sc.index.get(te, -1)))
    a["fonts"] = fams
    a["fonts_by_el"] = fam_by
    a["font_sizes"] = sizes
    sw = {}
    for l in sc.leaves:
        if l.role in ("node", "badge", "connector", "arrowhead"):
            st = casc.computed_color(l.el, "stroke", "none")
            if st != "none":
                sw.setdefault(l.role, Counter())[round(num(casc.computed(l.el, "stroke-width"), 1.0), 2)] += 1
    a["stroke_widths"] = sw
    # overflow / bounds
    over, oob = [], []
    vb = sc.canvas
    nodes_l = [l for l in sc.leaves if l.role in ("node", "badge") and l.bbox]
    for l in sc.leaves:
        if l.tag == "text" and l.role == "text" and l.bbox and text_of(l.el):
            cx, cy = center(l.bbox)
            host = None
            for n in nodes_l:
                b = n.bbox
                if b[0] <= cx <= b[2] and b[1] <= cy <= b[3] and (host is None or area(b) < area(host.bbox)):
                    host = n
            if host:
                tw, bw = l.bbox[2] - l.bbox[0], host.bbox[2] - host.bbox[0]
                if tw > bw * 1.02:
                    over.append((l.label, round(tw), round(bw), host.label))
        if l.bbox and l.role != "bg":
            b = l.bbox
            if b[0] < vb[0] - 2 or b[1] < vb[1] - 2 or b[2] > vb[0] + vb[2] + 2 or b[3] > vb[1] + vb[3] + 2:
                oob.append(l.label)
    a["overflow"], a["out_of_bounds"] = over, oob
    a["leftover_style_rules"] = [r.selector for r in casc.rules]
    return a


def font_size(casc, e):
    from geom import font_size_of
    return font_size_of(e, casc)


def chk(name, status, detail="", elements=None):
    d = {"check": name, "status": status, "detail": detail}
    if elements:
        d["elements"] = list(elements)[:12]
    return d


def verify(before, after, ir, terms=None, expected_assets=None, tol_px=1.0, asset_report=None):
    """before/after: dict name -> root (after may be missing). Returns report dict."""
    rep = {"figures": OrderedDict(), "cross": [], "summary": {}}
    allowed = S_.allowed_colors(ir)
    matcher = T_.TermMatcher(terms or []) if terms else None
    fam_target = S_.family_key(ir["typography"].get("family", ""))
    ana = {}
    for name, broot in before.items():
        checks = []
        aroot = after.get(name)
        if aroot is None:
            rep["figures"][name] = {"checks": [chk("output_exists", "FAIL", "no output for %s" % name)]}
            continue
        try:
            b, a = analyze(broot), analyze(aroot)
        except Exception as ex:
            rep["figures"][name] = {"checks": [chk("analyze", "FAIL", str(ex))]}
            continue
        ana[name] = a
        checks.append(chk("xml_valid", "PASS"))
        checks.append(chk("no_image_elements", "PASS" if not a["images"] else "FAIL", "%d <image>" % len(a["images"]), a["images"]))
        checks.append(chk("no_external_href", "PASS" if not a["external_refs"] else "FAIL", "", a["external_refs"]))
        checks.append(chk("unique_ids", "PASS" if not a["dup_ids"] else "FAIL", "duplicate ids", a["dup_ids"]))
        checks.append(chk("text_elements_kept", "PASS" if len(a["text_els"]) >= len(b["text_els"]) and (a["text_els"] or not b["text_els"]) else "FAIL",
                          "text elements %d -> %d" % (len(b["text_els"]), len(a["text_els"]))))
        checks.append(chk("node_count", "PASS" if a["nodes"] == b["nodes"] else "FAIL",
                          "logical nodes %d -> %d (assets added in 'add' mode are not counted; placeholders count 1)" % (b["nodes"], a["nodes"])))
        checks.append(chk("node_shapes_untouched", "PASS" if a["nodes_nonasset"] == b["nodes_nonasset"] else "FAIL",
                          "node shapes %d -> %d" % (b["nodes_nonasset"], a["nodes_nonasset"])))
        checks.append(chk("edge_count", "PASS" if a["edges"] == b["edges"] else "FAIL", "connectors %d -> %d, arrowheads %d -> %d" % (b["edges"], a["edges"], b["arrowheads"], a["arrowheads"])))
        exp_texts = [matcher.replace(t)[0] for t in b["texts"]] if matcher else list(b["texts"])
        cb, ca = Counter(exp_texts), Counter(a["texts"])
        missing, extra = list((cb - ca).elements()), list((ca - cb).elements())
        if missing or extra:
            ids = [i for t, i in a["text_els"] if t in extra]
            checks.append(chk("text_preserved", "FAIL", "missing=%s extra=%s" % (missing[:6], extra[:6]), ids))
        else:
            checks.append(chk("text_preserved", "PASS", "%d texts identical%s" % (len(a["texts"]), " (after terms)" if matcher else "")))
        drift = []
        if len(b["node_centroids"]) == len(a["node_centroids"]):
            for i, (p, q) in enumerate(zip(b["node_centroids"], a["node_centroids"])):
                if abs(p[0] - q[0]) > tol_px or abs(p[1] - q[1]) > tol_px:
                    drift.append("node#%d %s->%s" % (i, p, q))
        checks.append(chk("layout_axis", "PASS" if a["axis"] == b["axis"] and a["inversions"] == b["inversions"] and not drift else "FAIL",
                          "axis %s -> %s, order inversions %d -> %d, moved nodes %d" % (b["axis"], a["axis"], b["inversions"], a["inversions"], len(drift)), drift))
        # palette
        off = [(c, el, p) for c, el, p in a["declared_colors"] + [(c, el, p) for c, el, p, _ in a["leaf_colors"]] if c not in allowed]
        basics = {c for c, _, _ in off if c in ("#ffffff", "#000000")}
        offs = sorted({(c, el) for c, el, p in off if c not in ("#ffffff", "#000000")})
        if offs:
            checks.append(chk("colors_in_palette", "FAIL", "off-palette: %s" % sorted({c for c, _ in offs}), ["%s@%s" % (c, el) for c, el in offs]))
        else:
            checks.append(chk("colors_in_palette", "PASS", "all colours in palette" + ("; neutral basics %s outside palette" % sorted(basics) if basics else "")))
        # text colour role check: text elements must use declared text/title/contrast roles (not graphic fill palette)
        allowed_text_cols = {
            ir["roles"].get(k) for k in ("text", "title", "text_on_dark", "background", "surface")
        } | {"#ffffff", "#000000"} | {v for v in (ir.get("color_map") or {}).values() if isinstance(v, str)}
        allowed_text_cols = {c for c in allowed_text_cols if c}
        bad_txt_cols = sorted({(c, el) for c, el, _p, b_ in a["leaf_colors"] if b_ == "text" and c not in allowed_text_cols})
        if bad_txt_cols:
            checks.append(chk("text_colors_unified", "FAIL", "non-text-role colours on text: %s" % sorted({c for c, _ in bad_txt_cols}),
                              ["%s@%s" % (c, el) for c, el in bad_txt_cols]))
        else:
            checks.append(chk("text_colors_unified", "PASS", "all text colours in declared text roles"))
        fams = a["fonts"]
        fam_ok = set(fams) <= {fam_target}
        bad_f = [el for f, el in a["fonts_by_el"] if f != fam_target]
        checks.append(chk("fonts_unified", "PASS" if fam_ok else "FAIL", "families %s (target %s)" % (dict(fams), fam_target), bad_f))
        sizes_ok, szd = True, {}
        for lv, c in a["font_sizes"].items():
            szd[lv] = sorted(c)
            tgt = ir["typography"].get(lv + "_size")
            if tgt is not None and any(abs(s - float(tgt)) > 0.11 for s in c):
                sizes_ok = False
        checks.append(chk("font_sizes", "PASS" if sizes_ok else "WARN", "per level %s (target title/label/caption = %s/%s/%s)" % (
            szd, ir["typography"].get("title_size"), ir["typography"].get("label_size"), ir["typography"].get("caption_size"))))
        sw_ok = True
        for role, c in a["stroke_widths"].items():
            tgt = ir["stroke"].get("connector_width" if role in ("connector", "arrowhead") else "node_width")
            if tgt is not None and any(abs(w - float(tgt)) > 0.01 for w in c):
                sw_ok = False
        checks.append(chk("stroke_widths", "PASS" if sw_ok else "WARN", "per role %s" % {k: dict(v) for k, v in a["stroke_widths"].items()}))
        checks.append(chk("text_fits_box", "PASS" if not a["overflow"] else "WARN",
                          "%d text(s) estimated wider than their node (id, text_w, box_w, box)" % len(a["overflow"]) if a["overflow"] else "estimate ok",
                          ["%s %s>%s in %s" % o for o in a["overflow"]]))
        checks.append(chk("inside_viewbox", "PASS" if not a["out_of_bounds"] else "WARN", "", a["out_of_bounds"]))
        if a["leftover_style_rules"]:
            checks.append(chk("css_rules_flattened", "WARN", "unsupported <style> rules remain: %s" % a["leftover_style_rules"][:4]))
        if expected_assets is not None:
            for asset, exp in sorted(expected_assets.get(name, {}).items()):
                act = a["instances"].get(asset, 0)
                checks.append(chk("asset:%s" % asset, "PASS" if act == exp else "FAIL", "expected %d actual %d" % (exp, act)))
        if asset_report and isinstance(asset_report.get("bindings"), list):
            for b in asset_report["bindings"]:
                if b.get("figure") == name and str(b.get("status", "")).startswith("FAIL"):
                    checks.append(chk("asset_binding:%s@%s" % (b.get("asset"), b.get("target")),
                                      "FAIL", "%s (expected=%s actual=%s)" % (b.get("status"), b.get("expected"), b.get("actual"))))
        rep["figures"][name] = {"checks": checks, "stats": {
            "nodes": a["nodes"], "edges": a["edges"], "axis": a["axis"], "texts": len(a["texts"]),
            "fonts": dict(a["fonts"]), "instances": dict(a["instances"]),
            "colors": sorted(Counter(c for c, *_ in a["leaf_colors"]))}}
    # cross-figure
    names = list(ana)
    if len(names) >= 2:
        fset = {n: set(ana[n]["fonts"]) for n in names}
        rep["cross"].append(chk("series_fonts_identical", "PASS" if len({frozenset(v) for v in fset.values()}) == 1 else "FAIL", str({n: sorted(v) for n, v in fset.items()})))
        for bk in ("node_fill", "node_stroke", "line", "text", "bg"):
            sets = {n: set(ana[n]["colors_by_bucket"].get(bk, {})) for n in names}
            nonempty = {n: s for n, s in sets.items() if s}
            if len(nonempty) >= 2:
                inter = set.intersection(*nonempty.values())
                uni = set.union(*nonempty.values())
                j = len(inter) / len(uni) if uni else 1.0
                rep["cross"].append(chk("series_colors:" + bk, "PASS" if j >= 0.5 else "WARN", "jaccard=%.2f %s" % (j, {n: sorted(s) for n, s in nonempty.items()})))
        ws = {n: {r: sorted(c) for r, c in ana[n]["stroke_widths"].items()} for n in names}
        roles = {r for v in ws.values() for r in v}
        okw = all(len({tuple(v.get(r, [])) for v in ws.values() if v.get(r)}) <= 1 for r in roles)
        rep["cross"].append(chk("series_stroke_widths", "PASS" if okw else "WARN", str(ws)))
    # Unscoped or global failed asset bindings must fail verification
    if asset_report and isinstance(asset_report.get("bindings"), list):
        for b in asset_report["bindings"]:
            fig = b.get("figure")
            if str(b.get("status", "")).startswith("FAIL") and (not fig or fig not in ana):
                rep["cross"].append(chk("asset_binding:%s@%s" % (b.get("asset"), b.get("target")),
                                        "FAIL", "figure=%s %s (expected=%s actual=%s)" % (
                                            fig or "*", b.get("status"), b.get("expected"), b.get("actual"))))
    allc = [c for st in rep["figures"].values() for c in st["checks"]] + rep["cross"]
    rep["summary"] = {"PASS": sum(c["status"] == "PASS" for c in allc), "WARN": sum(c["status"] == "WARN" for c in allc),
                      "FAIL": sum(c["status"] == "FAIL" for c in allc)}
    rep["ok"] = rep["summary"]["FAIL"] == 0
    return rep


def print_report(rep):
    for name, fr in rep["figures"].items():
        log("== %s ==" % name)
        for c in fr["checks"]:
            line = "[%s] %s %s" % (c["status"], c["check"], c["detail"])
            if c["status"] != "PASS" and c.get("elements"):
                line += " | elements: %s" % c["elements"]
            if c["status"] != "PASS" or c["check"] in ("node_count", "edge_count", "layout_axis", "text_preserved", "colors_in_palette", "fonts_unified"):
                log(line)
    if rep["cross"]:
        log("== cross-figure consistency ==")
        for c in rep["cross"]:
            log("[%s] %s %s" % (c["status"], c["check"], c["detail"][:300]))
    log("SUMMARY", rep["summary"], "OK" if rep["ok"] else "NOT OK")


def expected_assets_from_map(path):
    """Resolved assets_map.json (ours) -> {figure: {asset: expected_total}}"""
    try:
        raw = read_json(path)
    except Exception:
        return None
    out = {}
    for b in raw.get("bindings", []) if isinstance(raw, dict) else []:
        if b.get("figure") and b.get("asset") and isinstance(b.get("expected"), int):
            out.setdefault(b["figure"], Counter())[b["asset"]] += b["expected"]
    return {k: dict(v) for k, v in out.items()} if out else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--style-config")
    ap.add_argument("--assets-map", help="resolved assets_map.json produced by this skill")
    a = ap.parse_args(argv)
    found = discover_inputs(a.input_dir, a.case, a.out_dir)
    cfgp = a.style_config or os.path.join(a.out_dir, "style_config.json")
    ir = read_json(cfgp)["style"] if os.path.isfile(cfgp) else None
    if ir is None:
        log("WARN no style_config.json in out dir; re-deriving style (palette checks may be approximate)")
        from unify_svg import load_style_ir
        ir = load_style_ir(found["style"])
        S_.complete_roles(ir)
        ir["typography"].setdefault("family", "Arial, Helvetica, sans-serif")
    before, after = OrderedDict(), OrderedDict()
    for p in found["series"]:
        n = os.path.basename(p)
        try:
            before[n] = load_svg(p)
        except Exception as ex:
            log("SKIP unreadable input %s: %s" % (n, ex))
            continue
        op = os.path.join(a.out_dir, n)
        if not os.path.isfile(op):
            op = os.path.join(a.out_dir, "figures", n)
        try:
            after[n] = load_svg(op)
        except Exception as ex:
            log("output %s unreadable: %s" % (n, ex))
    from apply_terms import load_terms
    terms = load_terms(found["terms"])
    amp = a.assets_map
    if not amp:
        for cand in ("assets_map_resolved.json", "assets_map.json"):
            cp = os.path.join(a.out_dir, cand)
            if os.path.isfile(cp):
                amp = cp
                break
    exp = expected_assets_from_map(amp) if amp and os.path.isfile(amp) else None
    rep = verify(before, after, ir, terms, exp)
    print_report(rep)
    jdump(rep, os.path.join(a.out_dir, "reports", "verify_report.json"))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
