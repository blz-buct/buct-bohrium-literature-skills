#!/usr/bin/env python3
"""Export reusable style_config.json and assets_map_resolved.json for future figures.

Usage: export_config.py --out-dir /app/output [--unify-report reports/unify_report.json]
                        [--assets-report reports/assets_report.json] [--terms terms.csv]
"""
import argparse
import os
import sys
from collections import OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
from apply_terms import load_terms


def build_style_config(ir, unify_rep=None, terms=None, role_overrides=None):
    """Build reusable style_config.json payload compatible with --prior-config."""
    learned_map = OrderedDict()
    for k, v in (ir.get("color_map") or {}).items():
        learned_map[k] = v
    if unify_rep and isinstance(unify_rep.get("color_table"), list):
        for row in unify_rep["color_table"]:
            old = row.get("old")
            new = row.get("new")
            bk = row.get("bucket")
            if old and new:
                if bk:
                    learned_map["%s|%s" % (old, bk)] = new
                learned_map.setdefault(old, new)

    ov = OrderedDict(ir.get("role_overrides") or {})
    if role_overrides:
        for k, v in role_overrides.items():
            ov[k] = v

    ir_copy = OrderedDict(ir)
    ir_copy["role_overrides"] = ov

    terms_out = []
    for t in (terms or []):
        terms_out.append(OrderedDict([
            ("source", t.get("source", "")),
            ("target", t.get("target", "")),
            ("case_sensitive", bool(t.get("case_sensitive", True))),
            ("whole_word", bool(t.get("whole_word", True))),
            ("regex", bool(t.get("regex", False))),
        ]))

    return OrderedDict([
        ("version", VERSION),
        ("source", ir.get("source") or "inferred"),
        ("palette", OrderedDict(ir.get("palette") or {})),
        ("roles", OrderedDict(ir.get("roles") or {})),
        ("categorical", list(ir.get("categorical") or [])),
        ("stroke", OrderedDict(ir.get("stroke") or {})),
        ("typography", OrderedDict(ir.get("typography") or {})),
        ("shape", OrderedDict(ir.get("shape") or {})),
        ("marker", OrderedDict(ir.get("marker") or {})),
        ("color_map", learned_map),
        ("role_overrides", ov),
        ("terms", terms_out),
        ("inferred_fields", list(ir.get("inferred_fields") or [])),
        ("explicit", list(ir.get("explicit") or [])),
        ("style", ir_copy),
    ])


def build_assets_map_resolved(assets_rep=None, assets=None):
    """Build reusable assets_map_resolved.json with stage->asset->symbol/counts/placements."""
    rep = assets_rep or {}
    symbols = OrderedDict(rep.get("symbols") or {})
    assets_info = OrderedDict()
    if assets:
        for stem, ast in assets.items():
            assets_info[stem] = OrderedDict([
                ("file", os.path.basename(ast.path) if getattr(ast, "path", None) else stem + ".svg"),
                ("viewBox", [round(v, 2) for v in ast.vb]),
                ("symbol_id", symbols.get(stem, "sym_%s" % stem)),
            ])
    else:
        for stem, sid in symbols.items():
            assets_info[stem] = OrderedDict([
                ("file", stem + ".svg"),
                ("symbol_id", sid),
            ])

    bindings = []
    for b in rep.get("bindings", []):
        stem = b.get("asset")
        sid = b.get("symbol") or symbols.get(stem) or ("sym_%s" % stem if stem else None)
        exp = b.get("expected", 0)
        act = b.get("actual", 0)
        bindings.append(OrderedDict([
            ("figure", b.get("figure")),
            ("stage", b.get("target")),
            ("target", b.get("target")),
            ("asset", stem),
            ("symbol_id", sid),
            ("expected", exp),
            ("expected_count", exp),
            ("actual", act),
            ("actual_count", act),
            ("placements", list(b.get("placements") or b.get("instances") or [])),
            ("status", b.get("status", "OK")),
        ]))

    return OrderedDict([
        ("version", VERSION),
        ("assets", assets_info),
        ("symbols", symbols),
        ("bindings", bindings),
        ("unknown_assets", list(rep.get("unknown_assets") or [])),
        ("warnings", list(rep.get("warnings") or [])),
    ])


def export_configs(out_dir, ir, unify_rep=None, assets_rep=None, assets=None, terms=None, role_overrides=None):
    """Write style_config.json and assets_map_resolved.json to out_dir."""
    style_cfg = build_style_config(ir, unify_rep=unify_rep, terms=terms, role_overrides=role_overrides)
    style_path = os.path.join(out_dir, "style_config.json")
    jdump(style_cfg, style_path)

    assets_cfg = build_assets_map_resolved(assets_rep=assets_rep, assets=assets)
    assets_path = os.path.join(out_dir, "assets_map_resolved.json")
    jdump(assets_cfg, assets_path)

    return OrderedDict([
        ("style_config_path", style_path),
        ("assets_map_path", assets_path),
        ("style_config", style_cfg),
        ("assets_map", assets_cfg),
    ])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--unify-report")
    ap.add_argument("--assets-report")
    ap.add_argument("--terms")
    a = ap.parse_args(argv)

    ur_path = a.unify_report or os.path.join(a.out_dir, "reports", "unify_report.json")
    ar_path = a.assets_report or os.path.join(a.out_dir, "reports", "assets_report.json")
    if not os.path.isfile(ur_path):
        log("ERROR missing unify_report.json at %s" % ur_path)
        return 1
    ur = read_json(ur_path)
    ir = ur.get("style") or {}
    unify_rep = ur.get("report") or {}
    assets_rep = read_json(ar_path) if os.path.isfile(ar_path) else {}
    terms = load_terms(a.terms) if a.terms else []

    res = export_configs(a.out_dir, ir, unify_rep=unify_rep, assets_rep=assets_rep, terms=terms)
    log("EXPORT style_config=%s assets_map=%s" % (res["style_config_path"], res["assets_map_path"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
