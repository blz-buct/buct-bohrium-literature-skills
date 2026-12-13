#!/usr/bin/env python3
"""Assemble result.json from the actual work artifacts.

Never invents counts or status: slide count, verification verdict,
evidence coverage and timing are computed from outline / build /
verification files. Missing artifacts downgrade status to partial and
are listed in limitations.
"""
import argparse, json, sys
from pathlib import Path


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8")) if p and Path(p).exists() else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case-id", required=True)
    ap.add_argument("--outline", required=True)
    ap.add_argument("--build-report")
    ap.add_argument("--verification")
    ap.add_argument("--outline-check")
    ap.add_argument("--render-report")
    ap.add_argument("--deck", help="path/name of the .pptx deliverable")
    ap.add_argument("--run-log")
    ap.add_argument("--contract-fields",
                    help="JSON file with the case output_contract fields; "
                         "keys preserved verbatim if not already present")
    ap.add_argument("--uncertainty", action="append", default=[])
    ap.add_argument("--limitation", action="append", default=[])
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    outline = load(a.outline)
    build, ver = load(a.build_report), load(a.verification)
    check, render, runlog = load(a.outline_check), load(a.render_report), load(a.run_log)
    slides = outline.get("slides", [])
    limitations = list(a.limitation)
    if not build:
        limitations.append("build_report.json missing: deck build not evidenced")
    if not ver:
        limitations.append("verification_report.json missing: deck not re-opened/verified")
    if not render:
        limitations.append("no rendered PDF/PNG preview produced (renderer unavailable or not run)")
    placeholders = [s["id"] for s in slides if (s.get("figure") or {})
                    and not s["figure"].get("image_path")]
    if placeholders:
        limitations.append(
            f"figure placeholders awaiting original artwork on slides "
            f"{placeholders}; placeholders are labelled, not data")
    ok = bool(build and ver and ver.get("verdict") == "PASS"
              and (not check or check.get("verdict") == "PASS"))
    evidence = [{"slide_id": s.get("id"), "slide_title": s.get("claim_title"),
                 "evidence": s.get("evidence", []),
                 "figure_or_table": (s.get("figure") or {}).get("ref")
                 or (s.get("table") or {}).get("ref")}
                for s in slides]
    result = {
        "case_id": a.case_id,
        "status": "complete" if ok else "partial",
        "task": "paper-to-academic-presentation",
        "audience": outline.get("audience"),
        "duration_minutes": outline.get("duration_minutes"),
        "outputs": {
            "editable_deck": a.deck,
            "outline": "outline.json",
            "evidence_map": "evidence_map.csv",
            "speaker_notes": "in deck notes + outline.json notes fields",
            "rendered_preview": (render or {}).get("pdf"),
            "verification_report": "verification_report.json" if ver else None,
        },
        "slides": [{"id": s.get("id"), "kind": s.get("kind", "claim"),
                    "claim_title": s.get("claim_title"),
                    "timing_seconds": s.get("timing_seconds"),
                    "has_notes": bool(s.get("notes"))} for s in slides],
        "evidence_map": evidence,
        "sources": sorted({e.get("source_ref") for s in slides
                           for e in s.get("evidence", []) if e.get("source_ref")}),
        "metrics": {
            "slide_count": len(slides),
            "content_slides": sum(1 for s in slides
                                  if s.get("kind", "claim") not in
                                  ("title", "closing", "backup")),
            "slides_with_evidence": sum(1 for s in slides if s.get("evidence")),
            "slides_with_notes": sum(1 for s in slides if s.get("notes")),
            "timing_seconds_total": sum(s.get("timing_seconds", 0) for s in slides),
            "outline_check": (check or {}).get("verdict"),
            "verification": (ver or {}).get("verdict"),
            "build_mode": (build or {}).get("mode"),
            "figure_placeholders": placeholders,
            "run_log_records": len(runlog.get("records", [])) if runlog else None,
        },
        "uncertainty": a.uncertainty,
        "limitations": limitations,
        "change_record": ["Deck generated from outline.json by "
                          "scripts/build_pptx.py; see build_report.json."],
    }
    contract = load(a.contract_fields)
    if contract:
        for k, v in contract.items():
            result.setdefault(k, v)
    Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=2),
                           encoding="utf-8")
    print(f"OK result.json status={result['status']} slides={len(slides)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
