#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_deck.py -- verify a built .pptx against the spec, the plan and the rules.

The checker is deliberately independent of python-pptx: it reads the OOXML
package with ``zipfile`` + ``xml.etree`` so it runs on a bare Python 3 box and
also validates decks written by ``ooxml_fallback.py``.

Exit codes
----------
0  every check passed (warnings allowed unless ``--strict``)
1  at least one check failed (wrong slide count, missing claim/notes/evidence,
   fabricated number, empty slide, corrupt package, ...)
2  usage error or missing input file

Typical use
-----------
    python check_deck.py --deck /app/work/deck.pptx --plan /app/work/deck_plan.json \\
        --spec /app/work/spec.json --report /app/work/check.json

The JSON report is what ``assemble_result.py`` copies into ``result.json``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
SLIDE_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
NOTES_RE = re.compile(r"^ppt/notesSlides/notesSlide(\d+)\.xml$")


def die(msg, code=2):
    sys.stderr.write("ERROR: %s\n" % msg)
    return code


def load_json(path, label):
    if not path:
        return None
    if not os.path.isfile(path):
        raise SystemExit(die("%s not found: %s" % (label, path), 2))
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except ValueError as exc:
        raise SystemExit(die("%s is not valid JSON: %s" % (label, exc), 2))
    except OSError as exc:
        raise SystemExit(die("cannot read %s: %s" % (label, exc), 2))


def norm(text):
    return re.sub(r"\s+", " ", (text or "")).strip()


def squeeze(text):
    return re.sub(r"[\s\u3000]+", "", (text or "")).lower()


def sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# OOXML text extraction (stdlib only)
# ---------------------------------------------------------------------------


def read_deck(path):
    """Return {slides:[{index,text,notes,shape_texts,min_size}], ...}."""
    result = {"ok": True, "errors": [], "slides": [], "entries": 0,
              "slide_count": 0, "has_notes_master": False}
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        result["ok"] = False
        result["errors"].append("not a zip package: %s" % exc)
        return result
    except OSError as exc:
        result["ok"] = False
        result["errors"].append("cannot open deck: %s" % exc)
        return result
    with zf:
        bad = zf.testzip()
        if bad:
            result["ok"] = False
            result["errors"].append("corrupt zip member: %s" % bad)
        names = zf.namelist()
        result["entries"] = len(names)
        result["has_notes_master"] = "ppt/notesMasters/notesMaster1.xml" in names
        slide_names = []
        for name in names:
            m = SLIDE_RE.match(name)
            if m:
                slide_names.append((int(m.group(1)), name))
        slide_names.sort()
        result["slide_count"] = len(slide_names)
        notes = {}
        for name in names:
            m = NOTES_RE.match(name)
            if m:
                notes[int(m.group(1))] = name
        for index, name in slide_names:
            try:
                root = ET.fromstring(zf.read(name))
            except ET.ParseError as exc:
                result["ok"] = False
                result["errors"].append("invalid XML in %s: %s" % (name, exc))
                continue
            runs, texts, sizes = [], [], []
            for t in root.iter("{%s}t" % NS["a"]):
                if t.text:
                    texts.append(t.text)
                    runs.append(t.text)
            for rpr in root.iter("{%s}rPr" % NS["a"]):
                if rpr.get("sz"):
                    try:
                        sizes.append(int(rpr.get("sz")) / 100.0)
                    except ValueError:
                        pass
            note_text = ""
            note_name = notes.get(index)
            if note_name:
                try:
                    nroot = ET.fromstring(zf.read(note_name))
                    note_text = norm(" ".join(t.text for t in nroot.iter("{%s}t" % NS["a"])
                                              if t.text))
                except ET.ParseError as exc:
                    result["ok"] = False
                    result["errors"].append("invalid XML in %s: %s" % (note_name, exc))
            result["slides"].append({
                "index": index, "text": norm(" ".join(texts)), "runs": texts,
                "notes": note_text, "min_font_pt": min(sizes) if sizes else None,
                "notes_part": note_name,
            })
        result["parts"] = names
    # declared slide count in presentation.xml must agree with part count
    try:
        with zipfile.ZipFile(path) as zf:
            proot = ET.fromstring(zf.read("ppt/presentation.xml"))
            declared = len(list(proot.iter("{%s}sldId" % NS["p"])))
            if declared != result["slide_count"]:
                result["ok"] = False
                result["errors"].append(
                    "presentation.xml declares %d slides but %d slide parts exist"
                    % (declared, result["slide_count"]))
            sld_sz = next(proot.iter("{%s}sldSz" % NS["p"]), None)
            if sld_sz is not None:
                result["slide_size_emu"] = [int(sld_sz.get("cx") or 0),
                                            int(sld_sz.get("cy") or 0)]
    except (KeyError, ET.ParseError, zipfile.BadZipFile):
        pass  # reported by the zip/XML checks above
    return result


