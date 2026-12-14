#!/usr/bin/env python3
"""Parse case.json output_contract, assemble and validate /app/output/result.json.

Supports diverse output_contract schemas (required_fields, fields, expected_outputs,
artifacts, outputs, deliverables, schema.required / schema.properties, dotted paths).
Uses unified dotted-path traversal for construction, --set, and validation.
Resolves required_files at their exact contract paths (no cross-directory basename fallback).

Usage: check_contract.py --case /input/case.json --out-dir /app/output [--result result.json] [--set k=v ...]
"""
import argparse
import json
import os
import re
import shutil
import sys
from collections import OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa

_MISSING = object()


def _get_dotted(d, key):
    parts = [p for p in str(key).split(".") if p]
    cur = d
    for p in parts:
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return _MISSING
    return cur


def _set_dotted(d, key, val):
    parts = [p for p in str(key).split(".") if p]
    if not parts:
        return
    cur = d
    for p in parts[:-1]:
        if p not in cur or not isinstance(cur[p], dict):
            cur[p] = OrderedDict()
        cur = cur[p]
    cur[parts[-1]] = val


def parse_set_args(items):
    out = []
    for it in items or []:
        if "=" not in it:
            continue
        k, raw = it.split("=", 1)
        k, raw = k.strip(), raw.strip()
        try:
            v = json.loads(raw)
        except Exception:
            v = raw
        out.append((k, v))
    return out


_META_CONTRACT_KEYS = {
    "required_fields", "required", "fields", "result_fields",
    "expected_outputs", "artifacts", "outputs", "deliverables", "files", "required_files",
    "schema", "result_schema", "description", "notes", "version", "type", "properties",
}


