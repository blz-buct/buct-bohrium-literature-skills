#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- merge spec + plan + check + deck into result.json.

``result.json`` is the only file the organizer reads.  It therefore has to be
self-describing: the delivered deck, the page-level evidence map, the render
record, and an honest uncertainty section that names what the pipeline could
not establish (missing template, unparsed material, figures that were only
captions, numeric facts that appear in a bullet but not in the source).

Contract handling
-----------------
``spec.json -> constraints.output_contract.required_fields`` is the organizer's
list.  Every declared field is emitted at the top level.  A field the pipeline
does not know how to produce is still emitted (``null``) and listed under
``contract.unresolved``; the run then reports ``status = "partial"`` instead of
pretending the contract was met.

Exit codes
----------
0  result.json written, contract satisfied, deck check passed
1  result.json written but the deck check failed or a contract field is unresolved
2  usage error / missing spec, plan or deck
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone

DEFAULT_REQUIRED = ["case_id", "status", "main_result", "evidence_map",
                    "render_record", "uncertainty"]


def die(msg, code=2):
    sys.stderr.write("ERROR: %s\n" % msg)
    return code


def load_json(path, label):
    if not path or not os.path.isfile(path):
        raise SystemExit(die("%s not found: %s" % (label, path), 2))
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except ValueError as exc:
        raise SystemExit(die("%s is not valid JSON: %s" % (label, exc), 2))


def sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def slide_rows(plan):
    rows = []
    for slide in (plan or {}).get("slides") or []:
        rows.append({
            "index": slide.get("index"),
            "role": slide.get("role"),
            "title": slide.get("title"),
            "claim": slide.get("claim"),
            "bullets": slide.get("bullets") or [],
            "notes_chars": len((slide.get("notes") or "")),
            "evidence": slide.get("evidence") or [],
            "source_sentence_ids": slide.get("source_sentence_ids") or [],
        })
    return rows


def summarise_main_result(plan, spec, deck_path, check):
    slides = (plan or {}).get("slides") or []
    title = ""
    for s in slides:
        if s.get("role") == "title":
            title = s.get("title") or ""
            break
    if not title:
        title = ((spec or {}).get("source") or {}).get("title") or \
                ((spec or {}).get("case") or {}).get("title") or "academic talk"
    key = next((s.get("claim") for s in slides
                if s.get("role") in ("results", "conclusion") and s.get("claim")), "")
    status = (check or {}).get("status") or "not-checked"
    return {
        "title": title,
        "one_line": ("%d-slide academic talk on %s; key claim: %s"
                     % (len(slides), title, key or "see evidence map"))[:1000],
        "deck_path": os.path.abspath(deck_path),
        "deck_bytes": os.path.getsize(deck_path),
        "deck_sha256": sha256_file(deck_path),
        "slide_count": len(slides),
        "audience": ((spec or {}).get("case") or {}).get("audience"),
        "duration_minutes": ((spec or {}).get("case") or {}).get("duration_minutes"),
        "language": (plan or {}).get("language") or ((spec or {}).get("case") or {}).get("language"),
        "check_status": status,
    }


