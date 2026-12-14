#!/usr/bin/env python3
"""Unify colours / strokes / shapes / fonts across a series of SVGs (DOM based, cascade aware).

Usage: unify_svg.py --input-dir /input --out-dir /app/output [--style style.json] [--prior-config style_config.json]
                    [--role-override ID=ROLE ...] [--no-add-stroke]
Roles: bg panel node badge connector arrowhead text marker asset placeholder other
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
from geom import num, mat_scale, ctm, area, contains, center, numbers, font_size_of

COLOR_PROPS = ("fill", "stroke", "color", "stop-color", "flood-color", "lighting-color")


def fmt(v):
    v = round(float(v), 3)
    return ("%g" % v)


# ------------------------------------------------------------------ css flattening
def flatten_css(root, casc):
    """Move every matched <style> rule into inline style of the matching elements (cascade-correct),
    drop the flattened rules from <style>, keep @-rules/unsupported selectors verbatim."""
    info = {"rules": len(casc.rules), "flattened_elements": 0, "kept_unsupported": []}
    if not casc.style_els:
        return info
    for e in walk(root):
        mr = casc.matched_rules(e)
        if not mr:
            continue
        merged = OrderedDict()
        imp_css = OrderedDict()
        for r in sorted(mr, key=lambda r: (r.spec, r.order)):
            for p, (v, imp) in r.decls.items():
                if imp:
                    imp_css[p] = (v, True)
                else:
                    merged[p] = (v, False)
        inline = parse_decls(e.get("style"))
        for p, (v, imp) in inline.items():
            merged[p] = (v, imp)
        for p, (v, imp) in imp_css.items():
            if not (p in inline and inline[p][1]):
                merged[p] = (v, True)
        e.set("style", fmt_decls(merged))
        info["flattened_elements"] += 1
    keep_rules = [r for r in casc.rules if not r.parsed]
    info["kept_unsupported"] = [r.selector for r in keep_rules]
    text = casc.kept
    if keep_rules:
        text += "\n" + "\n".join("%s{%s}" % (r.selector, fmt_decls(r.decls)) for r in keep_rules)
    first = True
    pm = casc.parents
    for s in casc.style_els:
        if first and text.strip():
            s.text = text.strip() + "\n"
            first = False
        else:
            p = pm.get(s)
            if p is not None:
                p.remove(s)
    return info


# ------------------------------------------------------------------ helpers
def gradient_buckets(root, casc, sc):
    gb = {}
    for l in sc.leaves:
        for prop, old, b in S_.leaf_colors(l, casc):
            if old and old.startswith("url:"):
                gb.setdefault(old[4:], b)
    # follow href chains: referenced gradient inherits bucket
    changed = True
    while changed:
        changed = False
        for e in walk(root):
            if ln(e.tag) in ("linearGradient", "radialGradient"):
                h = (href_of(e) or "").lstrip("#")
                gid = e.get("id")
                if gid in gb and h and h not in gb:
                    gb[h] = gb[gid]
                    changed = True
    return gb


def _norm_weight_out(w):
    w = str(w).strip().lower()
    return {"normal": "normal", "bold": "bold"}.get(w, w)


def text_container_fill(l, sc, mapped_fill):
    """smallest filled node-ish leaf whose bbox contains this text's bbox centre."""
    if not l.bbox:
        return None
    cx, cy = center(l.bbox)
    best = None
    for o in sc.leaves:
        if o.role in ("node", "badge", "panel", "bg") and o.bbox:
            b = o.bbox
            if b[0] <= cx <= b[2] and b[1] <= cy <= b[3]:
                f = mapped_fill.get(o.el)
                if f and f.startswith("#"):
                    a = area(b)
                    if best is None or a < best[0]:
                        best = (a, f, o)
    return best


# ------------------------------------------------------------------ main engine
def build_state(figs, overrides):
    """figs: list of dict(name, root) -> adds casc/scan (after css flatten)."""
    infos = {}
    for f in figs:
        casc = Cascade(f["root"])
        infos[f["name"]] = flatten_css(f["root"], casc)
        f["casc"] = Cascade(f["root"])
        f["scan"] = R_.scan(f["root"], f["casc"], overrides)
    return infos