def extract_contract_requirements(case_dict):
    """Parse flexible output_contract definitions -> dict(required_fields, field_types, required_files, expected_value_map, raw).
    Supports both wrapped schemas and organizer-local-v1 top-level {field: {type, required, value}} maps."""
    req_fields = []
    field_types = {}
    req_files = []
    expected_value_map = OrderedDict()
    if not isinstance(case_dict, dict):
        return {
            "required_fields": [], "field_types": {}, "required_files": [],
            "expected_files": [], "expected_value_map": {}, "raw": None,
        }

    oc = (case_dict.get("output_contract")
          or case_dict.get("contract")
          or case_dict.get("deliverables")
          or case_dict.get("expected_outputs"))

    def add_field(f, ftype=None):
        if isinstance(f, str) and f.strip():
            k = f.strip()
            if k not in req_fields:
                req_fields.append(k)
            if ftype and k not in field_types:
                field_types[k] = str(ftype).lower()

    def add_file(fp):
        if isinstance(fp, str) and fp.strip() and fp.strip() not in req_files:
            req_files.append(fp.strip())

    def scan_schema(schema, prefix=""):
        if not isinstance(schema, dict):
            return
        props = schema.get("properties")
        req_list = schema.get("required") if isinstance(schema.get("required"), list) else []
        for r in req_list:
            if isinstance(r, str):
                full = "%s.%s" % (prefix, r) if prefix else r
                t = props[r].get("type") if isinstance(props, dict) and isinstance(props.get(r), dict) else None
                add_field(full, t)
        if isinstance(props, dict):
            for fk, fv in props.items():
                if not isinstance(fv, dict):
                    continue
                full = "%s.%s" % (prefix, fk) if prefix else fk
                ftype = fv.get("type")
                if ftype:
                    field_types[full] = str(ftype).lower()
                if fv.get("required") is True:
                    add_field(full, ftype)
                val_ref = fv.get("value") or fv.get("path") or fv.get("file")
                if isinstance(val_ref, str) and val_ref.strip():
                    expected_value_map[full] = val_ref.strip()
                    if str(ftype).lower() in ("path", "file") or re.search(r"\.(svg|png|json|csv|md|txt)$", val_ref, re.I):
                        if fv.get("required", True):
                            add_file(val_ref.strip())
                if ftype == "object" or isinstance(fv.get("properties"), dict):
                    scan_schema(fv, full)

    def scan_obj(obj, prefix=""):
        if isinstance(obj, list):
            for x in obj:
                if isinstance(x, str):
                    if re.search(r"\.(svg|png|json|csv|md|txt)$", x, re.I) or "/" in x or "\\" in x:
                        add_file(x)
                    else:
                        add_field("%s.%s" % (prefix, x) if prefix else x)
                elif isinstance(x, dict):
                    nm = x.get("name") or x.get("field") or x.get("key")
                    if nm and x.get("required", True):
                        full = "%s.%s" % (prefix, nm) if prefix else nm
                        add_field(full, x.get("type"))
                    fp = x.get("value") or x.get("path") or x.get("file") or x.get("filename")
                    if isinstance(fp, str) and fp.strip():
                        if nm:
                            expected_value_map["%s.%s" % (prefix, nm) if prefix else nm] = fp.strip()
                        if x.get("required", True):
                            add_file(fp.strip())
        elif isinstance(obj, dict):
            for key in ("required_fields", "required", "fields", "result_fields"):
                val = obj.get(key)
                if isinstance(val, list):
                    for x in val:
                        if isinstance(x, str):
                            add_field("%s.%s" % (prefix, x) if prefix else x)
                        elif isinstance(x, dict):
                            nm = x.get("name") or x.get("field") or x.get("key")
                            if nm and x.get("required", True):
                                full = "%s.%s" % (prefix, nm) if prefix else nm
                                add_field(full, x.get("type"))
                            fp = x.get("value") or x.get("path") or x.get("file")
                            if isinstance(fp, str) and fp.strip() and nm:
                                expected_value_map["%s.%s" % (prefix, nm) if prefix else nm] = fp.strip()
                                if x.get("required", True) and (str(x.get("type")).lower() in ("path", "file") or re.search(r"\.(svg|png|json|csv)$", fp, re.I)):
                                    add_file(fp.strip())
                elif isinstance(val, dict):
                    for fk, fv in val.items():
                        full = "%s.%s" % (prefix, fk) if prefix else fk
                        if isinstance(fv, dict):
                            ftype = fv.get("type")
                            if ftype:
                                field_types[full] = str(ftype).lower()
                            if fv.get("required", True):
                                add_field(full, ftype)
                            fp = fv.get("value") or fv.get("path") or fv.get("file")
                            if isinstance(fp, str) and fp.strip():
                                expected_value_map[full] = fp.strip()
                                if fv.get("required", True) and (str(ftype).lower() in ("path", "file") or re.search(r"\.(svg|png|json|csv)$", fp, re.I)):
                                    add_file(fp.strip())
                            if isinstance(fv.get("properties"), dict) or isinstance(fv.get("fields"), dict):
                                scan_schema(fv, full)
                        elif fv is not False:
                            add_field(full)
            for key in ("expected_outputs", "artifacts", "outputs", "deliverables", "files", "required_files"):
                val = obj.get(key)
                if val is not None:
                    scan_obj(val, prefix="")
            schema = obj.get("schema") or obj.get("result_schema")
            if isinstance(schema, dict):
                scan_schema(schema, prefix="")
            # Top-level organizer-local-v1 entries: {field_name: {type, required, value}} or {field_name: "path.svg"}
            for fk, fv in obj.items():
                if str(fk).lower() in _META_CONTRACT_KEYS:
                    continue
                full = "%s.%s" % (prefix, fk) if prefix else fk
                if isinstance(fv, dict) and any(k in fv for k in ("type", "value", "required", "path", "file")):
                    ftype = fv.get("type")
                    if ftype:
                        field_types[full] = str(ftype).lower()
                    is_req = fv.get("required", True)
                    if is_req:
                        add_field(full, ftype)
                    val_ref = fv.get("value") or fv.get("path") or fv.get("file")
                    if isinstance(val_ref, str) and val_ref.strip():
                        expected_value_map[full] = val_ref.strip()
                        if is_req and (str(ftype).lower() in ("path", "file") or re.search(r"\.(svg|png|json|csv|md|txt)$", val_ref, re.I)):
                            add_file(val_ref.strip())
                elif isinstance(fv, str) and re.search(r"\.(svg|png|json|csv|md|txt)$", fv.strip(), re.I):
                    add_field(full, "path")
                    expected_value_map[full] = fv.strip()
                    add_file(fv.strip())

    if oc is not None:
        scan_obj(oc)

    if case_dict.get("case_id") or case_dict.get("id"):
        add_field("case_id", "string")

    return {
        "required_fields": req_fields,
        "field_types": field_types,
        "required_files": req_files,
        "expected_files": req_files,
        "expected_value_map": expected_value_map,
        "raw": oc,
    }