# ---------------------------------------------------------------------------
# checks
# ---------------------------------------------------------------------------


class Checker:
    def __init__(self):
        self.checks = []

    def add(self, cid, severity, ok, message, **extra):
        row = {"id": cid, "severity": severity, "ok": bool(ok), "message": message}
        row.update(extra)
        self.checks.append(row)
        return ok

    def error(self, cid, ok, message, **extra):
        return self.add(cid, "error", ok, message, **extra)

    def warn(self, cid, ok, message, **extra):
        return self.add(cid, "warning", ok, message, **extra)

    def failures(self):
        return [c for c in self.checks if c["severity"] == "error" and not c["ok"]]

    def warnings(self):
        return [c for c in self.checks if c["severity"] == "warning" and not c["ok"]]


def number_tokens(text):
    """Numeric tokens that carry a unit, a decimal or a comma group."""
    out = []
    for m in re.finditer(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+\.\d+|\d+)\s*"
                         r"(%|x|X|ms|s|GB|MB|KB|TB|B|W|kW|h|min|hours|points|pt)?(?![\w.])",
                         text or ""):
        raw = m.group(1) + (m.group(2) or "")
        if m.group(2) or "." in m.group(1) or "," in m.group(1):
            out.append(raw)
    return out


def canonical(token):
    t = token.replace(",", "").replace(" ", "")
    t = re.sub(r"(?i)hours$", "h", t)
    t = re.sub(r"(?i)points$", "pt", t)
    t = t.rstrip(".")
    return t.lower()


def allowed_numbers(spec):
    """Numeric tokens a slide may quote: extracted facts plus every token that
    literally occurs in the source sentences (so a value the extractor missed is
    not reported as fabricated), plus the talk duration shown on the title page."""
    allowed = set()
    source = (spec or {}).get("source") or {}
    for item in source.get("numbers") or []:
        if item.get("canonical"):
            allowed.add(canonical(item["canonical"]))
    texts = [source.get("abstract") or ""]
    texts.extend(s.get("text") or "" for s in source.get("sentences") or [])
    for para_sec in source.get("sections") or []:
        texts.extend(p.get("text") or "" for p in para_sec.get("paragraphs") or [])
    blob = " ".join(texts)
    allowed.update(canonical(t) for t in number_tokens(blob))
    duration = ((spec or {}).get("case") or {}).get("duration_minutes")
    if duration:
        allowed.add(canonical("%dmin" % int(duration)))
    return allowed


