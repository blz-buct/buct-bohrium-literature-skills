#!/usr/bin/env python3
"""Assemble /app/output/result.json from the actual run artifacts.

Reads (all optional except --out-dir): case.json (case_id + output_contract),
consistency_report.json, change_log.json, asset_mapping.json,
style_spec.json, inventory.json. Lists the files really present in the
output directory. Never invents counts, scores or a PASS: status is
"complete" only when a consistency report exists and did not FAIL;
"partial" when figures exist but checks failed or are missing;
"failed" when no figure output exists. Contract fields named in
output_contract that this script cannot fill from artifacts are emitted
as null and listed under "unfilled_contract_fields" -- fill them by hand
from the case before finishing, do not leave silent gaps.

Usage:
  python3 scripts/assemble_result.py --out-dir /app/output \
      [--case /input/case.json] [--consistency consistency_report.json] \
      [--change-log change_log.json] [--mapping asset_mapping.json] \
      [--spec style_spec.json] [--inventory inventory.json] \
      [--limitation "..."]...
Stdlib only.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import list_files  # noqa: E402

FIGURE_EXTS = {".svg", ".png", ".jpg", ".jpeg", ".pdf", ".tif", ".tiff"}


def load_json(path):
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--case")
    ap.add_argument("--consistency")
    ap.add_argument("--change-log")
    ap.add_argument("--mapping")
    ap.add_argument("--spec")
    ap.add_argument("--inventory")
    ap.add_argument("--limitation", action="append", default=[])
    args = ap.parse_args()

    case = load_json(args.case) or {}
    case_id = (case.get("case_id") or case.get("id")
               or (case.get("case") or {}).get("case_id")
               or (case.get("case") or {}).get("id")
               or (case.get("meta") or {}).get("case_id"))
    contract = case.get("output_contract") or {}
    consistency = load_json(args.consistency)
    change_log = load_json(args.change_log)
    mapping = load_json(args.mapping)
    spec = load_json(args.spec)
    inventory = load_json(args.inventory)

    os.makedirs(args.out_dir, exist_ok=True)
    present = [os.path.relpath(p, args.out_dir)
               for p in list_files(args.out_dir)]
    if "result.json" not in present:
        present.append("result.json")  # this script is about to write it
    figures = [p for p in present
               if os.path.splitext(p)[1].lower() in FIGURE_EXTS]

    if not figures:
        status = "failed"
    elif consistency and consistency.get("verdict") in ("PASS", "WARN"):
        status = "complete"
    else:
        status = "partial"

    result = {
        "case_id": case_id,
        "status": status,
        "task": "figure-series-style-unification",
        "outputs": {"figures": sorted(figures),
                    "all_files": sorted(present)},
        "style_spec": ({"name": spec.get("name"),
                        "palette": spec.get("palette"),
                        "typography": spec.get("typography")}
                       if spec else None),
        "asset_mapping": mapping,
        "consistency": ({"verdict": consistency.get("verdict"),
                         "figures_checked":
                             consistency.get("figures_checked"),
                         "fails": consistency.get("fails"),
                         "warnings": consistency.get("warnings"),
                         "panel_label_sequence":
                             consistency.get("panel_label_sequence")}
                        if consistency else None),
        "changes": change_log,
        "input_inventory": ({"file_count": inventory.get("file_count"),
                             "roles": inventory.get("roles"),
                             "warnings": inventory.get("warnings")}
                            if inventory else None),
        "metrics": {
            "figures_delivered": len(figures),
            "figures_checked": (consistency.get("figures_checked")
                                if consistency else 0),
            "consistency_fails": (len(consistency.get("fails") or [])
                                  if consistency else None),
            "consistency_warnings": (len(consistency.get("warnings") or [])
                                     if consistency else None),
        },
        "limitations": args.limitation,
        "sources": ["case input (case.json/task.md) and the assets/"
                    "references it points to; no external data added"],
    }

    # Honor the case output_contract: ensure every required field exists.
    # Contract shapes seen in the wild: a plain list of field names; a dict
    # with required_fields/required/output_fields; a fields dict; a dict
    # whose keys are the fields; and/or required_outputs naming files.
    required, required_files = [], []
    if isinstance(contract, list):
        required = contract
    elif isinstance(contract, dict) and contract:
        for key in ("required_fields", "required", "output_fields",
                    "result_fields"):
            if isinstance(contract.get(key), list):
                required = contract[key]
                break
        if not required and isinstance(contract.get("fields"), dict):
            required = list(contract["fields"].keys())
        if not required and isinstance(contract.get("fields"), list):
            required = contract["fields"]
        for key in ("required_outputs", "required_files", "output_files",
                    "files"):
            if isinstance(contract.get(key), list):
                required_files = contract[key]
                break
        if not required and not required_files:
            required = [k for k in contract.keys()
                        if k not in ("description", "notes")]
    # Entries that look like file names are delivery checks, not fields.
    ident = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
    fields = []
    for entry in required or []:
        if isinstance(entry, str) and ident.match(entry):
            fields.append(entry)
        elif isinstance(entry, str):
            required_files.append(entry)
    # Synonym contract keys filled from the same real artifacts.
    synonyms = {
        "figures": result["outputs"]["figures"],
        "figure_files": result["outputs"]["figures"],
        "output_figures": result["outputs"]["figures"],
        "files": result["outputs"]["all_files"],
        "deliverables": result["outputs"]["all_files"],
        "style_config": result["style_spec"],
        "style_configuration": result["style_spec"],
        "mapping": result["asset_mapping"],
        "consistency_report": result["consistency"],
        "change_log": result["changes"],
        "inventory": result["input_inventory"],
    }
    unfilled = []
    for field in fields:
        if field not in result:
            if field in synonyms and synonyms[field] is not None:
                result[field] = synonyms[field]
            else:
                result[field] = None
                unfilled.append(field)
    if unfilled:
        result["unfilled_contract_fields"] = unfilled
        if status == "complete":
            result["status"] = "partial"
        print("WARN: contract fields left null (fill from case): %s"
              % ", ".join(unfilled))
    missing_files = [f for f in required_files
                     if isinstance(f, str)
                     and os.path.basename(f) not in
                     {os.path.basename(p) for p in present}
                     and f not in present]
    if missing_files:
        result["missing_contract_files"] = missing_files
        if result["status"] == "complete":
            result["status"] = "partial"
        print("WARN: contract files missing from output dir: %s"
              % ", ".join(missing_files))

    out_path = os.path.join(args.out_dir, "result.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("result.json -> %s  status=%s  figures=%d"
          % (out_path, result["status"], len(figures)))
    return 0 if figures else 1


if __name__ == "__main__":
    sys.exit(main())