def _lookup_css_var(el, var_name, casc):
    cur = el
    while cur is not None:
        st = parse_decls(cur.get("style"))
        if var_name in st:
            return st[var_name][0]
        cur = casc.parents.get(cur)
    return None


def _resolve_var_expr(el, val, casc, depth=0):
    """Resolve CSS var(--x, fallback) along ancestor chain. Returns resolved string or None."""
    if not val or depth > 6:
        return val
    s = str(val).strip()
    m = re.match(r"^var\(\s*(--[\w-]+)\s*(?:,\s*(.+))?\)$", s, re.I)
    if not m:
        return s
    vname = m.group(1).lower()
    fb = m.group(2).strip() if m.group(2) else None
    found = _lookup_css_var(el, vname, casc)
    if found is not None:
        return _resolve_var_expr(el, found, casc, depth + 1)
    if fb is not None:
        return _resolve_var_expr(el, fb, casc, depth + 1)
    return None


def _protect_mask_gradients(root, casc):
    """Return set of gradient IDs referenced inside <mask>. Clone any shared with visible artwork."""
    mask_els = set()
    for m in walk(root):
        if ln(m.tag) == "mask":
            mask_els.update(walk(m))
    mask_gids = set()
    for e in mask_els:
        for prop in ("fill", "stroke"):
            v = get_local(e, prop) or casc.computed(e, prop)
            if v and "url(" in str(v):
                gid = url_id(v)
                if gid:
                    mask_gids.add(gid)
    # Follow href chains for mask gradients
    changed = True
    while changed:
        changed = False
        for e in walk(root):
            if ln(e.tag) in ("linearGradient", "radialGradient") and e.get("id") in mask_gids:
                h = (href_of(e) or "").lstrip("#")
                if h and h not in mask_gids:
                    mask_gids.add(h)
                    changed = True
    if not mask_gids:
        return mask_gids
    # If any visible element outside <mask> references a mask gradient, clone it for visible use
    import copy
    used_ids = {e.get("id") for e in walk(root) if e.get("id")}
    cloned = {}
    defs = get_defs(root)
    for e in walk(root):
        if e in mask_els:
            continue
        for prop in ("fill", "stroke"):
            v = get_local(e, prop)
            if v and "url(" in str(v):
                gid = url_id(v)
                if gid in mask_gids:
                    if gid not in cloned:
                        orig = casc.idmap.get(gid)
                        if orig is not None:
                            nid = gid + "__vis"
                            k = 1
                            while nid in used_ids:
                                k += 1
                                nid = "%s__vis%d" % (gid, k)
                            used_ids.add(nid)
                            cp = copy.deepcopy(orig)
                            cp.set("id", nid)
                            defs.append(cp)
                            cloned[gid] = nid
                    if gid in cloned:
                        set_prop(e, prop, "url(#%s)" % cloned[gid])
    return mask_gids


