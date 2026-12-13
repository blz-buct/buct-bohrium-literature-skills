"""Assemble /app/output/result.json from the actual delivered files.

The case's output_contract decides which top-level fields are mandatory.  The
assembler accepts either an explicit `required_fields` list or a contract
written as an object of field names, and maps common synonyms
(figures/figure_files, style_spec/style_config, asset_mapping/assets, ...)
onto what the pipeline actually produced.  Fields that cannot be filled are
reported in `unfilled_contract_fields`; declared files that are absent are
reported in `missing_contract_files`.

Usage:
    python assemble_result.py --case /input/case.json \
        --output /app/output [--style-spec style_spec.json] \
        [--asset-mapping asset_mapping.json] \
        [--consistency consistency_report.json] [--limitation "..."]
"""

import argparse
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

TEXT_EXT = {".svg", ".json", ".md", ".txt", ".csv", ".tsv", ".yaml", ".yml",
            ".html", ".css", ".py", ".sh"}


def _list_files(root, skip=("result.json",)):
    files = []
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.startswith("."):
                continue
            rel = common.relpath(os.path.join(base, name), root)
            if rel in skip:
                continue
            files.append(rel)
    return files


def _normalise_key(name):
    return "".join(ch if ch.isalnum() else "_" for ch in str(name).lower()).strip("_")


def load_contract(case):
    if not isinstance(case, dict):
        return {}, []
    contract = None
    for key in ("output_contract", "outputs_contract", "contract",
                "deliverables", "required_outputs"):
        if key in case:
            contract = case[key]
            break
    if contract is None:
        contract = {}
    required = []
    if isinstance(contract, list):
        required = [str(x) for x in contract]
        contract = {}
    elif isinstance(contract, dict):
        for key in ("required_fields", "required_outputs", "mandatory_fields",
                    "fields"):
            value = contract.get(key)
            if isinstance(value, list):
                required = [str(x) for x in value]
                break
        if not required:
            meta = {"schema_version", "version", "description", "notes",
                    "required_fields", "required_files", "files",
                    "output_dir", "format"}
            required = [str(k) for k in contract
                        if str(k).lower() not in meta
                        and not str(k).startswith("_")]
    return contract, required


def contract_files(contract):
    files = []
    if isinstance(contract, dict):
        for key in ("required_files", "files", "expected_files"):
            value = contract.get(key)
            if isinstance(value, list):
                files.extend(str(x) for x in value if isinstance(x, str))
    return files


def _marked_assets(path):
    """Count data-asset markers in one SVG, tolerating a malformed file."""
    counts = {}
    try:
        root = common.parse_svg(path).getroot()
    except Exception:
        return counts
    for el in common.iter_elements(root):
        if not isinstance(el.tag, str):
            continue
        token = el.get("data-asset")
        if token:
            counts[str(token)] = counts.get(str(token), 0) + 1
    return counts


def _declared_count(item, case):
    for key in ("count", "expected_count", "required_count", "quantity",
                "min_count"):
        value = item.get(key)
        if isinstance(value, int):
            return value
    if isinstance(case, dict):
        counts = case.get("asset_counts")
        if isinstance(counts, dict):
            for key in (item.get("id"), item.get("name"), item.get("asset")):
                if key in counts and isinstance(counts[key], int):
                    return counts[key]
    return None


