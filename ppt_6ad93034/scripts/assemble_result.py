#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Assemble result.json against the case's output_contract, plus a human summary.

    python scripts/assemble_result.py --case /input/case.json \
        --out /app/output --plan /app/output/deck_plan.json \
        --evidence /app/output/evidence_map.json --outline /app/output/outline.json \
        --check /app/output/check_report.json --preview /app/output/preview/manifest.json

The contract is data, not code: keys are matched case-insensitively with an alias
table, unknown keys are resolved heuristically, and anything still unresolved is
listed in `unfilled_contract_fields` instead of being silently invented.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _util as U  # noqa: E402

STATUS_VALUES = ("PASS", "PARTIAL", "FAILED")

ALIASES = {
    "case_id": ["caseid", "id", "caseidentifier", "casename", "taskid"],
    "status": ["status", "result", "outcome", "verdict", "state"],
    "outputs": ["outputs", "output", "deliverables", "files", "artifacts", "resultfiles",
                "delivery", "deliverable", "artifactsfiles", "products"],
    "slides": ["slides", "slidecount", "numslides", "numberofslides", "pages", "pagecount",
               "slidesummary", "slideoverview", "slide_list", "slidedeck"],
    "evidence": ["evidence", "evidencemap", "evidencemapping", "citations", "references",
                 "sources", "provenance", "evidencefile", "citationmap"],
    "outline": ["outline", "structure", "paperstructure", "contentstructure", "outlinefile"],
    "limitations": ["limitations", "limitation", "knownlimitations", "constraints", "caveats",
                    "notes", "risks", "knownissues"],
    "summary": ["summary", "description", "report", "overview", "executivesummary", "abstract",
                "readme", "result_summary"],
    "usage": ["usage", "requests", "budget", "resourceusage", "modelcalls", "cost", "runtime",
              "elapsed", "timing", "tokens"],
    "mode": ["mode", "operation", "tasktype", "task", "taskkind"],
    "title": ["title", "decktitle", "presentationtitle"],
    "language": ["language", "lang"],
    "metrics": ["metrics", "scores", "evaluation", "quality", "score"],
    "verification": ["verification", "checks", "selfcheck", "validation", "qa", "qualityassurance",
                     "testresults", "proof"],
    "preview": ["preview", "render", "renders", "images", "screenshots"],
    "edit_log": ["editlog", "edits", "changes", "changelog", "modifications"],
}
HEURISTICS = [
    ("case", "case_id"), ("status", "status"), ("result", "status"),
    ("output", "outputs"), ("file", "outputs"), ("deliver", "outputs"), ("artifact", "outputs"),
    ("slide", "slides"), ("page", "slides"),
    ("evidence", "evidence"), ("cite", "evidence"), ("source", "evidence"), ("quote", "evidence"),
    ("outline", "outline"), ("structur", "outline"),
    ("limit", "limitations"), ("caveat", "limitations"), ("issue", "limitations"),
    ("summar", "summary"), ("report", "summary"), ("description", "summary"),
    ("usage", "usage"), ("request", "usage"), ("token", "usage"), ("elapsed", "usage"), ("time", "usage"),
    ("mode", "mode"), ("title", "title"), ("lang", "language"),
    ("metric", "metrics"), ("score", "metrics"), ("evaluat", "metrics"),
    ("verif", "verification"), ("check", "verification"), ("test", "verification"), ("qa", "verification"),
    ("preview", "preview"), ("render", "preview"), ("image", "preview"), ("screenshot", "preview"),
    ("edit", "edit_log"), ("change", "edit_log"), ("modif", "edit_log"),
]


def _norm(key):
    return "".join(ch for ch in str(key).lower() if ch.isalnum())


def resolve_field(key, canonical, extra):
    nk = _norm(key)
    for name, aliases in ALIASES.items():
        if nk == name.replace("_", "") or nk in [_norm(a) for a in aliases]:
            return name
    for token, name in HEURISTICS:
        if token in nk:
            return name
    for k, v in (extra or {}).items():
        if _norm(k) == nk:
            return ("extra", k)
    return None


