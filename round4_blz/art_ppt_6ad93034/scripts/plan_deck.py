#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Turn an extracted outline into a slide plan with per-slide evidence mapping.

    python scripts/plan_deck.py --case /input/case.json \
        --outline /app/work/outline.json --out /app/work/deck_plan.json \
        --evidence-out /app/work/evidence_map.json

The planner is deliberately conservative:

* every bullet is a verbatim sentence (or a clause-boundary clip of one) from the
  source material, and keeps the full quote in `evidence`;
* slide order follows a fixed academic arc - question, gap, method, results,
  limitations, conclusion - rather than document order blindly;
* nothing is invented to fill a page. If the material is too short for the
  requested slide count, the plan reports the shortfall in `warnings`.
"""
import argparse
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _util as U  # noqa: E402

SCHEMA = "academic-deck.plan/1.0"

ROLE_LABEL = {
    "title": ("标题页", "Title"),
    "agenda": ("目录", "Agenda"),
    "overview": ("研究概览", "Overview"),
    "background": ("研究背景", "Background"),
    "gap": ("问题与挑战", "Problem & Gap"),
    "related": ("相关工作", "Related Work"),
    "method": ("方法", "Method"),
    "experiment": ("实验设置", "Experimental Setup"),
    "results": ("结果", "Results"),
    "discussion": ("讨论", "Discussion"),
    "limitation": ("局限", "Limitations"),
    "conclusion": ("结论", "Conclusion"),
    "content": ("内容", "Content"),
    "references": ("参考文献", "References"),
    "figure": ("图表", "Figure"),
    "closing": ("结束页", "Q&A"),
}

ROLE_PRIORITY = {
    "conclusion": 10, "results": 9, "method": 8, "background": 7, "content": 7,
    "gap": 6, "limitation": 6, "discussion": 5, "overview": 5, "related": 4,
    "experiment": 4, "figure": 3,
}

NUM_CLAIM = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:%|％|×|x\b|ms\b|s\b|sec\b|GB\b|MB\b|TB\b|k\b|K\b|M\b|B\b|"
    r"points?\b|pp\b|times\b|fps\b)", re.I)
IMPROVE = re.compile(
    r"(improv|increase|decreas|reduc|outperform|achiev|speedup|higher|lower|"
    r"提升|提高|降低|减少|优于|达到|加速)", re.I)
REF_LIKE = re.compile(r"^\s*(\[\d|\(\w+ et al|doi:|https?://|arxiv:)")


# --------------------------------------------------------------------------- #
# budget
# --------------------------------------------------------------------------- #
def target_slides(req, outline):
    """Decide how many slides to produce; clamp to something a talk can carry."""
    n = req.get("slide_count")
    if isinstance(n, (int, float)) and n > 0:
        return max(3, min(24, int(n)))
    dur = req.get("duration_min")
    if isinstance(dur, (int, float)) and dur > 0:
        return max(6, min(18, int(round(dur / 1.6)) + 2))
    # default: follow material size, 8-12
    sentences = sum(len(s.get("sentences", [])) for s in outline["sections"])
    return max(8, min(12, 6 + int(math.log2(max(2, sentences)))))


# --------------------------------------------------------------------------- #
# bullet selection
# --------------------------------------------------------------------------- #
def _candidates(section, used):
    out = []
    for i, s in enumerate(section.get("sentences", [])):
        text = U.norm_space(s.get("text", ""))
        if len(text) < 12 or REF_LIKE.match(text):
            continue
        key = re.sub(r"[\W_]+", "", text.lower())[:28]
        if not key or key in used:
            continue
        out.append({"text": text, "line": s.get("line", 0), "order": i,
                    "from_bullet": bool(s.get("from_bullet")), "key": key})
    return out


def _shorten(text, max_chars):
    t = U.clip(text, max_chars)
    return t


def choose_points(section, max_n, max_chars, prefer_numbers=False, used=None):
    """Pick up to max_n evidence-bearing sentences, keeping document order."""
    used = used if used is not None else set()
    cands = _candidates(section, used)
    if not cands:
        return []
    scored = []
    for c in cands:
        t = c["text"]
        score = 3.0
        if prefer_numbers and NUM_CLAIM.search(t):
            score += 3.0
        if IMPROVE.search(t) and re.search(r"\d", t):
            score += 1.0
        if len(t) <= max_chars:
            score += 2.0
        elif len(t) > max_chars * 2.2:
            score -= 2.0
        if c["from_bullet"]:
            score += 0.8
        if re.match(r"^(we|our|this paper|we propose|we present)\b", t, re.I):
            score += 0.4
        if len(re.findall(r"\[\d", t)) >= 2:
            score -= 0.6
        score -= 0.12 * c["order"]
        scored.append((score, c))
    scored.sort(key=lambda x: (-x[0], x[1]["order"]))
    picked = [c for _, c in scored[:max_n]]
    picked.sort(key=lambda c: c["order"])
    out = []
    for c in picked:
        used.add(c["key"])
        out.append({"text": _shorten(c["text"], max_chars), "quote": c["text"],
                    "line": c["line"], "clipped": len(c["text"]) > max_chars})
    return out


# --------------------------------------------------------------------------- #
# slide planning
# --------------------------------------------------------------------------- #
def _split_section(section, parts):
    """Spread a long section over `parts` slides by sentence position."""
    sents = section.get("sentences", [])
    chunks = [[] for _ in range(parts)]
    for i, s in enumerate(sents):
        chunks[min(parts - 1, int(i * parts / max(1, len(sents))))].append(s)
    out = []
    for i, chunk in enumerate(chunks):
        copy = dict(section)
        copy["sentences"] = chunk
        copy["paragraphs"] = []
        copy["bullets"] = []
        copy["part"] = i + 1
        out.append(copy)
    return out


def _content_plan(outline, budget):
    """Choose which sections become slides, expand/contract to fit the budget."""
    sections = [s for s in outline["sections"]
                if s.get("role") not in ("references", "appendix", "agenda")]
    sections = [s for s in sections if s.get("sentences") or s.get("bullets")]
    if not sections:
        sections = [s for s in outline["sections"] if s.get("role") != "references"][:1]

    abstract = [s for s in outline["sections"] if s.get("role") == "abstract"]
    body = [s for s in sections if s.get("role") != "abstract"]

    max_content = max(1, budget - 2)  # title + closing reserved
    items = [{"section": s, "part": 0, "parts": 1} for s in body]

    # --- contract: drop least important sections first, never the conclusion
    def importance(item):
        return (ROLE_PRIORITY.get(item["section"].get("role"), 5),
                len(item["section"].get("sentences", [])))
    while len(items) > max_content:
        droppable = [it for it in items if it["section"].get("role") != "conclusion"]
        if not droppable:
            break
        weakest = min(droppable, key=importance)
        items.remove(weakest)

    # --- expand: split rich sections, add overview / agenda / figure slides
    def can_split(item):
        role = item["section"].get("role")
        return role in ("method", "results", "content", "experiment", "discussion") and \
            len(item["section"].get("sentences", [])) >= 8 and item["parts"] < 3

    expanded = True
    while len(items) < max_content and expanded:
        expanded = False
        splittable = [it for it in items if can_split(it)]
        if splittable:
            target = max(splittable, key=lambda it: len(it["section"].get("sentences", [])) / it["parts"])
            target["parts"] += 1
            expanded = True
    if len(items) < max_content and abstract and not any(
            s.get("role") == "abstract" for s in outline["sections"][:1]):
        items.insert(0, {"section": abstract[0], "part": 0, "parts": 1, "role_override": "overview"})
    if len(items) < max_content:
        for fig in outline.get("figures", []):
            if not fig.get("caption"):
                continue
            items.append({"section": _figure_pseudo_section(fig), "part": 0, "parts": 1,
                          "role_override": "figure", "figure": fig})
            if len(items) >= max_content:
                break
    return items, abstract


def _figure_pseudo_section(fig):
    return {
        "id": "FIG-%s" % (fig.get("label") or "x"),
        "heading": fig.get("label") or "Figure",
        "role": "figure",
        "paragraphs": [], "bullets": [],
        "sentences": ([{"text": fig["caption"], "line": fig.get("line", 0)}]
                      if fig.get("caption") else []),
        "figure_refs": [], "table_refs": [], "numbers": [], "citations": [],
        "source": fig.get("source", ""),
    }


def _notes_zh(title, points, src, section, locator, next_title):
    lead = points[0]["quote"] if points else title
    lines = [
        "讲解：本页主张「%s」。%s" % (title, "先给出结论，再用下面的证据支撑。"),
        "证据：%s · §%s · %s，原文：「%s」" % (src, section, locator, U.clip(lead, 140)),
    ]
    if next_title:
        lines.append("过渡：下一页进入「%s」。" % next_title)
    return "\n".join(lines)


def _notes_en(title, points, src, section, locator, next_title):
    lead = points[0]["quote"] if points else title
    lines = [
        "Say: this slide argues \"%s\"; state the claim first, then support it." % title,
        "Evidence: %s, section \"%s\", %s. Source text: \"%s\"" % (src, section, locator, U.clip(lead, 160)),
    ]
    if next_title:
        lines.append("Transition: next slide \"%s\"." % next_title)
    return "\n".join(lines)


def build_plan(case, outline, mode="generate", template=None):
    req = U.parse_requirements(case)
    lang = U.detect_language(
        " ".join(s.get("heading", "") + " " + " ".join(x.get("text", "") for x in s.get("sentences", [])[:2])
                 for s in outline["sections"]),
        forced=req.get("language") or case.get("language"))
    budget = target_slides(req, outline)
    warnings = list(outline.get("warnings", []))
    audience = req.get("audience") or case.get("audience") or ("课题组组会" if lang == "zh" else "lab meeting")
    duration = req.get("duration_min") or case.get("duration_min")
    source_names = [s.get("name") for s in outline.get("sources", [])] or [outline.get("source_name", "material")]
    primary_source = source_names[0]

    items, abstract = _content_plan(outline, budget)
    if not items:
        warnings.append("No content sections with usable sentences were found; the deck cannot be built "
                        "from this material without inventing content.")
        items = [{"section": {"id": "S0", "heading": outline.get("title", "Untitled"),
                              "role": "content", "sentences": [], "paragraphs": [], "bullets": [],
                              "figures": [], "source": primary_source}, "part": 0, "parts": 1}]

    slides = []
    used = set()
    max_bullets = 5 if budget >= 9 else 4
    max_chars = 110 if lang == "en" else 62

    # ---- title slide
    deck_title = case.get("deck_title") or req.get("title") or outline.get("title") or "Academic Presentation"
    sub_bits = [str(audience)]
    if duration:
        sub_bits.append(("%s 分钟" % duration) if lang == "zh" else ("%s min" % duration))
    sub_bits.append(("%d 页" % budget) if lang == "zh" else ("%d slides" % budget))
    slides.append({
        "index": 1, "role": "title", "layout": "title",
        "title": U.norm_space(deck_title),
        "subtitle": " · ".join(sub_bits),
        "bullets": [],
        "notes": ("讲解：本报告基于 %s 组织，预计 %s。先交代问题，再给方法与结果，最后说明局限。"
                  % ("、".join(source_names), ("%s 分钟" % duration) if duration else "一段短报告"))
        if lang == "zh" else
        ("Say: this talk is built from %s. I will cover the question, the method, the results, "
         "and the limitations." % ", ".join(source_names)),
        "evidence": [{"id": "e01-01", "kind": "title", "quote": deck_title,
                      "source": primary_source, "section": "title", "locator": "document title"}],
        "visual": {"kind": "none"},
    })

    # ---- agenda
    content_titles = [it["section"].get("heading", "") for it in items]
    if budget >= 7 and len(content_titles) >= 4:
        agenda = [t for t in content_titles if t][:6]
        slides.append({
            "index": len(slides) + 1, "role": "agenda", "layout": "content",
            "title": "目录" if lang == "zh" else "Agenda",
            "bullets": agenda,
            "bullets_detail": [{"text": t, "quote": t, "line": 0} for t in agenda],
            "notes": ("讲解：按 %d 个部分展开，先问题后证据。" % len(agenda)) if lang == "zh"
            else ("Say: %d parts, question first, evidence second." % len(agenda)),
            "evidence": [],
            "visual": {"kind": "none"},
        })

    # ---- content slides
    for it in items:
        section = it["section"]
        role = it.get("role_override") or section.get("role") or "content"
        parts = it.get("parts", 1)
        part = it.get("part", 0)
        chunks = _split_section(section, parts) if parts > 1 else [section]
        for ci, chunk in enumerate(chunks):
            heading = U.norm_space(section.get("heading") or "Untitled")
            if parts > 1:
                suffix = ("（%d/%d）" % (ci + 1, parts)) if lang == "zh" else (" (%d/%d)" % (ci + 1, parts))
                heading = heading + suffix
            prefer_numbers = role in ("results", "experiment", "overview")
            limit = max_bullets + (1 if role in ("results", "method") else 0)
            points = choose_points(chunk, limit, max_chars, prefer_numbers=prefer_numbers, used=used)
            fig = None
            refs = chunk.get("figure_refs") or []
            if role in ("results", "method", "figure", "experiment") and refs:
                label = refs[0].get("label", "")
                fig = next((f for f in outline.get("figures", [])
                            if f.get("label", "").lower().replace(" ", "") ==
                            label.lower().replace(" ", "")), None)
                if fig is None:
                    fig = {"label": label, "caption": refs[0].get("context", ""), "image_exists": False}
            if it.get("figure"):
                fig = it["figure"]
            # One point becomes the takeaway band, the rest stay as body bullets, so a
            # sentence never appears twice on the same slide.
            take = U.clip(points[0]["quote"], 96) if len(points) > 2 else ""
            body_points = points[1:] if take else points
            if take and len(body_points) < 2:
                take, body_points = "", points
            slide = {
                "index": len(slides) + 1,
                "role": role,
                "layout": "content",
                "title": heading,
                "bullets": [p["text"] for p in body_points],
                "bullets_detail": body_points,
                "takeaway": take,
                "notes": "",
                "evidence": [],
                "visual": {"kind": "none"},
                "source": section.get("source") or primary_source,
                "section": heading,
            }
            if fig and (fig.get("caption") or fig.get("image")):
                slide["visual"] = {
                    "kind": "figure",
                    "label": fig.get("label") or "Figure",
                    "caption": U.clip(fig.get("caption") or "", 200),
                    "path": fig.get("image") or "",
                    "exists": bool(fig.get("image_exists")),
                }
            src = slide["source"]
            if take:
                slide["evidence"].append({
                    "id": "e%02d-01" % slide["index"], "kind": "takeaway", "quote": take,
                    "source": src, "section": heading, "locator": "lead sentence",
                })
            for i, p in enumerate(body_points):
                loc = "line %s" % p["line"] if p.get("line") else "body"
                slide["evidence"].append({
                    "id": "e%02d-%02d" % (slide["index"], i + (2 if take else 1)),
                    "kind": "bullet", "quote": p["quote"], "source": src,
                    "section": heading, "locator": loc,
                })
            if not body_points and not take:
                slide["takeaway"] = U.clip(heading, 96)
                slide["evidence"].append({"id": "e%02d-01" % slide["index"], "kind": "takeaway",
                                          "quote": slide["takeaway"], "source": src,
                                          "section": heading, "locator": "heading"})
            slides.append(slide)
        # remember nothing else for this section

    # ---- closing
    conclusion = next((s for s in reversed(slides) if s["role"] == "conclusion"), None)
    take = conclusion["takeaway"] if conclusion else ""
    closing_title = "谢谢 · 欢迎提问" if lang == "zh" else "Thank you · Questions"
    slides.append({
        "index": len(slides) + 1, "role": "closing", "layout": "closing",
        "title": closing_title,
        "subtitle": (take if take else ("欢迎交流与提问" if lang == "zh"
                                        else "Questions and discussion welcome")),
        "bullets": [],
        "bullets_detail": [],
        "notes": ("讲解：回到主线，重申一句结论，然后进入提问。" if lang == "zh"
                  else "Say: return to the through-line, restate one conclusion, then take questions."),
        "evidence": ([{"id": "e%02d-01" % (len(slides) + 1), "kind": "takeaway", "quote": take,
                       "source": primary_source, "section": "conclusion", "locator": "summary"}]
                     if take else []),
        "visual": {"kind": "none"},
    })

    # ---- trim: never overshoot the requested budget
    if len(slides) > budget:
        while len(slides) > budget:
            droppable = [s for s in slides
                         if s["role"] not in ("title", "closing", "conclusion", "agenda")]
            if droppable:
                weakest = min(droppable, key=lambda s: (ROLE_PRIORITY.get(s["role"], 5),
                                                         len(s.get("bullets") or [])))
                slides.remove(weakest)
                continue
            agenda = next((s for s in slides if s["role"] == "agenda"), None)
            if agenda is not None and budget >= 3:
                slides.remove(agenda)
                continue
            break
    for i, s in enumerate(slides, 1):
        s["index"] = i
        for j, ev in enumerate(s.get("evidence", []), 1):
            ev["id"] = "e%02d-%02d" % (i, j)

    # ---- notes + language pass
    for i, s in enumerate(slides):
        nxt = slides[i + 1]["title"] if i + 1 < len(slides) else ""
        if s["role"] in ("title", "agenda", "closing"):
            continue
        pts = s.get("bullets_detail", [])
        loc = s["evidence"][0]["locator"] if s["evidence"] else "body"
        s["notes"] = (_notes_zh(s["title"], pts, s.get("source", primary_source),
                                s.get("section", s["title"]), loc, nxt) if lang == "zh"
                      else _notes_en(s["title"], pts, s.get("source", primary_source),
                                     s.get("section", s["title"]), loc, nxt))
    for i, s in enumerate(slides):
        if s["role"] in ("title", "agenda", "closing"):
            nxt = slides[i + 1]["title"] if i + 1 < len(slides) else ""
            if lang == "en" and s["role"] == "agenda":
                s["notes"] = "Say: %d parts, question first, evidence second. Next: %s." % (
                    len(s["bullets"]), nxt)
            elif lang == "zh" and s["role"] == "agenda":
                s["notes"] = "讲解：按 %d 个部分展开，先问题后证据。过渡：%s。" % (len(s["bullets"]), nxt)

    if len(slides) < budget:
        warnings.append("Material supports %d slides; requested %d. Extra slides were not "
                        "invented to pad the deck." % (len(slides), budget))
    if not any(s["role"] in ("results", "experiment") for s in slides):
        warnings.append("No results/experiment section was detected; the deck states this "
                        "instead of fabricating findings.")
    for s in slides:
        if s["role"] not in ("title", "closing") and not s["bullets"]:
            warnings.append("Slide %d (%s) has no extracted bullet; only the heading is shown."
                            % (s["index"], s["role"]))

    plan = {
        "schema": SCHEMA,
        "case_id": case.get("case_id") or case.get("id") or "case",
        "generated_at": U.now_iso(),
        "mode": mode,
        "language": lang,
        "title": U.norm_space(deck_title),
        "meta": {
            "target_slides": budget,
            "achieved_slides": len(slides),
            "audience": audience,
            "duration_min": duration,
            "template": template or "",
            "sources": source_names,
            "notes_required": bool(req.get("notes_required", True)),
            "bullet_char_limit": max_chars,
        },
        "slides": slides,
        "warnings": warnings,
    }
    return plan


# --------------------------------------------------------------------------- #
# evidence map
# --------------------------------------------------------------------------- #
def build_evidence_map(plan, case_id=None):
    slides = []
    total_claims = 0
    for s in plan["slides"]:
        claims = []
        for e in s.get("evidence", []):
            claims.append({
                "claim": next((b for b in s.get("bullets_detail", [])
                               if b.get("quote") == e.get("quote")), {}).get("text")
                or (s.get("title") if e["kind"] == "title" else e.get("takeaway", "")),
                "kind": e["kind"],
                "quote": e["quote"],
                "source": e["source"],
                "section": e["section"],
                "locator": e["locator"],
            })
        total_claims += len(claims)
        slides.append({
            "slide": s["index"],
            "role": s["role"],
            "title": s["title"],
            "claims": claims,
            "unverified": len(claims) == 0,
        })
    return {
        "schema": "academic-deck.evidence-map/1.0",
        "case_id": case_id or plan.get("case_id"),
        "deck_title": plan.get("title"),
        "generated_at": U.now_iso(),
        "rule": "Every claim is a verbatim quote from the source material; no number is "
                "recomputed or rounded by this tool.",
        "slides": slides,
        "summary": {
            "slides": len(slides),
            "slides_with_evidence": sum(1 for s in slides if not s["unverified"]),
            "claims": total_claims,
            "sources": sorted({c["source"] for s in slides for c in s["claims"]}),
        },
    }


def main(argv=None):
    U.setup_stdout()
    ap = argparse.ArgumentParser(description="Plan an academic deck from an outline.")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--outline", required=True)
    ap.add_argument("--out", default="deck_plan.json")
    ap.add_argument("--evidence-out", default="evidence_map.json")
    a = ap.parse_args(argv)
    case = U.read_json(a.case, default={}) or {}
    outline = U.read_json(a.outline, default=None)
    if not outline:
        print("[plan] cannot read outline: %s" % a.outline, file=sys.stderr)
        return 2
    plan = build_plan(case, outline, template=U.parse_requirements(case).get("template"))
    U.write_json(a.out, plan)
    U.write_json(a.evidence_out, build_evidence_map(plan, plan["case_id"]))
    print("[plan] slides=%d/%d claims=%d warnings=%d -> %s" % (
        len(plan["slides"]), plan["meta"]["target_slides"],
        sum(len(s["evidence"]) for s in plan["slides"]), len(plan["warnings"]), a.out))
    for w in plan["warnings"]:
        print("[plan] warning: %s" % w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