def check(deck_path, spec, plan, expect_slides=None, strict=False):
    ck = Checker()
    ck.error("deck_exists", os.path.isfile(deck_path), "deck file exists: %s" % deck_path)
    if not os.path.isfile(deck_path):
        return ck, {"deck": deck_path}
    size = os.path.getsize(deck_path)
    ck.error("deck_nonempty", size > 1000, "deck size %d bytes" % size)
    deck = read_deck(deck_path)
    ck.error("deck_zip", deck["ok"], "; ".join(deck["errors"]) or "zip opens and every XML part parses")
    ck.error("deck_slide_parts", deck["slide_count"] > 0,
             "%d slide parts found" % deck["slide_count"])
    ck.error("deck_notes_parts", deck["has_notes_master"] or all(s["notes_part"] for s in deck["slides"]),
             "speaker notes present for %d/%d slides"
             % (sum(1 for s in deck["slides"] if s["notes_part"]), deck["slide_count"]))
    if deck.get("slide_size_emu"):
        w, h = deck["slide_size_emu"]
        ck.warn("deck_aspect_16x9", abs(w / float(h or 1) - 16 / 9.0) < 0.02,
                "slide size %dx%d EMU (ratio %.3f)" % (w, h, w / float(h or 1)))

    plan_slides = (plan or {}).get("slides") or []
    cons = (spec or {}).get("constraints") or {}
    sc = cons.get("slide_count") or {}
    min_s, max_s = sc.get("min"), sc.get("max")
    count = deck["slide_count"]

    # --- slide count -------------------------------------------------------
    if expect_slides is not None:
        ck.error("slide_count_expect", count == expect_slides,
                 "expected %d slides, deck has %d" % (expect_slides, count))
    if plan_slides:
        ck.error("slide_count_plan", count == len(plan_slides),
                 "plan has %d slides, deck has %d" % (len(plan_slides), count))
    if min_s is not None and count < min_s:
        ck.error("slide_count_min", False, "deck has %d slides, minimum is %s" % (count, min_s))
    elif min_s is not None:
        ck.error("slide_count_min", True, "deck has %d slides >= min %s" % (count, min_s))
    if max_s is not None and count > max_s:
        ck.error("slide_count_max", False, "deck has %d slides, maximum is %s" % (count, max_s))
    elif max_s is not None:
        ck.error("slide_count_max", True, "deck has %d slides <= max %s" % (count, max_s))

    max_bullets = int(cons.get("max_bullets") or 4)
    max_chars = int(cons.get("max_chars_per_bullet") or 110)
    require_notes = bool(cons.get("require_notes", True))
    require_evidence = bool(cons.get("require_evidence", True))

    spec_numbers = allowed_numbers(spec)
    check_numbers = bool(spec_numbers)

    # --- per slide ---------------------------------------------------------
    by_index = {s["index"]: s for s in deck["slides"]}
    for pos, slide in enumerate(plan_slides, start=1):
        idx = int(slide.get("index") or pos)
        built = by_index.get(idx) or {}
        tag = "slide%02d" % idx
        title = norm(slide.get("title"))
        claim = norm(slide.get("claim"))
        bullets = [norm(b) for b in (slide.get("bullets") or []) if norm(b)]
        notes = norm(slide.get("notes"))
        evidence = slide.get("evidence") or []
        text = built.get("text") or ""
        ck.error("%s_present" % tag, bool(text), "slide %d has text in the deck" % idx)
        ck.error("%s_title" % tag, bool(title), "slide %d has a title" % idx)
        ck.error("%s_claim" % tag, bool(claim), "slide %d has a one-line claim" % idx)
        if slide.get("role") != "title":
            ck.error("%s_bullets" % tag, 1 <= len(bullets) <= max_bullets,
                     "slide %d carries %d bullets (limit %d)" % (idx, len(bullets), max_bullets))
            ck.error("%s_no_duplicate_bullets" % tag,
                     len({squeeze(b) for b in bullets}) == len(bullets),
                     "slide %d bullets are unique" % idx)
            long_bullets = [b for b in bullets if len(b) > max_chars]
            ck.error("%s_bullet_length" % tag, not long_bullets,
                     "slide %d bullets <= %d chars%s" % (
                         idx, max_chars,
                         ("" if not long_bullets else "; too long: %s"
                          % ", ".join("%dch" % len(b) for b in long_bullets))))
        ck.error("%s_claim_not_bullet" % tag,
                 squeeze(claim) not in {squeeze(b) for b in bullets},
                 "slide %d claim is not repeated as a bullet" % idx)
        if require_notes:
            ck.error("%s_notes" % tag, len(notes) >= 40,
                     "slide %d notes cover focus/delivery/evidence (%d chars)" % (idx, len(notes)))
        if require_evidence and slide.get("role") != "title":
            ck.error("%s_evidence" % tag, len(evidence) >= 1,
                     "slide %d has %d source evidence rows" % (idx, len(evidence)))
        for ev in evidence:
            ck.warn("%s_%s_quote" % (tag, ev.get("source_id", "ev")),
                    bool(norm(ev.get("quote"))), "evidence quote is non-empty for %s"
                    % ev.get("source_id"))
        # claim must actually be on the slide (first characters survive wrapping)
        probe = squeeze(claim)[:24]
        ck.error("%s_claim_on_deck" % tag,
                 not probe or squeeze(text).find(probe) >= 0,
                 "slide %d claim text found in the deck XML" % idx)
        if check_numbers:
            text_for_numbers = " ".join([claim] + bullets)
            unknown = [t for t in number_tokens(text_for_numbers)
                       if canonical(t) not in spec_numbers]
            ck.error("%s_numbers_from_source" % tag, not unknown,
                     "slide %d numbers all appear in the source%s"
                     % (idx, "" if not unknown else ": CHECK %s" % ", ".join(sorted(set(unknown)))))
        if built.get("min_font_pt") is not None:
            ck.warn("%s_font_floor" % tag, built["min_font_pt"] >= 8,
                    "slide %d smallest font %.1f pt" % (idx, built["min_font_pt"]))

    # One claim per page means no two pages may carry the same claim.
    claim_seen, duplicated = {}, []
    for slide in plan_slides:
        key = squeeze(slide.get("claim"))
        if key and key in claim_seen:
            duplicated.append("slides %s/%s" % (claim_seen[key], slide.get("index")))
        elif key:
            claim_seen[key] = slide.get("index")
    ck.warn("plan_duplicate_claims", not duplicated,
            "every page carries a distinct claim%s"
            % ("" if not duplicated else ": repeated on " + ", ".join(duplicated)))

    # --- plan / build consistency -----------------------------------------
    build = (plan or {}).get("build") or {}
    if build.get("actual_slide_count"):
        ck.error("plan_slide_count", int(build["actual_slide_count"]) == len(plan_slides),
                 "plan build.actual_slide_count matches slides")
    if build.get("deck_sha256") and os.path.isfile(deck_path):
        actual = sha256_file(deck_path)
        match = actual == build["deck_sha256"]
        ck.warn("plan_deck_sha256", match,
                "deck sha256 %s plan (%s)" % ("matches" if match else "differs from",
                                              actual[:16]))
    if (plan or {}).get("evidence_map") is not None:
        ck.error("plan_evidence_map", len(plan["evidence_map"]) == len(plan_slides),
                 "evidence_map covers %d/%d slides"
                 % (len(plan.get("evidence_map") or {}), len(plan_slides)))
    if (plan or {}).get("layout_check") is not None:
        over = (plan["layout_check"] or {}).get("overflow_findings") or []
        ck.error("layout_overflow", not over,
                 "no text box overflows the slide (findings: %d)" % len(over))
    if plan and plan.get("status") and plan["status"] != "ok":
        ck.warn("plan_status", False, "plan status is '%s'" % plan["status"])

    # --- spec sanity ------------------------------------------------------
    if spec:
        ck.error("spec_case_id", bool((spec.get("case") or {}).get("case_id")),
                 "spec has a case id")
        ck.error("spec_has_source", bool((spec.get("source") or {}).get("sentences")),
                 "spec carries extracted sentences (%d)"
                 % len((spec.get("source") or {}).get("sentences") or []))
        ck.error("spec_has_numbers", bool((spec.get("source") or {}).get("numbers")),
                 "spec carries numeric facts (%d)"
                 % len((spec.get("source") or {}).get("numbers") or []))
    return ck, {"deck": deck, "size": size}