def build_asset_mapping(case, supplied_path, figures, output_dir):
    if supplied_path and os.path.isfile(supplied_path):
        mapping = common.read_json(supplied_path)
        if not isinstance(mapping, dict):
            mapping = {"items": mapping}
        source = os.path.abspath(supplied_path)
    else:
        mapping = None
        source = "case.json" if isinstance(case, dict) else None
        if isinstance(case, dict):
            for key in ("asset_mapping", "asset_mapping_spec", "assets"):
                value = case.get(key)
                if isinstance(value, (dict, list)):
                    mapping = value if isinstance(value, dict) else {
                        "items": value}
                    break
        if mapping is None:
            mapping = {
                "schema_version": "1.0",
                "items": [],
                "note": "The case did not declare an asset mapping and none "
                        "was supplied; no assets were copied. List required "
                        "objects/assets here before regenerating.",
            }
    out = dict(mapping)
    out.setdefault("schema_version", "1.0")
    if source:
        out.setdefault("source", source)
    actual = {}
    found_in = {}
    for rel in figures:
        for name, count in _marked_assets(os.path.join(output_dir, rel)).items():
            actual[name] = actual.get(name, 0) + count
            found_in.setdefault(name, []).append(rel)
    adjusted = []
    for item in out.get("items") or []:
        if isinstance(item, str):
            item = {"id": item, "name": item, "path": item}
        if not isinstance(item, dict):
            adjusted.append(item)
            continue
        item = dict(item)
        name = item.get("id") or item.get("name") or item.get("asset")
        if name is not None:
            name = str(name)
            item.setdefault("id", name)
            wanted = _declared_count(item, case)
            got = actual.get(name, 0)
            if wanted is not None:
                item["count"] = wanted
            item["actual_count"] = got
            item["found_in"] = found_in.get(name, [])
            if got == 0:
                item["status"] = "MISSING" if item.get("required") or wanted else "UNUSED"
            elif wanted is not None and got < wanted:
                item["status"] = "PARTIAL"
            else:
                item["status"] = "USED"
        adjusted.append(item)
    out["items"] = adjusted
    if isinstance(case, dict):
        counts = case.get("asset_counts")
        if isinstance(counts, dict):
            out["declared_counts"] = dict(counts)
        objects = case.get("objects")
        if isinstance(objects, list):
            out["objects"] = objects
    out["figures"] = list(figures)
    return out


def resolve_field(name, context):
    raw = str(name)
    key = _normalise_key(raw)
    if key in context:
        return context[key], key
    aliases = {
        "case": "case_id", "caseid": "case_id", "id": "case_id",
        "status": "status",
        "outputs": "outputs", "output": "outputs", "files": "outputs",
        "figures": "figures", "figure": "figures",
        "figure_files": "figures", "figurefiles": "figures",
        "source_figures": "figures", "svg": "figure_files",
        "figure_list": "figures",
        "style": "style_spec", "styles": "style_spec",
        "style_spec": "style_spec", "stylespec": "style_spec",
        "style_config": "style_spec", "styleconfig": "style_spec",
        "style_guide": "style_spec",
        "asset_mapping": "asset_mapping", "assetmapping": "asset_mapping",
        "asset_map": "asset_mapping", "assets": "asset_mapping",
        "consistency": "consistency", "consistency_report": "consistency",
        "audit": "consistency", "verification": "consistency",
        "limitations": "limitations", "limitation": "limitations",
        "unfilled_contract_fields": "unfilled_contract_fields",
        "missing_contract_files": "missing_contract_files",
        "previews": "previews", "preview": "previews", "png": "previews",
        "summary": "summary",
    }
    if key in aliases:
        mapped = aliases[key]
        return context.get(mapped), mapped
    for token, mapped in (("case", "case_id"), ("figure", "figures"),
                          ("style", "style_spec"), ("asset", "asset_mapping"),
                          ("consisten", "consistency"), ("audit", "consistency"),
                          ("limit", "limitations"), ("preview", "previews"),
                          ("output", "outputs")):
        if token in key:
            return context.get(mapped), mapped
    return None, None


