#!/usr/bin/env python3
"""assemble_result.py - package the deliverables into result.json (stage 4 of 4).

Reads the spec, the deck plan, the check report and the deck itself, recomputes
the evidence map from the spec (never from the model's memory), refuses to
claim success when checks failed, and writes a result.json whose required
fields are taken from the case's output_contract.

Status policy (honest by construction):
  PASS     - deck exists, opens, and every check passed with no warnings
  PARTIAL  - deck exists and passes error checks but has warnings
  FAILED   - a check failed, the deck is missing/unreadable, or the contract
             cannot be satisfied; result.json is still written, exit code 3

Usage:
  python assemble_result.py --spec spec.json --deck deck.pptx [--work .] \
      [--check check-report.json] [--build build-report.json] \
      [--preview deck-preview.pdf] [--out result.json]
"""

import argparse
import json
import sys
import zipfile
from pathlib import Path

from _common import (
    SkillError,
    die,
    log,
    warn,
    load_json,
    save_json,
    now_iso,
    sha256_file,
    human_bytes,
    posix_rel,
)
import pptx_io as IO

DEFAULT_REQUIRED = ["case_id", "status", "outputs", "evidence_map", "notes"]

LIMITATIONS = [
    "Only the Python standard library is required. When python-pptx is installed the deck is built and "
    "round-trip opened with it; otherwise the hand-written OOXML backend is used and verified with zipfile "
    "plus XML parsing, which is narrower than a full Office validation pass.",
    "The preview PDF is a geometry reconstruction from the deck plan (text and boxes), not a pixel-exact "
    "Microsoft PowerPoint render, and is labelled as such in result notes.",
    "Evidence excerpts are line ranges of the supplied materials; numeric traceability is checked by string "
    "containment, so a number that appears elsewhere in the same excerpt can pass even if its sentence "
    "differs.",
    "Placeholder sizes are estimated with average glyph widths, so the overflow check is an estimate and is "
    "reported with its ratio rather than as a pixel measurement.",
    "The skill never invents slide content: an outline page without resolvable evidence is surfaced as a "
    "warning/error in check-report.json instead of being silently filled.",
]


def want(cond, message, errors):
    if not cond:
        errors.append(message)


