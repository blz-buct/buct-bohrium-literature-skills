#!/usr/bin/env python3
"""One-shot pipeline entrypoint for G01 series figure asset reuse & style unification.

Executes: inspect -> terms -> assets -> unify -> export_config -> verify -> render_png -> write_result.
Degrades gracefully per step / per figure without crashing the whole run, and emits compact
plain-text diagnostics readable by a text-only harness.

Usage:
  run_case.py [--input-dir /input] [--out-dir /app/output] [--case-json /input/case.json]
              [--prior-config style_config.json] [--role-override ID=ROLE ...]
              [--skip-png] [--force-tier 1|2|3] [--set key=json ...]
"""
import argparse
import os
import sys
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
import inspect_series as I_
import apply_terms as T_
import apply_assets as A_
import styleir as S_
import unify_svg as U_
import verify_series as V_
import render_png as P_
import export_config as E_
import check_contract as C_


def _extract_prior_table(prior_cfg):
    """Convert exported style_config.json color_map ('old|bucket': new) -> {(old, bucket): new}."""
    out = {}
    if not isinstance(prior_cfg, dict):
        return out
    cm = prior_cfg.get("color_map") or {}
    if isinstance(cm, dict):
        for k, v in cm.items():
            if "|" in k and isinstance(v, str):
                old, bk = k.split("|", 1)
                out[(old, bk)] = v
    return out