def build_uncertainty(spec, plan, check):
    reported, unreported, assumptions, risks = [], [], [], []
    for diag in (spec or {}).get("diagnostics") or []:
        row = {"code": diag.get("code"), "severity": diag.get("severity"),
               "message": diag.get("message")}
        (reported if diag.get("severity") == "error" else assumptions).append(row)
    for diag in (plan or {}).get("diagnostics") or []:
        row = {"code": diag.get("code"), "severity": diag.get("severity"),
               "message": diag.get("message")}
        (reported if diag.get("severity") == "error" else assumptions).append(row)
    for mat in ((spec or {}).get("case") or {}).get("materials") or []:
        if mat.get("parse_status") and mat["parse_status"] != "parsed":
            unreported.append({"source": mat.get("path"), "status": mat.get("parse_status"),
                               "note": mat.get("parse_note") or "material was not fully parsed"})
    if not ((spec or {}).get("source") or {}).get("figures"):
        assumptions.append({"code": "no_figures", "severity": "info",
                            "message": "source had no figure captions; pages are text-only"})
    if not ((spec or {}).get("source") or {}).get("tables"):
        assumptions.append({"code": "no_tables", "severity": "info",
                            "message": "source had no table captions"})
    if not ((spec or {}).get("constraints") or {}).get("template", {}).get("exists"):
        assumptions.append({"code": "no_template", "severity": "info",
                            "message": "no organizer .pptx template supplied; built-in 16:9 academic layout used"})
    if check and check.get("status") != "pass":
        risks.append({"code": "deck_check_not_passed", "severity": "error",
                      "message": "deck check status is %s" % check.get("status"),
                      "failures": [c.get("id") for c in check.get("failures") or []][:20]})
    for row in (check or {}).get("checks") or []:
        if not row.get("ok") and row.get("severity") == "warning":
            risks.append({"code": row.get("id"), "severity": "warning",
                          "message": row.get("message")})
    return {
        "reported": reported,
        "unreported": unreported,
        "assumptions": assumptions,
        "risks": risks,
        "policy": ("Numbers, units and figure/table labels are copied from the parsed source; "
                   "anything not found in the source is listed here instead of being invented."),
    }


def build_compliance(spec, plan, check):
    cons = (spec or {}).get("constraints") or {}
    slides = (plan or {}).get("slides") or []
    max_bullets = int(cons.get("max_bullets") or 4)
    max_chars = int(cons.get("max_chars_per_bullet") or 110)
    body = [s for s in slides if s.get("role") != "title"]
    return {
        "slide_count": {"value": len(slides),
                        "constraint": cons.get("slide_count"),
                        "ok": (cons.get("slide_count") or {}).get("min", 0) <= len(slides)
                              <= ((cons.get("slide_count") or {}).get("max") or 10 ** 6)},
        "bullets_per_slide": {"max": max(len(s.get("bullets") or []) for s in body) if body else 0,
                              "constraint": max_bullets,
                              "ok": all(len(s.get("bullets") or []) <= max_bullets for s in body)},
        "bullet_chars": {"max": max([len(b) for s in body for b in (s.get("bullets") or [])] or [0]),
                         "constraint": max_chars,
                         "ok": all(len(b) <= max_chars for s in body for b in (s.get("bullets") or []))},
        "notes_on_every_slide": {"ok": all((s.get("notes") or "").strip() for s in slides)},
        "claim_on_every_slide": {"ok": all((s.get("claim") or "").strip() for s in slides)},
        "evidence_on_every_body_slide": {"ok": all(bool(s.get("evidence")) for s in body)},
        "numeric_fidelity": {"ok": bool(check and check.get("status") == "pass"),
                             "note": "checked by check_deck.py against spec numbers"},
    }