def _collect_file_refs(obj, out_dir, refs):
    """Collect local file path references from result.json values."""
    skip_keys = {"limitations", "warnings", "detail", "notes", "issues", "summary", "status", "case_id", "render_tier"}
    if isinstance(obj, dict):
        for k, v in obj.items():
            lk = str(k).lower()
            if lk in skip_keys:
                continue
            if isinstance(v, str) and (
                lk.endswith(("_path", "file", "svg", "png", "config", "map", "mapping", "report"))
                or re.search(r"\.(svg|png|json|csv)$", v.strip(), re.I)
            ):
                sv = v.strip()
                if sv and not sv.startswith(("http://", "https://", "#")) and " " not in sv:
                    refs.append((k, sv))
            else:
                _collect_file_refs(v, out_dir, refs)
    elif isinstance(obj, list):
        for it in obj:
            if isinstance(it, str) and re.search(r"\.(svg|png|json|csv)$", it.strip(), re.I):
                sv = it.strip()
                if not sv.startswith(("http://", "https://", "#")) and " " not in sv:
                    refs.append(("list_item", sv))
            else:
                _collect_file_refs(it, out_dir, refs)


def _resolve_exact_output_file(ref_path, out_dir):
    """Resolve ref_path strictly at its exact contract path (no cross-directory basename fallback)."""
    rp = str(ref_path).strip()
    if not rp:
        return None
    if os.path.isabs(rp):
        return rp if os.path.isfile(rp) else None
    norm_rp = rp.lstrip("./\\")
    cand = os.path.normpath(os.path.join(out_dir, norm_rp))
    out_abs = os.path.abspath(out_dir)
    if not (cand == out_abs or cand.startswith(out_abs + os.sep)):
        return None
    return cand if os.path.isfile(cand) else None


def _type_matches(val, expected_type):
    if not expected_type or val is None:
        return True
    et = expected_type.lower()
    if et == "object":
        return isinstance(val, dict)
    if et == "array":
        return isinstance(val, list)
    if et in ("string", "path", "file"):
        return isinstance(val, str)
    if et == "boolean":
        return isinstance(val, bool)
    if et == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if et == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    return True


def _clean_stem(name):
    st = os.path.splitext(os.path.basename(str(name)))[0].lower()
    st = re.sub(r"([_-](unified|styled|final|output|out|preview|render|fixed|clean|new|png|svg))+$", "", st)
    return st


def materialize_contract_files(case_dict, out_dir, figures_info=None, style_config_path=None, assets_map_path=None):
    """Copy produced artifacts to exact paths requested by output_contract (e.g. style_guide.json,
    assets_map.json, figures/series_a.svg, series_a_unified.svg) when those paths do not exist yet."""
    req = extract_contract_requirements(case_dict)
    targets = []
    for ef in req["required_files"]:
        if ef not in targets:
            targets.append(ef)
    for _fk, val in req["expected_value_map"].items():
        if isinstance(val, str) and re.search(r"\.(svg|png|json|csv)$", val, re.I) and val not in targets:
            targets.append(val)
    if not targets:
        return []

    figs = list(figures_info or [])
    by_stem_svg = {}
    by_stem_png = {}
    for f in figs:
        nm = f.get("name") or ""
        st = _clean_stem(nm)
        raw_st = os.path.splitext(os.path.basename(nm))[0].lower()
        sp = f.get("svg")
        pp = f.get("png")
        if sp and os.path.isfile(sp):
            by_stem_svg[raw_st] = sp
            by_stem_svg.setdefault(st, sp)
        if pp and os.path.isfile(pp):
            by_stem_png[raw_st] = pp
            by_stem_png.setdefault(st, pp)

    out_abs = os.path.abspath(out_dir)
    materialized = []
    for rel_target in targets:
        base_low = os.path.basename(rel_target).lower()
        if base_low == "result.json":
            continue
        if os.path.isabs(rel_target):
            dest = rel_target
        else:
            dest = os.path.normpath(os.path.join(out_abs, rel_target.lstrip("./\\")))
            if not (dest == out_abs or dest.startswith(out_abs + os.sep)):
                continue

        ext = os.path.splitext(base_low)[1]
        src = None
        if ext == ".json":
            if any(w in base_low for w in ("style", "theme", "palette", "config")):
                if style_config_path and os.path.isfile(style_config_path):
                    src = style_config_path
            elif any(w in base_low for w in ("asset", "icon", "map", "symbol")):
                if assets_map_path and os.path.isfile(assets_map_path):
                    src = assets_map_path
            elif any(w in base_low for w in ("verify", "report", "check")):
                vr = os.path.join(out_dir, "reports", "verify_report.json")
                if os.path.isfile(vr):
                    src = vr
        elif ext in (".svg", ".png"):
            pool = by_stem_svg if ext == ".svg" else by_stem_png
            raw_t = os.path.splitext(base_low)[0]
            clean_t = _clean_stem(base_low)
            src = pool.get(raw_t) or pool.get(clean_t)
            if not src:
                for k, p in pool.items():
                    if k and (raw_t.startswith(k) or k.startswith(clean_t)):
                        src = p
                        break
            if not src and len(pool) == 1:
                src = next(iter(pool.values()))

        if src and os.path.isfile(src) and os.path.abspath(src) != os.path.abspath(dest):
            need_copy = True
            if os.path.isfile(dest) and os.path.getsize(dest) == os.path.getsize(src):
                try:
                    if sha256_file(dest) == sha256_file(src):
                        need_copy = False
                except Exception:
                    need_copy = True
            if need_copy:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(src, dest)
                materialized.append((rel_target, os.path.basename(src)))
    return materialized


