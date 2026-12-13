#!/usr/bin/env python3
"""Post-Render Geometry Eye, theme/keep-out inspector, starting-deck retention checker & validator for Skill 09 (v4.0)."""

from __future__ import annotations

import argparse
import importlib.util
import io
import json
import re
import shutil
import statistics
import subprocess
import sys
import warnings
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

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
    try:
        from matplotlib import font_manager  # type: ignore

        cjk_keys = ("cjk", "wenquanyi", "noto sans sc", "yahei", "simhei", "pingfang", "source han", "heiti")
        for f in font_manager.fontManager.ttflist:
            if any(k in f.name.lower() for k in cjk_keys) and f.name not in fonts:
                fonts.append(f.name)
    except Exception:
        pass
    return fonts


def _emu_to_in(v: Optional[int]) -> Optional[float]:
    return round(v / 914400.0, 3) if isinstance(v, int) else None


def _emu_to_pt(v: Optional[int]) -> Optional[float]:
    return round(v / 12700.0, 2) if isinstance(v, int) else None


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _extract_theme_xml(pptx_path: Path) -> Dict[str, Any]:
    colors: Dict[str, str] = {}
    fonts: Dict[str, str] = {}
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            theme_files = sorted(n for n in zf.namelist() if re.match(r"ppt/theme/theme\d*\.xml$", n))
            if not theme_files:
                return {"colors": colors, "fonts": fonts}
            root = ET.fromstring(zf.read(theme_files[0]))
            ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            for tag in ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6"):
                el = root.find(f".//a:clrScheme/a:{tag}", ns)
                if el is not None:
                    srgb = el.find("a:srgbClr", ns)
                    sysc = el.find("a:sysClr", ns)
                    if srgb is not None and srgb.attrib.get("val"):
                        colors[tag] = "#" + srgb.attrib["val"]
                    elif sysc is not None and sysc.attrib.get("lastClr"):
                        colors[tag] = "#" + sysc.attrib["lastClr"]
            for sec in ("majorFont", "minorFont"):
                lat = root.find(f".//a:fontScheme/a:{sec}/a:latin", ns)
                ea = root.find(f".//a:fontScheme/a:{sec}/a:ea", ns)
                if lat is not None and lat.attrib.get("typeface"):
                    fonts[f"{sec}_latin"] = lat.attrib["typeface"]
                if ea is not None and ea.attrib.get("typeface"):
                    fonts[f"{sec}_ea"] = ea.attrib["typeface"]
    except Exception:
        pass
    return {"colors": colors, "fonts": fonts}