def status_of(ck, strict):
    failures = ck.failures()
    warnings = ck.warnings()
    if failures:
        return "fail"
    if strict and warnings:
        return "fail"
    return "pass"


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="check_deck.py",
        description="Check a built deck against spec/plan constraints: slide count, "
                    "claims, bullets, notes, evidence, numeric fidelity, OOXML validity. "
                    "Exit 1 on failed checks, 2 on usage errors.")
    p.add_argument("--deck", required=True, help="path to the .pptx to check")
    p.add_argument("--spec", default=None, help="spec.json from extract_spec.py")
    p.add_argument("--plan", default=None, help="deck_plan.json from build_deck.py")
    p.add_argument("--report", default=None, help="write the JSON check report here")
    p.add_argument("--expect-slides", type=int, default=None,
                   help="hard-required slide count (e.g. the organizer requirement)")
    p.add_argument("--strict", action="store_true", help="treat warnings as failures")
    p.add_argument("--quiet", action="store_true", help="only print the summary line")
    args = p.parse_args(argv)

    if args.expect_slides is not None and args.expect_slides < 1:
        return die("--expect-slides must be >= 1", 2)
    if not args.deck:
        return die("--deck is required", 2)

    spec = load_json(args.spec, "spec")
    plan = load_json(args.plan, "plan")
    if plan is None and spec is None and args.expect_slides is None:
        return die("give at least one of --spec, --plan or --expect-slides", 2)

    ck, info = check(args.deck, spec, plan, args.expect_slides, args.strict)
    status = status_of(ck, args.strict)
    report = {
        "schema_version": "1.0",
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(timespec="seconds"),
        "status": status,
        "deck": os.path.abspath(args.deck),
        "spec": os.path.abspath(args.spec) if args.spec else None,
        "plan": os.path.abspath(args.plan) if args.plan else None,
        "deck_sha256": sha256_file(args.deck) if os.path.isfile(args.deck) else None,
        "deck_bytes": os.path.getsize(args.deck) if os.path.isfile(args.deck) else None,
        "slide_count": (info.get("deck") or {}).get("slide_count"),
        "expect_slides": args.expect_slides,
        "strict": bool(args.strict),
        "summary": {
            "checks": len(ck.checks),
            "passed": len([c for c in ck.checks if c["ok"]]),
            "errors": len([c for c in ck.checks if c["severity"] == "error" and not c["ok"]]),
            "warnings": len([c for c in ck.checks if c["severity"] == "warning" and not c["ok"]]),
        },
        "checks": ck.checks,
        "failures": [c for c in ck.failures()],
    }
    if args.report:
        ensure = os.path.dirname(os.path.abspath(args.report))
        if ensure and not os.path.isdir(ensure):
            os.makedirs(ensure, exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2, sort_keys=True)
            fh.write("\n")

    if not args.quiet:
        for row in report["failures"]:
            sys.stderr.write("FAIL %-34s %s\n" % (row["id"], row["message"]))
        for row in ck.warnings():
            sys.stderr.write("WARN %-34s %s\n" % (row["id"], row["message"]))
    print("%s deck=%s slides=%s checks=%d errors=%d warnings=%d"
          % (status.upper(), args.deck, report["slide_count"],
             report["summary"]["checks"], report["summary"]["errors"],
             report["summary"]["warnings"]))
    return 0 if status == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
