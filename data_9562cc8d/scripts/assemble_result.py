#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Assemble the platform deliverable ``result.json`` from the run products.

The assembler never invents content. It copies the text artifacts into
``<output>/artifacts/``, records hashes and row counts, folds the independent
audit in, and reports every field the case contract asked for that could not be
produced (status ``partial``) or every check that failed (status ``failed``).

Exit codes: 0 = complete, 3 = partial (contract field missing),
4 = failed (audit missing/failed or figure absent), 2 = usage error.
"""

from __future__ import annotations

import argparse
import platform as py_platform
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

DEFAULT_REQUIRED = ["case_id", "status", "summary", "figure", "artifacts",
                    "evidence", "uncertainties", "changes"]

# deliverables copied into <output>/artifacts/ ; (source, kind, media type, note)
ARTIFACTS = [
    ("figure.svg", "figure", "image/svg+xml",
     "editable vector figure; live <text>, hex fills, one mark per observation"),
    ("figure.json", "figure_manifest", "application/json",
     "chart type, encodings, axis mapping, per-mark source values, statistics"),
    ("analysis_data.csv", "data", "text/csv",
     "analysis table after explicit cleaning rules (one row per observation)"),
    ("cleaning_log.json", "provenance", "application/json",
     "cleaning rules, row counts and the row ids kept"),
    ("profile.json", "provenance", "application/json",
     "input profile: types, units, missingness, duplicates, outliers, warnings"),
    ("check_report.json", "quality", "application/json",
     "independent audit: every mark re-derived from analysis_data.csv"),
]


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="assemble_result.py",
        description="Copy the run products into the output directory and write "
                    "result.json with the contract fields, evidence, uncertainties "
                    "and honest status.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="exit 0 = complete, 3 = partial, 4 = failed, 2 = usage error")
    p.add_argument("--case", required=True, help="case.json of the run")
    p.add_argument("--work", default="work", help="directory with run products")
    p.add_argument("--output", default="output",
                   help="delivery directory (result.json + artifacts/)")
    p.add_argument("--required", default=None,
                   help="comma-separated override of the required result fields")
    p.add_argument("--summary", default=None, help="one-paragraph result summary")
    p.add_argument("--quiet", action="store_true", help="only print the verdict")
    return p.parse_args(argv)


def contract_required(case: Dict[str, Any]) -> List[str]:
    for key in ("output_contract", "result_contract", "contract"):
        block = case.get(key)
        if isinstance(block, dict):
            fields = block.get("required_fields") or block.get("required")
            if isinstance(fields, list) and fields:
                return [str(f) for f in fields]
    return list(DEFAULT_REQUIRED)


def rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def figure_summary(manifest: Dict[str, Any], case: Dict[str, Any]) -> str:
    title = manifest.get("title") or case.get("title") or "figure"
    chart = manifest.get("chart")
    n = ((manifest.get("source") or {}).get("n_rows_used")
         or len(manifest.get("points") or []))
    width = manifest.get("width_mm")
    parts = [f"{title}: {chart} figure, {n} observations, {width} mm wide"]
    stats = (manifest.get("stats") or {}).get("fit") or {}
    if stats:
        first = next(iter(stats.values()))
        parts.append(f"OLS y = {first.get('slope'):.4g}x + {first.get('intercept'):.4g}, "
                     f"R²={first.get('r2'):.3f} (recomputed by the audit)")
    return "; ".join(parts)


def build_uncertainties(manifest: Dict[str, Any], profile: Dict[str, Any],
                        cleaning: Dict[str, Any], case: Dict[str, Any],
                        checks: Dict[str, Any]) -> List[str]:
    items: List[str] = []
    for key in manifest.get("units_unspecified") or []:
        items.append(f"{key} has no physical unit in the input; the axis is labelled "
                     f"'(unit not specified)' rather than inventing one.")
    for warning in profile.get("warnings") or []:
        items.append(f"input check: {warning}")
    policy = cleaning.get("policy") or {}
    if policy.get("outliers") == "flag":
        items.append("Outliers are flagged with the Tukey 1.5×IQR rule but retained "
                     "in the figure; dropping them would change the visible spread.")
    for fit in ((manifest.get("stats") or {}).get("fit") or {}).values():
        if int(fit.get("n") or 0) < 5:
            items.append(f"Series with n={fit.get('n')} is shown but its line fit is "
                         f"only indicative (small n).")
    if not (case.get("figure") or {}).get("intent"):
        items.append("The analysis intent was inferred from the task text, not pinned "
                     "by the case; the chart choice is recorded in profile.json.")
    if checks.get("n_failed"):
        items.extend(str(x) for x in checks.get("failures") or [])
    # de-duplicate, keep order
    seen, out = set(), []
    for x in items:
        x = " ".join(str(x).split())
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def build_changes(cleaning: Dict[str, Any]) -> List[Dict[str, Any]]:
    changes = []
    for rule in cleaning.get("rules") or []:
        if rule.get("id") == "R0-input":
            continue
        changes.append({"rule_id": rule.get("id"), "rule": rule.get("rule"),
                        "action": rule.get("action"),
                        "rows_affected": rule.get("rows_affected"),
                        "detail": rule.get("detail")})
    changes.append({"rule_id": "policy", "rule": "no cell value was edited; only "
                    "rows were kept, flagged or dropped as recorded", "action": "policy",
                    "rows_affected": 0, "detail": cleaning.get("policy")})
    return changes


def resolve_field(name: str, result: Dict[str, Any]) -> Any:
    if name in result:
        return result[name]
    aliases = {
        "figure_svg": result.get("figure"),
        "svg": result.get("figure"),
        "chart": (result.get("figure") or {}).get("chart"),
        "title": (result.get("figure") or {}).get("title"),
        "caption": (result.get("figure") or {}).get("caption"),
        "code": (result.get("evidence") or {}).get("reproduce"),
        "statistics": (result.get("evidence") or {}).get("statistics"),
        "data_summary": (result.get("evidence") or {}).get("data"),
        "quality": (result.get("evidence") or {}).get("quality_checks"),
        "logs": (result.get("evidence") or {}).get("quality_checks"),
        "uncertainty": result.get("uncertainties"),
        "limitations": result.get("uncertainties"),
        "change_records": result.get("changes"),
        "outputs": result.get("artifacts"),
    }
    return aliases.get(name)


def main(argv: Optional[Sequence[str]] = None) -> int:
    C.setup_stdout()
    args = parse_args(argv)
    case_path = Path(args.case).resolve()
    if not case_path.is_file():
        raise C.SkillError(f"case file not found: {case_path}")
    case, _ = C.load_case(case_path)
    work = Path(args.work).resolve()
    if not work.is_dir():
        raise C.SkillError(f"work directory not found: {work}")
    output = C.ensure_dir(Path(args.output).resolve())

    figure_path = work / "figure.svg"
    manifest_path = work / "figure.json"
    check_path = work / "check_report.json"
    if not a_file(manifest_path):
        raise C.SkillError(f"figure manifest not found: {manifest_path} (run plot.py first)")
    manifest = C.read_json(manifest_path)
    checks = C.read_json(check_path) if a_file(check_path) else {}
    profile = C.read_json(work / "profile.json") if a_file(work / "profile.json") else {}
    cleaning = (C.read_json(work / "cleaning_log.json")
                if a_file(work / "cleaning_log.json") else {})

    artifact_dir = C.ensure_dir(output / "artifacts")
    artifacts: List[Dict[str, Any]] = []
    for name, kind, media, note in ARTIFACTS:
        src = work / name
        if not a_file(src):
            continue
        dst = artifact_dir / name
        # byte-exact copy: a text-mode round trip on Windows would rewrite \n
        # as \r\n and silently break the hash recorded in figure.json
        shutil.copyfile(src, dst)
        artifacts.append({
            "path": rel(dst, output), "kind": kind, "media_type": media,
            "description": note, "bytes": dst.stat().st_size,
            "sha256": C.sha256_file(dst),
        })

    src_block = manifest.get("source") or {}
    status = "complete"
    notes: List[str] = []
    if not a_file(figure_path) or not checks:
        status = "failed"
        notes.append("figure.svg or check_report.json is missing; the package cannot "
                     "claim a verified figure.")
    elif not checks.get("ok"):
        status = "failed"
        notes.append("the independent audit failed; see artifacts/check_report.json")

    contract = (case.get("output_contract") if isinstance(case.get("output_contract"), dict)
                else {})
    required = ([args.required.replace(" ", "").split(",")]
                if args.required else contract_required(case))
    required = [f for f in required if f]

    fit_stats = (manifest.get("stats") or {}).get("fit") or {}
    evidence = {
        "data": {
            "source_path": src_block.get("data_path"),
            "data_sha256": src_block.get("data_sha256"),
            "n_rows_in": (cleaning.get("summary") or {}).get("n_rows_in"),
            "n_rows_used": src_block.get("n_rows_used"),
            "analysis_data_path": "artifacts/analysis_data.csv",
            "analysis_data_sha256": src_block.get("analysis_data_sha256"),
        },
        "cleaning": {
            "path": "artifacts/cleaning_log.json",
            "policy": cleaning.get("policy"),
            "summary": cleaning.get("summary"),
            "rules": [{"id": r.get("id"), "rule": r.get("rule"),
                       "action": r.get("action"),
                       "rows_affected": r.get("rows_affected")}
                      for r in cleaning.get("rules") or []],
        },
        "statistics": {
            "fit": fit_stats,
            "definition": "ordinary least squares per series; p is the two-sided "
                          "Student-t test of slope != 0; R² is the coefficient of "
                          "determination; all recomputed by check_figure.py",
        },
        "quality_checks": {
            "script": "scripts/check_figure.py",
            "ok": bool(checks.get("ok")),
            "n_checks": checks.get("n_checks"),
            "n_failed": checks.get("n_failed"),
            "failures": checks.get("failures") or [],
            "report": "artifacts/check_report.json",
        },
        "reproduce": [
            "python scripts/explore_data.py --case <case.json> --out <work>",
            "python scripts/plot.py --case <case.json> --work <work>",
            "python scripts/check_figure.py --case <case.json> --work <work>",
            "python scripts/assemble_result.py --case <case.json> --work <work> "
            "--output <out>",
        ],
        "environment": {
            "python": py_platform.python_version(),
            "implementation": py_platform.python_implementation(),
            "platform": py_platform.platform(),
        },
        "versions": {"skill": C.VERSION, "result_schema": "1.0",
                     "figure_manifest": manifest.get("skill")},
    }
    uncertainties = build_uncertainties(manifest, profile, cleaning, case, checks)

    title = manifest.get("title") or case.get("title") or "Research figure"
    summary = args.summary or figure_summary(manifest, case)
    result: Dict[str, Any] = {
        "skill": {"name": C.SKILL_NAME, "version": C.VERSION,
                  "manifest": "SKILL.md"},
        "case_id": case.get("case_id") or manifest.get("case_id"),
        "status": status,
        "summary": summary,
        "figure": {
            "path": "artifacts/figure.svg",
            "format": "svg",
            "chart": manifest.get("chart"),
            "title": title,
            "caption": manifest.get("caption") or manifest.get("subtitle"),
            "width_mm": manifest.get("width_mm"),
            "height_mm": manifest.get("height_mm"),
            "sha256": manifest.get("svg", {}).get("sha256"),
            "n_points": len(manifest.get("points") or []),
            "n_bars": len(manifest.get("bars") or []),
            "n_boxes": len(manifest.get("boxes") or []),
            "n_bins": len(manifest.get("bins") or []),
            "n_cells": len(manifest.get("cells") or []),
            "manifest": "artifacts/figure.json",
            "units_unspecified": manifest.get("units_unspecified") or [],
        },
        "artifacts": artifacts,
        "evidence": evidence,
        "uncertainties": uncertainties,
        "changes": build_changes(cleaning),
        "contract": {
            "required_fields": required,
            "fields_present": [],
            "fields_missing": [],
            "status": "satisfied",
        },
    }

    # satisfy / honestly report every contract field
    for name in required:
        value = resolve_field(name, result)
        if value is None or value == [] or value == "":
            result["contract"]["fields_missing"].append(name)
            result[name] = None
        else:
            result["contract"]["fields_present"].append(name)
            result[name] = value
    if result["contract"]["fields_missing"] and status == "complete":
        status = result["status"] = "partial"
        result["contract"]["status"] = "partial"
        notes.append("contract fields that could not be produced: "
                     + ", ".join(result["contract"]["fields_missing"]))
    if contract.get("format"):
        result["contract"]["format"] = contract.get("format")
    result["notes"] = notes

    out_path = output / "result.json"
    C.write_json(out_path, result)
    if not args.quiet:
        print(f"[assemble] status={status} case={result['case_id']} "
              f"artifacts={len(artifacts)}")
        print(f"[assemble] figure: {result['figure']['path']} "
              f"({C.sha256_file(figure_path)[:16] if a_file(figure_path) else 'missing'})")
        print(f"[assemble] contract: {result['contract']['status']} "
              f"present={result['contract']['fields_present']} "
              f"missing={result['contract']['fields_missing']}")
        print(f"[assemble] result: {out_path}")
        for note in notes:
            print(f"[assemble] note: {note}")
    if status == "failed":
        print("[assemble] FAILED: " + "; ".join(notes or ["audit failed"]),
              file=sys.stderr)
        return 4
    if status == "partial":
        print("[assemble] PARTIAL: " + "; ".join(result["contract"]["fields_missing"]),
              file=sys.stderr)
        return 3
    print(f"[assemble] wrote {out_path} ({out_path.stat().st_size} bytes)")
    return 0


def a_file(p: Path) -> bool:
    return p.is_file()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except C.SkillError as exc:
        print(f"[assemble] error: {exc}", file=sys.stderr)
        sys.exit(2)
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[assemble] unexpected failure: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        sys.exit(4)