def build_result_json(case_dict, out_dir, figures_info=None, style_config_path=None,
                      assets_map_path=None, terms_summary=None, verify_rep=None,
                      limitations=None, set_overrides=None, required_pngs_failed=False):
    """Assemble contract-compliant result.json dictionary."""
    case_id = ""
    if isinstance(case_dict, dict):
        case_id = case_dict.get("case_id") or case_dict.get("id") or ""
    if not case_id:
        case_id = os.path.basename(os.path.abspath(out_dir))

    figures_info = list(figures_info or [])
    verify_ok = bool(verify_rep.get("ok")) if isinstance(verify_rep, dict) and "ok" in verify_rep else True
    has_figs = len(figures_info) > 0
    lims = list(limitations or [])
    # Auto-materialize contract-declared paths before checking missing files
    materialize_contract_files(case_dict, out_dir, figures_info, style_config_path, assets_map_path)
    req = extract_contract_requirements(case_dict)

    # Check if any contract required_files are missing right now
    missing_req_files = [
        ef for ef in req["required_files"]
        if os.path.basename(ef).lower() != "result.json"
        and (not _resolve_exact_output_file(ef, out_dir) or os.path.getsize(_resolve_exact_output_file(ef, out_dir)) <= 0)
    ]

    if not has_figs:
        status = "failed"
    elif (not verify_ok or required_pngs_failed or missing_req_files
          or any("corrupt" in str(x).lower() or "skipped" in str(x).lower() or "failed" in str(x).lower() for x in lims)):
        status = "partial"
    else:
        status = "success"

    def rel_or_abs(p):
        if not p:
            return None
        try:
            rp = os.path.relpath(p, out_dir)
            if not rp.startswith(".."):
                return rp.replace("\\", "/")
        except Exception:
            pass
        return p.replace("\\", "/")

    figs_out = []
    svg_list, png_list = [], []
    for f in figures_info:
        sp = rel_or_abs(f.get("svg"))
        pp = rel_or_abs(f.get("png"))
        if sp:
            svg_list.append(sp)
        if pp:
            png_list.append(pp)
        entry = OrderedDict([
            ("name", f.get("name")),
            ("svg", sp),
            ("png", pp),
            ("render_tier", f.get("render_tier")),
            ("non_bg_ratio", f.get("non_bg_ratio")),
            ("nodes", f.get("nodes")),
            ("edges", f.get("edges")),
            ("axis", f.get("axis")),
            ("ok", bool(f.get("ok", True))),
        ])
        figs_out.append(entry)

    sc_ref = rel_or_abs(style_config_path) if style_config_path and os.path.isfile(style_config_path) else None
    am_ref = rel_or_abs(assets_map_path) if assets_map_path and os.path.isfile(assets_map_path) else None

    checks_out = OrderedDict([
        ("ok", verify_ok),
        ("summary", (verify_rep or {}).get("summary", {})),
        ("cross", [OrderedDict([("check", c.get("check")), ("status", c.get("status")), ("detail", c.get("detail", ""))])
                   for c in (verify_rep or {}).get("cross", [])]),
    ])

    res = OrderedDict([
        ("case_id", case_id),
        ("status", status),
        ("figures", figs_out),
        ("style_config", sc_ref),
        ("assets_map", am_ref),
        ("terms_applied", terms_summary if terms_summary is not None else OrderedDict([("rule_count", 0), ("replacements", 0)])),
        ("checks", checks_out),
        ("limitations", lims),
    ])

    # Auto-populate recognized top-level and dotted-path alias fields honoring declared types
    all_files = [x for x in (svg_list + png_list + [sc_ref, am_ref]) if x]
    outputs_obj = OrderedDict([
        ("svgs", svg_list),
        ("svg_files", svg_list),
        ("pngs", png_list),
        ("png_files", png_list),
        ("style_config", sc_ref),
        ("assets_map", am_ref),
        ("asset_mapping", am_ref),
    ])
    alias_map = {
        "svg_files": svg_list,
        "svgs": svg_list,
        "png_files": png_list,
        "pngs": png_list,
        "style_config_path": sc_ref,
        "assets_map_path": am_ref,
        "asset_mapping": am_ref,
        "asset_mapping_path": am_ref,
        "verified": verify_ok,
        "summary": checks_out["summary"],
        "artifacts": all_files,
        "outputs.svgs": svg_list,
        "outputs.svg_files": svg_list,
        "outputs.pngs": png_list,
        "outputs.png_files": png_list,
        "outputs.style_config": sc_ref,
        "outputs.assets_map": am_ref,
        "outputs.asset_mapping": am_ref,
    }
    ftypes = req["field_types"]
    exp_vals = req["expected_value_map"]
    has_dotted_outputs = any(rf.startswith("outputs.") for rf in req["required_fields"])
    for rf in req["required_fields"]:
        # If contract declares an explicit expected value (e.g. organizer-local-v1 {type: path, value: "assets_map.json"})
        if rf in exp_vals:
            ev = exp_vals[rf]
            if isinstance(ev, str) and (ftypes.get(rf) in ("path", "file") or re.search(r"\.(svg|png|json|csv)$", ev, re.I)):
                if _resolve_exact_output_file(ev, out_dir):
                    _set_dotted(res, rf, ev)
                    continue
            elif _get_dotted(res, rf) is _MISSING:
                _set_dotted(res, rf, ev)
                continue
        cur = _get_dotted(res, rf)
        if cur is not _MISSING and cur is not None and _type_matches(cur, ftypes.get(rf)):
            continue
        if rf == "outputs":
            if ftypes.get("outputs") == "object" or has_dotted_outputs:
                _set_dotted(res, "outputs", outputs_obj)
            else:
                _set_dotted(res, "outputs", all_files)
            continue
        if rf in alias_map and alias_map[rf] is not None:
            val = alias_map[rf]
            if _type_matches(val, ftypes.get(rf)):
                _set_dotted(res, rf, val)
        else:
            leaf = rf.rsplit(".", 1)[-1]
            if leaf in alias_map and alias_map[leaf] is not None and _type_matches(alias_map[leaf], ftypes.get(rf)):
                _set_dotted(res, rf, alias_map[leaf])
            elif ftypes.get(rf) in ("path", "file"):
                # Heuristic match for path fields without explicit value
                lrf = leaf.lower()
                if "png" in lrf:
                    for f in figs_out:
                        if f.get("png") and _clean_stem(f["name"]) in lrf:
                            _set_dotted(res, rf, f["png"])
                            break
                elif "svg" in lrf or any(_clean_stem(f["name"]) in lrf for f in figs_out):
                    for f in figs_out:
                        if f.get("svg") and _clean_stem(f["name"]) in lrf:
                            _set_dotted(res, rf, f["svg"])
                            break

    for k, v in (set_overrides or []):
        _set_dotted(res, k, v)

    return res