def unify(figs, ir, opts=None):
    """Mutates fig roots.  Returns report dict.  `ir` must already be inferred/completed."""
    opts = opts or {}
    rep = {"figures": {}, "color_table": [], "contrast_fixes": [], "term_overflow_fits": [], "warnings": [], "unresolved_paints": []}
    # Resolve CSS var(--x, fallback) on visible elements before collecting colour usage
    for f in figs:
        root, casc = f["root"], f["casc"]
        dirty = False
        for e in walk(root):
            for prop in COLOR_PROPS:
                v = get_local(e, prop)
                if v and "var(" in str(v).lower():
                    rv = _resolve_var_expr(e, v, casc)
                    if rv and color_value_kind(rv) in ("color", "none"):
                        set_prop(e, prop, rv)
                        dirty = True
                    else:
                        rep["unresolved_paints"].append({"figure": f["name"], "element": e.get("id") or ln(e.tag), "prop": prop, "value": v})
        if dirty:
            f["casc"] = Cascade(root)
            f["scan"] = R_.scan(root, f["casc"], opts.get("overrides"))
    usage, per_fig = S_.collect_usage(figs)
    # Include visible (non-mask) gradient stop colours in usage so they participate in colour-family mapping
    for f in figs:
        root, casc, sc = f["root"], f["casc"], f["scan"]
        mask_gids = _protect_mask_gradients(root, casc)
        f["_mask_gids"] = mask_gids
        gb = gradient_buckets(root, casc, sc)
        for e in walk(root):
            if ln(e.tag) == "stop":
                p = casc.parents.get(e)
                pid = p.get("id") if p is not None else None
                if pid in mask_gids:
                    continue
                v = get_local(e, "stop-color")
                if v and color_value_kind(v) == "color":
                    h = norm_hex(v)
                    bk = gb.get(pid, "node_fill")
                    usage[(h, bk)] += 1
                    per_fig.setdefault(f["name"], {}).setdefault(bk, []).append(h)
    prior = {}
    for k, v in (opts.get("prior_table") or {}).items():
        prior[k] = v
    mapper = S_.ColorMapper(ir, usage, per_fig, prior)
    T, S = ir["typography"], ir["stroke"]
    fam = T["family"]
    for f in figs:
        root, casc, sc = f["root"], f["casc"], f["scan"]
        fr = {"changed": Counter(), "before": {}, "after": {}}
        rep["figures"][f["name"]] = fr
        gb = gradient_buckets(root, casc, sc)
        # ---------- phase A: read plans
        text_plan = {}
        for l in sc.leaves:
            if l.tag != "text":
                continue
            el = l.el
            parent_fs = font_size_of(el, casc)
            subs = []
            for ts in el.iter():
                if is_el(ts) and ts is not el and ln(ts.tag) in ("tspan", "textPath"):
                    subs.append({
                        "el": ts, "fs": font_size_of(ts, casc), "weight": S_.norm_weight(casc.computed(ts, "font-weight")),
                        "shift": casc.computed(ts, "baseline-shift"), "dy": ts.get("dy"),
                    })
            text_plan[el] = {"fs": parent_fs, "weight": S_.norm_weight(casc.computed(el, "font-weight")),
                             "family": casc.computed(el, "font-family"), "subs": subs}
        fr["before"]["fonts"] = sorted({S_.family_key(p["family"]) or "(default)" for p in text_plan.values()})
        fr["before"]["font_sizes"] = sorted({round(p["fs"], 1) for p in text_plan.values()})
        stroke_before = Counter()
        for l in sc.leaves:
            if l.role in ("node", "badge", "connector", "arrowhead"):
                st = casc.computed_color(l.el, "stroke", "none")
                if st != "none":
                    stroke_before[(l.role, round(num(casc.computed(l.el, "stroke-width"), 1.0), 2))] += 1
        fr["before"]["stroke_widths"] = {"%s:%s" % k: v for k, v in sorted(stroke_before.items())}
        fr["before"]["colors"] = sorted({c for l in sc.leaves for _, c, _ in S_.leaf_colors(l, casc) if c and c.startswith("#")})
        mapped_fill = {}
        handled = set()
        # ---------- phase B1: colours of leaves
        for l in sc.leaves:
            el = l.el
            for prop, old, b in S_.leaf_colors(l, casc):
                if not old or not old.startswith("#"):
                    continue
                new = mapper.map(old, b)
                if l.role == "text" and l.level == "title" and new == ir["roles"]["text"]:
                    new = ir["roles"].get("title", new)
                raw = casc.computed(el, prop)
                pc = parse_color(raw) if raw else None
                set_prop(el, prop, new)
                if pc and pc[3] < 0.999 and not get_local(el, prop + "-opacity"):
                    set_prop(el, prop + "-opacity", fmt(pc[3]))
                if prop == "fill":
                    mapped_fill[el] = new
                fr["changed"][prop] += 1
                handled.add((el, prop))
            if mapped_fill.get(el) is None:
                gf = casc.computed_color(el, "fill", "none")
                if gf and gf.startswith("url:"):
                    mapped_fill[el] = None
        # ---------- phase B2: generic colour declarations on remaining elements
        in_mask = set()
        for m in walk(root):
            if ln(m.tag) == "mask":
                in_mask.update(walk(m))
        mask_gids = f.get("_mask_gids") or set()
        for e in walk(root):
            if e in in_mask or ln(e.tag) in ("style",):
                continue
            t = ln(e.tag)
            if t == "stop":
                p = casc.parents.get(e)
                if p is not None and p.get("id") in mask_gids:
                    continue
            under_text = t in ("tspan", "textPath") or any(ln(a.tag) == "text" for a in casc.ancestors(e))
            for prop in COLOR_PROPS:
                if (e, prop) in handled:
                    continue
                v = get_local(e, prop)
                if v is None:
                    continue
                k = color_value_kind(v)
                if k == "current":
                    c = casc.computed(e, "color")
                    h = norm_hex(c) if c and color_value_kind(c) == "color" else "#000000"
                elif k == "color":
                    h = norm_hex(v)
                else:
                    continue
                if t == "stop":
                    p = casc.parents.get(e)
                    bk = gb.get(p.get("id"), "node_fill") if p is not None else "node_fill"
                elif under_text:
                    bk = "text"
                elif prop == "stroke":
                    bk = "line"
                elif prop == "fill" and t in ("svg", "g"):
                    bk = "other"
                else:
                    bk = "other"
                new = mapper.map(h, bk)
                set_prop(e, prop, new)
                fr["changed"]["generic-" + prop] += 1
        # ---------- phase B3: strokes / shape
        nw, cw = S.get("node_width"), S.get("connector_width")
        explicit_stroke = "roles.node_stroke" in ir.get("explicit", [])
        cr = ir["shape"].get("corner_radius")
        cr_explicit = "shape.corner_radius" in ir.get("explicit", [])
        for l in sc.leaves:
            el = l.el
            if l.tag == "text" or l.role in ("marker", "bg", "other", "text"):
                continue
            old_stroke = casc.computed_color(el, "stroke", "none")
            has_stroke = old_stroke not in ("none", None)
            if l.role in ("node", "badge", "panel"):
                tw = nw
            elif l.role in ("connector", "arrowhead"):
                tw = cw
            elif l.role in ("asset", "placeholder"):
                tw = nw
            else:
                tw = None
            if (not has_stroke and l.role == "node" and explicit_stroke and opts.get("add_missing_stroke", True)
                    and tw and casc.computed_color(el, "fill", "none") != "none"):
                set_prop(el, "stroke", ir["roles"]["node_stroke"])
                has_stroke = True
                fr["changed"]["stroke-added"] += 1
            if has_stroke and tw:
                w = float(tw)
                if l.role in ("asset", "placeholder") and l.group is not None:
                    sc_ = mat_scale(ctm(el, casc))
                    w = max(0.05, w / sc_) if sc_ > 0 else w
                set_prop(el, "stroke-width", fmt(w))
                fr["changed"]["stroke-width"] += 1
                if S.get("linecap") and l.role not in ("asset", "placeholder"):
                    set_prop(el, "stroke-linecap", S["linecap"])
                if S.get("linejoin") and l.role not in ("asset", "placeholder"):
                    set_prop(el, "stroke-linejoin", S["linejoin"])
                if l.role == "connector" and S.get("connector_dash") is not None:
                    d = str(S["connector_dash"]).strip().lower()
                    if d in ("none", "solid", "0", ""):
                        del_prop(el, "stroke-dasharray")
                    else:
                        set_prop(el, "stroke-dasharray", d)
            if l.role == "node" and l.tag == "rect" and cr is not None and (cr_explicit or cr > 0) and l.bbox:
                w_, h_ = l.bbox[2] - l.bbox[0], l.bbox[3] - l.bbox[1]
                r = min(float(cr), w_ / 2.0, h_ / 2.0)
                if r > 0:
                    el.set("rx", fmt(r))
                    el.set("ry", fmt(r))
                else:
                    el.attrib.pop("rx", None)
                    el.attrib.pop("ry", None)
                fr["changed"]["corner-radius"] += 1
        if ir["marker"].get("size"):
            for m in walk(root):
                if ln(m.tag) == "marker":
                    m.set("markerWidth", fmt(ir["marker"]["size"]))
                    m.set("markerHeight", fmt(ir["marker"]["size"]))
        # ---------- phase B4: fonts (fit ONLY confirmed overflowing term-replaced labels)
        host_nodes = [o for o in sc.leaves if o.role in ("node", "badge") and o.bbox]

        def _est_w(txt_s, sz):
            return sum(1.0 if ord(ch) > 0x2E80 else 0.55 for ch in txt_s) * sz

        def _balanced_two_lines(txt_s):
            words = txt_s.split()
            if len(words) < 2:
                return None
            best = None
            for idx in range(1, len(words)):
                a = " ".join(words[:idx])
                b = " ".join(words[idx:])
                score = max(len(a), len(b))
                if best is None or score < best[0]:
                    best = (score, a, b)
            return (best[1], best[2]) if best else None

        for l in sc.leaves:
            if l.tag != "text":
                continue
            el, plan = l.el, text_plan[l.el]
            lvl = l.level or "label"
            base_fs = float(T[lvl + "_size"])
            new_fs = base_fs
            was_replaced = el.attrib.pop("data-term-replaced", None)
            wrapped_two = False
            if was_replaced and l.bbox:
                cx, cy = center(l.bbox)
                host = None
                for n in host_nodes:
                    b = n.bbox
                    if b[0] <= cx <= b[2] and b[1] <= cy <= b[3] and (host is None or area(b) < area(host.bbox)):
                        host = n
                if host is not None:
                    bw = host.bbox[2] - host.bbox[0]
                    bh = host.bbox[3] - host.bbox[1]
                    pad = max(6.0, bw * 0.04)
                    inner_w = max(10.0, bw - 2.0 * pad)
                    txt_now = text_of(el)
                    est_w = _est_w(txt_now, new_fs)
                    if est_w > inner_w:
                        has_styled_subs = any(
                            (sub["shift"] not in (None, "", "0", "baseline"))
                            or (sub["fs"] / plan["fs"] < 0.95 or sub["fs"] / plan["fs"] > 1.05)
                            for sub in plan["subs"]
                        ) if plan["fs"] else bool(plan["subs"])
                        split2 = _balanced_two_lines(txt_now) if (not has_styled_subs and bh >= new_fs * 3.0) else None
                        if split2 and max(_est_w(split2[0], new_fs), _est_w(split2[1], new_fs)) <= inner_w:
                            x_attr = el.get("x") or fmt(cx)
                            el.text = None
                            for ch in list(el):
                                el.remove(ch)
                            ts1 = mk(root, "tspan", OrderedDict([("x", x_attr), ("dy", fmt(-new_fs * 0.45))]), split2[0] + " ")
                            ts2 = mk(root, "tspan", OrderedDict([("x", x_attr), ("dy", fmt(new_fs * 1.2))]), split2[1])
                            el.append(ts1)
                            el.append(ts2)
                            plan["subs"] = []
                            wrapped_two = True
                            rep["term_overflow_fits"].append({
                                "figure": f["name"], "element": l.label, "mode": "wrap_2line",
                                "fs": round(new_fs, 2), "box_w": round(bw, 1),
                            })
                            fr["changed"]["term-wrap"] += 1
                        else:
                            floor_fs = max(8.5, base_fs * 0.72)
                            fitted = max(floor_fs, new_fs * (inner_w / est_w))
                            if fitted < new_fs - 0.05:
                                rep["term_overflow_fits"].append({
                                    "figure": f["name"], "element": l.label, "mode": "scale_fit",
                                    "fs_before": round(new_fs, 2), "fs_after": round(fitted, 2), "box_w": round(bw, 1),
                                })
                                new_fs = fitted
                                fr["changed"]["term-scale"] += 1
            set_prop(el, "font-family", fam)
            set_prop(el, "font-size", fmt(new_fs))
            wt = _norm_weight_out(T.get(lvl + "_weight", "normal"))
            set_prop(el, "font-weight", wt)
            if T.get("style"):
                set_prop(el, "font-style", T["style"])
            f_ratio = new_fs / plan["fs"] if plan["fs"] else 1.0
            for sub in plan["subs"]:
                ts = sub["el"]
                r = sub["fs"] / plan["fs"] if plan["fs"] else 1.0
                special = r < 0.95 or r > 1.05 or (sub["shift"] not in (None, "", "0", "baseline"))
                del_prop(ts, "font-family")
                if special:
                    set_prop(ts, "font-size", fmt(r * new_fs))
                else:
                    del_prop(ts, "font-size")
                if sub["weight"] != plan["weight"]:
                    set_prop(ts, "font-weight", _norm_weight_out(sub["weight"]))
                else:
                    del_prop(ts, "font-weight")
                if sub["dy"] and re.fullmatch(r"[-+0-9.\s,]+", sub["dy"]) and abs(f_ratio - 1) > 1e-6:
                    ts.set("dy", " ".join(fmt(float(x) * f_ratio) for x in re.split(r"[\s,]+", sub["dy"].strip()) if x))
            if el.get("dy") and re.fullmatch(r"[-+0-9.\s,]+", el.get("dy")) and abs(f_ratio - 1) > 1e-6:
                el.set("dy", " ".join(fmt(float(x) * f_ratio) for x in re.split(r"[\s,]+", el.get("dy").strip()) if x))
            fr["changed"]["font"] += 1
        for e in walk(root):  # other elements carrying font-family (g, svg, style leftovers)
            if ln(e.tag) != "text" and get_local(e, "font-family") is not None and ln(e.tag) != "tspan":
                set_prop(e, "font-family", fam)
        # Also unify fonts inside <symbol> elements referenced by visible <use>
        defs_set = set()
        for d in walk(root):
            if ln(d.tag) in ("defs", "symbol", "marker", "clipPath", "mask"):
                defs_set.update(walk(d))
        for u in walk(root):
            if ln(u.tag) == "use" and u not in defs_set:
                href = href_of(u)
                if href and href.startswith("#"):
                    ref = casc.idmap.get(href[1:])
                    if ref is not None and ln(ref.tag) == "symbol":
                        for te in walk(ref):
                            if ln(te.tag) == "text":
                                set_prop(te, "font-family", fam)
        # ---------- phase B5: contrast
        allowed_txt = [ir["roles"].get(k) for k in ("text", "text_on_dark", "background", "surface", "title")]
        allowed_txt = [c for c in dict.fromkeys(allowed_txt) if c] + ["#ffffff", "#000000"]
        for l in sc.leaves:
            if l.role != "text":
                continue
            tcol = mapped_fill.get(l.el)
            hit = text_container_fill(l, sc, mapped_fill)
            if not tcol or not hit:
                continue
            ratio = contrast_ratio(tcol, hit[1])
            if ratio < 3.0:
                good = [c for c in allowed_txt if contrast_ratio(c, hit[1]) >= 4.5]
                new = good[0] if good else max(allowed_txt, key=lambda c: contrast_ratio(c, hit[1]))
                set_prop(l.el, "fill", new)
                mapped_fill[l.el] = new
                rep["contrast_fixes"].append({"figure": f["name"], "element": l.label, "text": text_of(l.el)[:30],
                                              "before": tcol, "after": new, "on": hit[1],
                                              "ratio_before": round(ratio, 2), "ratio_after": round(contrast_ratio(new, hit[1]), 2)})
        fr["changed"] = dict(fr["changed"])
        fr["after"]["fonts"] = [S_.family_key(fam)]
    for (old, b), (new, why) in mapper.table.items():
        rep["color_table"].append({"old": old, "bucket": b, "new": new, "rule": why, "uses": usage.get((old, b), 0)})
    rep["multi_category_buckets"] = sorted(k for k, v in mapper.multi.items() if v)
    rep["families"] = mapper.families
    rep["mapper"] = mapper
    return rep