def run_pipeline(input_dir="/input", out_dir="/app/output", case_json=None,
                 prior_config=None, prior_assets_map=None, role_overrides=None, skip_png=False,
                 force_tier=None, set_overrides=None, add_missing_stroke=True,
                 style_override=None, terms_override=None, assets_map_override=None):
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(os.path.join(out_dir, "reports"), exist_ok=True)
    limitations = []

    # 1. Discover & Inspect
    found = discover_inputs(input_dir, case_json, out_dir)
    case_dict = found.get("case") or {}
    insp = I_.inspect_series(input_dir, case_json, out_dir)
    I_.print_report(insp)
    jdump(insp, os.path.join(out_dir, "reports", "inspect_report.json"))

    # Load valid series SVGs (keep separate pristine before_roots for verification)
    figs = []
    before_roots = OrderedDict()
    for p in found["series"]:
        name = os.path.basename(p)
        try:
            root = load_svg(p)
            before_roots[name] = load_svg(p)
            figs.append({"name": name, "path": p, "root": root})
        except Exception as ex:
            msg = "skipped corrupt/unreadable input SVG %s: %s" % (name, ex)
            log("WARN", msg)
            limitations.append(msg)

    if not figs:
        msg = "no readable series SVG figures found in %s" % (found["roots"])
        log("ERROR", msg)
        limitations.append(msg)
        res = C_.build_result_json(case_dict, out_dir, figures_info=[], limitations=limitations,
                                   set_overrides=set_overrides)
        res_path = os.path.join(out_dir, "result.json")
        jdump(res, res_path)
        return {"ok": False, "result": res, "result_path": res_path, "limitations": limitations}

    # Load optional prior config
    prior_cfg = None
    if prior_config and os.path.isfile(prior_config):
        try:
            prior_cfg = read_json(prior_config)
            log("PRIOR loaded %s" % prior_config)
        except Exception as ex:
            msg = "prior-config unreadable (%s): %s" % (prior_config, ex)
            log("WARN", msg)
            limitations.append(msg)

    # 2. Terms standardization
    terms_path = terms_override or found.get("terms")
    terms = []
    if terms_path and os.path.isfile(terms_path):
        try:
            terms = T_.load_terms(terms_path)
        except Exception as ex:
            msg = "terms.csv unreadable (%s): %s" % (terms_path, ex)
            log("WARN", msg)
            limitations.append(msg)
    elif prior_cfg and isinstance(prior_cfg.get("terms"), list):
        terms = prior_cfg["terms"]

    terms_summary = OrderedDict([("rule_count", len(terms)), ("replacements", 0), ("by_figure", OrderedDict())])
    if terms:
        try:
            trep = T_.run(figs, terms)
            total_rep = 0
            for fn, fr in trep.get("per_figure", {}).items():
                cnt = int(fr.get("replacements", 0))
                total_rep += cnt
                terms_summary["by_figure"][fn] = cnt
            terms_summary["replacements"] = total_rep
            log("TERMS rules=%d total_replacements=%d by_figure=%s" % (
                len(terms), total_rep, dict(terms_summary["by_figure"])))
            jdump(trep, os.path.join(out_dir, "reports", "terms_report.json"))
        except Exception as ex:
            msg = "terms step failed (degraded): %s" % ex
            log("WARN", msg)
            limitations.append(msg)
    else:
        log("TERMS none")

    # 3. Assets binding (also auto-discover companion assets_map_resolved.json next to --prior-config)
    ov = U_.parse_overrides(role_overrides)
    am_path = assets_map_override or found.get("assets_map")
    if not am_path and prior_assets_map and os.path.isfile(prior_assets_map):
        am_path = prior_assets_map
    elif not am_path and prior_config and os.path.isfile(prior_config):
        cand_am = os.path.join(os.path.dirname(os.path.abspath(prior_config)), "assets_map_resolved.json")
        if os.path.isfile(cand_am):
            am_path = cand_am
    assets_loaded = OrderedDict()
    assets_rep = None
    if found["assets"] or (am_path and os.path.isfile(am_path)):
        try:
            assets_loaded, asset_errs = A_.load_assets(found["assets"])
            for ae in asset_errs:
                limitations.append("asset load error: %s" % ae)
            bindings = []
            if am_path and os.path.isfile(am_path):
                raw_am = read_json(am_path)
                ser_stems = [os.path.splitext(f["name"])[0] for f in figs]
                bindings = A_.parse_assets_map(raw_am, list(assets_loaded.keys()), ser_stems)
                if raw_am and not bindings:
                    limitations.append("assets_map present (%s) but 0 bindings parsed" % os.path.basename(am_path))
            if bindings or assets_loaded:
                assets_rep = A_.run(figs, assets_loaded, bindings, overrides=ov)
                A_.print_report(assets_rep)
                jdump(assets_rep, os.path.join(out_dir, "reports", "assets_report.json"))
                for ua in assets_rep.get("unknown_assets", []):
                    limitations.append("unknown asset referenced in assets_map: %s" % ua)
                if not assets_rep.get("ok"):
                    limitations.append("asset binding failed: inspect reports/assets_report.json")
        except Exception as ex:
            msg = "assets step failed (degraded): %s" % ex
            log("WARN", msg)
            limitations.append(msg)
    else:
        log("ASSETS none")

    # 4. Style unification
    style_path = style_override or found.get("style")
    ir = U_.load_style_ir(style_path, prior_cfg)
    merged_ov = dict(ir.get("role_overrides") or {})
    merged_ov.update(ov)
    U_.build_state(figs, merged_ov)
    S_.infer_ir(ir, figs)
    if ir.get("inferred_fields"):
        limitations.append("inferred style fields: " + ", ".join(ir["inferred_fields"][:6]))

    unify_opts = {
        "add_missing_stroke": add_missing_stroke,
        "prior_table": _extract_prior_table(prior_cfg),
    }
    unify_rep = U_.unify(figs, ir, unify_opts)
    U_.print_report(unify_rep, ir)
    unify_rep_save = dict(unify_rep)
    unify_rep_save.pop("mapper", None)
    jdump({"report": unify_rep_save, "style": ir}, os.path.join(out_dir, "reports", "unify_report.json"))

    # Save unified SVGs
    after_roots = OrderedDict()
    saved_svgs = OrderedDict()
    for f in figs:
        out_svg = os.path.join(out_dir, f["name"])
        try:
            save_svg(f["root"], out_svg)
            after_roots[f["name"]] = load_svg(out_svg)
            saved_svgs[f["name"]] = out_svg
        except Exception as ex:
            msg = "failed to save unified SVG %s: %s" % (f["name"], ex)
            log("ERROR", msg)
            limitations.append(msg)

    # 5. Export reusable configs
    exported = E_.export_configs(
        out_dir, ir, unify_rep=unify_rep_save, assets_rep=assets_rep,
        assets=assets_loaded, terms=terms, role_overrides=merged_ov,
    )
    log("CONFIG exported style_config.json & assets_map_resolved.json")

    # 6. Verify invariants + cross-figure consistency (carry all asset bindings incl. failed/unscoped)
    exp_assets = V_.expected_assets_from_map(exported["assets_map_path"])
    verify_rep = V_.verify(before_roots, after_roots, ir, terms=terms, expected_assets=exp_assets, asset_report=assets_rep)
    V_.print_report(verify_rep)
    jdump(verify_rep, os.path.join(out_dir, "reports", "verify_report.json"))
    if not verify_rep.get("ok"):
        limitations.append("verification reported %d FAIL check(s); inspect reports/verify_report.json" % verify_rep["summary"].get("FAIL", 0))

    # 7. Render PNG previews (3-tier fallback, zero cv2)
    png_reports = OrderedDict()
    png_failures = 0
    if not skip_png:
        for name, svg_path in saved_svgs.items():
            png_path = os.path.join(out_dir, os.path.splitext(name)[0] + ".png")
            try:
                pr = P_.render_svg_to_png(svg_path, png_path, force_tier=force_tier)
                png_reports[name] = pr
                log("PNG %s | tier=%s %dx%d non_bg=%.4f edge=%.4f" % (
                    name, pr["tier"], pr["width"], pr["height"], pr["non_bg_ratio"], pr["edge_non_bg_ratio"]))
                if pr["tier"] != "tier1_rsvg_convert" and pr["tier"].startswith(("tier2", "tier3")):
                    note = "PNG rendered via %s fallback (no system SVG CLI)" % pr["tier"]
                    if note not in limitations:
                        limitations.append(note)
            except Exception as ex:
                png_failures += 1
                msg = "PNG rasterization failed for %s: %s" % (name, ex)
                log("WARN", msg)
                limitations.append(msg)
        jdump(png_reports, os.path.join(out_dir, "reports", "png_report.json"))
    else:
        log("PNG skipped (--skip-png)")

    required_pngs_failed = (not skip_png) and (png_failures > 0)

    # 8. Build & validate result.json
    figures_info = []
    for name, svg_path in saved_svgs.items():
        pr = png_reports.get(name) or {}
        vstats = (verify_rep.get("figures", {}).get(name) or {}).get("stats") or {}
        vchecks = (verify_rep.get("figures", {}).get(name) or {}).get("checks") or []
        fig_ok = all(c.get("status") != "FAIL" for c in vchecks)
        figures_info.append(OrderedDict([
            ("name", name),
            ("svg", svg_path),
            ("png", pr.get("png")),
            ("render_tier", pr.get("tier")),
            ("non_bg_ratio", pr.get("non_bg_ratio")),
            ("nodes", vstats.get("nodes")),
            ("edges", vstats.get("edges")),
            ("axis", vstats.get("axis")),
            ("ok", fig_ok),
        ]))

    res = C_.build_result_json(
        case_dict, out_dir,
        figures_info=figures_info,
        style_config_path=exported["style_config_path"],
        assets_map_path=exported["assets_map_path"],
        terms_summary=terms_summary,
        verify_rep=verify_rep,
        limitations=limitations,
        set_overrides=set_overrides,
        required_pngs_failed=required_pngs_failed,
    )
    res_path = os.path.join(out_dir, "result.json")
    jdump(res, res_path)
    c_ok, crep = C_.validate_result_json(res, case_dict, out_dir)
    if not c_ok and res.get("status") == "success":
        res["status"] = "partial"
        jdump(res, res_path)
    log("CONTRACT %s | required=%s verified_files=%d" % (
        "PASS" if c_ok else "FAIL", crep["required_fields"], crep["verified_file_refs"]))
    for iss in crep["issues"]:
        log("  CONTRACT FAIL:", iss)

    assets_ok = True if assets_rep is None else bool(assets_rep.get("ok"))
    overall_ok = bool(verify_rep.get("ok") and c_ok and assets_ok and not required_pngs_failed)
    return OrderedDict([
        ("ok", overall_ok),
        ("verify_ok", bool(verify_rep.get("ok"))),
        ("contract_ok", bool(c_ok)),
        ("result_path", res_path),
        ("result", res),
        ("verify_report", verify_rep),
        ("contract_report", crep),
        ("limitations", limitations),
    ])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--case-json", "--case", dest="case_json")
    ap.add_argument("--prior-config", help="reusable style_config.json from an earlier run")
    ap.add_argument("--prior-assets-map", help="reusable assets_map_resolved.json from an earlier run")
    ap.add_argument("--role-override", action="append", default=[], help="ID=ROLE override (repeatable)")
    ap.add_argument("--skip-png", action="store_true")
    ap.add_argument("--force-tier", type=int, choices=[1, 2, 3])
    ap.add_argument("--no-add-stroke", action="store_true")
    ap.add_argument("--style", help="explicit style.json path")
    ap.add_argument("--terms", help="explicit terms.csv path")
    ap.add_argument("--assets-map", help="explicit assets_map.json path")
    ap.add_argument("--set", dest="sets", action="append", default=[], help="override result.json field: key=json")
    a = ap.parse_args(argv)

    out = run_pipeline(
        input_dir=a.input_dir,
        out_dir=a.out_dir,
        case_json=a.case_json,
        prior_config=a.prior_config,
        prior_assets_map=a.prior_assets_map,
        role_overrides=a.role_override,
        skip_png=a.skip_png,
        force_tier=a.force_tier,
        set_overrides=C_.parse_set_args(a.sets),
        add_missing_stroke=not a.no_add_stroke,
        style_override=a.style,
        terms_override=a.terms,
        assets_map_override=a.assets_map,
    )
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
