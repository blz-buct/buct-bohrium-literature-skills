#!/usr/bin/env python3
"""Inspect G04 case inputs, original image properties, fonts, and environment resources.

Pure PIL + numpy + stdlib (zero cv2). Outputs a text-harness-friendly JSON report.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


IMAGE_GEN_KEYWORDS = (
    "image", "img", "edit", "gen", "flux", "gpt-image", "gemini", "imagen",
    "seedream", "qwen-image", "dall", "sdxl", "diffusion", "nanobanana",
)
VLM_OCR_KEYWORDS = (
    "vlm", "vision", "ocr", "paddleocr", "tesseract", "easyocr", "qwen-vl",
    "gpt-4o", "gemini", "claude", "multimodal", "read_image", "inspect_image",
)


def _load_json_safe(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"_parse_error": str(exc), "_raw_preview": path.read_text(encoding="utf-8", errors="replace")[:500]}


def _find_resources_yaml(explicit: str | None) -> Path | None:
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    candidates.extend([
        Path("/app/environment/resources.yaml"),
        Path("environment/resources.yaml"),
        Path("/environment/resources.yaml"),
        Path("/input/resources.yaml"),
    ])
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand
    return None


def _parse_resources_yaml(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {"found": False, "path": None, "image_edit_tools": [], "vlm_ocr_tools": [], "entries": []}
    raw = path.read_text(encoding="utf-8", errors="replace")
    parsed: Any = None
    try:
        import yaml  # type: ignore

        parsed = yaml.safe_load(raw)
    except Exception:
        parsed = None

    entries: list[dict[str, str]] = []
    if isinstance(parsed, dict):
        for key in ("resources", "tools", "models", "services", "endpoints"):
            val = parsed.get(key)
            if isinstance(val, list):
                for item in val:
                    if isinstance(item, dict):
                        entries.append({str(k): str(v) for k, v in item.items()})
                    else:
                        entries.append({"name": str(item)})
            elif isinstance(val, dict):
                for k, v in val.items():
                    entries.append({"name": str(k), "detail": str(v)})
        if not entries:
            for k, v in parsed.items():
                entries.append({"name": str(k), "detail": str(v)[:200]})
    elif isinstance(parsed, list):
        for item in parsed:
            if isinstance(item, dict):
                entries.append({str(k): str(v) for k, v in item.items()})
            else:
                entries.append({"name": str(item)})
    else:
        # Lightweight line fallback when PyYAML is unavailable: group "- " list items into dicts
        current_item: dict[str, str] | None = None
        for line in raw.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("- "):
                if current_item:
                    entries.append(current_item)
                current_item = {}
                rest = stripped[2:].strip()
                if ":" in rest:
                    k, v = rest.split(":", 1)
                    current_item[k.strip()] = v.strip().strip("\"'")
                else:
                    current_item["name"] = rest.strip("\"'")
            elif ":" in stripped:
                k, v = stripped.split(":", 1)
                val = v.strip().strip("\"'")
                if current_item is not None and (line.startswith(" ") or line.startswith("\t")):
                    if val:
                        current_item[k.strip()] = val
                else:
                    if current_item:
                        entries.append(current_item)
                        current_item = None
                    if val:
                        entries.append({k.strip(): val})
        if current_item:
            entries.append(current_item)

    image_edit_tools: list[dict[str, str]] = []
    vlm_ocr_tools: list[dict[str, str]] = []
    for entry in entries:
        blob = " ".join(entry.values()).lower()
        if any(kw in blob for kw in IMAGE_GEN_KEYWORDS):
            image_edit_tools.append(entry)
        if any(kw in blob for kw in VLM_OCR_KEYWORDS):
            vlm_ocr_tools.append(entry)

    return {
        "found": True,
        "path": str(path),
        "raw_lines": len(raw.splitlines()),
        "image_edit_tools": image_edit_tools,
        "vlm_ocr_tools": vlm_ocr_tools,
        "entries": entries[:40],
    }


def _discover_fonts() -> dict[str, list[str]]:
    search_dirs = [
        "/usr/share/fonts",
        "/usr/local/share/fonts",
        os.path.expanduser("~/.fonts"),
        "C:/Windows/Fonts",
    ]
    cjk_patterns = ("noto", "sourcehan", "wqy", "simhei", "simsun", "msyh", "yahei", "pingfang", "cjk", "droidsansfallback", "ukai", "uming", "stsong")
    latin_patterns = ("dejavusans", "arial", "helvetica", "liberation", "nimbus", "calibri", "times", "roboto", "inter", "freesans")

    cjk_fonts: list[str] = []
    latin_fonts: list[str] = []
    seen: set[str] = set()

    for base in search_dirs:
        if not os.path.isdir(base):
            continue
        for ext in ("*.ttf", "*.otf", "*.ttc"):
            for fpath in glob.glob(os.path.join(base, "**", ext), recursive=True):
                norm = fpath.replace("\\", "/")
                if norm in seen:
                    continue
                seen.add(norm)
                lname = os.path.basename(norm).lower()
                if any(p in lname for p in cjk_patterns):
                    cjk_fonts.append(norm)
                elif any(p in lname for p in latin_patterns):
                    latin_fonts.append(norm)

    return {
        "cjk": sorted(cjk_fonts)[:12],
        "latin": sorted(latin_fonts)[:12],
    }


def _inspect_image(img_path: Path) -> dict[str, Any]:
    if not img_path.exists():
        return {"exists": False, "path": str(img_path)}
    with Image.open(img_path) as im:
        width, height = im.size
        mode = im.mode
        fmt = im.format
        dpi = im.info.get("dpi")
        rgb = im.convert("RGB")
        arr = np.asarray(rgb, dtype=np.uint8)

    # Border background estimation (median of 4 outer 4px strips)
    b = max(2, min(8, width // 50, height // 50))
    border_pixels = np.concatenate(
        [
            arr[:b, :, :].reshape(-1, 3),
            arr[-b:, :, :].reshape(-1, 3),
            arr[:, :b, :].reshape(-1, 3),
            arr[:, -b:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_rgb = [int(round(float(c))) for c in np.median(border_pixels, axis=0)]
    bg_hex = "#{:02x}{:02x}{:02x}".format(*bg_rgb)

    # Dominant quantized colors (16-level bins per channel)
    small = np.asarray(rgb.resize((min(width, 256), min(height, 256)), Image.Resampling.BILINEAR), dtype=np.uint8)
    quant = (small // 32) * 32 + 16
    flat = quant.reshape(-1, 3)
    colors, counts = np.unique(flat, axis=0, return_counts=True)
    order = np.argsort(-counts)[:6]
    total = float(flat.shape[0])
    palette = [
        {
            "rgb": [int(c) for c in colors[idx]],
            "hex": "#{:02x}{:02x}{:02x}".format(*[int(c) for c in colors[idx]]),
            "ratio": round(float(counts[idx]) / total, 4),
        }
        for idx in order
    ]

    aspect = round(width / float(height), 4) if height else 0.0
    orientation = "landscape" if width > height * 1.05 else ("portrait" if height > width * 1.05 else "square")

    return {
        "exists": True,
        "path": str(img_path),
        "bytes": img_path.stat().st_size,
        "format": fmt,
        "mode": mode,
        "width": width,
        "height": height,
        "aspect_ratio": aspect,
        "orientation": orientation,
        "dpi": [float(d) for d in dpi] if isinstance(dpi, (tuple, list)) else None,
        "estimated_bg_rgb": bg_rgb,
        "estimated_bg_hex": bg_hex,
        "dominant_palette": palette,
    }


def _summarize_terms(terms_data: Any) -> dict[str, Any]:
    if terms_data is None:
        return {"present": False, "count": 0, "entries": []}
    entries: list[dict[str, str]] = []
    if isinstance(terms_data, list):
        for item in terms_data:
            if isinstance(item, dict):
                src = item.get("source") or item.get("en") or item.get("from") or item.get("original") or ""
                tgt = item.get("target") or item.get("zh") or item.get("to") or item.get("replacement") or ""
                entries.append({"source": str(src), "target": str(tgt)})
    elif isinstance(terms_data, dict):
        # Support {"terms": [...]} or {"mappings": {...}} or flat {en: zh}
        if isinstance(terms_data.get("terms"), list):
            return _summarize_terms(terms_data["terms"])
        if isinstance(terms_data.get("mappings"), dict):
            for k, v in terms_data["mappings"].items():
                entries.append({"source": str(k), "target": str(v)})
        elif isinstance(terms_data.get("glossary"), list):
            return _summarize_terms(terms_data["glossary"])
        else:
            for k, v in terms_data.items():
                if isinstance(v, (str, int, float)):
                    entries.append({"source": str(k), "target": str(v)})
    return {"present": True, "count": len(entries), "entries": entries}


def _extract_task_signals(task_text: str) -> dict[str, Any]:
    lines = [ln.strip() for ln in task_text.splitlines() if ln.strip()]
    arrows = re.findall(r"([^\s，。,;；]+)\s*(?:->|→|=>|改为|替换为)\s*([^\s，。,;；]+)", task_text)
    has_delete = bool(re.search(r"(删除|去掉|移除|去除|delete|remove)", task_text, re.IGNORECASE))
    has_formula = bool(re.search(r"([α-ωΑ-Ωμ±≤≥×÷^_]|公式|formula|下标|上标|subscript|superscript)", task_text, re.IGNORECASE))
    return {
        "line_count": len(lines),
        "char_count": len(task_text),
        "arrow_replacements_hint": [{"from": a, "to": b} for a, b in arrows[:20]],
        "mentions_deletion": has_delete,
        "mentions_formula_or_symbol": has_formula,
    }


def inspect_case(
    input_dir: Path,
    resources_yaml: str | None = None,
) -> dict[str, Any]:
    case_json = _load_json_safe(input_dir / "case.json")
    font_rules = _load_json_safe(input_dir / "font_rules.json")
    capability_scope = _load_json_safe(input_dir / "capability_scope.json")
    terms_raw = _load_json_safe(input_dir / "terms.json")
    task_md_path = input_dir / "task.md"
    task_text = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path.exists() else ""

    original_path = input_dir / "original.png"
    if not original_path.exists() and isinstance(case_json, dict):
        for item in case_json.get("input_files", []):
            p = item.get("path", "") if isinstance(item, dict) else ""
            if p.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                cand = input_dir / Path(p).name
                if cand.exists():
                    original_path = cand
                    break

    res_path = _find_resources_yaml(resources_yaml)
    resources_info = _parse_resources_yaml(res_path)

    report = {
        "case_id": case_json.get("case_id") if isinstance(case_json, dict) else None,
        "title": case_json.get("title") if isinstance(case_json, dict) else None,
        "output_root": case_json.get("output_root", "/app/output") if isinstance(case_json, dict) else "/app/output",
        "output_contract": case_json.get("output_contract", {}) if isinstance(case_json, dict) else {},
        "input_files_present": sorted([p.name for p in input_dir.iterdir() if p.is_file()]) if input_dir.exists() else [],
        "image": _inspect_image(original_path),
        "font_rules": font_rules,
        "capability_scope": capability_scope,
        "terms_summary": _summarize_terms(terms_raw),
        "task_signals": _extract_task_signals(task_text),
        "system_fonts": _discover_fonts(),
        "resources": resources_info,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G04 case inputs, image metadata, fonts, and resources.")
    parser.add_argument("--input-dir", default="/input", help="Directory containing case.json, original.png, task.md, etc.")
    parser.add_argument("--resources-yaml", default=None, help="Optional explicit path to environment/resources.yaml")
    parser.add_argument("--out", default=None, help="Optional path to write JSON report (e.g., /app/work/inspect_report.json)")
    args = parser.parse_args()

    report = inspect_case(Path(args.input_dir), args.resources_yaml)
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
