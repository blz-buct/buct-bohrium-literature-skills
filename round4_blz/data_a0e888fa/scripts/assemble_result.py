#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Assemble /app/output/result.json from the produced files and the evidence log.

Behaviour:
  * copies a produced file to a contract-declared path when the names differ;
  * describes every deliverable with size, sha256, format and row count;
  * reports the verification summary from work/check.json;
  * lists any declared contract field that could not be filled in
    `unfilled_contract_fields` instead of silently omitting it;
  * sets status=completed only when there are no unfilled required outputs and
    the checker reported no hard errors.
"""

import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

SUPPORTED_RESULT_FIELDS = {
    "case_id", "status", "outputs", "files", "evidence", "limitations", "quality",
    "verification", "report", "method", "reproduce", "notes", "summary", "generated_at",
    "unfilled_contract_fields", "scores",
}


def find_produced(output_dir, contract_path):
    """Map a contract path to an existing produced file."""
    basename = os.path.basename(contract_path)
    candidates = [
        os.path.join(output_dir, basename),
        os.path.join(output_dir, contract_path),
        os.path.join(output_dir, contract_path.lstrip("./\\")),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    stem = os.path.splitext(basename)[0]
    for name in sorted(os.listdir(output_dir)):
        if os.path.splitext(name)[0] == stem:
            return os.path.join(output_dir, name)
    return None


def describe(path, key=None, role=None):
    name = os.path.basename(path)
    info = {
        "key": key or os.path.splitext(name)[0],
        "path": name,
        "role": role,
        "bytes": os.path.getsize(path),
        "sha256": C.sha256_file(path),
        "format": os.path.splitext(name)[1].lstrip(".").lower() or "unknown",
        "exists": True,
    }
    if info["format"] == "csv":
        try:
            table = C.read_table(path)
            info["rows"] = len(table["rows"])
            info["columns"] = C.unique_headers(table["headers"])
        except Exception:  # noqa: BLE001
            info["rows"] = None
    elif info["format"] == "json":
        try:
            with open(path, encoding="utf-8") as fh:
                payload = json.load(fh)
            if isinstance(payload, dict):
                info["top_level_keys"] = sorted(payload.keys())[:20]
            elif isinstance(payload, list):
                info["records"] = len(payload)
        except Exception:  # noqa: BLE001
            info["parse_warning"] = "not valid JSON"
    elif info["format"] in ("md", "txt"):
        with open(path, encoding="utf-8", errors="replace") as fh:
            info["lines"] = sum(1 for _ in fh)
    return info


def main(argv=None):
    parser = argparse.ArgumentParser(description="Assemble result.json for the output contract.")
    parser.add_argument("--input", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)
    case, task_text, case_warnings = C.load_case(args.input)
    case_id = C.get_any(case, ["case_id", "caseId", "id", "案例编号", "案例id"]) or ""
    case_id = str(case_id) if case_id != "" else "unknown-case"
    contract, result_fields, raw_contract = C.parse_contract(case)

    limitations, unfilled, warnings = [], [], list(case_warnings)

    evidence = {}
    evidence_path = os.path.join(args.output, "evidence.json")
    if os.path.isfile(evidence_path):
        try:
            with open(evidence_path, encoding="utf-8") as fh:
                evidence = json.load(fh)
        except Exception as exc:  # noqa: BLE001
            warnings.append("evidence.json unreadable: %s" % exc)
    else:
        warnings.append("evidence.json missing - outputs are not reproducible")
    if isinstance(evidence, dict):
        limitations.extend(evidence.get("limitations", []) or [])
        warnings.extend(evidence.get("warnings", []) or [])

    check_summary = {}
    check_path = os.path.join(args.work, "check.json")
    if os.path.isfile(check_path):
        try:
            with open(check_path, encoding="utf-8") as fh:
                check_summary = json.load(fh)
        except Exception as exc:  # noqa: BLE001
            warnings.append("check.json unreadable: %s" % exc)
    else:
        warnings.append("check.json missing - run check.py before assembling for verification evidence")
    hard_errors = check_summary.get("errors", []) if isinstance(check_summary, dict) else []
    # check.py always warns that result.json is not assembled yet (it runs before
    # this script); that warning is resolved by the very act of writing result.json.
    check_warnings = [
        item for item in (check_summary.get("warnings", []) if isinstance(check_summary, dict) else [])
        if not (item.get("check") == "result_json" and "not assembled" in str(item.get("detail", "")))
    ]

    # ---- contract outputs ---------------------------------------------------
    outputs = []
    seen_names = set()
    for entry in contract:
        path = entry.get("path") if isinstance(entry, dict) else str(entry)
        if not path:
            continue
        name = os.path.basename(path)
        if name == "result.json" or name in seen_names:
            continue
        produced = find_produced(args.output, path)
        required = bool(entry.get("required", True)) if isinstance(entry, dict) else True
        if produced is None:
            unfilled.append({
                "field": "outputs.%s" % name,
                "reason": "contract declares this file but no producer wrote it",
                "required": required,
            })
            continue
        target = os.path.join(args.output, path)
        if os.path.abspath(produced) != os.path.abspath(target):
            if os.path.dirname(target):
                os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(produced, target)
        seen_names.add(name)
        outputs.append(describe(target, key=entry.get("key") if isinstance(entry, dict) else None,
                                role=entry.get("description") if isinstance(entry, dict) else None))
    # include produced files that the contract did not name explicitly
    for name in sorted(os.listdir(args.output)):
        if name == "result.json" or name in seen_names:
            continue
        path = os.path.join(args.output, name)
        if not os.path.isfile(path):
            continue
        if os.path.splitext(name)[1].lower() not in (".csv", ".json", ".md", ".txt"):
            continue
        outputs.append(describe(path, role="produced by the cleaning pipeline"))

    # ---- declared result fields --------------------------------------------
    declared_names = []
    if isinstance(result_fields, dict):
        declared_names = list(result_fields.keys())
    elif isinstance(result_fields, list):
        for item in result_fields:
            if isinstance(item, str):
                declared_names.append(item)
            elif isinstance(item, dict):
                name = C.get_any(item, ["name", "field", "key", "字段", "名称"])
                if name:
                    declared_names.append(str(name))

    values = {
        "case_id": case_id,
        "status": None,  # set below
        "outputs": outputs,
        "files": [item["path"] for item in outputs],
        "evidence": {
            "path": "evidence.json" if os.path.isfile(evidence_path) else None,
            "sha256": C.sha256_file(evidence_path) if os.path.isfile(evidence_path) else None,
            "steps": len(evidence.get("steps", [])) if isinstance(evidence, dict) else 0,
            "counts": evidence.get("counts", {}) if isinstance(evidence, dict) else {},
            "policy": evidence.get("policy", {}) if isinstance(evidence, dict) else {},
            "field_summary": evidence.get("field_summary", []) if isinstance(evidence, dict) else [],
            "quarantine": evidence.get("quarantine", {}) if isinstance(evidence, dict) else {},
        },
        "limitations": limitations + [
            "status semantics: completed only when every required output is present and the checker "
            "reported no hard error; partial means outputs exist but some contract field or check failed.",
        ],
        "quality": {
            "checks_passed": sum(1 for c in check_summary.get("checks", [])
                                 if c.get("status") == "pass") if isinstance(check_summary, dict) else 0,
            "warnings": check_warnings,
            "errors": hard_errors,
            "report": "check.json in the work directory",
        },
        "verification": None,
        "report": "report.md" if os.path.isfile(os.path.join(args.output, "report.md")) else None,
        "method": {
            "tool": "data-cleaning-skill",
            "version": "1.0",
            "principle": "no imputation; no silent row loss; every change logged with rule, "
                         "affected row count and before/after values",
            "scripts": ["explore.py", "clean.py", "check.py", "assemble_result.py"],
        },
        "reproduce": [
            "python scripts/explore.py --input /input --work /app/work --output /app/output",
            "python scripts/clean.py --input /input --work /app/work --output /app/output",
            "python scripts/check.py --input /input --work /app/work --output /app/output",
            "python scripts/assemble_result.py --input /input --work /app/work --output /app/output",
        ],
        "generated_at": C.now_iso(),
        "unfilled_contract_fields": unfilled,
    }
    values["verification"] = values["quality"]

    if declared_names:
        for name in declared_names:
            if name not in values:
                if name in SUPPORTED_RESULT_FIELDS:
                    values[name] = values.get(name)
                else:
                    values[name] = None
                    unfilled.append({"field": name, "reason": "declared result field has no producer",
                                     "required": True})
        for name in declared_names:
            if name not in values:
                unfilled.append({"field": name, "reason": "declared result field missing",
                                 "required": True})

    has_data = any(item["format"] == "csv" for item in outputs)
    hard_required_missing = [u for u in unfilled if u.get("required", True)]
    if not has_data:
        status = "failed"
    elif hard_errors or hard_required_missing:
        status = "partial"
    else:
        status = "completed"
    values["status"] = status
    if status != "completed":
        values["limitations"].append(
            "final status is %s: %d unfilled contract field(s), %d check error(s), %d warning(s)."
            % (status, len(unfilled), len(hard_errors), len(warnings)))

    result_path = os.path.join(args.output, "result.json")
    C.write_json(result_path, values)
    C.write_json(os.path.join(args.work, "assemble_manifest.json"), {
        "case_id": case_id,
        "status": status,
        "outputs": [{"path": item["path"], "bytes": item["bytes"], "sha256": item["sha256"]}
                    for item in outputs],
        "unfilled_contract_fields": unfilled,
        "warnings": warnings,
        "generated_at": values["generated_at"],
    })

    if not args.quiet:
        print("assemble: case=%s status=%s outputs=%d unfilled=%d" % (
            case_id, status, len(outputs), len(unfilled)))
        for item in outputs:
            print("  - %-22s %7d bytes  %s" % (item["path"], item["bytes"], item["format"]))
        for warning in warnings:
            print("  warning: %s" % warning)
    return 0 if has_data else 1


if __name__ == "__main__":
    sys.exit(main())