def _collect_keep_out_zones(prs: Any) -> List[Dict[str, Any]]:
    zones: List[Dict[str, Any]] = []
    seen: Set[Tuple[float, float, float, float]] = set()
    sources = [("master", m.shapes) for m in prs.slide_masters] + [(f"layout:{l.name}", l.shapes) for l in prs.slide_layouts]
    for src_label, shapes in sources:
        for sh in shapes:
            try:
                if sh.is_placeholder:
                    continue
            except Exception:
                pass
            l_pt = _emu_to_pt(getattr(sh, "left", None))
            t_pt = _emu_to_pt(getattr(sh, "top", None))
            w_pt = _emu_to_pt(getattr(sh, "width", None))
            h_pt = _emu_to_pt(getattr(sh, "height", None))
            if None in (l_pt, t_pt, w_pt, h_pt):
                continue
            assert l_pt is not None and t_pt is not None and w_pt is not None and h_pt is not None
            # Ignore huge full-slide background fills (>85% of slide area)
            sw_pt = _emu_to_pt(prs.slide_width) or 960.0
            sh_pt = _emu_to_pt(prs.slide_height) or 540.0
            if w_pt * h_pt > 0.70 * sw_pt * sh_pt or w_pt <= 1.0 or h_pt <= 1.0:
                continue
            key = (round(l_pt, 1), round(t_pt, 1), round(w_pt, 1), round(h_pt, 1))
            if key in seen:
                continue
            seen.add(key)
            zones.append({
                "source": src_label,
                "name": getattr(sh, "name", "decor"),
                "bbox_pt": [l_pt, t_pt, round(l_pt + w_pt, 2), round(t_pt + h_pt, 2)],
                "bbox_in": [_emu_to_in(sh.left), _emu_to_in(sh.top), _emu_to_in(sh.left + sh.width), _emu_to_in(sh.top + sh.height)],
            })
    return zones[:20]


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
        title_txt = sl.shapes.title.text.strip() if sl.shapes.title else ""
        texts = []
        pic_count = 0
        table_count = 0
        for sh in sl.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                t = sh.text_frame.text.strip()
                texts.append(t)
                all_texts.append(t)
            if sh.has_table:
                table_count += 1
            if "PICTURE" in str(sh.shape_type):
                pic_count += 1
        notes_txt = ""
        try:
            if sl.has_notes_slide:
                notes_txt = sl.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass
        slides_inv.append({
            "slide_number": s_idx,
            "layout_name": sl.slide_layout.name,
            "title": title_txt[:120],
            "text_snippets": [x[:100] for x in texts[:5]],
            "key_tokens": _extract_key_tokens(texts)[:12],
            "pictures": pic_count,
            "tables": table_count,
            "has_notes": bool(notes_txt),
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


def cmd_deep_inspect(args: argparse.Namespace) -> int:
    pptx_p = Path(args.pptx)
    if not pptx_p.is_file():
        print(json.dumps({"command": "deep-inspect", "error": f"file_not_found: {pptx_p}"}, ensure_ascii=False, indent=2))
        return 0
    try:
        from pptx import Presentation  # type: ignore
    except Exception as exc:
        print(json.dumps({"command": "deep-inspect", "error": f"python_pptx_unavailable: {exc}"}, ensure_ascii=False, indent=2))
        return 0

    prs = Presentation(str(pptx_p))
    layouts_info = []
    for idx, lay in enumerate(prs.slide_layouts):
        phs = []
        for ph in lay.placeholders:
            phs.append({
                "idx": ph.placeholder_format.idx,
                "type": str(ph.placeholder_format.type),
                "name": ph.name,
                "left_in": _emu_to_in(ph.left),
                "top_in": _emu_to_in(ph.top),
                "width_in": _emu_to_in(ph.width),
                "height_in": _emu_to_in(ph.height),
            })
        layouts_info.append({"layout_idx": idx, "name": lay.name, "placeholders": phs})

    starting_info = None
    if args.starting and Path(args.starting).is_file():
        st_prs = Presentation(str(args.starting))
        starting_info = _inventory_deck(st_prs)

    print(json.dumps({
        "command": "deep-inspect",
        "file": str(pptx_p),
        "slide_width_in": _emu_to_in(prs.slide_width),
        "slide_height_in": _emu_to_in(prs.slide_height),
        "slide_width_pt": _emu_to_pt(prs.slide_width),
        "slide_height_pt": _emu_to_pt(prs.slide_height),
        "theme": _extract_theme_xml(pptx_p),
        "keep_out_zones": _collect_keep_out_zones(prs),
        "layouts": layouts_info,
        "template_existing_slides": _inventory_deck(prs),
        "starting_deck_inventory": starting_info,
    }, ensure_ascii=False, indent=2))
    return 0


def _overlap_ratio(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix = min(ax1, bx1) - max(ax0, bx0)
    iy = min(ay1, by1) - max(ay0, by0)
    if ix <= 4.0 or iy <= 2.5:
        return 0.0
    inter = ix * iy
    area_a = max(1.0, (ax1 - ax0) * (ay1 - ay0))
    area_b = max(1.0, (bx1 - bx0) * (by1 - by0))
    return inter / min(area_a, area_b)


def _inspect_rendered_pdf(
    pdf_path: Path,
    expected_slides: int,
    keep_out_zones: List[Dict[str, Any]],
) -> Dict[str, Any]:
    pymupdf = _import_pymupdf()
    overlaps: List[Dict[str, Any]] = []
    overflows: List[Dict[str, Any]] = []
    keepout_hits: List[Dict[str, Any]] = []
    embedded_fonts: Set[str] = set()
    page_count = 0
    backend = None

    if pymupdf is not None:
        backend = "pymupdf"
        doc = pymupdf.open(str(pdf_path))
        page_count = len(doc)
        for pidx, page in enumerate(doc, start=1):
            pw, ph = float(page.rect.width), float(page.rect.height)
            for f in page.get_fonts(full=False):
                if len(f) >= 4 and f[3]:
                    embedded_fonts.add(str(f[3]).split("+")[-1])
            raw_dict = page.get_text("dict")
            text_boxes: List[Tuple[Tuple[float, float, float, float], str]] = []
            for blk in raw_dict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    txt = re.sub(r"\s+", " ", "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip())
                    if len(txt) < 2:
                        continue
                    lb = ln.get("bbox")
                    if not lb or len(lb) < 4:
                        continue
                    box = (float(lb[0]), float(lb[1]), float(lb[2]), float(lb[3]))
                    text_boxes.append((box, txt))
                    overshoot = []
                    if box[0] < 2.0:
                        overshoot.append(f"left({box[0]:.1f}pt)")
                    if box[1] < 2.0:
                        overshoot.append(f"top({box[1]:.1f}pt)")
                    if box[2] > pw - 2.0:
                        overshoot.append(f"right(+{box[2]-pw:.1f}pt)")
                    if box[3] > ph - 2.0:
                        overshoot.append(f"bottom(+{box[3]-ph:.1f}pt)")
                    if overshoot:
                        overflows.append({
                            "page": pidx,
                            "edges": overshoot,
                            "bbox_pt": [round(v, 1) for v in box],
                            "text": txt[:60],
                        })
                    for kz in keep_out_zones:
                        kbox = tuple(kz["bbox_pt"])
                        if _overlap_ratio(box, kbox) > 0.15:  # type: ignore[arg-type]
                            keepout_hits.append({
                                "page": pidx,
                                "keepout": kz["name"],
                                "text": txt[:60],
                                "text_bbox_pt": [round(v, 1) for v in box],
                            })

            for i in range(len(text_boxes)):
                for j in range(i + 1, len(text_boxes)):
                    ratio = _overlap_ratio(text_boxes[i][0], text_boxes[j][0])
                    if ratio > 0.08:
                        overlaps.append({
                            "page": pidx,
                            "overlap_ratio": round(ratio, 3),
                            "a": text_boxes[i][1][:45],
                            "b": text_boxes[j][1][:45],
                        })
        doc.close()
    else:
        try:
            import pdfplumber  # type: ignore

            backend = "pdfplumber"
            with pdfplumber.open(str(pdf_path)) as pdf:
                page_count = len(pdf.pages)
                for pidx, page in enumerate(pdf.pages, start=1):
                    pw, ph = float(page.width), float(page.height)
                    words = page.extract_words() or []
                    for w in words:
                        if float(w["x1"]) > pw - 2.0 or float(w["bottom"]) > ph - 2.0:
                            overflows.append({"page": pidx, "text": w.get("text", "")[:40]})
        except Exception as exc:
            return {"inspected": False, "error": str(exc)}

    return {
        "inspected": True,
        "backend": backend,
        "pdf_page_count": page_count,
        "page_count_matches_pptx": (page_count == expected_slides) if expected_slides else True,
        "embedded_fonts": sorted(embedded_fonts)[:16],
        "pdf_text_overlaps": overlaps[:15],
        "pdf_boundary_overflows": overflows[:15],
        "pdf_keepout_collisions": keepout_hits[:10],
    }


def _has_ea_font_in_shape(shape: Any) -> bool:
    try:
        from pptx.oxml.ns import qn  # type: ignore

        for p in shape.text_frame.paragraphs:
            for r in p.runs:
                if r.text.strip() and _contains_cjk(r.text):
                    rPr = r._r.find(qn("a:rPr"))
                    if rPr is None or rPr.find(qn("a:ea")) is None:
                        return False
        return True
    except Exception:
        return True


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

    prs = Presentation(str(pptx_p))
    tpl_prs = Presentation(str(args.template)) if args.template and Path(args.template).is_file() else None
    keep_out_zones = _collect_keep_out_zones(tpl_prs or prs)

    if tpl_prs is not None:
        if prs.slide_width != tpl_prs.slide_width or prs.slide_height != tpl_prs.slide_height:
            issues.append("slide_dimensions_mismatch_with_template")

    # Render if no explicit --pdf provided
    pdf_p = Path(args.pdf) if args.pdf else (out_dir / f"{pptx_p.stem}.pdf")
    rendered_now = False
    render_note = None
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
                render_note = f"render_failed: {exc}"
        else:
            render_note = "soffice_or_pdftoppm_not_available"

    # PPTX structure checks
    non_blank = 0
    unused_phs = 0
    notes_cnt = 0
    cjk_missing_ea: List[str] = []
    distorted_pics: List[Dict[str, Any]] = []
    max_dist_pct = 0.0
    title_tops: List[float] = []

    for s_idx, sl in enumerate(prs.slides, start=1):
        if "blank" not in (sl.slide_layout.name or "").lower():
            non_blank += 1
        if sl.shapes.title and sl.shapes.title.top is not None and s_idx > 1:
            t_in = _emu_to_in(sl.shapes.title.top)
            if t_in is not None:
                title_tops.append(t_in)
        try:
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip():
                notes_cnt += 1
        except Exception:
            pass
        for ph in sl.placeholders:
            if ph.has_text_frame and not ph.text_frame.text.strip():
                unused_phs += 1
        for sh in sl.shapes:
            if sh.has_text_frame and _contains_cjk(sh.text_frame.text or "") and not _has_ea_font_in_shape(sh):
                cjk_missing_ea.append(f"Slide {s_idx}: {sh.name}")
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    from PIL import Image  # type: ignore

                    with Image.open(io.BytesIO(sh.image.blob)) as im:
                        nat = im.width / max(1, im.height)
                    ren = (sh.width or 1) / max(1, sh.height or 1)
                    pct = abs(ren - nat) / nat * 100.0
                    max_dist_pct = max(max_dist_pct, pct)
                    if pct > 5.0:
                        distorted_pics.append({"slide": s_idx, "shape": sh.name, "distortion_pct": round(pct, 2)})
                except Exception:
                    pass

    # Starting-deck source token retention check (Mode B)
    missing_source_tokens: List[str] = []
    if args.starting and Path(args.starting).is_file():
        st_inv = _inventory_deck(Presentation(str(args.starting)))
        out_inv = _inventory_deck(prs)
        out_corpus = "\n".join(
            t for s in prs.slides for sh in s.shapes if sh.has_text_frame for t in [sh.text_frame.text]
        )
        for tok in st_inv["all_key_tokens"]:
            if re.sub(r"\s+", " ", tok).lower() not in re.sub(r"\s+", " ", out_corpus).lower():
                missing_source_tokens.append(tok)
        if missing_source_tokens:
            issues.append(f"missing_starting_deck_tokens: {missing_source_tokens}")

    # PDF Post-Render Geometry Eye
    pdf_eye: Optional[Dict[str, Any]] = None
    if pdf_p.is_file():
        pdf_eye = _inspect_rendered_pdf(pdf_p, len(prs.slides), keep_out_zones)
        if pdf_eye.get("pdf_text_overlaps"):
            issues.append(f"pdf_text_overlaps: {len(pdf_eye['pdf_text_overlaps'])}")
        if pdf_eye.get("pdf_boundary_overflows"):
            issues.append(f"pdf_boundary_overflows: {len(pdf_eye['pdf_boundary_overflows'])}")
        if pdf_eye.get("pdf_keepout_collisions"):
            warnings.append(f"pdf_keepout_collisions: {len(pdf_eye['pdf_keepout_collisions'])}")
        if pdf_eye.get("inspected") and not pdf_eye.get("page_count_matches_pptx"):
            issues.append("pdf_page_count_mismatch")

    # PNG preview check
    pngs = sorted(out_dir.glob("*.png"))
    blank_pngs: List[str] = []
    if pngs:
        try:
            from PIL import Image, ImageStat  # type: ignore

            for png in pngs:
                with Image.open(png) as im:
                    stat = ImageStat.Stat(im.convert("RGB"))
                    if sum(stat.stddev) / 3.0 < 1.2:
                        blank_pngs.append(png.name)
        except Exception:
            pass
    if blank_pngs:
        issues.append(f"blank_preview_pngs: {blank_pngs}")

    slide_cnt = len(prs.slides)
    inheritance_ratio = round(non_blank / slide_cnt, 3) if slide_cnt else 0.0
    notes_cov = round(notes_cnt / slide_cnt, 3) if slide_cnt else 0.0
    title_drift = round(max(title_tops) - min(title_tops), 3) if len(title_tops) >= 2 else 0.0

    if unused_phs > 0:
        issues.append(f"unused_empty_placeholders_remaining: {unused_phs}")
    if distorted_pics:
        issues.append(f"aspect_ratio_distortion_gt_5pct: {distorted_pics}")
    if cjk_missing_ea:
        warnings.append(f"cjk_runs_missing_a_ea: {cjk_missing_ea[:6]}")
    if title_drift > 0.35:
        warnings.append(f"content_title_vertical_drift_in: {title_drift}")

    print(json.dumps({
        "command": "render-and-see",
        "slide_count": slide_cnt,
        "rendered_now": rendered_now,
        "render_note": render_note,
        "master_inheritance_ratio": inheritance_ratio,
        "unused_placeholders": unused_phs,
        "max_aspect_distortion_pct": round(max_dist_pct, 3),
        "ea_font_ok": len(cjk_missing_ea) == 0,
        "notes_coverage": notes_cov,
        "title_vertical_drift_in": title_drift,
        "missing_source_tokens": missing_source_tokens,
        "pdf_geometry_eye": pdf_eye,
        "png_preview_count": len(pngs),
        "blank_pngs": blank_pngs,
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
    try:
        from pptx import Presentation  # type: ignore

        pb, pa = Presentation(str(b_p)), Presentation(str(a_p))
        print(json.dumps({
            "command": "diff",
            "before": _inventory_deck(pb),
            "after": _inventory_deck(pa),
        }, ensure_ascii=False, indent=2))
    except Exception as exc:
        print(json.dumps({"command": "diff", "error": str(exc)}, ensure_ascii=False, indent=2))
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
        issues.append(f"case_id_mismatch: expected={case_obj.get('case_id')} got={res_obj.get('case_id')}")

    req_keys = extract_contract_keys(case_obj.get("output_contract"))
    missing_keys = [k for k in req_keys if k not in res_obj]
    if missing_keys:
        issues.append(f"missing_output_contract_keys: {missing_keys}")

    if res_obj.get("status") not in ("success", "partial", "failed"):
        warnings.append("status_should_be_success_partial_or_failed")

    out_dir = Path(args.output_dir) if args.output_dir else res_p.parent
    existing_files = sorted(p.name for p in out_dir.iterdir() if p.is_file()) if out_dir.is_dir() else []

    print(json.dumps({
        "command": "validate",
        "case_id_ok": not any("case_id_mismatch" in i for i in issues),
        "missing_contract_keys": missing_keys,
        "output_dir_files": existing_files,
        "warnings": warnings,
        "issues": issues,
        "valid": len(issues) == 0,
    }, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Post-Render Geometry Eye for Skill 09 (v4.0)")
    sub = p.add_subparsers(dest="subcmd", required=True)

    sub.add_parser("env-check").set_defaults(func=cmd_env_check)

    di = sub.add_parser("deep-inspect")
    di.add_argument("--pptx", required=True)
    di.add_argument("--starting", default=None)
    di.set_defaults(func=cmd_deep_inspect)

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
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