def print_report(rep, ir):
    rows = [(c["old"], c["bucket"], c["new"], c["uses"], c["rule"]) for c in rep["color_table"]]
    log("-- colour map (old, role-bucket -> new) --")
    log(table(rows, ["old", "bucket", "new", "uses", "rule"]))
    for name, fr in rep["figures"].items():
        log("-- %s: colours %s -> palette | fonts %s -> %s | sizes %s -> labels/titles per style | strokes %s | changed %s"
            % (name, len(fr["before"]["colors"]), fr["before"]["fonts"], fr["after"]["fonts"],
               fr["before"]["font_sizes"], fr["before"]["stroke_widths"], fr["changed"]))
    for c in rep["contrast_fixes"]:
        log("contrast-fix %(figure)s %(element)s '%(text)s' %(before)s->%(after)s on %(on)s (%(ratio_before)s->%(ratio_after)s)" % c)
    if ir["inferred_fields"]:
        log("inferred_fields:", ", ".join(ir["inferred_fields"]))


def parse_overrides(items):
    out = {}
    for it in items or []:
        if "=" in it:
            k, v = it.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def load_style_ir(style_path, prior_cfg=None):
    ir = None
    if style_path and os.path.isfile(style_path):
        try:
            ir = S_.parse_style(read_json(style_path), style_path)
        except Exception as ex:
            log("WARN style.json unreadable (%s) -> inferring style from series" % ex)
    if ir is None:
        ir = S_.empty_ir()
        ir["inferred_fields"].append("style.json missing/unreadable -> everything inferred")
    if prior_cfg and isinstance(prior_cfg.get("style"), dict):
        pr = prior_cfg["style"]
        base = S_.empty_ir()
        base.update(pr)
        for k in ("palette", "roles", "stroke", "typography", "shape", "marker", "color_map", "role_overrides", "extra"):
            merged = OrderedDict(ir.get(k) or {})
            merged.update(pr.get(k) or {})  # prior (confirmed) wins
            base[k] = merged
        base["categorical"] = pr.get("categorical") or ir["categorical"]
        base["explicit"] = sorted(set(pr.get("explicit", [])) | set(ir.get("explicit", [])))
        base["source"] = "prior-config+%s" % (style_path or "none")
        base["inferred_fields"] = [x for x in pr.get("inferred_fields", [])]
        ir = base
    return ir


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case")
    ap.add_argument("--series-dir", help="read series SVGs from here instead of discovery")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--style")
    ap.add_argument("--prior-config")
    ap.add_argument("--role-override", action="append", default=[])
    ap.add_argument("--no-add-stroke", action="store_true")
    a = ap.parse_args(argv)
    found = discover_inputs(a.input_dir, a.case, a.out_dir)
    paths = sorted(glob.glob(os.path.join(a.series_dir, "*.svg")), key=natural_key) if a.series_dir else found["series"]
    prior = read_json(a.prior_config) if a.prior_config and os.path.isfile(a.prior_config) else None
    ir = load_style_ir(a.style or found["style"], prior)
    figs = []
    for p in paths:
        try:
            figs.append({"name": os.path.basename(p), "path": p, "root": load_svg(p)})
        except Exception as ex:
            log("SKIP %s: %s" % (p, ex))
    if not figs:
        log("no series figures")
        return 1
    ov = dict(ir.get("role_overrides") or {})
    ov.update(parse_overrides(a.role_override))
    build_state(figs, ov)
    S_.infer_ir(ir, figs)
    rep = unify(figs, ir, {"add_missing_stroke": not a.no_add_stroke})
    for f in figs:
        save_svg(f["root"], os.path.join(a.out_dir, f["name"]))
    print_report(rep, ir)
    rep.pop("mapper", None)
    jdump({"report": rep, "style": ir}, os.path.join(a.out_dir, "reports", "unify_report.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
