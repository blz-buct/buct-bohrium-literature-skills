#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 4 - assemble: package the analysis into the platform's result.json.

Inputs : --output DIR with analysis.json, evidence.json, figure_spec.json,
         cleaned.csv, report.md, figure.svg, quality.json
         --work DIR with explore.json
Outputs: <output>/result.json and <output>/manifest.json

The result follows the output_contract declared by /input/case.json (or the
canonical field set when no contract is declared).  Every claim keeps the id of
the evidence step that produced it, so a reviewer can walk from a sentence back
to the recomputation.  Nothing is invented here: missing pieces are recorded in
``contract.unfilled_fields`` and the status drops to ``partial``/``failed``
instead of being filled with a guess.

Exit codes: 0 completed, 1 failed or partial without --allow-partial, 2 bad args.
"""

from __future__ import annotations

import argparse
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

CANONICAL_FIELDS = ["case_id", "status", "summary", "results", "statistics",
                    "cleaning", "evidence", "figure", "report", "uncertainties",
                    "method", "reproduce", "quality"]

REPRO_COMMANDS = [
    "python scripts/explore_data.py --input /input --work /app/work --output /app/output",
    "python scripts/analyze.py --input /input --work /app/work --output /app/output",
    "python scripts/check_analysis.py --input /input --work /app/work --output /app/output",
    "python scripts/assemble_result.py --input /input --work /app/work --output /app/output",
]


def build_parser():
    parser = argparse.ArgumentParser(
        prog="assemble_result.py",
        description="Assemble result.json for the case contract and write a manifest of every artifact.",
        epilog="Exit codes: 0 completed, 1 failed/partial (unless --allow-partial), 2 bad arguments.",
    )
    parser.add_argument("--input", default="/input", help="directory with case.json and task.md")
    parser.add_argument("--work", default="/app/work", help="scratch directory with explore.json")
    parser.add_argument("--output", default="/app/output", help="deliverable directory")
    parser.add_argument("--allow-partial", action="store_true",
                        help="exit 0 even when the result is partial (failures still exit 1)")
    parser.add_argument("--allow-failed", action="store_true",
                        help="exit 0 even when the result is failed (for CI smoke tests)")
    parser.add_argument("--quiet", action="store_true", help="only print the summary line")
    return parser


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def primary_description(inference, selection):
    name = (selection.get("value") or {}).get("name") or "the outcome"
    if not inference or not inference.get("ok"):
        return {
            "available": False,
            "reason": (inference or {}).get("error") or "no inferential test was run",
            "outcome": name,
        }
    groups = list(inference.get("groups") or [])
    return {
        "available": True,
        "test": inference.get("test"),
        "test_label": {
            "welch_t": "Welch two-sample t-test",
            "anova_oneway": "one-way ANOVA",
            "pearson_r": "Pearson correlation",
            "spearman_rho": "Spearman rank correlation",
            "chi_square": "chi-square test of independence",
            "none": "none",
        }.get(inference.get("test"), inference.get("test")),
        "outcome": name,
        "unit": inference.get("unit", ""),
        "groups": groups,
        "group_sizes": inference.get("group_sizes") or [],
        "means": {groups[index]: inference.get("mean_%s" % ("a" if index == 0 else "b"))
                  for index in range(min(2, len(groups)))},
        "statistic_name": inference.get("statistic_name"),
        "statistic": inference.get("statistic"),
        "df": inference.get("df"),
        "p_value": inference.get("p_value"),
        "alpha": inference.get("alpha", 0.05),
        "mean_difference": inference.get("mean_difference"),
        "ci95_difference": inference.get("ci95_difference"),
        "effect_size": inference.get("effect_size"),
        "significant": (inference.get("p_value") is not None
                        and inference.get("p_value") < (inference.get("alpha") or 0.05)),
        "decision": inference.get("decision"),
        "direction": ("higher" if (inference.get("mean_a") or 0) > (inference.get("mean_b") or 0)
                      else "lower"),
        "assumptions": inference.get("assumptions"),
        "variance_test": inference.get("variance_test"),
    }


def build_summary(analysis, selection):
    inference = analysis.get("inference") or {}
    counts = (analysis.get("cleaning") or {}).get("counts") or {}
    name = (selection.get("value") or {}).get("name") or "the outcome"
    unit = (selection.get("value") or {}).get("unit", "")
    parts = []
    if inference.get("ok"):
        groups = inference.get("groups") or []
        alpha = inference.get("alpha", 0.05)
        significant = inference.get("p_value") is not None and inference["p_value"] < alpha
        if len(groups) == 2:
            parts.append("%s 两组均值分别为 %s 与 %s %s（n = %s 与 %s）"
                         % (name, C.fmt_value(inference.get("mean_a")), C.fmt_value(inference.get("mean_b")),
                            unit, inference.get("n_a"), inference.get("n_b")))
            parts.append("%s 检验 %s = %s，df = %s，p = %s"
                         % ({"welch_t": "Welch"}.get(inference.get("test"), inference.get("test")),
                            inference.get("statistic_name"), C.fmt_value(inference.get("statistic")),
                            C.fmt_value(inference.get("df")), C.fmt_p(inference["p_value"])))
            if significant:
                higher = groups[0] if (inference.get("mean_a") or 0) > (inference.get("mean_b") or 0) else groups[1]
                delta = abs(inference.get("mean_difference") or 0)
                ci = inference.get("ci95_difference") or [None, None]
                parts.append("在 α = %s 下差异具有统计学意义，%s 比另一组高 %s %s（95%% CI [%s, %s]）"
                             % (alpha, higher, C.fmt_value(delta), unit,
                                C.fmt_value(ci[0]), C.fmt_value(ci[1])))
            else:
                parts.append("在 α = %s 下未发现统计学显著差异" % alpha)
            effect = inference.get("effect_size") or {}
            if effect:
                parts.append("效应量 %s = %s（%s）" % (effect.get("name"), C.fmt_value(effect.get("value")),
                                                     effect.get("magnitude", "unknown")))
        else:
            parts.append("%s 的 %s 检验 %s = %s，p = %s"
                         % (name, inference.get("test"), inference.get("statistic_name"),
                            C.fmt_value(inference.get("statistic")), C.fmt_p(inference.get("p_value"))))
    else:
        descriptives = analysis.get("descriptives") or []
        if descriptives:
            parts.append("未运行推断检验，仅报告 %s 的描述统计" % name)
        else:
            parts.append("分析未产生可报告的统计结果")
    if counts:
        parts.append("数据清洗：载入 %s 行，去重 %s 行、缺失/哨兵 %s 行、超范围 %s 行后，%s 行进入分析"
                     % (counts.get("rows_loaded"), counts.get("duplicates_removed"),
                        counts.get("excluded_missing"), counts.get("excluded_out_of_range"),
                        counts.get("rows_analyzed")))
    parts.append("所有数字均可由 cleaned.csv 复算，步骤见 evidence.steps")
    return "；".join(parts) + "。"


def read_optional(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    payload = C.read_json(path)
    return default if payload is None else payload


def artifact_entry(path, root):
    return {"path": os.path.relpath(path, root).replace("\\", "/"),
            "bytes": C.file_bytes(path), "sha256": C.sha256_file(path)}


def assemble(input_dir, work_dir, output_dir, allow_partial=False, allow_failed=False, quiet=False):
    case, task_text, case_warnings = C.load_case(input_dir)
    analysis = read_optional(os.path.join(output_dir, "analysis.json"))
    evidence = read_optional(os.path.join(output_dir, "evidence.json"))
    figure_spec = read_optional(os.path.join(output_dir, "figure_spec.json"))
    quality = read_optional(os.path.join(output_dir, "quality.json"))
    explore = read_optional(os.path.join(work_dir, "explore.json")) or {}

    errors, warnings = [], list(case_warnings)
    if analysis is None:
        errors.append("analysis.json is missing: run analyze.py first")

    entries, contract_fields, contract = C.parse_contract(case)
    required_fields = contract_fields or CANONICAL_FIELDS
    required_files = [entry["path"] for entry in entries if entry.get("required")] or [
        "result.json", "report.md", "figure.svg", "evidence.json"]

    selection = (analysis or {}).get("selection") or {}
    inference = (analysis or {}).get("inference") or {}
    cleaning = (analysis or {}).get("cleaning") or {}
    dataset = (analysis or {}).get("dataset") or {}
    figure = (analysis or {}).get("figure") or {}

    if inference.get("ok"):
        status = "completed"
    elif (analysis or {}).get("descriptives"):
        status = "partial"
    else:
        status = "failed"
    if analysis is None:
        status = "failed"
    if errors:
        status = "failed" if analysis is None else "partial"

    check_ok = bool(quality and quality.get("status") == "passed")
    if analysis is not None and not check_ok:
        warnings.append("quality.json is missing or not passed; run check_analysis.py")
        status = "partial" if status == "completed" else status

    result_figure = None
    if figure.get("path"):
        figure_path = os.path.join(output_dir, os.path.basename(figure["path"]))
        result_figure = {
            "path": "figure.svg",
            "chart_type": figure.get("chart_type"),
            "encoding": figure.get("encoding", "UTF-8 SVG 1.1"),
            "n": figure.get("n"),
            "inference_id": figure.get("inference_id"),
            "bytes": C.file_bytes(figure_path) if os.path.isfile(figure_path) else 0,
            "sha256": C.sha256_file(figure_path) if os.path.isfile(figure_path) else "",
            "spec": {key: figure.get(key) for key in ("chart_type", "x", "y", "axis", "rationale")},
        }
        if not os.path.isfile(figure_path):
            warnings.append("figure.svg is missing from the output directory")

    report_path = os.path.join(output_dir, "report.md")
    result_report = {"path": "report.md", "bytes": C.file_bytes(report_path),
                     "sha256": C.sha256_file(report_path)}

    code = {}
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    for name in sorted(os.listdir(scripts_dir)):
        if name.endswith(".py"):
            code[name] = {"bytes": C.file_bytes(os.path.join(scripts_dir, name)),
                          "sha256": C.sha256_file(os.path.join(scripts_dir, name))}

    result = {
        "schema_version": C.SCHEMA_VERSION,
        "case_id": C.case_id_of(case),
        "challenge_id": C.get_any(case, ["challenge_id", "challengeId", "id"]),
        "title": C.get_any(case, ["title", "name", "题目"]),
        "status": status,
        "summary": build_summary(analysis or {}, selection),
        "task_excerpt": C.norm_space(task_text)[:500],
        "dataset": {
            "source_file": dataset.get("source_file"),
            "kind": dataset.get("kind"),
            "sha256": dataset.get("sha256"),
            "rows_loaded": dataset.get("rows_loaded"),
            "columns": dataset.get("columns"),
            "table": dataset.get("table"),
            "query": dataset.get("query"),
        },
        "results": {
            "primary": primary_description(inference, selection),
            "secondary": (analysis or {}).get("secondary") or [],
            "correlations": (analysis or {}).get("correlations") or [],
            "descriptives": (analysis or {}).get("descriptives") or [],
        },
        "statistics": (analysis or {}).get("statistics") or [],
        "claims": (analysis or {}).get("claims") or [],
        "cleaning": {
            "counts": cleaning.get("counts"),
            "rules": cleaning.get("rules"),
            "bounds": cleaning.get("bounds"),
            "duplicates": cleaning.get("duplicates"),
            "columns": cleaning.get("columns"),
        },
        "figure": result_figure,
        "figures": [result_figure] if result_figure else [],
        "report": result_report,
        "evidence": evidence or {"steps": [], "note": "evidence.json missing"},
        "method": (analysis or {}).get("method") or {},
        "selection": selection,
        "uncertainties": (analysis or {}).get("uncertainties") or [],
        "limitations": list(dict.fromkeys(
            ((analysis or {}).get("uncertainties") or []) + warnings +
            ["统计结论仅适用于本数据与所声明的模型；观察性数据不支持因果表述。"])),
        "sources": [{"path": dataset.get("source_file"), "sha256": dataset.get("sha256")}],
        "reproduce": {
            "commands": REPRO_COMMANDS,
            "inputs": {"case": "case.json", "task": "task.md"},
            "artifacts": ["raw_snapshot.csv", "cleaned.csv", "analysis.json", "evidence.json",
                          "figure_spec.json", "figure.svg", "report.md", "quality.json"],
            "notes": "每个统计量都能用 cleaned.csv 与 evidence.steps 中的参数独立复算。",
        },
        "code": code,
        "quality": {
            "status": (quality or {}).get("status", "not_run"),
            "errors": (quality or {}).get("errors"),
            "warnings": (quality or {}).get("warnings"),
            "checks_total": (quality or {}).get("checks_total"),
            "source": "quality.json",
        },
        "contract": {
            "required_fields": required_fields,
            "required_files": required_files,
            "declared": bool(contract_fields),
            "unfilled_fields": [],
            "missing_files": [],
        },
        "generated_by": "assemble_result.py",
        "generated_at": utc_now(),
        "warnings": warnings,
        "errors": errors,
    }

    unfilled = [field for field in required_fields
                if result.get(field) in (None, "", [], {})]
    missing_files = [path for path in required_files
                     if path != "result.json" and not os.path.isfile(os.path.join(output_dir, path))]
    result["contract"]["unfilled_fields"] = unfilled
    result["contract"]["missing_files"] = missing_files
    if unfilled:
        warnings.append("contract fields without content: %s" % ", ".join(unfilled))
    if missing_files:
        warnings.append("contract files missing: %s" % ", ".join(missing_files))
    if unfilled or missing_files:
        if status == "completed":
            status = "partial"
        result["status"] = status

    # result.json: always written so a reviewer sees what happened, even on failure.
    result_path = os.path.join(output_dir, "result.json")
    C.write_json(result_path, result)

    artifacts = []
    for name in ("result.json", "manifest.json", "analysis.json", "evidence.json", "quality.json",
                 "figure_spec.json", "figure.svg", "report.md", "cleaned.csv", "raw_snapshot.csv",
                 "field_dictionary.csv", "explore.md"):
        path = os.path.join(output_dir, name)
        if os.path.isfile(path):
            artifacts.append(artifact_entry(path, output_dir))
    manifest = {
        "schema_version": C.SCHEMA_VERSION,
        "case_id": result["case_id"],
        "generated_by": "assemble_result.py",
        "generated_at": result["generated_at"],
        "status": status,
        "files": artifacts,
        "counts": {"files": len(artifacts),
                   "bytes": sum(item["bytes"] for item in artifacts)},
        "reproduce": REPRO_COMMANDS,
    }
    C.write_json(os.path.join(output_dir, "manifest.json"), manifest)

    if not quiet:
        print("assemble: case=%s status=%s fields=%d files=%d"
              % (result["case_id"], status, len(required_fields) - len(unfilled),
                 len(artifacts)))
        for warning in warnings:
            print("  warning: %s" % warning, file=sys.stderr)
        for error in errors:
            print("  error: %s" % error, file=sys.stderr)
        if unfilled:
            print("  missing field content: %s" % ", ".join(unfilled), file=sys.stderr)
        if missing_files:
            print("  missing contract files: %s" % ", ".join(missing_files), file=sys.stderr)
        print("assemble: result.json -> %s" % result_path)

    if status == "failed":
        return 0 if allow_failed else 1
    if status == "partial":
        return 0 if (allow_partial or allow_failed) else 1
    return 0


def main(argv=None):
    C.setup_stdout()
    args = build_parser().parse_args(argv)
    for label, path in (("--input", args.input), ("--work", args.work), ("--output", args.output)):
        if not path:
            print("error: %s is required" % label, file=sys.stderr)
            return 2
    if not os.path.isdir(args.output):
        print("error: --output directory does not exist: %s" % args.output, file=sys.stderr)
        return 2
    return assemble(args.input, args.work, args.output, allow_partial=args.allow_partial,
                    allow_failed=args.allow_failed, quiet=args.quiet)


if __name__ == "__main__":
    sys.exit(main())