def build_values(ctx):
    plan = ctx.get("plan") or {}
    check = ctx.get("check") or {}
    evidence = ctx.get("evidence") or {}
    usage = ctx.get("usage") or {}
    deck = ctx.get("deck") or {}
    slides = plan.get("slides", [])
    outputs = ctx.get("outputs") or []
    errors = check.get("errors") or []
    warnings = ctx.get("warnings") or []
    limitations = list(ctx.get("limitations") or [])
    if not deck.get("exists"):
        status = "FAILED"
        limitations.append("No .pptx was produced, so the deliverable is a report only.")
    elif errors:
        status = "PARTIAL"
        limitations.append("Self-check reported %d error(s); see check_report.json." % len(errors))
    else:
        status = "PASS"
    if status == "PASS" and (warnings or ctx.get("extra_warnings")):
        status = "PARTIAL"
    if not limitations:
        limitations.append("No functional limitation was hit in this run; deck quality is bounded by "
                           "the extraction fidelity recorded in evidence_map.json.")
    claims = evidence.get("summary", {}).get("claims", 0)
    summary = ("%s — %d slides, %s mode, %d evidence claims, generated %s. Status %s. "
               "Deliverables: deck.pptx, deck_plan.json, evidence_map.json, outline.json, "
               "check_report.json, summary.md." % (
                   deck.get("title") or plan.get("title") or "Academic deck",
                   len(slides), plan.get("mode") or ctx.get("mode") or "generate",
                   claims, U.now_iso()[:10], status))
    return {
        "schema": "academic-deck.result/1.0",
        "case_id": ctx.get("case_id"),
        "status": status,
        "generated_at": U.now_iso(),
        "title": deck.get("title") or plan.get("title"),
        "summary": summary,
        "language": plan.get("language") or ctx.get("language"),
        "mode": plan.get("mode") or ctx.get("mode"),
        "deck": deck,
        "slides": [{"index": s.get("index"), "role": s.get("role"),
                    "layout": s.get("layout"), "title": s.get("title"),
                    "bullets": len(s.get("bullets") or []),
                    "evidence": len(s.get("evidence") or []),
                    "source": s.get("source")}
                   for s in slides],
        "slide_count": len(slides),
        "outputs": outputs,
        "evidence": {"path": "evidence_map.json",
                     "summary": evidence.get("summary", {})},
        "outline": {"path": "outline.json",
                    "sections": len((ctx.get("outline") or {}).get("sections", [])),
                    "figures": len((ctx.get("outline") or {}).get("figures", [])),
                    "tables": len((ctx.get("outline") or {}).get("tables", []))},
        "verification": {"ok": bool(check.get("ok")),
                         "slides": check.get("slides"),
                         "checks": [{"id": c.get("id"), "status": c.get("status")}
                                    for c in check.get("checks", [])],
                         "errors": errors, "warnings": warnings},
        "preview": ctx.get("preview"),
        "usage": usage,
        "limitations": limitations,
        "unfilled_contract_fields": [],
        "edit_log": ctx.get("edit_log") or [],
    }


def assemble(case, ctx):
    case = case or {}
    contract = case.get("output_contract") or {}
    values = build_values(ctx)
    extra = ctx.get("extra_values") or {}
    result = dict(values)
    unresolved = []
    if isinstance(contract, dict) and contract:
        for key in contract.keys():
            if key in values:
                result[key] = values[key]
                continue
            name = resolve_field(key, values, extra)
            if isinstance(name, tuple):
                result[key] = extra.get(name[1])
                continue
            if name and name in values:
                result[key] = values[name]
            elif name:
                unresolved.append(key)
                result[key] = None
            else:
                unresolved.append(key)
                result[key] = None
    else:
        unresolved = []
    # never list the contract itself as unfilled when it is absent
    result["unfilled_contract_fields"] = unresolved
    result["contract_fields"] = list(contract.keys()) if isinstance(contract, dict) else []
    return result


def summarize_md(result, plan):
    lines = ["# %s" % (result.get("title") or "Academic deck"), "",
             "- case: `%s`" % result.get("case_id"),
             "- status: **%s**" % result.get("status"),
             "- mode: %s" % result.get("mode"),
             "- slides: %s" % result.get("slide_count"),
             "- generated: %s" % result.get("generated_at"), ""]
    deck = result.get("deck") or {}
    if deck.get("exists"):
        lines += ["## Deliverables", "",
                  "| file | bytes |", "| --- | ---: |"]
        for o in result.get("outputs", []):
            lines.append("| `%s` | %s |" % (o.get("path"), o.get("bytes", "")))
        lines.append("")
    lines += ["## Slide plan", "", "| # | role | title | bullets | evidence | source |",
              "| ---: | --- | --- | ---: | ---: | --- |"]
    for s in result.get("slides", []):
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            s.get("index"), s.get("role"), (s.get("title") or "").replace("|", "/"),
            s.get("bullets"), s.get("evidence"), (s.get("source") or "").replace("|", "/")))
    lines += ["", "## Self-check", ""]
    v = result.get("verification") or {}
    lines.append("- overall: %s" % ("ok" if v.get("ok") else "not ok"))
    for c in v.get("checks", []):
        lines.append("- %s: %s" % (c.get("id"), c.get("status")))
    if v.get("errors"):
        lines += ["", "### Errors", ""] + ["- %s" % e for e in v["errors"]]
    if result.get("limitations"):
        lines += ["", "## Limitations", ""] + ["- %s" % l for l in result["limitations"]]
    if result.get("unfilled_contract_fields"):
        lines += ["", "## Unfilled contract fields", ""] + \
                 ["- `%s`" % f for f in result["unfilled_contract_fields"]]
    return "\n".join(lines) + "\n"


