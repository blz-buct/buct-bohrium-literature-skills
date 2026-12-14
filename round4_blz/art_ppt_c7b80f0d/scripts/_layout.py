#!/usr/bin/env python3
"""Deterministic 16:9 academic layout for both writers.

The same function composes the boxes for the python-pptx writer and for the
OOXML fallback, so a deck built without python-pptx keeps identical geometry
and the checker can verify either one with the same rules.
"""

from __future__ import annotations

import json
import os

from _common import EMU_PER_INCH, count_lines, text_height_pt, clamp

DEFAULT_THEME = {
    "name": "academic-16x9",
    "slide": {"width_in": 13.333, "height_in": 7.5},
    "colors": {
        "bg": "FFFFFF",
        "title": "1F3864",
        "claim": "1F4E79",
        "body": "222222",
        "muted": "6B7280",
        "accent": "C00000",
        "rule": "C9D3E0",
    },
    "fonts": {"latin": "Arial", "east_asia": "Microsoft YaHei", "mono": "Consolas"},
    "sizes": {
        "title": 30,
        "title_slide": 40,
        "subtitle": 20,
        "claim": 20,
        "body": 18,
        "body_min": 14,
        "evidence": 9,
        "meta": 11,
    },
    "margins": {"left": 0.6, "right": 0.6, "top": 0.45, "bottom": 0.3},
}

ROLE_LABELS = {
    "title": {"en": "", "zh": ""},
    "problem": {"en": "Problem & motivation", "zh": "问题与动机"},
    "gap": {"en": "Why this is hard", "zh": "难点与缺口"},
    "contributions": {"en": "Contributions", "zh": "主要贡献"},
    "approach": {"en": "Approach at a glance", "zh": "方法概览"},
    "method": {"en": "Method detail", "zh": "方法细节"},
    "setup": {"en": "Evaluation setup", "zh": "评测设置"},
    "results": {"en": "Key results", "zh": "关键结果"},
    "results2": {"en": "Additional evidence", "zh": "补充证据"},
    "limitations": {"en": "Limitations & scope", "zh": "局限与适用范围"},
    "conclusion": {"en": "Conclusion & takeaways", "zh": "结论与要点"},
    "future": {"en": "Open questions", "zh": "开放问题"},
}


def load_theme(path=None) -> dict:
    theme = json.loads(json.dumps(DEFAULT_THEME))
    if path and os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as fh:
            custom = json.load(fh)
        for key, value in custom.items():
            if isinstance(value, dict) and isinstance(theme.get(key), dict):
                theme[key].update(value)
            else:
                theme[key] = value
    return theme


def slide_size(theme):
    return float(theme["slide"]["width_in"]), float(theme["slide"]["height_in"])


def role_label(role: str, lang: str) -> str:
    labels = ROLE_LABELS.get(role, {"en": role.title(), "zh": role})
    return labels.get("zh" if lang.startswith("zh") else "en", role.title())


def _para(text, size, color, bold=False, space_after=4, align="l", italic=False):
    return {
        "text": text,
        "size": size,
        "color": color,
        "bold": bold,
        "italic": italic,
        "space_after": space_after,
        "align": align,
    }


def fit_bullets(bullets, theme, lang):
    """Pick the largest font size that fits the fixed body area."""
    sizes = theme["sizes"]
    body_w = slide_size(theme)[0] - theme["margins"]["left"] - theme["margins"]["right"]
    body_h_in = 3.5
    body_h_pt = body_h_in * 72.0
    index = 0
    while True:
        size = max(sizes["body_min"], sizes["body"] - index)
        paras = [
            _para("•  " + b, size, theme["colors"]["body"],
                  space_after=8 if size >= 16 else 6)
            for b in bullets
        ]
        needed = text_height_pt(paras, (body_w - 0.25) * 72.0, default_size=size,
                                line_spacing=1.16, space_after=8)
        if needed <= body_h_pt or size <= sizes["body_min"]:
            return size, paras, needed, body_h_pt
        index += 1