def guess_limits(case, output_dir, consistency, change_log):
    limitations = []
    if not shutil.which("rsvg-convert") and not shutil.which("inkscape"):
        try:
            import cairosvg  # noqa: F401
            has_cairo = True
        except Exception:
            has_cairo = False
        if not has_cairo:
            limitations.append(
                "No SVG renderer (cairosvg, rsvg-convert, inkscape) is "
                "available in this environment, so PNG previews were not "
                "generated. The editable SVGs are the delivered figures; no "
                "PNG was fabricated or renamed.")
    if consistency is None:
        limitations.append("consistency_report.json was not found; the "
                           "figures were not audited by this assembler.")
    elif consistency.get("status") not in ("PASS",):
        limitations.append("consistency audit status is %s; see "
                           "consistency_report.md for the failing items."
                           % consistency.get("status"))
    if change_log is None:
        limitations.append("change_log.json was not found; content-fidelity "
                           "fingerprints are not available.")
    if isinstance(case, dict):
        notes = case.get("limitations")
        if isinstance(notes, list):
            limitations.extend(str(n) for n in notes if isinstance(n, str))
    return limitations


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Assemble result.json for a figure-series delivery.")
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--style-spec", default=None)
    parser.add_argument("--asset-mapping", default=None)
    parser.add_argument("--consistency", default=None)
    parser.add_argument("--change-log", default=None)
    parser.add_argument("--limitation", action="append", default=[])
    parser.add_argument("--result", default=None)
    args = parser.parse_args(argv)

    output_dir = os.path.abspath(args.output)
    common.ensure_dir(output_dir)
    if not os.path.isfile(args.case):
        common.eprint("ERROR: case.json not found: %s" % args.case)
        return 2
    try:
        case = common.read_json(args.case)
    except Exception as exc:
        common.eprint("ERROR: cannot read case.json: %s" % exc)
        return 2

    def find(name, explicit):
        if explicit and os.path.isfile(explicit):
            return os.path.abspath(explicit)
        candidate = os.path.join(output_dir, name)
        return candidate if os.path.isfile(candidate) else None

    style_path = find("style_spec.json", args.style_spec)
    consistency_path = find("consistency_report.json", args.consistency)
    change_log_path = find("change_log.json", args.change_log)
    asset_path = find("asset_mapping.json", args.asset_mapping)

    spec = None
    if style_path:
        try:
            import style_tokens as st
            spec = st.normalize_style_spec(common.read_json(style_path))
        except Exception as exc:
            print("WARN: style spec could not be read: %s" % exc)
    consistency = None
    if consistency_path:
        try:
            consistency = common.read_json(consistency_path)
        except Exception as exc:
            print("WARN: consistency report could not be read: %s" % exc)
    change_log = None
    if change_log_path:
        try:
            change_log = common.read_json(change_log_path)
        except Exception as exc:
            print("WARN: change log could not be read: %s" % exc)

    all_files = _list_files(output_dir)
    figures = sorted(f for f in all_files if f.lower().endswith(".svg"))
    previews = sorted(f for f in all_files if f.lower().endswith((".png",
                                                                  ".webp")))
    case_id = None
    if isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id") or \
            case.get("caseId")
    case_id = case_id or os.path.splitext(os.path.basename(args.case))[0]

    # Publish reusable config next to the figures.
    if spec is not None:
        published_spec = os.path.join(output_dir, "style_spec.json")
        if style_path and os.path.abspath(style_path) != published_spec:
            common.write_json(published_spec, spec)
        elif not style_path:
            common.write_json(published_spec, spec)
        all_files = _list_files(output_dir)
        figures = sorted(f for f in all_files if f.lower().endswith(".svg"))

    asset_mapping = build_asset_mapping(case, asset_path, figures, output_dir)
    published_mapping = os.path.join(output_dir, "asset_mapping.json")
    common.write_json(published_mapping, asset_mapping)
    all_files = _list_files(output_dir)
    figures = sorted(f for f in all_files if f.lower().endswith(".svg"))
    previews = sorted(f for f in all_files if f.lower().endswith((".png",
                                                                  ".webp")))

    limitations = guess_limits(case, output_dir, consistency, change_log)
    if spec is None:
        limitations.append("No style_spec.json was found in the output; the "
                           "reusable style configuration is missing.")
    if not asset_mapping.get("items"):
        limitations.append("asset_mapping.items is empty; object/asset "
                           "correspondence is not machine-readable. Fill it "
                           "in before regenerating.")
    limitations.extend(args.limitation)
    # preserve order, drop duplicates
    seen = set()
    unique_limitations = []
    for item in limitations:
        if item not in seen:
            seen.add(item)
            unique_limitations.append(item)
    limitations = unique_limitations

    consistency_summary = {
        "status": (consistency or {}).get("status", "NOT_RUN"),
        "report": "consistency_report.json" if consistency else None,
        "errors": ((consistency or {}).get("summary") or {}).get("errors"),
        "warnings": ((consistency or {}).get("summary") or {}).get("warnings"),
    }
    change_summary = {
        "figures": ((change_log or {}).get("summary") or {}).get("figures"),
        "changes": ((change_log or {}).get("summary") or {}).get("changes"),
        "report": "change_log.json" if change_log else None,
    }

    contract, required = load_contract(case)
    declared_files = contract_files(contract)
    missing_files = [f for f in declared_files
                     if not os.path.isfile(os.path.join(output_dir, f))]

    outputs = [f for f in all_files if f != "result.json"]
    consistency_value = consistency if consistency is not None else {
        "status": consistency_summary["status"],
        "summary": {},
    }
    context = {
        "case_id": case_id,
        "status": None,
        "outputs": outputs,
        "figure_files": figures,
        "figures": figures,
        "previews": previews,
        "style_spec": spec,
        "style_config": spec,
        "asset_mapping": asset_mapping,
        "consistency": consistency_value,
        "limitations": limitations,
        "unfilled_contract_fields": [],
        "missing_contract_files": missing_files,
        "summary": {
            "figures": len(figures),
            "previews": len(previews),
            "style_spec": bool(spec),
            "asset_mapping": bool(asset_mapping),
            "consistency": consistency_summary["status"],
        },
        "change_log": change_summary,
    }

    unfilled = []
    filled = {}
    status_names = []
    for name in required:
        value, mapped = resolve_field(name, context)
        if mapped == "status":
            status_names.append(name)
            continue
        if value is None or value == []:
            unfilled.append(name)
            filled[name] = None
        else:
            # keep the original contract key, but normalise field contents
            filled[name] = value
    context["unfilled_contract_fields"] = unfilled

    complete = (not unfilled and not missing_files and
                consistency_summary["status"] == "PASS" and len(figures) > 0)
    if not figures:
        status = "failed"
    elif complete:
        status = "complete"
    else:
        status = "partial"
    context["status"] = status
    for name in status_names:
        filled[name] = status

    if consistency_summary["status"] == "FAIL":
        limitations.append("The consistency audit failed; fix the reported "
                           "issues and re-run before submitting.")
        context["limitations"] = limitations

    result = {
        "schema_version": "1.0",
        "case_id": case_id,
        "status": status,
        "status_detail": {
            "figures": len(figures),
            "previews": len(previews),
            "consistency": consistency_summary["status"],
            "unfilled_fields": len(unfilled),
            "missing_files": len(missing_files),
        },
        "outputs": outputs,
        "outputs_detail": {
            "figures": figures,
            "previews": previews,
            "style_config": "style_spec.json" if spec else None,
            "asset_mapping": "asset_mapping.json",
            "consistency_report": "consistency_report.json"
            if consistency else None,
            "change_log": "change_log.json" if change_log else None,
        },
        "figures": figures,
        "style_spec": spec,
        "style_config": spec,
        "asset_mapping": asset_mapping,
        "consistency": consistency_value,
        "consistency_summary": consistency_summary,
        "consistency_report": consistency,
        "change_log": change_summary,
        "limitations": limitations,
        "unfilled_contract_fields": unfilled,
        "missing_contract_files": missing_files,
        "contract": {
            "path": os.path.abspath(args.case),
            "required_fields": required,
            "filled_fields": filled,
            "declared_files": declared_files,
        },
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"),
    }
    result_path = args.result or os.path.join(output_dir, "result.json")
    common.write_json(result_path, result)
    print("wrote %s: status=%s, %d figure(s), %d preview(s), %d required "
          "field(s), %d unfilled, %d missing file(s)"
          % (result_path, status, len(figures), len(previews), len(required),
             len(unfilled), len(missing_files)))
    if unfilled:
        print("  unfilled: %s" % ", ".join(unfilled))
    if missing_files:
        print("  missing: %s" % ", ".join(missing_files))
    return 0 if status != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