def collect_outputs(out_dir):
    out = Path(out_dir)
    rows = []
    for rel, kind in [("deck.pptx", "deck"), ("deck_plan.json", "plan"),
                      ("evidence_map.json", "evidence"), ("outline.json", "outline"),
                      ("check_report.json", "verification"), ("summary.md", "summary"),
                      ("change_log.json", "log"), ("preview/manifest.json", "preview"),
                      ("usage.json", "usage")]:
        p = out / rel
        if p.is_file():
            rows.append({"path": rel, "kind": kind, "bytes": p.stat().st_size,
                         "sha256": U.sha256_file(p)})
    for p in sorted(out.glob("preview/*.png"))[:16]:
        rows.append({"path": "preview/" + p.name, "kind": "preview-image",
                     "bytes": p.stat().st_size, "sha256": U.sha256_file(p)})
    pdf = out / "preview" / "deck.pdf"
    if pdf.is_file():
        rows.append({"path": "preview/deck.pdf", "kind": "preview-pdf",
                     "bytes": pdf.stat().st_size, "sha256": U.sha256_file(pdf)})
    return rows


def main(argv=None):
    U.setup_stdout()
    ap = argparse.ArgumentParser(description="Assemble result.json for the output contract.")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--outline", default="")
    ap.add_argument("--plan", default="")
    ap.add_argument("--evidence", default="")
    ap.add_argument("--check", default="")
    ap.add_argument("--preview", default="")
    ap.add_argument("--change-log", default="")
    ap.add_argument("--limitations", default="", help="extra limitations, ; separated")
    ap.add_argument("--result-name", default="result.json")
    a = ap.parse_args(argv)
    out = Path(a.out)
    case = U.read_json(a.case, default={}) or {}
    ctx = {
        "case_id": case.get("case_id") or case.get("id") or "unknown-case",
        "plan": U.read_json(a.plan, default={}) if a.plan else {},
        "evidence": U.read_json(a.evidence, default={}) if a.evidence else {},
        "outline": U.read_json(a.outline, default={}) if a.outline else {},
        "check": U.read_json(a.check, default={}) if a.check else {},
        "preview": U.read_json(a.preview, default=None) if a.preview else None,
        "change_log": U.read_json(a.change_log, default=None) if a.change_log else None,
        "limitations": [x.strip() for x in a.limitations.split(";") if x.strip()],
        "warnings": [],
    }
    deck_path = out / "deck.pptx"
    if deck_path.is_file():
        ctx["deck"] = {"exists": True, "path": "deck.pptx", "bytes": deck_path.stat().st_size,
                       "sha256": U.sha256_file(deck_path),
                       "backend": (ctx.get("change_log") or {}).get("backend", "unknown"),
                       "slides": len((ctx.get("plan") or {}).get("slides", [])),
                       "title": (ctx.get("plan") or {}).get("title")}
    else:
        ctx["deck"] = {"exists": False}
        ctx["limitations"].append("deck.pptx was not produced.")
    ctx["outputs"] = collect_outputs(out)
    result = assemble(case, ctx)
    result["outputs"] = ctx["outputs"]
    U.write_json(out / a.result_name, result)
    md = summarize_md(result, ctx.get("plan") or {})
    (out / "summary.md").write_text(md, encoding="utf-8")
    print("[result] status=%s slides=%s unfilled=%d -> %s" % (
        result["status"], result.get("slide_count"), len(result["unfilled_contract_fields"]),
        out / a.result_name))
    return 0 if result["status"] != "FAILED" else 1


if __name__ == "__main__":
    sys.exit(main())
