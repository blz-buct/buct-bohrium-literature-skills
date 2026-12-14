#!/usr/bin/env python3
"""Assemble /app/output/result.json from figure directories + profile.
Usage: assemble_result.py --case-id ID --outdir /app/output \
    --figdir /app/output/fig1 [--figdir ...] [--profile profile.json] \
    [--status complete|partial] [--limitation "..."] [--uncertainty "..."]
Keeps every field the output contract asks for; never invents values.
"""
import argparse, json, os

def contract_fields_of(contract):
    """Field names from any output_contract shape: list of names, list of
    {name|key|field: ...} dicts, {fields: [...]}, {fields: {...}}, or a
    plain {field: spec} dict. Unknown shapes yield [] (never invented)."""
    if isinstance(contract, list):
        out = []
        for item in contract:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for k in ("name", "key", "field"):
                    if isinstance(item.get(k), str):
                        out.append(item[k]); break
        return out
    if isinstance(contract, dict):
        fields = contract.get("fields", contract)
        if isinstance(fields, (list, dict)) and fields is not contract:
            return contract_fields_of(fields)
        return [str(k) for k in contract.keys()]
    return []



def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case-id", default=None,
                    help="case_id verbatim; or supply --case-json")
    ap.add_argument("--case-json", default=None,
                    help="/input/case.json: case_id + output_contract fields "
                         "are carried into result.json verbatim")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--figdir", action="append", default=[])
    ap.add_argument("--profile")
    ap.add_argument("--status", default="complete",
                    choices=["complete", "partial", "failed"])
    ap.add_argument("--limitation", action="append", default=[])
    ap.add_argument("--uncertainty", action="append", default=[])
    ap.add_argument("--change", action="append", default=[])
    a = ap.parse_args()

    figures, sources, checks = [], [], []
    for d in a.figdir:
        with open(os.path.join(d, "figure_spec.json"), encoding="utf-8") as f:
            spec = json.load(f)
        caption = open(os.path.join(d, "caption.md"), encoding="utf-8").read().strip()
        entry = {"directory": os.path.basename(os.path.normpath(d)),
                  "chart": spec["chart"], "x": spec.get("x"), "y": spec.get("y"),
                  "group": spec.get("group"), "panel": spec.get("panel"),
                  "files": spec["files"] + ["plot_data.csv", "caption.md",
                                            "figure_spec.json"],
                  "caption": caption, "stats": spec.get("stats"),
                  "error_definition": spec.get("error_definition"),
                  "renderer": spec.get("renderer")}
        chk_path = os.path.join(d, "check_report.json")
        if os.path.isfile(chk_path):
            with open(chk_path, encoding="utf-8") as f:
                chk = json.load(f)
            entry["check_verdict"] = chk["verdict"]
            entry["check_warnings"] = chk["n_warnings"]
            checks.append(chk["verdict"])
        figures.append(entry)
        src = os.path.basename(spec["data"])
        if src not in sources:
            sources.append(src)

    profile_summary = None
    if a.profile and os.path.isfile(a.profile):
        with open(a.profile, encoding="utf-8") as f:
            p = json.load(f)
        profile_summary = {"n_rows": p["n_rows"], "n_columns": p["n_columns"],
                           "n_duplicate_rows": p["n_duplicate_rows"],
                           "warnings": p["warnings"]}

    result = {
        "case_id": a.case_id,
        "status": a.status,
        "task": "research-data-visualization",
        "sources": sources,
        "figures": figures,
        "profile_summary": profile_summary,
        "verification": {"figures_checked": len(checks),
                         "verdicts": checks,
                         "method": "scripts/check_figure.py recomputes plotted "
                                   "values from source data and checks labels, "
                                   "error definition, caption and exports"},
        "uncertainty": a.uncertainty or [
            "Chart choice follows documented rules (resources/chart-selection-rules.md); "
            "alternative defensible charts are listed in recommendation.json."],
        "limitations": a.limitation,
        "change_records": a.change or [
            "No source values modified; rows with missing plotted values excluded "
            "and counted in each caption; outliers shown, not deleted."],
        "metrics": {"n_figures": len(figures),
                    "n_figures_passing_checks": checks.count("PASS")},
    }
    # Honour the case output contract verbatim: every named field is
    # present; unfilled ones are null + listed, never silently dropped.
    if a.case_json and os.path.isfile(a.case_json):
        with open(a.case_json, encoding="utf-8") as f:
            case = json.load(f)
        result["case_id"] = a.case_id or case.get("case_id") or case.get("id")
        unfilled = []
        for field in contract_fields_of(case.get("output_contract")):
            if field not in result:
                result[field] = None
                unfilled.append(field)
        result["unfilled_contract_fields"] = unfilled
    if not result.get("case_id"):
        ap.error("--case-id or --case-json (with case_id) is required")
    os.makedirs(a.outdir, exist_ok=True)
    out = os.path.join(a.outdir, "result.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"result.json -> {out} (status={a.status}, {len(figures)} figure(s))")


if __name__ == "__main__":
    main()