def build_result(spec, plan, check, deck_path):
    case = (spec or {}).get("case") or {}
    cons = (spec or {}).get("constraints") or {}
    contract = cons.get("output_contract") or {}
    required = contract.get("required_fields") or DEFAULT_REQUIRED
    resolved = {
        "case_id": case.get("case_id") or (plan or {}).get("case_id"),
        "status": None,  # set after everything else is known
        "main_result": summarise_main_result(plan, spec, deck_path, check),
        "evidence_map": (plan or {}).get("evidence_map") or {},
        "render_record": {
            "writer": (plan or {}).get("writer") or (plan or {}).get("render", {}).get("writer"),
            "template": (plan or {}).get("template") or (plan or {}).get("render", {}).get("template"),
            "slide_size_in": (plan or {}).get("render", {}).get("slide_size_in"),
            "fonts": (plan or {}).get("render", {}).get("fonts"),
            "built_at": (plan or {}).get("build", {}).get("built_at"),
            "layout_check": (plan or {}).get("layout_check"),
            "zip_entries": (plan or {}).get("build", {}).get("zip_entries"),
            "deck_sha256": (plan or {}).get("build", {}).get("deck_sha256"),
            "deck_bytes": (plan or {}).get("build", {}).get("deck_bytes"),
            "actual_slide_count": (plan or {}).get("build", {}).get("actual_slide_count"),
        },
        "uncertainty": build_uncertainty(spec, plan, check),
        "sources": [dict(m) for m in (case.get("materials") or [])],
        "slides": slide_rows(plan),
        "compliance": build_compliance(spec, plan, check),
        "check": check,
        "budget": {
            "model_requests_allowed": ((cons.get("budget") or {}).get("model_requests") or 64),
            "model_requests_used": 0,
            "seconds_allowed": ((cons.get("budget") or {}).get("seconds") or 900),
            "tokens_per_response": ((cons.get("budget") or {}).get("tokens_per_response") or 16384),
            "note": "the pipeline is deterministic (stdlib only) and makes no model calls",
        },
        "diagnostics": (spec or {}).get("diagnostics") or [],
    }
    unresolved = []
    for field in required:
        if field not in resolved:
            resolved[field] = None
            unresolved.append(field)
    check_ok = bool(check and check.get("status") == "pass")
    contract_ok = not unresolved
    if check_ok and contract_ok:
        status = "ok"
    elif not check_ok and not contract_ok:
        status = "failed"
    else:
        status = "partial"
    resolved["status"] = status
    resolved["contract"] = {
        "declared_in_case": bool(contract.get("declared_in_case")),
        "required_fields": required,
        "unresolved_fields": unresolved,
        "satisfied": contract_ok,
        "note": contract.get("notes"),
    }
    resolved["schema_version"] = "1.0"
    resolved["skill_version"] = (spec or {}).get("skill_version") or (plan or {}).get("skill_version")
    resolved["generated_at"] = now_iso()
    return resolved, status, check_ok, contract_ok


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="assemble_result.py",
        description="Merge spec.json, deck_plan.json, check.json and the built .pptx "
                    "into result.json (honest status: ok / partial / failed).")
    p.add_argument("--spec", required=True, help="spec.json from extract_spec.py")
    p.add_argument("--plan", required=True, help="deck_plan.json from build_deck.py")
    p.add_argument("--deck", required=True, help="built .pptx")
    p.add_argument("--check", default=None, help="check.json from check_deck.py (optional but recommended)")
    p.add_argument("--out", required=True, help="path of the result.json to write")
    p.add_argument("--copy-deck", action="store_true",
                   help="copy the deck next to result.json so the delivery folder is self-contained")
    p.add_argument("--case-id", default=None, help="override the case id in the result")
    p.add_argument("--quiet", action="store_true", help="only print the summary line")
    args = p.parse_args(argv)

    spec = load_json(args.spec, "spec")
    plan = load_json(args.plan, "plan")
    check = load_json(args.check, "check") if args.check else None
    if not os.path.isfile(args.deck):
        return die("deck not found: %s" % args.deck, 2)

    result, status, check_ok, contract_ok = build_result(spec, plan, check, args.deck)
    if args.case_id:
        result["case_id"] = args.case_id

    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    deck_delivered = args.deck
    if args.copy_deck:
        target = os.path.join(out_dir, os.path.basename(args.deck))
        if os.path.abspath(target) != os.path.abspath(args.deck):
            shutil.copyfile(args.deck, target)
        deck_delivered = target
        result["main_result"]["deck_path"] = os.path.abspath(target)

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")

    if not args.quiet:
        if not check_ok:
            sys.stderr.write("WARN deck check did not pass; result status=%s\n" % status)
        for field in result["contract"]["unresolved_fields"]:
            sys.stderr.write("WARN contract field not produced: %s\n" % field)
    print("result=%s status=%s slides=%s deck=%s"
          % (args.out, status, result["main_result"]["slide_count"], deck_delivered))
    if status == "ok":
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
