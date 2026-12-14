#!/usr/bin/env python3
"""Build an editable 16:9 academic deck (and its plan) from spec.json.

Two writers share one layout:
  * python-pptx, when importable (default and preferred);
  * a stdlib-only OOXML writer (``ooxml_fallback.py``) otherwise, so the skill
    still produces a valid, editable .pptx on a bare Python install.

Every slide is a single claim plus support bullets, and both are copied from
source sentences. Speaker notes are generated separately and never restate the
slide text. The plan is written before the deck, so an agent can edit the plan
and rebuild with ``--from-plan``.

Exit codes: 0 ok, 2 usage/invalid plan, 3 no usable plan content, 4 build failed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

from _common import (
    EMU_PER_INCH, SCHEMA_VERSION, SKILL_VERSION, clamp, dedupe, die, ensure_dir,
    file_size, now_iso, norm_ws, read_json, sha256_file, shorten, squeeze,
    split_sentences, warn, write_json, zip_report,
)
from _layout import (
    DEFAULT_THEME, all_text, boxes_overflow, compose_slide, load_theme,
    role_label, slide_size,
)

ROLE_SEQUENCE = [
    "title", "problem", "gap", "contributions", "approach", "method", "setup",
    "results", "results2", "limitations", "conclusion", "future", "discussion",
]
ROLE_POOL = {
    "problem": ["problem"],
    "gap": ["problem", "method"],
    "contributions": ["approach", "method"],
    "approach": ["approach", "method"],
    "method": ["method", "approach"],
    "setup": ["setup", "method"],
    "results": ["results", "setup"],
    "results2": ["results"],
    "limitations": ["limitations", "conclusion"],
    "conclusion": ["conclusion", "approach"],
    "future": ["future", "limitations"],
}
EXTRA_ROLES = ["contributions", "method", "results2", "setup", "gap", "future"]
QUESTION = {
    "problem": "What problem does the paper address, and why does it matter?",
    "gap": "What makes the problem hard, and what is missing in prior work?",
    "contributions": "What does the paper claim as its contribution?",
    "approach": "What is the core idea in one sentence?",
    "method": "How is the idea implemented, at the level the audience needs?",
    "setup": "On what data, metrics and baselines is this evaluated?",
    "results": "What changed against the baseline, and by how much?",
    "results2": "Which second piece of evidence supports the claim?",
    "limitations": "Where does the evidence stop, and what is out of scope?",
    "conclusion": "What should the audience remember?",
    "future": "What is explicitly left open?",
    "discussion": "What else in the source deserves a page of its own?",
}
NOTES = {
    "title": {
        "en": ("Open with the paper's own framing: say the title, then the one-sentence "
               "takeaway that the rest of the talk defends. Name the audience and the "
               "time budget so the room knows what to expect."),
        "zh": ("用论文自己的表述开场：先报标题，再给出一句话结论，后文都在支撑它。"
               "说明听众与时长，让听众知道接下来会听到什么。"),
    },
    "problem": {
        "en": ("Open on the gap, not on the method. Say the problem in one sentence, "
               "then add the context that is not written on the slide. Keep the quoted lines "
               "in reserve for the question round."),
        "zh": ("先讲缺口，不要先讲方法。用一句话说明问题，再补充页面上没有的背景。"
               "引用原句留到提问环节使用。"),
    },
    "gap": {
        "en": ("Name the specific difficulty and the assumption it creates. Avoid claiming "
               "that nobody has tried this unless the source says so."),
        "zh": "点明具体难点及其带来的假设；除非原文明确说明，否则不要声称无人做过。",
    },
    "contributions": {
        "en": ("Separate what the paper contributes from what it merely reuses. Point at the "
               "quoted source when a claim sounds broader than the evidence."),
        "zh": "区分论文自身贡献与复用部分；当表述强于证据时，指回引用原文。",
    },
    "approach": {
        "en": ("Explain the pipeline as a sequence of decisions, not as a list of modules. "
               "If the audience is non-specialist, add one concrete example aloud."),
        "zh": "按决策顺序解释流程，而不是罗列模块；面向非专家时口头补一个具体例子。",
    },
    "method": {
        "en": ("Stay at the level needed to read the results. Say explicitly which details "
               "you are skipping and where they are in the source."),
        "zh": "停留在读懂结果所需的粒度；明确说明跳过了哪些细节以及它们在原文的位置。",
    },
    "setup": {
        "en": ("State dataset, metric and baseline once. Flag any number that the paper does "
               "not report, instead of estimating it."),
        "zh": "一次说清数据集、指标与基线；论文未报告的数值要说明缺失，不要估算。",
    },
    "results": {
        "en": ("Lead with the measured delta, then say what it is relative to. Keep units and "
               "signs exactly as quoted. Do not present a schematic as a result."),
        "zh": "先讲测得的差值，再说明相对什么；单位与正负号严格照原文。不要把示意图当结果。",
    },
    "results2": {
        "en": ("Use this page for a second, independent piece of evidence. Say what would "
               "falsify the claim if the audience asks about robustness."),
        "zh": "这一页放第二条独立证据；若被问到稳健性，说明什么结果会推翻该主张。",
    },
    "limitations": {
        "en": ("Read the scope conditions aloud. If the source reports no limitation, say "
               "that explicitly instead of inventing one."),
        "zh": "口头说明适用范围；若原文未报告局限，明确说明，而不是自行编造。",
    },
    "conclusion": {
        "en": ("Close on the takeaway and one open question. Do not introduce new results "
               "in the last thirty seconds."),
        "zh": "以结论和一个开放问题收尾；最后三十秒不要引入新结果。",
    },
    "future": {
        "en": ("Attribute each open direction to the source. Distinguish the authors' stated "
               "future work from your own suggestion."),
        "zh": "每条开放方向都要归属到原文；区分作者自述的未来工作与自己的建议。",
    },
    "discussion": {
        "en": ("This page carries additional source material that did not fit the main line. "
               "Keep it short and label it as supporting evidence."),
        "zh": "这一页承载未能进入主线的补充材料；保持简短，并标注为支撑证据。",
    },
}


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="build_deck.py",
        description="Plan and render an editable academic .pptx from spec.json.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--spec", default=None, help="spec.json from extract_spec.py")
    p.add_argument("--out", default=None, help="output .pptx path")
    p.add_argument("--plan-out", default=None, help="deck_plan.json output path")
    p.add_argument("--work-dir", default=None, help="working directory (default /app/work or ./work)")
    p.add_argument("--from-plan", default=None,
                   help="rebuild from an edited deck_plan.json instead of generating one")
    p.add_argument("--plan-only", action="store_true", help="write the plan, do not render")
    p.add_argument("--writer", default="auto", choices=["auto", "pptx", "ooxml"],
                   help="renderer; auto uses python-pptx when importable")
    p.add_argument("--template", default=None, help="override the .pptx template")
    p.add_argument("--theme", default=None, help="theme JSON path")
    p.add_argument("--no-images", action="store_true", help="never embed figure images")
    p.add_argument("--strict", action="store_true",
                   help="exit 4 if warnings were emitted while planning")
    p.add_argument("--quiet", action="store_true", help="only print output paths")
    return p.parse_args(argv)


def default_work_dir(explicit=None):
    if explicit:
        return explicit
    # "/app/work" is the container convention; on Windows it would resolve to
    # C:\app\work and silently write outside the task sandbox, so only honour
    # it on POSIX.
    if os.name != "nt" and os.path.isdir("/app/work") and os.access("/app/work", os.W_OK):
        return "/app/work"
    return "work"


# ---------------------------------------------------------------------------
# planning
# ---------------------------------------------------------------------------


class Planner:
    def __init__(self, spec, theme=None):
        self.spec = spec
        self.theme = theme or load_theme()
        self.sections = spec.get("source", {}).get("sections", [])
        self.sentences = spec.get("source", {}).get("sentences", [])
        self.figures = {f["id"]: f for f in spec.get("source", {}).get("figures", [])}
        self.tables = {t["id"]: t for t in spec.get("source", {}).get("tables", [])}
        self.paragraphs = {}
        self.section_of = {}
        for sec in self.sections:
            self.section_of[sec["id"]] = sec
            for para in sec["paragraphs"]:
                self.paragraphs[para["id"]] = para
        self.narrative = spec.get("narrative", {})
        self.lang = (spec.get("case", {}).get("language") or "en")
        self.cons = spec.get("constraints", {})
        self.max_bullets = int(self.cons.get("max_bullets", 4))
        self.max_chars = int(self.cons.get("max_chars_per_bullet", 110))
        self.used = set()
        self.used_squeeze = set()
        self.diagnostics = []
        self.slides = []

    def is_zh(self):
        return str(self.lang).lower().startswith("zh")

    def role_title(self, role):
        return role_label(role, self.lang)

    def _sentence_ok(self, sent):
        text = sent.get("text", "")
        # 10 characters: short but complete claims ("only one GPU is covered.")
        # still carry meaning, while stray fragments stay out.
        return len(text) >= 10 and squeeze(text) not in self.used_squeeze

    def take(self, role, count):
        """Take unused sentences for a role, preferring its narrative pool."""
        pools = ROLE_POOL.get(role, ["problem"])
        # If the paper has a section of this role, protect that section's
        # sentences for the page that owns them: a results page must not eat the
        # conclusion, and a limitations page must not eat the future work.
        own_section = any(sec.get("role") == role for sec in self.sections)
        out = []
        for pool_name in pools:
            # A role owns its own pool. Only fall back when that pool has
            # nothing left, otherwise a neighbouring role silently steals the
            # conclusion or the method sentences and the deck loses its arc.
            if out:
                break
            for item in self.narrative.get(pool_name, []) or []:
                sid = item.get("sentence_id")
                sent = next((s for s in self.sentences if s["id"] == sid), None)
                if sent is None or not self._sentence_ok(sent):
                    continue
                sec_role = (self.section_of.get(sent.get("section_id")) or {}).get("role")
                if own_section and sec_role and sec_role != role:
                    continue
                out.append(sent)
                self.used.add(sid)
                self.used_squeeze.add(squeeze(sent["text"]))
                if len(out) >= count:
                    return out
        return out

    def take_padding(self, count):
        out = []
        for sec in self.sections:
            if re.search(r"reference|参考文献|acknowledg|致谢", sec.get("heading") or "", re.I):
                continue
            for para in sec["paragraphs"]:
                for sent in para.get("sentences", []):
                    if not self._sentence_ok(sent):
                        continue
                    if len(sent["text"]) < 25:
                        continue
                    out.append(sent)
                    self.used.add(sent["id"])
                    self.used_squeeze.add(squeeze(sent["text"]))
                    if len(out) >= count:
                        return out
        return out

    def take_nearby(self, sent, count):
        """Support the claim with its own paragraph, then its own section.

        Used only when the role's narrative pool is too small; it keeps a page
        grounded in the passage the claim came from instead of borrowing a
        sentence from an unrelated section.
        """
        out = []
        para = self.paragraphs.get(sent.get("paragraph_id")) or {}
        sec = self.section_of.get(sent.get("section_id")) or {}
        pools = [para.get("sentences") or [],
                 [s for p in sec.get("paragraphs") or [] for s in (p.get("sentences") or [])]]
        for pool in pools:
            for cand in pool:
                if cand.get("id") == sent.get("id") or not self._sentence_ok(cand):
                    continue
                out.append(cand)
                self.used.add(cand["id"])
                self.used_squeeze.add(squeeze(cand["text"]))
                if len(out) >= count:
                    return out
            if out:
                return out
        return out

    def evidence_for(self, sentences, limit=3):
        evidence, seen = [], set()
        for sent in sentences:
            para = self.paragraphs.get(sent.get("paragraph_id"))
            if para is None:
                continue
            key = para["id"]
            if key not in seen:
                seen.add(key)
                text = norm_ws(para.get("text", ""))
                quote = text[:220].rstrip()
                sec = self.section_of.get(para.get("section_id") or sent.get("section_id"), {})
                evidence.append({
                    "source_type": "paragraph",
                    "label": (sec.get("heading") or "Source").strip()[:80],
                    "source_id": para["id"],
                    "locator": para.get("locator_text") or sent.get("locator_text", ""),
                    "quote": quote,
                    "quote_truncated": len(text) > len(quote),
                })
            for ev_id in sent.get("evidence_ids", []) or []:
                obj = self.figures.get(ev_id) or self.tables.get(ev_id)
                if not obj or obj["id"] in seen:
                    continue
                seen.add(obj["id"])
                evidence.append({
                    "source_type": obj.get("kind", "figure"),
                    "label": obj.get("label", ""),
                    "source_id": obj["source_id"],
                    "locator": obj.get("locator_text", ""),
                    "quote": obj.get("caption", "")[:220],
                    "quote_truncated": False,
                })
            if len(evidence) >= limit:
                break
        return evidence[:limit]

    def evidence_line(self, evidence):
        if not evidence:
            return ""
        parts = []
        for ev in evidence[:3]:
            loc = ev.get("locator") or ""
            label = ev.get("label") or ev.get("source_type")
            if loc and loc not in label:
                parts.append("%s (%s)" % (label, loc))
            else:
                parts.append(label)
        prefix = "来源：" if self.is_zh() else "Source: "
        return (prefix + "; ".join(parts))[:230]

    def make_notes(self, role, evidence, next_role):
        lang = "zh" if self.is_zh() else "en"
        table = NOTES.get(role) or NOTES["discussion"]
        base = (table.get(lang) or table.get("en") or "").strip()
        label = self.role_title(role)
        loc = evidence[0].get("locator") if evidence else ""
        focus = ("%s. %s" % (label, base)) if (label and base) else (label or base)
        focus = focus.rstrip("。. ").strip()
        if lang == "zh":
            lines = [
                "本页焦点：%s。" % focus,
                "讲解顺序：先说一句主张，再按页面顺序展开；不要照读页面文字。",
                "证据位置：%s。被问到未写明的数据时，回到原文核对，原文没有就回答“未报告”。" % (loc or "见讲稿"),
            ]
            if next_role:
                lines.append("过渡到下一页：%s。" % self.role_title(next_role))
            question = QUESTION.get(role) or "这页最可能被追问什么？"
            lines.append("预计提问：%s 回答时只引用原文，不补充推测。" % question)
        else:
            lines = [
                "Page focus: %s." % focus,
                "Delivery: state the claim first, then walk the support in order; do not read the slide.",
                "Evidence: %s. If asked for a value that is not quoted, check the source and say "
                "'not reported' rather than estimate." % (loc or "see the cited source"),
            ]
            if next_role:
                lines.append("Transition: the next page covers %s." % self.role_title(next_role).lower())
            question = QUESTION.get(role) or "What is the most likely question on this page?"
            lines.append("Anticipated question: %s Answer only from the quoted source." % question)
        return "\n".join(lines)

    def build_slide(self, role, next_role, index):
        if role == "title":
            return self.build_title_slide(index)
        count = max(2, min(self.max_bullets, 4))
        sents = self.take(role, count + 1)
        if len(sents) < 1 and role == "discussion":
            sents = self.take_padding(count + 1)
        if not sents:
            return None
        claim_sent = sents[0]
        bullet_sents = sents[1:]
        if not bullet_sents:
            bullet_sents = self.take(role, 2) or self.take_nearby(claim_sent, max(2, count))
        if not bullet_sents:
            return None
        claim = shorten(claim_sent["text"], 150)
        bullets, sources = [], []
        for sent in bullet_sents:
            text = shorten(sent["text"], self.max_chars)
            if squeeze(text) == squeeze(claim) or any(squeeze(text) == squeeze(b) for b in bullets):
                continue
            bullets.append(text)
            sources.append(sent["id"])
            if len(bullets) >= self.max_bullets:
                break
        if not bullets:
            for cand in self.take_nearby(claim_sent, max(2, count)):
                text = shorten(cand["text"], self.max_chars)
                if squeeze(text) == squeeze(claim) or any(squeeze(text) == squeeze(b) for b in bullets):
                    continue
                bullets.append(text)
                sources.append(cand["id"])
                if len(bullets) >= self.max_bullets:
                    break
        if not bullets:
            return None
        evidence = self.evidence_for([claim_sent] + [s for s in bullet_sents if s["id"] in sources])
        slide = {
            "index": index,
            "role": role,
            "layout": "content",
            "title": self.role_title(role),
            "claim": claim,
            "bullets": bullets,
            "notes": self.make_notes(role, evidence, next_role),
            "evidence": evidence,
            "evidence_line": self.evidence_line(evidence),
            "source_sentence_ids": [claim_sent["id"]] + sources,
            "section_ids": dedupe([claim_sent.get("section_id")] +
                                  [s.get("section_id") for s in bullet_sents if s.get("section_id")]),
        }
        img = next((self.figures[ev["source_id"]] for ev in evidence
                    if ev.get("source_type") == "figure"
                    and self.figures.get(ev.get("source_id"), {}).get("image_path")), None)
        if img and not self.spec.get("__no_images"):
            slide["image"] = {"path": img["image_path"], "caption": img.get("caption", ""),
                              "figure_id": img["id"]}
        return slide

    def build_title_slide(self, index):
        title = self.spec.get("source", {}).get("title") or self.spec.get("case", {}).get("title") \
            or self.spec.get("case", {}).get("case_id") or "Academic presentation"
        abstract = (self.spec.get("source", {}).get("abstract") or "").strip()
        # The title page carries the talk's one-line takeaway, never the whole
        # abstract: prefer the paper's own "we present ..." sentence, else the
        # first sentence that reports a measured value, else the first sentence.
        sentences = split_sentences(abstract) if abstract else []
        headline = next((s for s in sentences
                         if re.search(r"\b(we|this paper|this work)\b[^.]*"
                                      r"\b(present|propose|introduce|describe)\b", s, re.I)), None)
        if headline is None:
            headline = next((s for s in sentences if re.search(r"\d", s)), None)
        if headline is None and sentences:
            headline = sentences[0]
        claim = shorten(headline, 150) if headline else role_label("problem", self.lang)
        # The title page has spoken for its headline sentence: body pages must not
        # repeat it verbatim as their own claim.
        if headline:
            self.used_squeeze.add(squeeze(headline))
        self.used_squeeze.add(squeeze(claim))
        audience = self.spec.get("case", {}).get("audience") or "academic peers"
        duration = self.spec.get("case", {}).get("duration_minutes") or 10
        meta = ("Audience: %s  ·  %s min  ·  Case %s  ·  Source: %s" % (
            audience, duration, self.spec.get("case", {}).get("case_id", "n/a"),
            ", ".join(m.get("path", "?") for m in self.spec.get("case", {}).get("materials", [])
                      if m.get("parse_status") == "parsed") or "provided material"))
        if self.is_zh():
            meta = "听众：%s  ·  %s 分钟  ·  案例 %s  ·  来源：%s" % (
                audience, duration, self.spec.get("case", {}).get("case_id", "n/a"),
                ", ".join(m.get("path", "?") for m in self.spec.get("case", {}).get("materials", [])
                          if m.get("parse_status") == "parsed") or "给定材料")
        evidence = []
        first_para = next((p for s in self.sections for p in s["paragraphs"]
                           if p.get("text") and len(p["text"]) > 20), None)
        if first_para:
            evidence.append({
                "source_type": "paragraph", "label": "Abstract / opening",
                "source_id": first_para["id"],
                "locator": first_para.get("locator_text", ""),
                "quote": first_para["text"][:220].rstrip(),
                "quote_truncated": len(first_para["text"]) > 220,
            })
        return {
            "index": index,
            "role": "title",
            "layout": "title",
            "title": title,
            "claim": claim,
            "bullets": [],
            "notes": self.make_notes("title", evidence, "problem"),
            "evidence": evidence,
            "evidence_line": self.evidence_line(evidence),
            "meta": meta,
            "source_sentence_ids": [],
            "section_ids": [],
        }

    def plan(self):
        case = self.spec.get("case", {})
        slide_range = self.spec.get("constraints", {}).get("slide_count", {}) or case.get("slide_count", {})
        min_s = int(slide_range.get("min", 5))
        max_s = int(slide_range.get("max", 12))
        duration = int(case.get("duration_minutes") or 10)
        suggested = int(round(duration * 0.9))
        target = clamp(suggested, min_s, max_s)
        target = clamp(target, 1, 20)
        roles = ["title", "problem", "approach", "results", "limitations", "conclusion"]
        # Add optional roles until the target is met, keeping a speakable order.
        while len(roles) < target:
            added = False
            for role in EXTRA_ROLES:
                if role in roles:
                    continue
                probe = self.take(role, 2)
                # put the probed sentences back; planning is idempotent
                for sent in probe:
                    self.used.discard(sent["id"])
                    self.used_squeeze.discard(squeeze(sent["text"]))
                if probe:
                    roles.append(role)
                    added = True
                    break
            if not added:
                break
        roles = sorted(dedupe(roles), key=lambda r: ROLE_SEQUENCE.index(r)
                       if r in ROLE_SEQUENCE else 99)
        # Keep title first, conclusion last, discussion at the end.
        roles = [r for r in roles if r == "title"] + [r for r in roles if r != "title"]
        slides, index = [], 1
        for i, role in enumerate(roles):
            next_role = roles[i + 1] if i + 1 < len(roles) else None
            slide = self.build_slide(role, next_role, index)
            if slide is None:
                self.diagnostics.append({
                    "code": "role_skipped", "severity": "warning",
                    "message": "no unused source sentences for role '%s'; slide omitted" % role})
                continue
            slides.append(slide)
            index += 1
        # Pad with discussion slides when the deck is still short of the minimum.
        guard = 0
        while len(slides) < min_s and guard < 10:
            guard += 1
            pad_sents = self.take_padding(5)
            if len(pad_sents) < 2:
                break
            role = "discussion"
            evidence = self.evidence_for(pad_sents)
            slide = {
                "index": len(slides) + 1, "role": role, "layout": "content",
                "title": self.role_title(role),
                "claim": shorten(pad_sents[0]["text"], 150),
                "bullets": [shorten(s["text"], self.max_chars) for s in pad_sents[1:5]],
                "notes": self.make_notes(role, evidence, None),
                "evidence": evidence,
                "evidence_line": self.evidence_line(evidence),
                "source_sentence_ids": [s["id"] for s in pad_sents[:5]],
                "section_ids": dedupe([s.get("section_id") for s in pad_sents[:5]]),
            }
            slides.append(slide)
        # Truncate only if we overshot the hard maximum.
        if len(slides) > max_s:
            self.diagnostics.append({
                "code": "deck_truncated", "severity": "warning",
                "message": "plan had %d slides, max is %d" % (len(slides), max_s)})
            slides = slides[:max_s]
        for i, slide in enumerate(slides, start=1):
            slide["index"] = i
            slide["notes"] = re.sub(r"\n+", "\n", slide["notes"]).strip()
        if len(slides) < min_s:
            self.diagnostics.append({
                "code": "slide_count_below_min", "severity": "error",
                "message": "only %d slides could be grounded in the source; minimum is %d"
                           % (len(slides), min_s)})
        if len(slides) > max_s:
            self.diagnostics.append({
                "code": "slide_count_above_max", "severity": "error",
                "message": "%d slides exceed the maximum %d" % (len(slides), max_s)})
        return {
            "schema_version": SCHEMA_VERSION,
            "skill_version": SKILL_VERSION,
            "generated_at": now_iso(),
            "case_id": case.get("case_id"),
            "status": "partial" if any(d["severity"] == "error" for d in self.diagnostics) else
                      ("partial" if self.spec.get("status") == "partial" else "ok"),
            "language": self.lang,
            "audience": case.get("audience"),
            "duration_minutes": case.get("duration_minutes"),
            "slide_count": {"actual": len(slides), "min": min_s, "max": max_s, "target": target},
            "theme": self.theme,
            "constraints": self.spec.get("constraints", {}),
            "slides": slides,
            "evidence_map": {str(s["index"]): s.get("evidence", []) for s in slides},
            "diagnostics": self.diagnostics + [
                d for d in self.spec.get("diagnostics", []) if d.get("severity") == "error"],
        }


# ---------------------------------------------------------------------------
# renderers
# ---------------------------------------------------------------------------


def _rgb(hex_color):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string((hex_color or "000000").lstrip("#").upper())


def _set_ea_font(run, typeface):
    from pptx.oxml.ns import qn
    from lxml import etree
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = etree.SubElement(rPr, qn("a:ea"))
    ea.set("typeface", typeface)


def _template_fonts(prs):
    """Read major/minor latin + accent1 from a pptx template without extra deps."""
    try:
        xml = prs.slide_masters[0].part.package.presentation_part.blob
    except Exception:
        return {}, None
    text = xml.decode("utf-8", errors="replace")
    fonts = {}
    for kind in ("majorFont", "minorFont"):
        m = re.search(r"<a:%s>.*?<a:latin typeface=\"([^\"]+)\"" % kind, text, re.S)
        if m:
            fonts[kind] = m.group(1)
    m = re.search(r"<a:accent1>.*?<a:srgbClr val=\"([0-9A-Fa-f]{6})\"", text, re.S)
    return fonts, (m.group(1).upper() if m else None)


def render_with_pptx(plan, theme, out_path, template_path=None, diagnostics=None):
    from pptx import Presentation
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.util import Emu, Pt

    diagnostics = diagnostics if diagnostics is not None else []
    W_in, H_in = slide_size(theme)
    fonts = theme["fonts"]
    if template_path:
        try:
            prs = Presentation(template_path)
            tpl_fonts, accent = _template_fonts(prs)
            if tpl_fonts.get("minorFont"):
                fonts = dict(fonts, latin=tpl_fonts["minorFont"])
            if accent and not theme.get("_keep_colors"):
                theme = json.loads(json.dumps(theme))
                theme["colors"]["accent"] = accent
        except Exception as exc:  # unreadable template: honest fallback
            diagnostics.append({"code": "template_unreadable", "severity": "error",
                                "message": "cannot open template %s: %s; built-in layout used"
                                           % (os.path.basename(template_path), exc)})
            prs = Presentation()
            template_path = None
    else:
        prs = Presentation()
    if not template_path:
        prs.slide_width = Emu(int(W_in * EMU_PER_INCH))
        prs.slide_height = Emu(int(H_in * EMU_PER_INCH))
    else:
        W_in = prs.slide_width / float(EMU_PER_INCH)
        H_in = prs.slide_height / float(EMU_PER_INCH)
    blank = None
    try:
        blank = prs.slide_layouts[6]
    except IndexError:
        blank = prs.slide_layouts[-1]
    scale_x = W_in / slide_size(theme)[0]
    scale_y = H_in / slide_size(theme)[1]

    for slide_data in plan["slides"]:
        slide = prs.slides.add_slide(blank)
        boxes = compose_slide(slide_data, theme, plan.get("language", "en"),
                              len(plan["slides"]), has_image=bool(slide_data.get("image")))
        for box in boxes:
            if box["kind"] == "rect":
                shape = slide.shapes.add_shape(
                    1, Emu(int(box["x"] * scale_x * EMU_PER_INCH)),
                    Emu(int(box["y"] * scale_y * EMU_PER_INCH)),
                    Emu(int(box["w"] * scale_x * EMU_PER_INCH)),
                    Emu(int(box["h"] * scale_y * EMU_PER_INCH)))
                shape.fill.solid()
                shape.fill.fore_color.rgb = _rgb(box.get("fill", "000000"))
                shape.line.fill.background()
                shape.shadow.inherit = False
                continue
            if box["kind"] == "image":
                path = box.get("path")
                if path and os.path.isfile(path):
                    try:
                        slide.shapes.add_picture(
                            path, Emu(int(box["x"] * scale_x * EMU_PER_INCH)),
                            Emu(int(box["y"] * scale_y * EMU_PER_INCH)),
                            width=Emu(int(box["w"] * scale_x * EMU_PER_INCH)),
                            height=Emu(int(box["h"] * scale_y * EMU_PER_INCH)))
                    except Exception as exc:
                        diagnostics.append({"code": "image_embed_failed", "severity": "warning",
                                            "message": "%s: %s" % (path, exc)})
                continue
            shape = slide.shapes.add_textbox(
                Emu(int(box["x"] * scale_x * EMU_PER_INCH)),
                Emu(int(box["y"] * scale_y * EMU_PER_INCH)),
                Emu(int(box["w"] * scale_x * EMU_PER_INCH)),
                Emu(int(box["h"] * scale_y * EMU_PER_INCH)))
            tf = shape.text_frame
            tf.word_wrap = True
            tf.auto_size = None
            tf.vertical_anchor = MSO_ANCHOR.TOP
            tf.margin_left = 0
            tf.margin_right = 0
            tf.margin_top = 0
            tf.margin_bottom = 0
            for i, para in enumerate(box["paragraphs"]):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.alignment = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT,
                               "c": PP_ALIGN.CENTER}.get(para.get("align", "l"), PP_ALIGN.LEFT)
                p.space_after = Pt(para.get("space_after", 0))
                p.line_spacing = 1.12
                run = p.add_run()
                run.text = para.get("text", "")
                run.font.size = Pt(para.get("size", 18))
                run.font.bold = bool(para.get("bold"))
                run.font.italic = bool(para.get("italic"))
                run.font.name = fonts["latin"]
                run.font.color.rgb = _rgb(para.get("color", "000000"))
                _set_ea_font(run, fonts["east_asia"])
        notes = slide.notes_slide.notes_text_frame
        notes.text = ""
        for i, line in enumerate((slide_data.get("notes") or "").split("\n")):
            p = notes.paragraphs[0] if i == 0 else notes.add_paragraph()
            p.text = line

    ensure_dir(os.path.dirname(os.path.abspath(out_path)))
    prs.save(out_path)
    return {"writer": "python-pptx", "template": os.path.basename(template_path) if template_path else None,
            "slide_size_in": [round(W_in, 3), round(H_in, 3)], "fonts": fonts}


def render(plan, theme, out_path, writer="auto", template_path=None):
    diagnostics = []
    chosen = writer
    if writer in ("auto", "pptx"):
        try:
            import pptx  # noqa: F401
            available = True
        except Exception:
            available = False
        if not available:
            if writer == "pptx":
                die("python-pptx was requested but is not importable", 4)
            chosen = "ooxml"
        elif chosen == "auto":
            chosen = "pptx"
    if chosen == "auto":
        chosen = "ooxml"
    if chosen == "pptx":
        info = render_with_pptx(plan, theme, out_path, template_path, diagnostics)
    else:
        if template_path:
            diagnostics.append({"code": "template_ignored_fallback", "severity": "warning",
                                "message": "template needs python-pptx; built-in layout used"})
        from ooxml_fallback import build as ooxml_build
        info = ooxml_build(plan, theme, out_path)
        info["template"] = None
        if any(s.get("image") for s in plan["slides"]):
            diagnostics.append({"code": "images_omitted_fallback", "severity": "warning",
                                "message": "figure images are not embedded by the stdlib writer"})
    info["diagnostics"] = diagnostics
    return info


# ---------------------------------------------------------------------------
# plan validation for --from-plan
# ---------------------------------------------------------------------------


def validate_plan(plan):
    if not isinstance(plan, dict):
        die("plan must be a JSON object", 2)
    slides = plan.get("slides")
    if not isinstance(slides, list) or not slides:
        die("plan has no slides", 2)
    for i, slide in enumerate(slides, start=1):
        if not isinstance(slide, dict):
            die("slide %d is not an object" % i, 2)
        for key in ("role", "title", "claim", "notes"):
            if not isinstance(slide.get(key), str) or not slide.get(key).strip():
                die("slide %d is missing a non-empty '%s'" % (i, key), 2)
        if not isinstance(slide.get("bullets", []), list):
            die("slide %d bullets must be a list" % i, 2)
        if not isinstance(slide.get("evidence", []), list):
            die("slide %d evidence must be a list" % i, 2)
        slide.setdefault("index", i)
    plan.setdefault("language", "en")
    return plan


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main(argv=None):
    args = parse_args(argv)
    work_dir = default_work_dir(args.work_dir)
    out_path = args.out or os.path.join(work_dir, "deck.pptx")
    plan_out = args.plan_out or os.path.join(work_dir, "deck_plan.json")
    ensure_dir(os.path.dirname(os.path.abspath(out_path)))
    ensure_dir(os.path.dirname(os.path.abspath(plan_out)))

    if args.from_plan:
        spec_path = args.spec
        plan = validate_plan(read_json(args.from_plan))
        theme = load_theme(args.theme)
        template_path = args.template or plan.get("template", {}).get("path")
        if args.plan_only:
            write_json(plan_out, plan)
            print(plan_out)
            return 0
        plan["build"] = dict(plan.get("build") or {})
        plan["build"].update({"planned_at": plan.get("generated_at"), "rebuilt_at": now_iso(),
                              "from_plan": True})
        info = render(plan, theme, out_path, args.writer, template_path)
        plan["writer"] = info
        plan["render"] = {"slide_size_in": info.get("slide_size_in"),
                          "template_mode": "from_plan", "boxes": None}
        plan["build"].update({
            "deck_path": os.path.basename(out_path),
            "deck_bytes": file_size(out_path),
            "deck_sha256": sha256_file(out_path),
            "actual_slide_count": len(plan["slides"]),
        })
        write_json(plan_out, plan)
        print(out_path)
        return 0

    if not args.spec:
        default_spec = os.path.join(work_dir, "spec.json")
        if not os.path.isfile(default_spec):
            die("--spec is required (or place spec.json in the work dir)", 2)
        args.spec = default_spec
    spec = read_json(args.spec)
    if not spec.get("source", {}).get("sentences"):
        die("spec has no sentences; run extract_spec.py on real material first", 3)

    theme = load_theme(args.theme)
    template_path = args.template or spec.get("constraints", {}).get("template", {}).get("path")
    if template_path and not os.path.isfile(template_path):
        template_path = None
    planner = Planner(spec)
    plan = planner.plan()
    plan["spec_path"] = os.path.basename(args.spec)
    plan["template"] = {"path": template_path, "name": os.path.basename(template_path)
                        if template_path else "builtin-academic-16x9"}
    plan["status"] = "partial" if any(d.get("severity") == "error" for d in plan["diagnostics"]) \
        else plan.get("status", "ok")

    # Per-slide overflow estimate from the same layout used by the writers.
    overflow = []
    for slide in plan["slides"]:
        boxes = compose_slide(slide, theme, plan.get("language", "en"),
                              len(plan["slides"]), has_image=bool(slide.get("image")))
        for finding in boxes_overflow(boxes, theme):
            overflow.append(dict(finding, slide=slide["index"], title=slide["title"]))
    if overflow:
        plan["diagnostics"].extend([
            {"code": "layout_overflow_risk", "severity": "warning",
             "message": "slide %s box %s needs %.1fpt in %.1fpt" %
                        (f["slide"], f["box"], f["needed_pt"], f["available_pt"])}
            for f in overflow])
    plan["layout_check"] = {"overflow_findings": overflow}

    write_json(plan_out, plan)
    if args.plan_only:
        if args.quiet:
            print(plan_out)
        else:
            print("wrote %s (%d slides)" % (plan_out, len(plan["slides"])))
        if args.strict and any(d.get("severity") == "error" for d in plan["diagnostics"]):
            die("plan has errors under --strict", 4)
        return 0

    info = render(plan, theme, out_path, args.writer, template_path)
    plan["writer"] = {k: v for k, v in info.items() if k != "diagnostics"}
    plan["diagnostics"].extend(info.get("diagnostics") or [])
    plan["render"] = {
        "slide_size_in": info.get("slide_size_in"),
        "template_mode": "template" if info.get("template") else "builtin",
        "boxes": [
            {"slide": s["index"], "boxes": [
                {"name": b["name"], "kind": b["kind"], "x": round(b["x"], 3),
                 "y": round(b["y"], 3), "w": round(b["w"], 3), "h": round(b["h"], 3)}
                for b in compose_slide(s, theme, plan.get("language", "en"),
                                       len(plan["slides"]), has_image=bool(s.get("image")))
             ]} for s in plan["slides"]
        ],
    }
    report = zip_report(out_path)
    if not report.get("valid_zip"):
        die("written deck is not a valid zip: %s" % report.get("error", "bad member"), 4)
    plan["build"] = {
        "planned_at": plan["generated_at"],
        "built_at": now_iso(),
        "deck_path": os.path.basename(out_path),
        "deck_bytes": file_size(out_path),
        "deck_sha256": sha256_file(out_path),
        "actual_slide_count": len(plan["slides"]),
        "zip_entries": report.get("entries"),
        "writer": info.get("writer"),
    }
    write_json(plan_out, plan)
    if args.quiet:
        print(out_path)
        print(plan_out)
    else:
        print("wrote %s (%d slides, %s, %d bytes)" %
              (out_path, len(plan["slides"]), info.get("writer"), file_size(out_path)))
        print("wrote %s" % plan_out)
    if args.strict and any(d.get("severity") == "error" for d in plan["diagnostics"]):
        die("plan/deck has errors under --strict", 4)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        die("unexpected failure: %s: %s" % (type(exc).__name__, exc), 1)
