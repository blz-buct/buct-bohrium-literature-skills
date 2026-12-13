#!/usr/bin/env python3
"""Validate a slide outline JSON before building the deck.

Checks (FAIL blocks the build, WARN must be fixed or justified):
- slide budget vs duration/audience and any fixed slide count
- one claim per slide: titles are conclusions, not section labels
- bullet discipline: <=6 per slide, short lines, font-floor overflow risk
- evidence: every content slide links to paper fig/table/section/page;
  every number on a slide appears in its evidence quote or the source
- figure/table refs exist in the paper inventory (no invented Fig. 7)
- speaker notes exist, are long enough, and do not copy the bullets
- a limitations/conditions slide is present; timing sums to the budget

Usage: validate_outline.py --outline outline.json
       [--inventory paper_inventory.json] [--source source.txt]
       [--out outline_check.json]
"""
import argparse, json, re, sys
from pathlib import Path

GENERIC = {"introduction", "background", "methods", "method", "results",
           "result", "discussion", "conclusion", "conclusions", "summary",
           "overview", "experiment", "experiments", "引言", "背景", "方法",
           "结果", "讨论", "结论", "总结", "概述", "实验"}
NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?\s*%?")
MAX_BULLETS, MAX_BULLET_CHARS, MAX_TITLE_CHARS = 6, 110, 95


def norm(s):
    return re.sub(r"[\s,]", "", str(s)).lower().replace("−", "-")