def validate_result_json(result, case_dict, out_dir):
    """Validate result.json against output_contract and exact filesystem paths. -> (ok, report)."""
    issues = []
    warnings = []
    # 1. Strict JSON serialization (allow_nan=False)
    try:
        json.dumps(clean_json(result), ensure_ascii=False, allow_nan=False)
    except Exception as ex:
        issues.append("JSON serialization failed: %s" % ex)

    # 2. case_id check
    expected_cid = (case_dict or {}).get("case_id") or (case_dict or {}).get("id")
    if expected_cid and result.get("case_id") != expected_cid:
        issues.append("case_id mismatch: expected %r got %r" % (expected_cid, result.get("case_id")))

    # 3. Required fields (unified dotted-path traversal + declared type check)
    req = extract_contract_requirements(case_dict)
    ftypes = req["field_types"]
    missing_fields = []
    type_errors = []
    for rf in req["required_fields"]:
        val = _get_dotted(result, rf)
        if val is _MISSING or val is None:
            missing_fields.append(rf)
        elif not _type_matches(val, ftypes.get(rf)):
            type_errors.append("%s expected %s got %s" % (rf, ftypes.get(rf), type(val).__name__))
    if missing_fields:
        issues.append("missing required contract fields: %s" % missing_fields)
    if type_errors:
        issues.append("contract field type mismatch: %s" % type_errors)

    # 4. Required files from output_contract (exact path match, no basename fallback)
    missing_req_files = []
    for ef in req["required_files"]:
        if os.path.basename(ef).lower() == "result.json":
            continue
        rp = _resolve_exact_output_file(ef, out_dir)
        if not rp or os.path.getsize(rp) <= 0:
            missing_req_files.append(ef)
    if missing_req_files:
        issues.append("missing required contract files: %s" % missing_req_files)

    # 5. All referenced files exist at exact path and size > 0
    refs = []
    _collect_file_refs(result, out_dir, refs)
    bad_refs = []
    verified_refs = 0
    for k, rp in refs:
        found = _resolve_exact_output_file(rp, out_dir)
        if not found:
            bad_refs.append("%s=%s (missing)" % (k, rp))
        elif os.path.getsize(found) <= 0:
            bad_refs.append("%s=%s (empty 0 bytes)" % (k, rp))
        else:
            verified_refs += 1
    if bad_refs:
        issues.append("invalid file references: %s" % bad_refs)

    ok = len(issues) == 0
    return ok, OrderedDict([
        ("ok", ok),
        ("required_fields", req["required_fields"]),
        ("missing_fields", missing_fields),
        ("missing_required_files", missing_req_files),
        ("verified_file_refs", verified_refs),
        ("issues", issues),
        ("warnings", warnings),
    ])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--case", help="path to case.json")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--result", help="path to result.json (default <out-dir>/result.json)")
    ap.add_argument("--set", dest="sets", action="append", default=[], help="override/add field: key=json_value")
    ap.add_argument("--lenient", action="store_true", help="return 0 even if contract issues exist")
    a = ap.parse_args(argv)

    cp = find_case_json(a.input_dir, a.case)
    case_dict = read_json(cp) if cp and os.path.isfile(cp) else {}
    res_path = a.result or os.path.join(a.out_dir, "result.json")

    if os.path.isfile(res_path):
        result = read_json(res_path)
        for k, v in parse_set_args(a.sets):
            _set_dotted(result, k, v)
    else:
        svgs = sorted(glob.glob(os.path.join(a.out_dir, "*.svg")), key=natural_key)
        figs = []
        for sp in svgs:
            stem = os.path.splitext(os.path.basename(sp))[0]
            pp = os.path.join(a.out_dir, stem + ".png")
            figs.append({"name": os.path.basename(sp), "svg": sp, "png": pp if os.path.isfile(pp) else None, "ok": True})
        vrp = os.path.join(a.out_dir, "reports", "verify_report.json")
        vrep = read_json(vrp) if os.path.isfile(vrp) else None
        result = build_result_json(
            case_dict, a.out_dir,
            figures_info=figs,
            style_config_path=os.path.join(a.out_dir, "style_config.json"),
            assets_map_path=os.path.join(a.out_dir, "assets_map_resolved.json"),
            verify_rep=vrep,
            set_overrides=parse_set_args(a.sets),
        )

    jdump(result, res_path)
    ok, vrep = validate_result_json(result, case_dict, a.out_dir)
    log("CONTRACT %s | required=%s verified_files=%d" % (
        "PASS" if ok else "FAIL", vrep["required_fields"], vrep["verified_file_refs"]))
    for w in vrep["warnings"]:
        log("  WARN:", w)
    for iss in vrep["issues"]:
        log("  FAIL:", iss)
    return 0 if (ok or a.lenient) else 1


if __name__ == "__main__":
    sys.exit(main())
