#!/usr/bin/env python3
"""Surgical Run-Level PPTX Editor, PyMuPDF Figure Extractor, Post-Render PDF Eye & Diff Tool for Skill 07 (v4.0)."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import warnings
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from xml.sax.saxutils import escape as xml_escape

sys.dont_write_bytecode = True

KEY_TOKEN_RE = re.compile(
    r"(?:\b(?:Fig(?:ure)?\.?\s*\d+[A-Za-z]?|Table\s*\d+|Eq\.?\s*\d+)\b|[pn]\s*[=<>≤≥]\s*\d+(?:\.\d+)?|\b\d+(?:\.\d+)?\s*%)",
    re.I,
)


def _import_pymupdf():
    try:
        import pymupdf  # type: ignore

        return pymupdf
    except Exception:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                import fitz as pymupdf  # type: ignore

            return pymupdf
        except Exception:
            return None


def probe_module(name: str) -> Dict[str, Any]:
    if name == "pymupdf":
        mod = _import_pymupdf()
        return {"available": mod is not None, "version": getattr(mod, "__version__", None) if mod else None}
    spec = importlib.util.find_spec(name)
    if spec is None:
        return {"available": False, "version": None}
    ver = None
    try:
        mod = __import__(name)
        ver = getattr(mod, "__version__", None)
    except Exception:
        pass
    return {"available": True, "version": ver}


def detect_cjk_fonts() -> List[str]:
    fonts: List[str] = []
    if shutil.which("fc-list"):
        try:
            out = subprocess.check_output(["fc-list", ":lang=zh", "family"], text=True, timeout=5)
            fonts.extend(sorted({ln.split(",")[0].strip() for ln in out.splitlines() if ln.strip()}))
        except Exception:
            pass
    return fonts


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _emu_to_in(v: Optional[int]) -> Optional[float]:
    return round(v / 914400.0, 3) if isinstance(v, int) else None


def preserve_run_replace(shape: Any, new_lines: List[str], cjk_font: Optional[str] = None) -> int:
    """Replace text_frame paragraphs while preserving original first-run <a:rPr> style (font, size, bold, color)."""
    from pptx.oxml import parse_xml  # type: ignore
    from pptx.oxml.ns import qn  # type: ignore

    tf = shape.text_frame
    template_rPr = None
    for p in tf.paragraphs:
        for r in p.runs:
            rPr = r._r.find(qn("a:rPr"))
            if rPr is not None:
                template_rPr = copy.deepcopy(rPr)
                break
        if template_rPr is not None:
            break

    pPr_template = None
    if tf.paragraphs:
        pPr = tf.paragraphs[0]._p.find(qn("a:pPr"))
        if pPr is not None:
            pPr_template = copy.deepcopy(pPr)

    tf.clear()
    tf.word_wrap = True
    chosen_ea = cjk_font or (detect_cjk_fonts()[0] if detect_cjk_fonts() else None)

    for idx, line in enumerate(new_lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        if pPr_template is not None and p._p.find(qn("a:pPr")) is None:
            p._p.insert(0, copy.deepcopy(pPr_template))
        r = p.add_run()
        r.text = line
        if template_rPr is not None:
            old_rPr = r._r.find(qn("a:rPr"))
            if old_rPr is not None:
                r._r.remove(old_rPr)
            r._r.insert(0, copy.deepcopy(template_rPr))
        if chosen_ea and _contains_cjk(line):
            rPr = r._r.get_or_add_rPr()
            for old_ea in rPr.findall(qn("a:ea")):
                rPr.remove(old_ea)
            safe_f = xml_escape(chosen_ea, {'"': "&quot;", "'": "&apos;"})
            rPr.append(parse_xml(f'<a:ea xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" typeface="{safe_f}"/>'))
    return len(new_lines)


def remove_unused_placeholders(slide: Any) -> int:
    removed = 0
    for ph in list(slide.placeholders):
        if ph.has_text_frame and not ph.text_frame.text.strip():
            sp = ph._element
            sp.getparent().remove(sp)
            removed += 1
    return removed


def fit_picture_in_box(slide: Any, img_path: str | Path, box_left: int, box_top: int, box_w: int, box_h: int) -> Any:
    from PIL import Image  # type: ignore

    with Image.open(img_path) as im:
        pw, ph = im.size
    ratio = pw / max(1, ph)
    target_w = box_w
    target_h = int(target_w / ratio)
    if target_h > box_h:
        target_h = box_h
        target_w = int(target_h * ratio)
    left = int(box_left + (box_w - target_w) / 2)
    top = int(box_top + (box_h - target_h) / 2)
    return slide.shapes.add_picture(str(img_path), left, top, width=target_w, height=target_h)


def _extract_key_tokens(texts: List[str]) -> List[str]:
    found: List[str] = []
    seen: Set[str] = set()
    for t in texts:
        for m in KEY_TOKEN_RE.findall(t):
            norm = re.sub(r"\s+", " ", m.strip())
            if norm not in seen:
                seen.add(norm)
                found.append(norm)
    return found


def _inventory_deck(prs: Any) -> Dict[str, Any]:
    slides_inv = []
    all_texts: List[str] = []
    for s_idx, sl in enumerate(prs.slides, start=1):
        title = sl.shapes.title.text.strip() if sl.shapes.title else ""
        texts = [sh.text_frame.text.strip() for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        all_texts.extend(texts)
        slides_inv.append({
            "slide_number": s_idx,
            "layout_name": sl.slide_layout.name,
            "title": title[:120],
            "shape_count": len(sl.shapes),
            "key_tokens": _extract_key_tokens(texts)[:12],
        })
    return {"slide_count": len(slides_inv), "all_key_tokens": _extract_key_tokens(all_texts), "slides": slides_inv}


def cmd_env_check(_: argparse.Namespace) -> int:
    print(json.dumps({
        "command": "env-check",
        "python_version": sys.version.split()[0],
        "python_libs": {m: probe_module(m) for m in ("pptx", "pymupdf", "pdfplumber", "PIL", "lxml")},
        "cli_tools": {t: bool(shutil.which(t)) for t in ("soffice", "libreoffice", "pdftoppm", "pdftotext", "fc-list")},
        "cjk_fonts": detect_cjk_fonts(),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_extract_pdf_figures(args: argparse.Namespace) -> int:
    pdf_p = Path(args.pdf)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not pdf_p.is_file():
        print(json.dumps({"command": "extract-pdf-figures", "error": f"pdf_not_found: {pdf_p}"}, ensure_ascii=False, indent=2))
        return 0
    pymupdf = _import_pymupdf()
    if pymupdf is None:
        print(json.dumps({"command": "extract-pdf-figures", "error": "pymupdf_unavailable"}, ensure_ascii=False, indent=2))
        return 0

    doc = pymupdf.open(str(pdf_p))
    extracted: List[Dict[str, Any]] = []
    seen_xrefs: Set[int] = set()
    for pno, page in enumerate(doc, start=1):
        for idx, info in enumerate(page.get_images(full=True)):
            xref = info[0]
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            pix = pymupdf.Pixmap(doc, xref)
            if pix.width < args.min_px or pix.height < args.min_px:
                pix = None
                continue
            if pix.n - pix.alpha > 3:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            out_file = out_dir / f"page{pno}_fig{idx}_{pix.width}x{pix.height}.png"
            pix.save(str(out_file))
            extracted.append({
                "file": str(out_file),
                "page": pno,
                "width_px": pix.width,
                "height_px": pix.height,
                "aspect_ratio": round(pix.width / max(1, pix.height), 4),
            })
            pix = None
    doc.close()
    print(json.dumps({"command": "extract-pdf-figures", "pdf": str(pdf_p), "count": len(extracted), "figures": extracted}, ensure_ascii=False, indent=2))
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    pptx_p = Path(args.pptx)
    if not pptx_p.is_file():
        print(json.dumps({"command": "inspect", "error": f"file_not_found: {pptx_p}"}, ensure_ascii=False, indent=2))
        return 0
    from pptx import Presentation  # type: ignore

    prs = Presentation(str(pptx_p))
    layouts = []
    for idx, lay in enumerate(prs.slide_layouts):
        layouts.append({
            "layout_idx": idx,
            "name": lay.name,
            "placeholders": [
                {"idx": ph.placeholder_format.idx, "name": ph.name, "width_in": _emu_to_in(ph.width), "height_in": _emu_to_in(ph.height)}
                for ph in lay.placeholders
            ],
        })
    print(json.dumps({
        "command": "inspect",
        "slide_width_in": _emu_to_in(prs.slide_width),
        "slide_height_in": _emu_to_in(prs.slide_height),
        "layouts": layouts,
        "inventory": _inventory_deck(prs),
    }, ensure_ascii=False, indent=2))
    return 0


def _inspect_rendered_pdf(pdf_path: Path, expected_slides: int) -> Dict[str, Any]:
    pymupdf = _import_pymupdf()
    if pymupdf is None:
        return {"inspected": False, "reason": "pymupdf_unavailable"}
    doc = pymupdf.open(str(pdf_path))
    overlaps: List[Dict[str, Any]] = []
    overflows: List[Dict[str, Any]] = []
    fonts: Set[str] = set()
    page_count = len(doc)
    for pidx, page in enumerate(doc, start=1):
        pw, ph = float(page.rect.width), float(page.rect.height)
        for f in page.get_fonts(full=False):
            if len(f) >= 4 and f[3]:
                fonts.add(str(f[3]).split("+")[-1])
        boxes: List[Tuple[Tuple[float, float, float, float], str]] = []
        for blk in page.get_text("dict").get("blocks", []):
            if blk.get("type") != 0:
                continue
            for ln in blk.get("lines", []):
                txt = re.sub(r"\s+", " ", "".join(s.get("text", "") for s in ln.get("spans", [])).strip())
                if len(txt) < 2:
                    continue
                lb = ln.get("bbox")
                if not lb or len(lb) < 4:
                    continue
                b = (float(lb[0]), float(lb[1]), float(lb[2]), float(lb[3]))
                boxes.append((b, txt))
                if b[0] < 2.0 or b[1] < 2.0 or b[2] > pw - 2.0 or b[3] > ph - 2.0:
                    overflows.append({"page": pidx, "bbox": [round(v, 1) for v in b], "text": txt[:50]})
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i][0], boxes[j][0]
                ix, iy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
                if ix > 4.0 and iy > 2.5:
                    ratio = (ix * iy) / min(max(1.0, (a[2] - a[0]) * (a[3] - a[1])), max(1.0, (b[2] - b[0]) * (b[3] - b[1])))
                    if ratio > 0.08:
                        overlaps.append({"page": pidx, "ratio": round(ratio, 3), "a": boxes[i][1][:35], "b": boxes[j][1][:35]})
    doc.close()
    return {
        "inspected": True,
        "pdf_page_count": page_count,
        "page_count_matches_pptx": page_count == expected_slides,
        "embedded_fonts": sorted(fonts)[:16],
        "pdf_text_overlaps": overlaps[:15],
        "pdf_boundary_overflows": overflows[:15],
    }


def cmd_render_and_see(args: argparse.Namespace) -> int:
    pptx_p = Path(args.pptx)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    issues: List[str] = []
    warnings: List[str] = []

    if not pptx_p.is_file():
        print(json.dumps({"command": "render-and-see", "passed": False, "issues": [f"file_not_found: {pptx_p}"]}, ensure_ascii=False, indent=2))
        return 0

    from pptx import Presentation  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore
    from pptx.oxml.ns import qn  # type: ignore

    prs = Presentation(str(pptx_p))
    pdf_p = Path(args.pdf) if args.pdf else (out_dir / f"{pptx_p.stem}.pdf")
    rendered_now = False
    if not args.pdf:
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        pdftoppm = shutil.which("pdftoppm")
        if soffice and pdftoppm:
            try:
                subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_p)], check=True, capture_output=True, timeout=90)
                if pdf_p.is_file():
                    subprocess.run([pdftoppm, "-png", "-r", str(args.dpi), str(pdf_p), str(out_dir / "slide")], check=True, capture_output=True, timeout=90)
                    rendered_now = True
            except Exception as exc:
                warnings.append(f"render_failed: {exc}")
        else:
            warnings.append("soffice_or_pdftoppm_not_available")

    unused_phs = 0
    non_blank = 0
    notes_cnt = 0
    cjk_missing_ea = 0
    max_dist_pct = 0.0

    for sl in prs.slides:
        if "blank" not in (sl.slide_layout.name or "").lower():
            non_blank += 1
        try:
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip():
                notes_cnt += 1
        except Exception:
            pass
        for ph in sl.placeholders:
            if ph.has_text_frame and not ph.text_frame.text.strip():
                unused_phs += 1
        for sh in sl.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.text.strip() and _contains_cjk(r.text):
                            rPr = r._r.find(qn("a:rPr"))
                            if rPr is None or rPr.find(qn("a:ea")) is None:
                                cjk_missing_ea += 1
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    from PIL import Image  # type: ignore

                    with Image.open(io.BytesIO(sh.image.blob)) as im:
                        nat = im.width / max(1, im.height)
                    ren = (sh.width or 1) / max(1, sh.height or 1)
                    pct = abs(ren - nat) / nat * 100.0
                    max_dist_pct = max(max_dist_pct, pct)
                    if pct > 5.0:
                        issues.append(f"picture_aspect_distortion_gt_5pct: {pct:.2f}%")
                except Exception:
                    pass

    missing_tokens: List[str] = []
    if args.starting and Path(args.starting).is_file():
        st_inv = _inventory_deck(Presentation(str(args.starting)))
        out_corpus = re.sub(r"\s+", " ", "\n".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)).lower()
        for tok in st_inv["all_key_tokens"]:
            if re.sub(r"\s+", " ", tok).lower() not in out_corpus:
                missing_tokens.append(tok)
        if missing_tokens:
            issues.append(f"missing_starting_deck_tokens: {missing_tokens}")

    pdf_eye = _inspect_rendered_pdf(pdf_p, len(prs.slides)) if pdf_p.is_file() else None
    if pdf_eye and pdf_eye.get("pdf_text_overlaps"):
        issues.append(f"pdf_text_overlaps: {len(pdf_eye['pdf_text_overlaps'])}")
    if pdf_eye and pdf_eye.get("pdf_boundary_overflows"):
        issues.append(f"pdf_boundary_overflows: {len(pdf_eye['pdf_boundary_overflows'])}")

    if unused_phs > 0:
        issues.append(f"unused_empty_placeholders_remaining: {unused_phs}")
    if cjk_missing_ea > 0:
        warnings.append(f"cjk_runs_missing_a_ea: {cjk_missing_ea}")

    sc = len(prs.slides)
    print(json.dumps({
        "command": "render-and-see",
        "slide_count": sc,
        "rendered_now": rendered_now,
        "master_inheritance_ratio": round(non_blank / sc, 3) if sc else 0.0,
        "unused_placeholders": unused_phs,
        "max_aspect_distortion_pct": round(max_dist_pct, 3),
        "ea_font_ok": cjk_missing_ea == 0,
        "notes_coverage": round(notes_cnt / sc, 3) if sc else 0.0,
        "missing_source_tokens": missing_tokens,
        "pdf_geometry_eye": pdf_eye,
        "warnings": warnings,
        "issues": issues,
        "passed": len(issues) == 0,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    b_p, a_p = Path(args.before), Path(args.after)
    if not b_p.is_file() or not a_p.is_file():
        print(json.dumps({"command": "diff", "error": "missing_before_or_after_pptx"}, ensure_ascii=False, indent=2))
        return 0
    from pptx import Presentation  # type: ignore

    print(json.dumps({
        "command": "diff",
        "before": _inventory_deck(Presentation(str(b_p))),
        "after": _inventory_deck(Presentation(str(a_p))),
    }, ensure_ascii=False, indent=2))
    return 0


def extract_contract_keys(contract: Any) -> List[str]:
    if isinstance(contract, dict):
        if isinstance(contract.get("required_fields"), list):
            return [str(x) for x in contract["required_fields"]]
        if isinstance(contract.get("fields"), dict):
            return [str(k) for k in contract["fields"].keys()]
        if isinstance(contract.get("fields"), list):
            return [str(x) for x in contract["fields"]]
        return [str(k) for k in contract.keys() if k not in ("description", "notes", "format")]
    if isinstance(contract, list):
        return [str(x) for x in contract]
    return []


def cmd_validate(args: argparse.Namespace) -> int:
    issues: List[str] = []
    warnings: List[str] = []
    res_p, case_p = Path(args.result), Path(args.case)
    res_obj: Dict[str, Any] = {}
    case_obj: Dict[str, Any] = {}
    if res_p.is_file():
        try:
            res_obj = json.loads(res_p.read_text(encoding="utf-8"))
        except Exception as exc:
            issues.append(f"invalid_result_json: {exc}")
    else:
        issues.append(f"missing_result_json: {res_p}")
    if case_p.is_file():
        try:
            case_obj = json.loads(case_p.read_text(encoding="utf-8"))
        except Exception as exc:
            warnings.append(f"invalid_case_json: {exc}")
    if case_obj.get("case_id") and res_obj.get("case_id") != case_obj.get("case_id"):
        issues.append("case_id_mismatch")
    missing_keys = [k for k in extract_contract_keys(case_obj.get("output_contract")) if k not in res_obj]
    if missing_keys:
        issues.append(f"missing_output_contract_keys: {missing_keys}")
    print(json.dumps({"command": "validate", "missing_contract_keys": missing_keys, "warnings": warnings, "issues": issues, "valid": len(issues) == 0}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Surgical Editor & PDF Geometry Eye for Skill 07 (v4.0)")
    sub = p.add_subparsers(dest="subcmd", required=True)
    sub.add_parser("env-check").set_defaults(func=cmd_env_check)
    ex = sub.add_parser("extract-pdf-figures")
    ex.add_argument("--pdf", required=True)
    ex.add_argument("--out-dir", required=True)
    ex.add_argument("--min-px", type=int, default=80)
    ex.set_defaults(func=cmd_extract_pdf_figures)
    ins = sub.add_parser("inspect")
    ins.add_argument("--pptx", required=True)
    ins.set_defaults(func=cmd_inspect)
    rs = sub.add_parser("render-and-see")
    rs.add_argument("--pptx", required=True)
    rs.add_argument("--out-dir", required=True)
    rs.add_argument("--template", default=None)
    rs.add_argument("--starting", default=None)
    rs.add_argument("--pdf", default=None)
    rs.add_argument("--dpi", type=int, default=150)
    rs.set_defaults(func=cmd_render_and_see)
    df = sub.add_parser("diff")
    df.add_argument("--before", required=True)
    df.add_argument("--after", required=True)
    df.set_defaults(func=cmd_diff)
    va = sub.add_parser("validate")
    va.add_argument("--result", required=True)
    va.add_argument("--case", required=True)
    va.add_argument("--output-dir", default=None)
    va.set_defaults(func=cmd_validate)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
