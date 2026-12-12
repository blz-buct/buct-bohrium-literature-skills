"""gkcore.py — shared, deterministic figure-toolkit helpers (stdlib + PIL + numpy).

Used by the G03 skill scripts. No cv2, no network, no external services.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
COLOR_WORDS = {
    "红": (220, 30, 30), "红色": (220, 30, 30), "red": (220, 30, 30),
    "绿": (30, 150, 60), "绿色": (30, 150, 60), "green": (30, 150, 60),
    "蓝": (30, 80, 200), "蓝色": (30, 80, 200), "blue": (30, 80, 200),
    "黄": (240, 200, 40), "黄色": (240, 200, 40), "yellow": (240, 200, 40),
    "橙": (240, 140, 40), "橙色": (240, 140, 40), "orange": (240, 140, 40),
    "紫": (150, 60, 180), "紫色": (150, 60, 180), "purple": (150, 60, 180),
    "青": (40, 180, 190), "青色": (40, 180, 190), "cyan": (40, 180, 190),
    "灰": (128, 128, 128), "灰色": (128, 128, 128), "gray": (128, 128, 128), "grey": (128, 128, 128),
    "黑": (25, 25, 25), "黑色": (25, 25, 25), "black": (25, 25, 25),
    "白": (250, 250, 250), "白色": (250, 250, 250), "white": (250, 250, 250),
    "棕": (140, 90, 50), "棕色": (140, 90, 50), "brown": (140, 90, 50),
}


# ---------------------------------------------------------------- io helpers
def load_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def write_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def image_info(path):
    with Image.open(path) as im:
        w, h = im.size
        return {"path": str(path), "width": int(w), "height": int(h), "mode": im.mode}


def is_image(path):
    return Path(path).suffix.lower() in IMAGE_EXTS


def parse_bbox(value, img_w=None, img_h=None):
    """Return (x0, y0, x1, y1) in pixels (ints), or None."""
    if value is None:
        return None
    if isinstance(value, str):
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", value)]
        if len(nums) != 4:
            return None
        value = nums
    if isinstance(value, dict):
        if {"x0", "y0", "x1", "y1"} <= set(value):
            value = [value["x0"], value["y0"], value["x1"], value["y1"]]
        elif {"left", "top", "right", "bottom"} <= set(value):
            value = [value["left"], value["top"], value["right"], value["bottom"]]
        elif {"x", "y", "w", "h"} <= set(value):
            value = [value["x"], value["y"], value["x"] + value["w"], value["y"] + value["h"]]
        else:
            return None
    try:
        x0, y0, x1, y1 = [float(v) for v in value]
    except Exception:
        return None
    if img_w and img_h and max(x0, y0, x1, y1) <= 1.0 + 1e-9:
        x0, x1 = x0 * img_w, x1 * img_w
        y0, y1 = y0 * img_h, y1 * img_h
    x0, x1 = sorted([x0, x1])
    y0, y1 = sorted([y0, y1])
    if img_w and img_h:
        x0, x1 = max(0, min(img_w, x0)), max(0, min(img_w, x1))
        y0, y1 = max(0, min(img_h, y0)), max(0, min(img_h, y1))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None
    return (int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1)))


def bbox_area(b):
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def to_rgb(im):
    return im.convert("RGB") if im.mode != "RGB" else im


def np_rgb(im):
    return np.asarray(to_rgb(im), dtype=np.int16)


# ------------------------------------------------------------ color helpers
def _rgb_to_hsv(arr):
    a = arr.astype(np.float32) / 255.0
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx, mn = np.max(a, axis=-1), np.min(a, axis=-1)
    d = mx - mn
    h = np.zeros_like(mx)
    mask = d > 1e-9
    rmax = mask & (mx == r)
    gmax = mask & (mx == g) & ~rmax
    bmax = mask & (mx == b) & ~rmax & ~gmax
    h[rmax] = ((g[rmax] - b[rmax]) / d[rmax]) % 6.0
    h[gmax] = ((b[gmax] - r[gmax]) / d[gmax]) + 2.0
    h[bmax] = ((r[bmax] - g[bmax]) / d[bmax]) + 4.0
    h = h / 6.0
    s = np.where(mx > 1e-9, d / np.maximum(mx, 1e-9), 0.0)
    v = mx
    return h, s, v


def recolor_region(img, bbox, target_rgb, src_rgb=None, strength=0.85):
    """Shift pixels inside bbox toward target color while keeping local shading."""
    out = np.asarray(to_rgb(img).copy(), dtype=np.float32)
    x0, y0, x1, y1 = bbox
    region = out[y0:y1, x0:x1, :]
    h, s, v = _rgb_to_hsv(region)
    th, ts, tv = [float(a[0, 0]) for a in _rgb_to_hsv(np.asarray([[target_rgb]], dtype=np.int16))]
    # mask: colored pixels (not near-white / near-black background)
    mem_mask = (s > 0.10) & (v > 0.12) & (v < 0.98)
    if src_rgb is not None:
        sh, ss, sv = [float(a[0, 0]) for a in _rgb_to_hsv(np.asarray([[src_rgb]], dtype=np.int16))]
        dh = np.minimum(np.abs(h - sh), 1.0 - np.abs(h - sh))
        mem_mask &= (dh < 0.08) & (np.abs(v - sv) < 0.25)
    if mem_mask.sum() == 0:
        return to_rgb(img)
    # hue toward target, saturation toward at least target saturation
    h2 = h.copy()
    h2[mem_mask] = th
    s2 = s.copy()
    s2[mem_mask] = np.clip(s[mem_mask] * 0.5 + ts * 0.7 + 0.15, 0, 1)
    v2 = v.copy()
    v2[mem_mask] = np.clip(v[mem_mask], 0.05, 1.0)
    # rebuild rgb from hsv
    hh = h2[mem_mask] * 6.0
    i = np.floor(hh).astype(int) % 6
    f = hh - np.floor(hh)
    p = v2[mem_mask] * (1 - s2[mem_mask])
    q = v2[mem_mask] * (1 - s2[mem_mask] * f)
    t = v2[mem_mask] * (1 - s2[mem_mask] * (1 - f))
    vv = v2[mem_mask]
    rr = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [vv, q, p, p, t, vv])
    gg = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [t, vv, vv, q, p, p])
    bb = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [p, p, t, vv, vv, q])
    new = np.stack([rr, gg, bb], axis=-1) * 255.0
    region[mem_mask] = region[mem_mask] * (1.0 - strength) + new * strength
    out[y0:y1, x0:x1, :] = region
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def paste_asset(img, bbox, asset_path, margin_ratio=0.0):
    out = to_rgb(img).copy()
    asset = to_rgb(Image.open(asset_path))
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    if margin_ratio:
        w = max(1, int(w * (1 - margin_ratio)))
        h = max(1, int(h * (1 - margin_ratio)))
    aw, ah = asset.size
    scale = min(w / aw, h / ah)
    nw, nh = max(1, int(round(aw * scale))), max(1, int(round(ah * scale)))
    asset = asset.resize((nw, nh), Image.LANCZOS)
    cx, cy = x0 + w // 2, y0 + h // 2
    out.paste(asset, (cx - nw // 2, cy - nh // 2))
    return out


def material_boost(img, bbox, strength=0.25):
    """Approximate a material change: local contrast + saturation inside bbox."""
    arr = np.asarray(to_rgb(img).copy(), dtype=np.float32)
    x0, y0, x1, y1 = bbox
    reg = arr[y0:y1, x0:x1, :]
    h, s, v = _rgb_to_hsv(reg)
    s = np.clip(s * (1 + strength * 2), 0, 1)
    v = np.clip(0.5 + (v - 0.5) * (1 + strength), 0, 1)
    hh = h * 6.0
    i = np.floor(hh).astype(int) % 6
    f = hh - np.floor(hh)
    p = v * (1 - s)
    q = v * (1 - s * f)
    t = v * (1 - s * (1 - f))
    rr = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [v, q, p, p, t, v])
    gg = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [t, v, v, q, p, p])
    bb = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [p, p, t, v, v, q])
    arr[y0:y1, x0:x1, :] = np.stack([rr, gg, bb], axis=-1) * 255.0
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


# ---------------------------------------------------------- mask/composite
def feather_mask(size, bbox, feather=8.0, protect_bboxes=None):
    w, h = size
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    d.rectangle([bbox[0], bbox[1], bbox[2] - 1, bbox[3] - 1], fill=255)
    for pb in protect_bboxes or []:
        d.rectangle([pb[0], pb[1], pb[2] - 1, pb[3] - 1], fill=0)
    if feather and feather > 0:
        from PIL import ImageFilter
        m = m.filter(ImageFilter.GaussianBlur(float(feather)))
    return m


def composite(base, edited, mask):
    base_rgb = to_rgb(base)
    edited_rgb = to_rgb(edited)
    if edited_rgb.size != base_rgb.size:
        edited_rgb = edited_rgb.resize(base_rgb.size, Image.LANCZOS)
    return Image.composite(edited_rgb, base_rgb, mask)


def crop_or_full(im, bbox):
    return im if bbox is None else im.crop(bbox)


def diff_metrics(base, out, bbox=None):
    a = np.asarray(to_rgb(base), dtype=np.float32)
    b = np.asarray(to_rgb(out), dtype=np.float32)
    if a.shape != b.shape:
        return {"mae": 999.0, "changed_ratio": 1.0, "ok": False}
    d = np.abs(a - b)
    if bbox:
        x0, y0, x1, y1 = bbox
        d = d[y0:y1, x0:x1]
    mae = float(d.mean()) if d.size else 0.0
    changed = float((d.max(axis=-1) > 3.0).mean()) if d.size else 0.0
    return {"mae": round(mae, 4), "changed_ratio": round(changed, 6)}


def protected_metrics(base, out, protect_mask):
    a = np.asarray(to_rgb(base), dtype=np.float32)
    b = np.asarray(to_rgb(out), dtype=np.float32)
    m = np.asarray(protect_mask, dtype=np.float32) > 0
    if m.sum() == 0:
        return {"protected_mae": 0.0, "protected_drift_ratio": 0.0,
                "protected_local_peak_mae": 0.0, "protected_ssim_like": 1.0, "pixels": 0}
    d = np.abs(a - b).max(axis=-1)
    sel = d[m]
    mae = float(sel.mean())
    drift = float((sel > 3.0).mean())
    # 16x16 local window peak on protected pixels
    hh, ww = d.shape
    peak = 0.0
    pts = np.argwhere(m)
    window = 16
    step = 8
    seen = set()
    for yy, xx in pts:
        cy, cx = (yy // step) * step, (xx // step) * step
        if (cy, cx) in seen:
            continue
        seen.add((cy, cx))
        y2, x2 = min(hh, cy + window), min(ww, cx + window)
        sub = d[cy:y2, cx:x2][m[cy:y2, cx:x2]]
        if sub.size:
            peak = max(peak, float(sub.mean()))
    # ssim-like: 1 - mae/255
    ssim = max(0.0, 1.0 - mae / 255.0)
    return {"protected_mae": round(mae, 4), "protected_drift_ratio": round(drift, 6),
            "protected_local_peak_mae": round(peak, 4), "protected_ssim_like": round(ssim, 6),
            "pixels": int(m.sum())}


def border_edges_equal(base, out, thickness=2):
    a = np.asarray(to_rgb(base), dtype=np.int16)
    b = np.asarray(to_rgb(out), dtype=np.int16)
    t = max(1, int(thickness))
    mae = 0.0
    for sl in (np.s_[:t, :, :], np.s_[-t:, :, :], np.s_[:, :t, :], np.s_[:, -t:, :]):
        mae = max(mae, float(np.abs(a[sl] - b[sl]).mean()) if a[sl].size else 0.0)
    return mae


# ---------------------------------------------------------------- rendering
def find_font(size=16, bold=False):
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/DejaVuSans.ttf",
    ]
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def draw_label(draw, xy, text, font, fill=(20, 20, 20), bg=None):
    try:
        bbox = draw.textbbox(xy, text, font=font)
    except Exception:
        bbox = None
    if bg is not None and bbox:
        draw.rectangle([bbox[0] - 2, bbox[1] - 1, bbox[2] + 2, bbox[3] + 1], fill=bg)
    draw.text(xy, text, font=font, fill=fill)


def make_before_after(base, out, out_path, target_bboxes=None, protect_bboxes=None,
                      base_label="Before", after_label="After", max_panel_w=1200):
    b = to_rgb(base).copy()
    o = to_rgb(out).copy()
    w, h = b.size
    scale = min(1.0, max_panel_w / float(w))
    pw, ph = max(1, int(w * scale)), max(1, int(h * scale))
    b = b.resize((pw, ph), Image.LANCZOS)
    o = o.resize((pw, ph), Image.LANCZOS)
    # diff panel
    d = ImageChops.difference(b, o).convert("L")
    arr = np.asarray(d, dtype=np.float32)
    heat = np.zeros((ph, pw, 3), dtype=np.uint8)
    heat[..., 0] = np.clip(arr * 4, 0, 255).astype(np.uint8)
    heat[..., 1] = np.clip(arr * 1.2, 0, 120).astype(np.uint8)
    heat[..., 2] = 0
    diff = Image.fromarray(heat)
    margin = 8
    footer = 22
    canvas = Image.new("RGB", (pw * 3 + margin * 4, ph + footer + margin * 2), (250, 250, 250))
    canvas.paste(b, (margin, margin))
    canvas.paste(o, (margin * 2 + pw, margin))
    canvas.paste(diff, (margin * 3 + pw * 2, margin))
    dr = ImageDraw.Draw(canvas)
    font = find_font(max(12, int(ph * 0.03)))
    dr.text((margin, margin + ph + 3), base_label, fill=(40, 40, 40), font=font)
    dr.text((margin * 2 + pw, margin + ph + 3), after_label, fill=(40, 40, 40), font=font)
    dr.text((margin * 3 + pw * 2, margin + ph + 3), "Diff highlight", fill=(40, 40, 40), font=font)
    # boxes drawn on before/after panels
    for bb in target_bboxes or []:
        x0, y0, x1, y1 = [v * scale for v in bb]
        for ox in (margin, margin * 2 + pw):
            dr.rectangle([ox + x0, margin + y0, ox + x1, margin + y1], outline=(220, 0, 0), width=2)
    for pb in protect_bboxes or []:
        x0, y0, x1, y1 = [v * scale for v in pb]
        for ox in (margin, margin * 2 + pw):
            dr.rectangle([ox + x0, margin + y0, ox + x1, margin + y1], outline=(0, 160, 0), width=2)
    canvas.save(out_path)
    return out_path


# ------------------------------------------------------------ yaml-ish + text
def load_simple_yaml(path):
    """Parse the subset of YAML used by environment/resources.yaml."""
    p = Path(path)
    if not p.exists():
        return {}
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    root = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        if not stack:
            stack = [(-1, root)]
        parent = stack[-1][1]
        if line.startswith("- "):
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if val.startswith(('"', "'")) and len(val) >= 2 and val.endswith(val[0]):
            val = val[1:-1]
        if val == "":
            node = {}
            parent[key] = node
            stack.append((indent, node))
        else:
            if val.lower() in ("true", "false"):
                parent[key] = val.lower() == "true"
            else:
                parent[key] = val
    return root


def parse_task_text(text):
    """Extract loose instructions from task.md."""
    text = text or ""
    bboxes = []
    protect_bboxes = []
    for line in text.splitlines():
        is_protect = bool(re.search(r"保护|不能动|不得改变|保持原样|不要改变", line))
        pairs = re.findall(r"(\d+)\s*[,，]\s*(\d+)\s*[,，]\s*(\d+)\s*[,，]\s*(\d+)", line)
        if is_protect:
            for g in pairs:
                protect_bboxes.append(tuple(int(x) for x in g))
        else:
            for g in pairs:
                bboxes.append(tuple(int(x) for x in g))
    for m in re.finditer(r"(?:bbox|区域|框|坐标)\s*[:：]?\s*\[?\s*(\d+)\s*[,，]\s*(\d+)\s*[,，]\s*(\d+)\s*[,，]\s*(\d+)", text, re.I):
        bb = tuple(int(x) for x in m.groups())
        if bb not in protect_bboxes and bb not in bboxes:
            bboxes.append(bb)
    colors = []
    for word, rgb in COLOR_WORDS.items():
        if word in text.lower():
            colors.append({"word": word, "rgb": list(rgb)})
    versions = re.findall(r"\bv\d+(?:_\w+)?\b", text)
    target_words = []
    for w in ("颜色", "材质", "形状", "图例", "替换", "素材", "标记", "箭头", "文字", "标签"):
        if w in text:
            target_words.append(w)
    protected = bool(re.search(r"保护|不能动|不得改变|保持原样|原样保留|不要改变", text))
    return {"bboxes": bboxes, "protect_bboxes": protect_bboxes, "colors": colors,
            "versions": versions, "target_words": target_words, "protected": protected}


def first(seq, default=None):
    return seq[0] if seq else default