def slide_numbers(slide):
    txt = slide.get("claim_title", "") + " " + " ".join(
        b.get("text", "") if isinstance(b, dict) else str(b)
        for b in slide.get("bullets", []))
    if slide.get("table"):
        txt += " " + " ".join(str(c) for row in slide["table"].get("rows", [])
                               for c in row)
    return [m.group(0).strip() for m in NUM_RE.finditer(txt)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outline", required=True)
    ap.add_argument("--inventory")
    ap.add_argument("--source")
    ap.add_argument("--out")
    a = ap.parse_args()
    o = json.loads(Path(a.outline).read_text(encoding="utf-8"))
    slides = o.get("slides", [])
    inv = json.loads(Path(a.inventory).read_text(encoding="utf-8")) \
        if a.inventory else None
    source = norm(Path(a.source).read_text(encoding="utf-8")) \
        if a.source else ""
    issues = []  # (level, slide_id, message)

    def fail(sid, msg): issues.append(("FAIL", sid, msg))
    def warn(sid, msg): issues.append(("WARN", sid, msg))

    if not slides:
        fail("-", "outline has no slides")
    dur = o.get("duration_minutes")
    fixed = o.get("fixed_slide_count")
    content = [s for s in slides if s.get("kind", "claim")
               not in ("title", "closing", "backup")]
    if fixed and len(slides) != fixed:
        fail("-", f"slide count {len(slides)} != fixed_slide_count {fixed}")
    if dur:
        # ~1 content slide per 1.5-2 min; title/closing are free.
        lo, hi = max(3, round(dur / 2.2)), round(dur / 1.3) + 1
        if not lo <= len(content) <= hi:
            warn("-", f"{len(content)} content slides for {dur} min; "
                      f"budget is {lo}-{hi} (1 per 1.5-2 min)")
    kinds = [s.get("kind", "claim") for s in slides]
    if "title" not in kinds:
        warn("-", "no title slide")
    if not any(s.get("kind") == "limitations" or
               re.search(r"limit|局限|限制|不足|条件", s.get("claim_title", ""), re.I)
               for s in slides):
        fail("-", "no limitations/conditions slide (required: conditions "
                  "and limits must be spoken, not hidden)")
    total_t = sum(s.get("timing_seconds", 0) for s in slides)
    if dur and total_t and not 0.8 * dur * 60 <= total_t <= 1.05 * dur * 60:
        warn("-", f"timing sum {total_t}s vs budget {dur*60}s")

    fig_refs = {e["ref"] for e in inv["figures"]} if inv else None
    tab_refs = {e["ref"] for e in inv["tables"]} if inv else None
    seen_titles = set()
    for s in slides:
        sid = s.get("id", "?")
        kind = s.get("kind", "claim")
        title = (s.get("claim_title") or "").strip()
        if not title:
            fail(sid, "missing claim_title"); continue
        if title.lower().strip(" :：") in GENERIC and kind not in ("title",):
            fail(sid, f"title {title!r} is a section label, not a claim; "
                      "rewrite as the slide's conclusion")
        if len(title) > MAX_TITLE_CHARS:
            warn(sid, f"title {len(title)} chars > {MAX_TITLE_CHARS}; "
                      "will shrink below readable size")
        if title in seen_titles:
            warn(sid, "duplicate slide title")
        seen_titles.add(title)
        bullets = s.get("bullets", [])
        if len(bullets) > MAX_BULLETS:
            fail(sid, f"{len(bullets)} bullets > {MAX_BULLETS}; split the slide")
        for b in bullets:
            t = b.get("text", "") if isinstance(b, dict) else str(b)
            if len(t) > MAX_BULLET_CHARS:
                fail(sid, f"bullet {len(t)} chars > {MAX_BULLET_CHARS}: "
                          f"{t[:50]}... (overflow / unreadable at 18pt floor)")
            # Sentence-final punctuation + a new sentence (decimals like
            # 92.4% and semicolon lists are not two sentences).
            if re.search(r"(?<![\d.])[.!?。]\s+[A-Z\u4e00-\u9fff].{15,}", t):
                warn(sid, f"bullet looks like two sentences: {t[:60]}...")
        ev = s.get("evidence", [])
        if kind in ("claim", "figure", "table", "limitations") and not ev:
            fail(sid, "content slide has no evidence link to the paper")
        for e in ev:
            if not (e.get("source_ref") or e.get("locator")):
                fail(sid, "evidence entry lacks source_ref/locator")
        fig = s.get("figure") or {}
        if fig.get("ref") and fig_refs is not None and fig["ref"] not in fig_refs:
            fail(sid, f"figure ref {fig['ref']!r} not in paper inventory "
                      f"{sorted(fig_refs)} (invented or mislabelled figure)")
        tab = s.get("table") or {}
        if tab.get("ref") and tab_refs is not None and tab["ref"] not in tab_refs:
            fail(sid, f"table ref {tab['ref']!r} not in paper inventory "
                      f"{sorted(tab_refs)}")
        if fig and not fig.get("caption"):
            warn(sid, "figure slide without caption (units/conditions lost)")
        notes = (s.get("notes") or "").strip()
        if kind not in ("title",) and len(notes) < 60:
            fail(sid, f"speaker notes {len(notes)} chars < 60; notes must "
                      "carry transition, emphasis, conditions, likely Q&A")
        bullet_text = norm(" ".join(
            b.get("text", "") if isinstance(b, dict) else str(b)
            for b in bullets))
        if notes and bullet_text and norm(notes)[:120] in bullet_text:
            warn(sid, "notes copy the bullets instead of adding guidance")
        # Numbers on the slide must be traceable.
        evidence_text = norm(" ".join(
            str(e.get("quote", "")) + str(e.get("source_ref", ""))
            for e in ev))
        for n in slide_numbers(s):
            if norm(n) in evidence_text or (source and norm(n) in source):
                continue
            if re.fullmatch(r"(19|20)\d\d", n):
                continue
            fail(sid, f"number {n!r} on slide not found in evidence quote"
                      + (" or source text" if source else
                         " (pass --source to check against the paper)"))
    fails = [i for i in issues if i[0] == "FAIL"]
    report = {"slides": len(slides), "content_slides": len(content),
              "duration_minutes": dur, "timing_seconds_total": total_t,
              "verdict": "FAIL" if fails else "PASS",
              "issues": [{"level": l, "slide": s, "message": m}
                         for l, s, m in issues]}
    if a.out:
        Path(a.out).write_text(json.dumps(report, ensure_ascii=False,
                                          indent=2), encoding="utf-8")
    for l, s, m in issues:
        print(f"{l} [{s}] {m}")
    print(f"VERDICT {report['verdict']} slides={len(slides)} "
          f"fails={len(fails)} warns={len(issues)-len(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
