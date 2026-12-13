#!/usr/bin/env python3
"""Deterministic local PIL label patcher (surgical fallback when no image-edit API is available
or for tiny single-token typo fixes / threshold deletions).

Pure PIL + numpy + stdlib (zero cv2).
Supports:
- Adaptive border background sampling & clean erasure
- CJK / Latin system font auto-discovery
- Automatic word/character wrapping & font-size fitting inside target bbox
- Clean deletion (empty text) with background restoration
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" for ch in text)


def _find_font_path(needs_cjk: bool, preferred: str | None = None) -> str | None:
    if preferred and os.path.isfile(preferred):
        return preferred

    search_dirs = [
        "/usr/share/fonts",
        "/usr/local/share/fonts",
        os.path.expanduser("~/.fonts"),
        "C:/Windows/Fonts",
    ]
    cjk_priority = (
        "notosanscjk", "sourcehansans", "msyh.ttc", "msyhbd.ttc", "simhei.ttf",
        "wqy-zenhei", "wqy-microhei", "droidsansfallback", "simsun.ttc", "pingfang",
    )
    latin_priority = (
        "dejavusans.ttf", "arial.ttf", "liberationSans-regular.ttf", "liberationsans-regular.ttf",
        "calibri.ttf", "helvetica", "freesans.ttf", "roboto-regular.ttf",
    )
    priorities = cjk_priority if needs_cjk else latin_priority

    found: list[str] = []
    for base in search_dirs:
        if not os.path.isdir(base):
            continue
        for ext in ("*.ttf", "*.otf", "*.ttc"):
            found.extend(glob.glob(os.path.join(base, "**", ext), recursive=True))

    lower_map = [(os.path.basename(p).lower(), p) for p in found]
    for pat in priorities:
        for lname, full in lower_map:
            if pat in lname:
                return full
    # Fallback to any available font
    if needs_cjk:
        for lname, full in lower_map:
            if any(k in lname for k in ("cjk", "noto", "han", "yahei", "hei", "song", "wqy")):
                return full
    for lname, full in lower_map:
        if any(k in lname for k in ("sans", "arial", "dejavu", "liberation")):
            return full
    return found[0] if found else None


def _load_font(font_path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if font_path:
        try:
            return ImageFont.truetype(font_path, size=max(8, size))
        except Exception:
            pass
    return ImageFont.load_default()


def _sample_background_rgb(arr: np.ndarray, bbox: list[int], pad: int = 3) -> tuple[int, int, int]:
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in bbox]
    x0 = max(0, min(w - 1, x0))
    y0 = max(0, min(h - 1, y0))
    x1 = max(x0 + 1, min(w, x1))
    y1 = max(y0 + 1, min(h, y1))

    strips = []
    if y0 - pad >= 0:
        strips.append(arr[max(0, y0 - pad):y0, x0:x1].reshape(-1, 3))
    if y1 + pad <= h:
        strips.append(arr[y1:min(h, y1 + pad), x0:x1].reshape(-1, 3))
    if x0 - pad >= 0:
        strips.append(arr[y0:y1, max(0, x0 - pad):x0].reshape(-1, 3))
    if x1 + pad <= w:
        strips.append(arr[y0:y1, x1:min(w, x1 + pad)].reshape(-1, 3))

    if strips:
        ring = np.concatenate([s for s in strips if s.size > 0], axis=0)
        if ring.size > 0:
            med = np.median(ring, axis=0)
            return (int(round(float(med[0]))), int(round(float(med[1]))), int(round(float(med[2]))))

    region = arr[y0:y1, x0:x1].reshape(-1, 3)
    med = np.median(region, axis=0)
    return (int(round(float(med[0]))), int(round(float(med[1]))), int(round(float(med[2]))))


def _sample_text_rgb(arr: np.ndarray, bbox: list[int], bg_rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = max(0, bbox[0]), max(0, bbox[1]), min(w, bbox[2]), min(h, bbox[3])
    patch = arr[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    if patch.size == 0:
        return (20, 20, 20)
    bg = np.array(bg_rgb, dtype=np.float32)
    dist = np.linalg.norm(patch - bg, axis=1)
    fg_mask = dist > max(35.0, float(np.percentile(dist, 85)))
    if np.any(fg_mask):
        fg = np.median(patch[fg_mask], axis=0)
        return (int(round(float(fg[0]))), int(round(float(fg[1]))), int(round(float(fg[2]))))
    # Fallback high-contrast choice
    lum = 0.299 * bg_rgb[0] + 0.587 * bg_rgb[1] + 0.114 * bg_rgb[2]
    return (20, 20, 20) if lum > 128 else (245, 245, 245)


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    if "\n" in text:
        lines: list[str] = []
        for part in text.splitlines():
            lines.extend(_wrap_text(draw, part, font, max_width))
        return lines

    if draw.textlength(text, font=font) <= max_width:
        return [text]

    # Tokenize: split by spaces for Latin, or character-by-character for CJK
    if _contains_cjk(text) and " " not in text:
        tokens = list(text)
        sep = ""
    else:
        tokens = text.split(" ")
        sep = " "

    lines = []
    cur = ""
    for tok in tokens:
        cand = f"{cur}{sep}{tok}" if cur else tok
        if draw.textlength(cand, font=font) <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = tok
    if cur:
        lines.append(cur)
    return lines


def _fit_text_in_box(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_path: str | None,
    box_w: int,
    box_h: int,
    max_font_size: int | None = None,
    min_font_size: int = 10,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, list[str], int]:
    start_size = max_font_size or max(min_font_size, min(int(box_h * 0.72), 64))
    best_font = _load_font(font_path, min_font_size)
    best_lines = [text]
    best_line_h = min_font_size + 4

    for size in range(start_size, min_font_size - 1, -1):
        font = _load_font(font_path, size)
        lines = _wrap_text(draw, text, font, max(12, box_w - 4))
        line_h = int(round(size * 1.25))
        total_h = line_h * len(lines)
        max_line_w = max((draw.textlength(ln, font=font) for ln in lines), default=0.0)
        if total_h <= box_h - 2 and max_line_w <= box_w - 2:
            return font, lines, line_h
        best_font, best_lines, best_line_h = font, lines, line_h

    return best_font, best_lines, best_line_h


def apply_patches(
    input_path: Path,
    output_path: Path,
    patches: list[dict[str, Any]],
) -> dict[str, Any]:
    with Image.open(input_path) as im:
        rgb = im.convert("RGB")
        arr = np.asarray(rgb, dtype=np.uint8)
        out_img = rgb.copy()

    draw = ImageDraw.Draw(out_img)
    applied = []

    for idx, patch in enumerate(patches, start=1):
        bbox = patch["bbox"]
        x0, y0, x1, y1 = [int(v) for v in bbox]
        text = str(patch.get("text", ""))
        action = patch.get("action", "delete" if not text.strip() else "replace")

        bg_rgb = tuple(patch["bg_rgb"]) if patch.get("bg_rgb") else _sample_background_rgb(arr, [x0, y0, x1, y1])
        fg_rgb = tuple(patch["text_rgb"]) if patch.get("text_rgb") else _sample_text_rgb(arr, [x0, y0, x1, y1], bg_rgb)

        # Erase target bbox cleanly with sampled background
        draw.rectangle([x0, y0, x1, y1], fill=bg_rgb)

        rendered_lines: list[str] = []
        used_font_path: str | None = None
        if action != "delete" and text.strip():
            needs_cjk = _contains_cjk(text)
            used_font_path = _find_font_path(needs_cjk=needs_cjk, preferred=patch.get("font_path"))
            font, lines, line_h = _fit_text_in_box(
                draw=draw,
                text=text,
                font_path=used_font_path,
                box_w=max(1, x1 - x0),
                box_h=max(1, y1 - y0),
                max_font_size=patch.get("font_size"),
                min_font_size=int(patch.get("min_font_size", 10)),
            )
            rendered_lines = lines
            total_h = line_h * len(lines)
            align = patch.get("align", "center")
            cur_y = y0 + max(0, (y1 - y0 - total_h) // 2)
            for ln in lines:
                tw = draw.textlength(ln, font=font)
                if align == "left":
                    tx = x0 + 2
                elif align == "right":
                    tx = max(x0, x1 - tw - 2)
                else:
                    tx = x0 + max(0.0, (x1 - x0 - tw) / 2.0)
                draw.text((tx, cur_y), ln, fill=fg_rgb, font=font)
                cur_y += line_h

        applied.append({
            "patch_id": patch.get("id", f"P{idx:02d}"),
            "action": action,
            "bbox": [x0, y0, x1, y1],
            "bg_rgb": list(bg_rgb),
            "text_rgb": list(fg_rgb),
            "text": text,
            "rendered_lines": rendered_lines,
            "font_path": used_font_path,
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    out_img.save(output_path, format="PNG")
    return {
        "input": str(input_path),
        "output": str(output_path),
        "width": out_img.width,
        "height": out_img.height,
        "patches_applied": len(applied),
        "details": applied,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Surgical PIL label patcher (zero cv2).")
    parser.add_argument("--input", required=True, help="Input original PNG path")
    parser.add_argument("--output", required=True, help="Output patched PNG path")
    parser.add_argument("--patches-json", required=True, help="JSON file with list of patch dicts {bbox, text, action?, align?, font_size?}")
    args = parser.parse_args()

    raw = json.loads(Path(args.patches_json).read_text(encoding="utf-8"))
    patches = raw["patches"] if isinstance(raw, dict) and "patches" in raw else raw
    result = apply_patches(Path(args.input), Path(args.output), patches)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