def compose_slide(slide: dict, theme: dict, lang: str, total: int, has_image: bool = False) -> list:
    """Return a list of boxes in inches with paragraph runs.

    Box kinds: "text" (paragraphs) and "rect" (solid fill, used for rules).
    """
    W, H = slide_size(theme)
    m = theme["margins"]
    colors, sizes, fonts = theme["colors"], theme["sizes"], theme["fonts"]
    left, right = m["left"], W - m["right"]
    role = slide.get("role", "problem")

    if role == "title":
        boxes = [
            {"kind": "rect", "name": "accent", "x": left, "y": 1.55, "w": 1.35, "h": 0.09,
             "fill": colors["accent"]},
            {"kind": "text", "name": "title", "x": left, "y": 1.72, "w": right - left, "h": 2.15,
             "paragraphs": [_para(slide.get("title", ""), sizes["title_slide"],
                                  colors["title"], bold=True, space_after=0)]},
            {"kind": "text", "name": "subtitle", "x": left, "y": 4.15, "w": right - left - 1.0, "h": 0.95,
             "paragraphs": [_para(slide.get("claim", ""), sizes["subtitle"],
                                  colors["claim"], space_after=0)]},
            {"kind": "text", "name": "meta", "x": left, "y": 6.35, "w": right - left, "h": 0.55,
             "paragraphs": [_para(slide.get("meta", ""), sizes["meta"],
                                  colors["muted"], space_after=0)]},
        ]
        return boxes

    title_w = right - left
    body_left = left
    body_w = right - left
    if has_image:
        body_w = (right - left) * 0.56

    bullets = slide.get("bullets") or []
    size, paras, needed, available = fit_bullets(bullets, theme, lang)

    boxes = [
        {"kind": "text", "name": "title", "x": left, "y": m["top"], "w": title_w, "h": 0.82,
         "paragraphs": [_para(slide.get("title", ""), sizes["title"],
                              colors["title"], bold=True, space_after=0)]},
        {"kind": "rect", "name": "rule", "x": left, "y": 1.34, "w": title_w, "h": 0.025,
         "fill": colors["rule"]},
        {"kind": "rect", "name": "claim_bar", "x": left, "y": 1.62, "w": 0.065, "h": 0.62,
         "fill": colors["accent"]},
        {"kind": "text", "name": "claim", "x": left + 0.2, "y": 1.5, "w": title_w - 0.2, "h": 0.9,
         "paragraphs": [_para(slide.get("claim", ""), sizes["claim"],
                              colors["claim"], bold=True, space_after=0)]},
        {"kind": "text", "name": "body", "x": body_left, "y": 2.72, "w": body_w, "h": 3.55,
         "paragraphs": paras,
         "fit": {"font_pt": size, "needed_pt": round(needed, 1), "available_pt": round(available, 1)}},
        {"kind": "text", "name": "evidence", "x": left, "y": 6.6, "w": (right - left) - 1.2, "h": 0.5,
         "paragraphs": [_para(slide.get("evidence_line", ""), sizes["evidence"],
                              colors["muted"], space_after=0)]},
        {"kind": "text", "name": "page", "x": right - 1.05, "y": 6.6, "w": 1.05, "h": 0.4,
         "paragraphs": [_para("%d/%d" % (slide.get("index", 0), total), sizes["evidence"],
                              colors["muted"], space_after=0, align="r")]},
    ]
    if has_image and slide.get("image", {}).get("path"):
        img = slide["image"]
        boxes.append({"kind": "image", "name": "figure", "x": right - (right - left) * 0.40,
                      "y": 2.7, "w": (right - left) * 0.38, "h": 3.4,
                      "path": img["path"], "caption": img.get("caption", "")})
    return boxes


def boxes_overflow(boxes, theme) -> list:
    """Estimate overflow for every text box. Returns findings (empty == fine)."""
    findings = []
    for box in boxes:
        if box.get("kind") != "text":
            continue
        avail_w_pt = max(24.0, (box["w"] - 0.06) * 72.0)
        needed = text_height_pt(box["paragraphs"], avail_w_pt, default_size=18,
                                line_spacing=1.18, space_after=4)
        avail_h_pt = box["h"] * 72.0
        ratio = needed / avail_h_pt if avail_h_pt else 99.0
        if ratio > 1.02:
            findings.append({
                "box": box["name"],
                "ratio": round(ratio, 3),
                "needed_pt": round(needed, 1),
                "available_pt": round(avail_h_pt, 1),
                "font_pt": min((p.get("size", 0) for p in box["paragraphs"]), default=0),
            })
    return findings


def all_text(slide: dict) -> str:
    parts = [slide.get("title", ""), slide.get("claim", "")]
    parts.extend(slide.get("bullets") or [])
    return " ".join(parts)


def boxes_text(boxes) -> str:
    out = []
    for box in boxes:
        for para in box.get("paragraphs", []):
            out.append(para.get("text", ""))
    return "\n".join(out)
