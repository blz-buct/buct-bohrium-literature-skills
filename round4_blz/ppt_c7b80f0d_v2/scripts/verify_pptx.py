#!/usr/bin/env python3
"""Re-open a built .pptx and verify it against the outline and paper.

Checks: slide count and titles match the outline; speaker notes present
on every content slide; body font never below the 18pt floor (footer /
caption exempt); no shape sticks out of the slide; overflow risk per
text box; every number printed on a slide is traceable to the source
text (when --source is given); figure placeholders are labelled as
placeholders, never dressed up as data.

Writes verification_report.json; exit 1 on FAIL.
Requires python-pptx.
"""
import argparse, json, math, re, sys
from pathlib import Path

try:
    from pptx import Presentation
except ImportError:
    print("ERROR python-pptx missing: pip install python-pptx"); sys.exit(2)

NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?\s*%?")
BODY_FLOOR = 18


def norm(s):
    return re.sub(r"[\s,]", "", str(s)).lower().replace("−", "-")


def est_lines(text, width_in, size_pt):
    w = sum(1.0 if ord(c) > 0x2E7F else 0.52 for c in text)
    return max(1, math.ceil(w / max(8, width_in * 72 / size_pt)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--outline", required=True)
    ap.add_argument("--source", help="source.txt from extract_paper.py")
    ap.add_argument("--out")
    a = ap.parse_args()
    outline = json.loads(Path(a.outline).read_text(encoding="utf-8"))
    source = norm(Path(a.source).read_text(encoding="utf-8")) if a.source else ""
    prs = Presentation(a.pptx)
    W, H = prs.slide_width.inches, prs.slide_height.inches
    issues, per_slide = [], []

    def fail(sid, m): issues.append(("FAIL", sid, m))
    def warn(sid, m): issues.append(("WARN", sid, m))

    if len(prs.slides) != len(outline["slides"]):
        fail("-", f"pptx has {len(prs.slides)} slides, outline "
                  f"{len(outline['slides'])}")
    for idx, (slide, spec) in enumerate(
            zip(prs.slides, outline["slides"]), 1):
        sid = spec.get("id", f"S{idx}")
        texts, min_body, max_risk = [], None, 0.0
        for shape in slide.shapes:
            if shape.left is not None and (
                    shape.left.inches < -0.05 or shape.top.inches < -0.05 or
                    shape.left.inches + shape.width.inches > W + 0.05 or
                    shape.top.inches + shape.height.inches > H + 0.05):
                fail(sid, f"shape {shape.shape_type} extends outside slide")
            if not shape.has_text_frame:
                continue
            txt = shape.text_frame.text.strip()
            if not txt:
                continue
            texts.append(txt)
            sizes = [r.font.size.pt for p in shape.text_frame.paragraphs
                     for r in p.runs if r.font.size]
            is_footer = txt.startswith(("Source:", "来源")) or \
                (len(txt) <= 3 and txt.isdigit())
            if sizes and not is_footer:
                biggest = max(sizes)
                # Body boxes are the ones with bullet glyphs or level text.
                if "•" in txt or "–" in txt:
                    min_body = min(sizes) if min_body is None else \
                        min(min_body, min(sizes))
                lines = sum(est_lines(p.text, shape.width.inches, biggest)
                            for p in shape.text_frame.paragraphs if p.text)
                need = lines * biggest * 1.12 / 72
                max_risk = max(max_risk, need / max(shape.height.inches, 0.1))
        joined = "\n".join(texts)
        if norm(spec.get("claim_title", ""))[:40] not in norm(joined):
            fail(sid, "claim title not found on the built slide")
        for b in spec.get("bullets", []):
            t = b.get("text", "") if isinstance(b, dict) else str(b)
            if t and norm(t)[:40] not in norm(joined):
                fail(sid, f"bullet missing on slide: {t[:50]}")
        if min_body is not None and min_body < BODY_FLOOR:
            fail(sid, f"body font {min_body}pt below {BODY_FLOOR}pt floor")
        if max_risk > 1.15:
            fail(sid, f"overflow risk {max_risk:.2f} (>1.15): shorten or split")
        elif max_risk > 0.95:
            warn(sid, f"overflow risk {max_risk:.2f}: check rendered preview")
        notes = ""
        if slide.has_notes_slide:
            notes = slide.notes_slide.placeholders[1].text.strip()
        if spec.get("kind") != "title" and len(notes) < 60:
            fail(sid, f"speaker notes missing/short ({len(notes)} chars)")
        fig = spec.get("figure") or {}
        if fig and not fig.get("image_path") and \
                "insert original figure" not in joined.lower() and \
                fig.get("ref", "") not in joined:
            warn(sid, "figure placeholder not labelled on slide")
        if source:
            for m in NUM_RE.finditer(joined):
                n = m.group(0).strip()
                if re.fullmatch(r"(19|20)\d\d", n) or \
                        norm(n) in source or \
                        norm(n) in norm(spec.get("claim_title", "")) and False:
                    continue
                # Slide numbers / page refs are not data.
                if n == str(idx):
                    continue
                fail(sid, f"number {n!r} on slide not traceable to source text")
        per_slide.append({"slide": idx, "id": sid,
                          "title": spec.get("claim_title"),
                          "notes_chars": len(notes),
                          "min_body_pt": min_body,
                          "overflow_risk": round(max_risk, 2),
                          "shapes": len(slide.shapes)})
    fails = [i for i in issues if i[0] == "FAIL"]
    report = {"pptx": a.pptx, "slides": len(prs.slides),
              "slide_size_in": [round(W, 2), round(H, 2)],
              "verdict": "FAIL" if fails else "PASS",
              "issues": [{"level": l, "slide": s, "message": m}
                         for l, s, m in issues],
              "per_slide": per_slide}
    if a.out:
        Path(a.out).write_text(json.dumps(report, ensure_ascii=False,
                                          indent=2), encoding="utf-8")
    for l, s, m in issues:
        print(f"{l} [{s}] {m}")
    print(f"VERDICT {report['verdict']} slides={len(prs.slides)} "
          f"fails={len(fails)} warns={len(issues)-len(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
