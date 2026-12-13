#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render a visual preview of the deck and be explicit about its fidelity.

    python scripts/render_preview.py --pptx /app/output/deck.pptx \
        --plan /app/output/deck_plan.json --out /app/output/preview

Two tiers, recorded in preview/manifest.json:
  * "pdf"        – LibreOffice (soffice) converted the real .pptx to PDF. Highest
                   fidelity available offline; PNGs additionally produced when
                   poppler's pdftoppm exists.
  * "schematic"  – Pillow draws an approximation from deck_plan.json (text layout
                   only). Clearly labelled: it is NOT a PowerPoint render and must
                   not be presented as pixel-accurate.
  * "none"       – neither tool available; limitation is reported.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _util as U  # noqa: E402

SOFFICE_CANDIDATES = [
    "soffice", "libreoffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice", "/usr/bin/libreoffice", "/Applications/LibreOffice.app/Contents/MacOS/soffice",
]
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/PingFang.ttc",
]


def find_soffice():
    for cand in SOFFICE_CANDIDATES:
        path = shutil.which(cand) if os.path.basename(cand) == cand else (cand if Path(cand).is_file() else None)
        if path:
            return path
    return None


def find_font():
    for cand in FONT_CANDIDATES:
        if Path(cand).is_file():
            return cand
    return None


def to_pdf(pptx, out_dir, timeout=120):
    soffice = find_soffice()
    if not soffice:
        return None, "LibreOffice/soffice not found"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [soffice, "--headless", "--norestore", "--convert-to", "pdf",
                 "--outdir", tmp, str(pptx)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
            pdfs = list(Path(tmp).glob("*.pdf"))
            if proc.returncode == 0 and pdfs:
                target = Path(out_dir) / "deck.pdf"
                shutil.copyfile(pdfs[0], target)
                return target, "soffice --convert-to pdf"
            err = (proc.stderr or b"").decode("utf-8", "replace").strip()[-300:]
            return None, "soffice failed rc=%s %s" % (proc.returncode, err)
    except Exception as exc:
        return None, "soffice error: %s" % exc


def pdf_to_pngs(pdf, out_dir, timeout=120):
    exe = shutil.which("pdftoppm") or shutil.which("pdftoppm.exe")
    if not exe:
        return []
    try:
        proc = subprocess.run([exe, "-r", "110", "-png", str(pdf), str(Path(out_dir) / "slide")],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        if proc.returncode == 0:
            return sorted(p.name for p in Path(out_dir).glob("slide*.png"))
    except Exception:
        pass
    return []


def _wrap(draw, text, font, width):
    words = []
    for chunk in text.split(" "):
        words.extend(chunk.split("\u3000"))
    lines, cur = [], ""
    for ch in text:
        trial = cur + ch
        if draw.textlength(trial, font=font) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


def schematic(plan, out_dir, limit=12):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception as exc:
        return [], "Pillow unavailable: %s" % exc
    font_path = find_font()
    if not font_path:
        return [], "no CJK-capable font found for schematic preview"

    def font(size, bold=False):
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            return ImageFont.load_default()

    W, H = 1280, 720
    files = []
    slides = plan.get("slides", [])
    for slide in slides[:limit]:
        img = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(img)
        role = slide.get("role", "content")
        if role in ("title", "closing"):
            d.rectangle([0, 0, W, H], fill=(31, 56, 100))
            title_font = font(52 if role == "title" else 44, bold=True)
            y = 230
            for line in _wrap(d, slide.get("title", ""), title_font, W - 180)[:3]:
                d.text((90, y), line, font=title_font, fill="white")
                y += 62
            sub = slide.get("subtitle") or ""
            if sub:
                small = font(24)
                for line in _wrap(d, sub, small, W - 200)[:3]:
                    d.text((92, y + 12), line, font=small, fill=(203, 213, 225))
                    y += 34
        else:
            d.rectangle([0, 0, W, 8], fill=(37, 99, 235))
            d.text((88, 56), slide.get("title", ""), font=font(34, bold=True), fill=(31, 56, 100))
            d.line([(88, 122), (W - 88, 122)], fill=(229, 231, 235), width=2)
            y = 160
            body = font(22)
            for b in slide.get("bullets", [])[:6]:
                for line in _wrap(d, "\u2022  " + b, body, W - 200)[:4]:
                    d.text((96, y), line, font=body, fill=(31, 41, 55))
                    y += 34
                y += 6
            take = slide.get("takeaway") or ""
            if take:
                d.text((88, 620), take, font=font(20, bold=True), fill=(37, 99, 235))
            d.line([(88, 668), (W - 88, 668)], fill=(229, 231, 235), width=1)
            d.text((88, 676), slide.get("source") or "", font=font(15), fill=(107, 114, 128))
            num = "%d / %d" % (slide.get("index", 0), len(slides))
            d.text((W - 140, 676), num, font=font(15), fill=(107, 114, 128))
        name = "slide-%02d.png" % slide.get("index", len(files) + 1)
        img.save(Path(out_dir) / name)
        files.append(name)
    return files, "Pillow schematic from deck_plan.json (approximation, not a PowerPoint render)"


def render(pptx, plan, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": "academic-deck.preview/1.0", "generated_at": U.now_iso(),
                "pptx": str(pptx), "method": "none", "fidelity": "none",
                "files": [], "notes": [], "soffice": find_soffice(), "font": find_font()}
    pdf, why = to_pdf(pptx, out)
    if pdf:
        pdf = Path(pdf)
        manifest["files"].append(pdf.name)
        manifest["method"] = "pdf"
        manifest["fidelity"] = "high (LibreOffice conversion of the real file)"
        manifest["notes"].append("PDF preview is the real deck converted headlessly; fonts may differ from PowerPoint.")
        pngs = pdf_to_pngs(pdf, out)
        manifest["files"].extend(pngs)
        if pngs:
            manifest["fidelity"] = "high (PDF + PNG renders)"
        else:
            manifest["notes"].append("pdftoppm not found; slide PNGs are schematic fallback images.")
            pngs, sch_why = schematic(plan, out)
            manifest["files"].extend(pngs)
            manifest["schematic_reason"] = sch_why
    else:
        manifest["notes"].append(why)
        pngs, sch_why = schematic(plan, out)
        manifest["files"].extend(pngs)
        if pngs:
            manifest["method"] = "schematic"
            manifest["fidelity"] = "low (schematic drawing from plan, NOT a PowerPoint render)"
            manifest["notes"].append(sch_why)
        else:
            manifest["notes"].append(sch_why)
    U.write_json(out / "manifest.json", manifest)
    return manifest


def main(argv=None):
    U.setup_stdout()
    ap = argparse.ArgumentParser(description="Render a deck preview and record its fidelity.")
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    plan = U.read_json(a.plan, default={})
    m = render(a.pptx, plan, a.out)
    print("[preview] method=%s files=%d" % (m["method"], len(m["files"])))
    return 0 if m["method"] != "none" else 0


if __name__ == "__main__":
    sys.exit(main())
