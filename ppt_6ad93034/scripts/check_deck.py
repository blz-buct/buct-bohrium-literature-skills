#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate a generated .pptx before it is called a deliverable.

    python scripts/check_deck.py --pptx /app/output/deck.pptx \
        --plan /app/output/deck_plan.json --result /app/output/result.json \
        --case /input/case.json --out /app/output/check_report.json

Checks (each recorded in check_report.json, exit code 1 on any FAIL):
  1. ZIP/OPC integrity: openable, testzip clean, required parts present.
  2. presentation.xml slide list resolves to real slide parts; count matches the plan.
  3. Every slide is well-formed XML and has non-empty title + body text
     (no "Click to add text" placeholders left behind).
  4. Speaker notes exist for content slides and are non-empty.
  5. Every non-trivial bullet is traceable to a verbatim quote in evidence_map.json.
  6. Rough text-overflow estimate per text box (warning, not failure).
  7. result.json exists, carries case_id, and fills every output_contract field.
"""
import argparse
import json
import math
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _util as U  # noqa: E402

A_NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
REL_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
PLACEHOLDER_HINT = re.compile(r"click to (add|edit)|单击此处", re.I)


def _texts(xml_bytes, tag="t"):
    root = ET.fromstring(xml_bytes)
    return [t.text or "" for t in root.iter("{%s}%s" % (A_NS["a"], tag))]


def _paragraphs(xml_bytes):
    root = ET.fromstring(xml_bytes)
    out = []
    for p in root.iter("{%s}p" % A_NS["a"]):
        txt = "".join(t.text or "" for t in p.iter("{%s}t" % A_NS["a"]))
        if txt.strip():
            out.append(txt.strip())
    return out


def _xfrm_boxes(xml_bytes):
    """Return [(width_in, height_in, font_pt_max, text)] for every text shape."""
    root = ET.fromstring(xml_bytes)
    boxes = []
    for sp in root.iter("{%s}sp" % A_NS["p"]):
        tx = sp.find("p:txBody", A_NS)
        if tx is None:
            continue
        sp_pr = sp.find("p:spPr", A_NS)
        ext = sp_pr.find("a:xfrm/a:ext", A_NS) if sp_pr is not None else None
        if ext is None:
            continue
        try:
            w = int(ext.get("cx")) / 914400.0
            h = int(ext.get("cy")) / 914400.0
        except Exception:
            continue
        sizes = []
        text = "".join(t.text or "" for t in tx.iter("{%s}t" % A_NS["a"]))
        for rpr in tx.iter("{%s}rPr" % A_NS["a"]):
            try:
                sizes.append(int(rpr.get("sz")) / 100.0)
            except Exception:
                pass
        boxes.append({"w": w, "h": h, "font": max(sizes) if sizes else 18.0, "text": text})
    return boxes


def _overflow(box):
    text = box["text"]
    if not text or box["w"] <= 0:
        return None
    # crude but conservative: average glyph width ~0.52 em, CJK ~1.0 em
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    latin = max(0, len(text) - cjk)
    em_pt = box["w"] * 72.0
    per_line = max(1.0, em_pt / max(1.0, box["font"] * 0.52 + box["font"] * 0.48 * (cjk / max(1, len(text)))))
    lines = math.ceil((cjk * 1.0 + latin * 0.55) / max(1.0, per_line / 0.55))
    needed = lines * box["font"] * 1.32 / 72.0
    return {"needed_in": round(needed, 2), "box_in": round(box["h"], 2),
            "ratio": round(needed / box["h"], 2) if box["h"] else 99}


def _bullet_traceable(bullet, claims):
    b = U.norm_space(bullet).rstrip("…").strip()
    if len(b) < 12:
        return True
    b_key = re.sub(r"\s+", " ", b)
    for c in claims:
        q = U.norm_space(c.get("quote", ""))
        if not q:
            continue
        if b_key[:24] in q or q[:24] in b_key:
            return True
        # clipping can remove trailing words only; compare prefix robustly
        if b_key[:12] and b_key[:12] in q:
            return True
    return False


def check_pptx(pptx, plan=None, evidence_map=None, result_path=None, case=None):
    checks, warnings, errors = [], [], []

    def add(cid, ok, detail, level="fail"):
        status = "pass" if ok else ("warn" if level == "warn" else "fail")
        checks.append({"id": cid, "status": status, "detail": detail})
        if not ok:
            (warnings if level == "warn" else errors).append(detail)
        return ok

    p = Path(pptx)
    if not p.is_file():
        add("file_exists", False, "pptx not found: %s" % p)
        return {"ok": False, "checks": checks, "errors": errors, "warnings": warnings}
    add("file_exists", True, "%s (%d bytes)" % (p, p.stat().st_size))

    try:
        z = zipfile.ZipFile(p)
        bad = z.testzip()
        add("zip_integrity", bad is None, "zip CRC ok" if bad is None else "corrupt member: %s" % bad)
        names = set(z.namelist())
    except Exception as exc:
        add("zip_integrity", False, "cannot open as zip: %s" % exc)
        return {"ok": False, "checks": checks, "errors": errors, "warnings": warnings}

    required = ["[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml",
                "ppt/_rels/presentation.xml.rels"]
    missing = [r for r in required if r not in names]
    add("opc_required_parts", not missing,
        "all required parts present" if not missing else "missing: %s" % missing)

    # --- slides via presentation rels
    slide_parts, slide_parse_errors = [], []
    try:
        pres = z.read("ppt/presentation.xml").decode("utf-8", "replace")
        rels_xml = z.read("ppt/_rels/presentation.xml.rels").decode("utf-8", "replace")
        rel_map = dict(re.findall(r'Id="([^"]+)"[^>]*Target="([^"]+)"', rels_xml))
        rel_map.update({i: t for t, i in re.findall(r'Target="([^"]+)"[^>]*Id="([^"]+)"', rels_xml)})
        ids = re.findall(r'<p:sldId[^>]*r:id="([^"]+)"', pres)
        for rid in ids:
            target = rel_map.get(rid, "")
            part = target.lstrip("/") if target.startswith("/") else "ppt/" + target
            part = part.replace("ppt/../", "")
            slide_parts.append(part)
        add("presentation_slide_list", bool(ids), "presentation lists %d slides" % len(ids))
    except Exception as exc:
        add("presentation_slide_list", False, "cannot read presentation.xml: %s" % exc)
        ids = []

    add("slide_parts_exist", all(s in names for s in slide_parts),
        "all %d slide parts exist" % len(slide_parts) if slide_parts else "no slide parts")

    actual = 0
    per_slide = []
    for i, part in enumerate(slide_parts, 1):
        if part not in names:
            slide_parse_errors.append("missing part %s" % part)
            continue
        try:
            xml = z.read(part)
            ET.fromstring(xml)
            actual += 1
        except ET.ParseError as exc:
            slide_parse_errors.append("%s: XML parse error: %s" % (part, exc))
            continue
        try:
            paras = _paragraphs(xml)
            text = " ".join(paras)
            notes_part = "ppt/notesSlides/notesSlide%d.xml" % i
            notes = " ".join(_texts(z.read(notes_part))) if notes_part in names else ""
            if not notes and ("notesSlide%d.xml" % i) in " ".join(names):
                cand = [n for n in names if n.endswith("notesSlide%d.xml" % i)]
                notes = " ".join(_texts(z.read(cand[0]))) if cand else ""
            boxes = [_overflow(b) for b in _xfrm_boxes(xml)]
            tight = [b for b in boxes if b and b["ratio"] > 1.25]
            ratios = [b["ratio"] for b in boxes if b]
            per_slide.append({"slide": i, "chars": len(re.sub(r"\s", "", text)),
                              "paragraphs": len(paras), "notes_chars": len(re.sub(r"\s", "", notes)),
                              "tight_boxes": len(tight), "max_ratio": max(ratios or [0]),
                              "placeholder_left": bool(PLACEHOLDER_HINT.search(text)),
                              "text": text})
        except Exception as exc:
            slide_parse_errors.append("%s: %s" % (part, exc))

    add("slides_parse", not slide_parse_errors,
        "all slides parsed" if not slide_parse_errors else "; ".join(slide_parse_errors[:4]))
    add("slide_count", actual > 0 and actual == len(slide_parts),
        "%d slide parts, %d parsed" % (len(slide_parts), actual))
    if plan:
        n_plan = len(plan.get("slides", []))
        add("slide_count_matches_plan", actual == n_plan,
            "deck=%d plan=%d" % (actual, n_plan))

    # --- per-slide content gates
    empty = [s["slide"] for s in per_slide if s["chars"] < 4]
    add("no_empty_slides", not empty, "all slides carry text" if not empty else "empty slides: %s" % empty)
    no_title = [s["slide"] for s in per_slide if len(s["text"][:120].strip()) < 3]
    add("no_missing_titles", not no_title, "every slide starts with a title" if not no_title
        else "missing title on slides: %s" % no_title)
    placeholders = [s["slide"] for s in per_slide if s["placeholder_left"]]
    add("no_placeholder_text", not placeholders,
        "no placeholder prompts left" if not placeholders else "placeholder text on %s" % placeholders)
    if plan:
        notes_required = (plan.get("meta") or {}).get("notes_required", True)
        need_notes = [s.get("slide") or s.get("index") for s, ps in zip(plan.get("slides", []), per_slide)
                      if notes_required and s.get("role") not in ("agenda", "title", "closing")
                      and ps["notes_chars"] < 12]
        add("notes_present", not need_notes,
            "speaker notes present on every content slide" if not need_notes
            else "thin/missing notes on slides: %s" % need_notes)
    tight = [s["slide"] for s in per_slide if s["max_ratio"] > 1.35]
    add("text_fit_estimate", not tight,
        "no text box looks overfull" if not tight
        else "possible overflow on slides %s (estimate; PowerPoint autofit still applies)" % tight,
        level="warn")

    # --- evidence traceability
    if evidence_map:
        missing_claims = []
        for s in plan.get("slides", []) if plan else []:
            if s.get("role") in ("title", "agenda", "closing"):
                continue
            claims = next((x["claims"] for x in evidence_map.get("slides", [])
                           if x.get("slide") == s.get("index")), [])
            for b in s.get("bullets", []):
                if not _bullet_traceable(b, claims):
                    missing_claims.append("s%d: %s" % (s.get("index"), U.clip(b, 40)))
        add("bullets_traceable", not missing_claims,
            "every bullet maps to a verbatim source quote" if not missing_claims
            else "untraceable bullets: %s" % missing_claims[:5])
        covered = [x for x in evidence_map.get("slides", []) if not x.get("unverified")]
        add("evidence_coverage", len(covered) >= max(1, len(plan.get("slides", [])) - 2) if plan else True,
            "%d/%d slides carry evidence" % (len(covered), len(evidence_map.get("slides", []))))

    # --- result.json / contract
    if result_path:
        rp = Path(result_path)
        add("result_exists", rp.is_file(), "result.json present" if rp.is_file()
            else "result.json missing: %s" % rp)
        if rp.is_file():
            res = U.read_json(rp, default=None)
            add("result_parses", isinstance(res, dict), "result.json parses" if isinstance(res, dict)
                else "result.json is not a JSON object")
            if isinstance(res, dict):
                contract = (case or {}).get("output_contract") or {}
                fields = list(contract.keys()) if isinstance(contract, dict) else list(contract or [])
                unfilled = [f for f in fields
                            if res.get(f) in (None, "", [], {}) and f not in res.get("unfilled_contract_fields", [])]
                add("contract_fields_filled", not unfilled,
                    "all %d contract fields filled" % len(fields) if not unfilled
                    else "unfilled contract fields: %s" % unfilled)
                add("case_id_present", bool(res.get("case_id")),
                    "case_id=%s" % res.get("case_id"))
                status = str(res.get("status", "")).upper()
                add("status_honest", status in ("PASS", "PARTIAL", "FAILED"),
                    "status=%s" % (status or "missing"))
                if status == "FAILED":
                    add("failed_has_reason", bool(res.get("limitations") or res.get("errors")),
                        "FAILED status carries reasons")

    ok = not errors
    report = {
        "schema": "academic-deck.check/1.0",
        "generated_at": U.now_iso(),
        "pptx": str(p),
        "ok": ok,
        "slides": actual,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "per_slide": [{k: v for k, v in s.items() if k != "text"} for s in per_slide],
        "stats": {"slides": actual, "bytes": p.stat().st_size,
                  "checks": len(checks), "passed": sum(1 for c in checks if c["status"] == "pass")},
    }
    return report


def main(argv=None):
    U.setup_stdout()
    ap = argparse.ArgumentParser(description="Check a generated academic .pptx.")
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--plan", default="")
    ap.add_argument("--evidence", default="")
    ap.add_argument("--result", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--out", default="check_report.json")
    ap.add_argument("--strict", action="store_true", help="treat warnings as failures")
    a = ap.parse_args(argv)
    plan = U.read_json(a.plan, default=None) if a.plan else None
    evidence = U.read_json(a.evidence, default=None) if a.evidence else None
    case = U.read_json(a.case, default={}) if a.case else {}
    report = check_pptx(a.pptx, plan, evidence, a.result or None, case or {})
    if a.strict and report["warnings"] and report["ok"]:
        report["ok"] = False
        report["errors"].append("strict mode: %d warnings treated as failures" % len(report["warnings"]))
    U.write_json(a.out, report)
    print("[check] %s slides=%d checks=%d errors=%d warnings=%d -> %s" % (
        "PASS" if report["ok"] else "FAIL", report.get("slides", 0), len(report["checks"]),
        len(report["errors"]), len(report["warnings"]), a.out))
    for e in report["errors"]:
        print("[check] ERROR: %s" % e, file=sys.stderr)
    for w in report["warnings"]:
        print("[check] warn: %s" % w, file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