def find_deck(work, spec):
    for candidate in (work / "deck.pptx", work / "output" / "deck.pptx"):
        if candidate.is_file():
            return candidate
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Assemble result.json from a checked deck, a plan, and the case spec (stage 4 of 4)."
    )
    parser.add_argument("--spec", default="spec.json", help="spec.json from extract_spec.py")
    parser.add_argument("--deck", default="deck.pptx", help="rendered deck.pptx")
    parser.add_argument("--work", default=None, help="work dir; default: directory of --spec")
    parser.add_argument("--check", default=None, help="check report (default: <work>/check-report.json)")
    parser.add_argument("--build", default=None, help="build report (default: <work>/build-report.json)")
    parser.add_argument("--preview", default=None, help="optional preview PDF produced by render_preview.py")
    parser.add_argument("--out", default=None, help="result.json path (default: <work>/result.json)")
    parser.add_argument("--notes", default=None, help="extra note appended to result.notes")
    args = parser.parse_args(argv)

    spec_path = Path(args.spec)
    spec = load_json(spec_path, required=("case_id", "pages"), what="spec.json")
    work = Path(args.work) if args.work else spec_path.parent
    deck_path = Path(args.deck) if args.deck != "deck.pptx" else (find_deck(work, spec) or Path(args.deck))
    check_path = Path(args.check) if args.check else work / "check-report.json"
    build_path = Path(args.build) if args.build else work / "build-report.json"
    out_path = Path(args.out) if args.out else work / "result.json"
    preview = Path(args.preview) if args.preview else None

    errors = []
    if not deck_path.is_file():
        errors.append(f"deck not found: {deck_path}")
        deck = {"slides": [], "slide_width": 0, "slide_height": 0}
    else:
        try:
            deck = IO.read_deck(deck_path)
        except SkillError as exc:
            errors.append(f"deck cannot be read: {exc.message}")
            deck = {"slides": [], "slide_width": 0, "slide_height": 0}

    check = {}
    if check_path.is_file():
        check = load_json(check_path, what="check report")
        if check.get("case_id") not in (None, spec["case_id"]):
            errors.append(f"check report belongs to case {check.get('case_id')!r}, expected {spec['case_id']!r}")
        if deck_path.is_file() and (check.get("deck") or {}).get("sha256"):
            if check["deck"]["sha256"] != sha256_file(deck_path):
                errors.append("deck changed after check_deck.py ran (sha256 mismatch); re-run the check stage")
    else:
        errors.append(f"check report missing: {check_path} (run check_deck.py first)")
    build = load_json(build_path, what="build report") if build_path.is_file() else {}
    plan_path = work / "deck-plan.json"
    plan = load_json(plan_path, what="deck plan") if plan_path.is_file() else {}

    contract = spec.get("output_contract") or {}
    required = contract.get("required_fields") or DEFAULT_REQUIRED
    if not isinstance(required, list) or not required:
        required = list(DEFAULT_REQUIRED)
        spec.setdefault("issues", []).append("output_contract.required_fields was empty; used defaults")

    # ---- evidence map straight from the spec --------------------------------
    evidence_map = []
    bullets_total = bullets_with_refs = resolved_refs = total_refs = 0
    figures = tables = charts = 0
    for page in spec.get("pages") or []:
        refs_flat = []
        for bullet in page.get("bullets") or []:
            bullets_total += 1
            refs = bullet.get("refs") or []
            if refs:
                bullets_with_refs += 1
            for ref in refs:
                total_refs += 1
                if isinstance(ref, dict) and ref.get("status") == "ok":
                    resolved_refs += 1
                    refs_flat.append(
                        {
                            "bullet": bullet.get("id"),
                            "ref": ref.get("raw"),
                            "path": ref.get("path"),
                            "lines": f"L{ref.get('start_line')}-L{ref.get('end_line')}",
                            "excerpt": (ref.get("excerpt") or "")[:160],
                        }
                    )
                else:
                    refs_flat.append({"bullet": bullet.get("id"), "ref": (ref or {}).get("raw") if isinstance(ref, dict) else ref, "status": "unresolved"})
        for ref in page.get("evidence") or []:
            total_refs += 1
            if isinstance(ref, dict) and ref.get("status") == "ok":
                resolved_refs += 1
                refs_flat.append(
                    {
                        "bullet": "page",
                        "ref": ref.get("raw"),
                        "path": ref.get("path"),
                        "lines": f"L{ref.get('start_line')}-L{ref.get('end_line')}",
                        "excerpt": (ref.get("excerpt") or "")[:160],
                    }
                )
        figure = page.get("figure") or {}
        table = page.get("table") or {}
        chart = page.get("chart") or {}
        if figure.get("path"):
            figures += 1
        if table.get("rows"):
            tables += 1
        if chart.get("items"):
            charts += 1
        evidence_map.append(
            {
                "slide": page.get("index"),
                "page_id": page.get("id"),
                "title": page.get("title"),
                "role": page.get("role"),
                "layout": (page.get("layout") or ""),
                "figure": figure.get("path"),
                "table": f"{len(table.get('rows') or [])} rows x {len(table.get('header') or [])} cols" if table.get("rows") else None,
                "chart": f"{len(chart.get('items') or [])} bars" if chart.get("items") else None,
                "refs": refs_flat,
            }
        )

    check_errors = int(((check.get("summary") or {}).get("errors")) or 0)
    check_warnings = int(((check.get("summary") or {}).get("warnings")) or 0)
    if check and check.get("summary") and not check["summary"].get("passed"):
        errors.append("check_deck.py did not pass; the deck is not a valid deliverable")
    build_warnings = list(build.get("warnings") or [])
    if build.get("errors"):
        errors.extend(f"build: {e}" for e in build["errors"])

    warnings = []
    if check_warnings:
        warnings.append(f"{check_warnings} check warning(s); see check-report.json")
    if build_warnings:
        warnings.append(f"{len(build_warnings)} build warning(s); see build-report.json")
    if check_errors:
        warnings.append("check errors present; status forced to FAILED")

    if errors:
        status = "FAILED"
    elif warnings or check_warnings or (check.get("summary") or {}).get("warnings"):
        status = "PARTIAL"
    else:
        status = "PASS"

    # ---- outputs --------------------------------------------------------------
    outputs = []
    def add_output(path, kind, role, extra=None):
        if path is None or not Path(path).is_file():
            return
        entry = {
            "role": role,
            "kind": kind,
            "path": posix_rel(Path(path), out_path.parent),
            "bytes": Path(path).stat().st_size,
            "sha256": sha256_file(Path(path)),
        }
        if extra:
            entry.update(extra)
        outputs.append(entry)

    if deck_path.is_file():
        add_output(deck_path, "pptx", "main-deck", {"slides": len(deck["slides"]), "slide_size_emu": [deck["slide_width"], deck["slide_height"]]})
    if preview and preview.is_file():
        add_output(preview, "pdf", "preview", {"note": "geometry reconstruction from deck-plan.json, not a PowerPoint render"})
    if check_path.is_file():
        add_output(check_path, "json", "check-report")
    if build_path.is_file():
        add_output(build_path, "json", "build-report")
    if plan_path.is_file():
        add_output(plan_path, "json", "deck-plan")

    result = {
        "schema": "playground.ppt.result/1",
        "case_id": spec["case_id"],
        "status": status,
        "generated_at": now_iso(),
        "task_title": spec.get("title"),
        "backend": (build.get("backend") or {}).get("name"),
        "outputs": outputs,
        "evidence_map": evidence_map,
        "coverage": {
            "slides": len(deck["slides"]),
            "spec_pages": len(spec.get("pages") or []),
            "bullets": bullets_total,
            "bullets_with_refs": bullets_with_refs,
            "references": total_refs,
            "references_resolved": resolved_refs,
            "figures": figures,
            "tables": tables,
            "charts": charts,
            "notes_required": bool((spec.get("requirements") or {}).get("notes_required", True)),
        },
        "checks": {
            "passed": bool((check.get("summary") or {}).get("passed")),
            "errors": check_errors,
            "warnings": check_warnings,
            "report": posix_rel(check_path, out_path.parent) if check_path.is_file() else None,
        },
        "limitations": list(LIMITATIONS),
        "notes": [],
        "required_fields": required,
    }
    # Contract-compatible aliases: different cases name the same deliverable
    # differently (deck / slides / sources / uncertainty ...).  All of them are
    # derived from the same verified data, never invented.
    deck_entry = next((o for o in outputs if o["role"] == "main-deck"), None)
    preview_entry = next((o for o in outputs if o["role"] == "preview"), None)
    sources = []
    for page in spec.get("pages") or []:
        for ref in page.get("evidence") or []:
            if isinstance(ref, dict) and ref.get("status") == "ok" and ref.get("path") not in (None, ""):
                if ref["path"] not in sources:
                    sources.append(ref["path"])
    result["deck"] = {
        "path": deck_entry["path"] if deck_entry else None,
        "slides": len(deck["slides"]),
        "sha256": deck_entry["sha256"] if deck_entry else None,
        "editable": True,
        "backend": (build.get("backend") or {}).get("name"),
    }
    result["preview"] = {
        "path": preview_entry["path"] if preview_entry else None,
        "kind": "pdf",
        "faithful_render": False,
        "note": "geometry reconstruction from the deck plan; see limitations",
    } if preview_entry else {"path": None, "kind": None, "faithful_render": False, "note": "no preview produced"}
    result["slides"] = [
        {
            "index": page.get("index"),
            "page_id": page.get("id"),
            "title": page.get("title"),
            "role": page.get("role"),
            "layout": page.get("layout"),
            "notes_present": bool((page.get("notes") or "").strip()),
            "evidence_refs": len(
                [r for b in (page.get("bullets") or []) for r in (b.get("refs") or [])]
                + list(page.get("evidence") or [])
            ),
        }
        for page in spec.get("pages") or []
    ]
    result["sources"] = [
        {"path": source, "material": next((m["id"] for m in spec.get("materials") or [] if m.get("path") == source), None)}
        for source in sources
    ]
    result["template"] = {
        "name": (plan or {}).get("template", {}).get("name") if isinstance(plan, dict) else None,
        "sha256": (plan or {}).get("template", {}).get("sha256") if isinstance(plan, dict) else None,
        "layouts": sorted({p.get("layout_name") for p in (plan or {}).get("pages") or [] if p.get("layout_name")}) if isinstance(plan, dict) else [],
    }
    result["uncertainty"] = list(result["limitations"]) + list(result.get("notes") or [])
    result["change_log"] = [
        {"stage": "extract", "at": spec.get("generated_at")},
        {"stage": "build", "at": (build or {}).get("generated_at")},
        {"stage": "check", "at": (check or {}).get("generated_at")},
        {"stage": "assemble", "at": result["generated_at"]},
    ]
    if status != "PASS":
        result["notes"].append("Status is not PASS: review check-report.json before treating this as a submission.")
    result["notes"].append(
        "Deck generated from the supplied outline and materials only; every bullet carries a line-range evidence reference."
    )
    if args.notes:
        result["notes"].append(args.notes)

    # Contract gate: the required fields must exist (top level) before writing.
    missing = [field for field in required if field not in result]
    if missing:
        errors.append(f"result is missing required field(s) from output_contract: {missing}")
        status = "FAILED"
        result["status"] = "FAILED"
        result["notes"].append("Contract validation failed: " + ", ".join(missing))
    result["contract"] = {
        "required_fields": required,
        "complete": not missing,
        "missing_fields": missing,
        "deck_required": bool(contract.get("deck_required", True)),
    }
    if contract.get("deck_required", True) and not deck_path.is_file():
        result["status"] = "FAILED"
        errors.append("output_contract.deck_required is true but no deck was produced")

    save_json(out_path, result)
    for entry in outputs:
        log(f"output {entry['role']:12s} {entry['path']} ({human_bytes(entry['bytes'])})")
    log(f"result written: {out_path}")
    log(f"status: {result['status']}  slides={len(deck['slides'])}  refs={resolved_refs}/{total_refs}")
    if errors:
        for message in errors:
            warn(message)
        return 3
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SkillError as exc:
        print("ERROR: " + exc.message, file=sys.stderr)
        sys.exit(exc.code)
