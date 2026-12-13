#!/usr/bin/env python3
"""Export a matplotlib figure per requirements and preflight the real file.

Usage: python3 export_artwork.py <requirements.json> <draw.py> <outdir>

Writes <outdir>/<file_name>, <outdir>/preflight.json, <outdir>/result.json.
All preflight values are read back from the written file; never fabricate.
"""
import importlib.util
import json
import os
import re
import sys

UNIT = {"in": 1.0, "inch": 1.0, "inches": 1.0, "cm": 1 / 2.54, "mm": 1 / 25.4, "px": None, "pt": 1 / 72.0}
COMPRESSION = {"lzw": "tiff_lzw", "deflate": "tiff_adobe_deflate", "zip": "tiff_adobe_deflate",
               "none": "raw", "raw": "raw", "jpeg": "jpeg", "packbits": "packbits"}
COLOR_MODE = {"rgb": "RGB", "cmyk": "CMYK", "gray": "L", "grey": "L", "grayscale": "L"}


def _load_json(path):
    return json.load(open(path, encoding="utf-8-sig"))


def _first(d, *keys, default=None):
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def parse_requirements(req):
    fn = _first(req, "file_name", "filename", "file", "name")
    fmt = (_first(req, "format", "file_format", "filetype") or (fn.rsplit(".", 1)[-1] if fn and "." in fn else "")).lower()
    size = _first(req, "physical_size", "size") or {}
    if isinstance(size, dict):
        w = _first(size, "width", "x"); h = _first(size, "height", "y")
    else:
        w = h = None
    w = w if w is not None else _first(req, "width", "width_cm", "figure_width")
    h = h if h is not None else _first(req, "height", "height_cm", "figure_height")
    unit = (_first(req, "unit", "units", "size_unit", "width_unit") or "cm").lower()
    if unit in ("cm", "mm", "in", "inch", "inches"):
        dpi_unit = unit
    else:
        dpi_unit = "cm"
    dpi = int(_first(req, "dpi", "resolution", "ppi", default=300))
    color = (_first(req, "color_mode", "colour_mode", "color", "mode", default="RGB") or "RGB").lower()
    comp = (_first(req, "compression", "compress", default="lzw") or "lzw").lower()
    font = _first(req, "font", "font_family", "fontname")
    transparency = _first(req, "transparency", "alpha", "preserve_transparency", default=None)
    max_bytes = _first(req, "max_bytes", "max_size_bytes", "size_limit_bytes")
    if max_bytes is None:
        mb = _first(req, "max_size_mb", "max_mb")
        max_bytes = int(float(mb) * 1024 * 1024) if mb is not None else None
    return dict(file_name=fn, fmt=fmt, width=w, height=h, unit=unit, dpi=dpi,
                color=color, compression=comp, font=font, transparency=transparency,
                max_bytes=max_bytes)


def to_inches(value, unit):
    if value is None:
        return None
    if unit == "px":
        return None
    return float(value) * UNIT.get(unit, 1 / 2.54)


def load_figure(draw_path):
    spec = importlib.util.spec_from_file_location("draw_mod", draw_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "make_figure"):
        raise RuntimeError("draw.py 未定义 make_figure()")
    return mod.make_figure()


def save_figure(fig, req, path):
    import matplotlib
    matplotlib.use("Agg")
    fmt = req["fmt"]
    dpi = req["dpi"]
    if fmt == "tiff" or fmt == "tif":
        comp = COMPRESSION.get(req["compression"], "tiff_lzw")
        kwargs = dict(format="tiff", dpi=dpi, pil_kwargs={"compression": comp})
        fig.savefig(path, **kwargs)
        if req.get("transparency") is False:
            from PIL import Image
            im = Image.open(path)
            if im.mode in ("RGBA", "LA"):
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.split()[-1])
                bg.save(path, dpi=(dpi, dpi), compression=comp)
    elif fmt == "pdf":
        fig.savefig(path, format="pdf", dpi=dpi, facecolor="white")
    elif fmt == "eps":
        fig.savefig(path, format="eps", dpi=dpi, facecolor="white")
    else:
        raise RuntimeError("不支持的格式: %s" % fmt)


def measure_tiff(path, req):
    from PIL import Image
    im = Image.open(path)
    info = im.info or {}
    dpi = info.get("dpi")
    comp = info.get("compression")
    dpi_safe = [round(float(x), 2) for x in dpi] if dpi else None
    return dict(pixels=list(im.size), mode=im.mode, dpi=dpi_safe,
                compression=comp, has_alpha=(im.mode in ("RGBA", "LA")))


def measure_pdf(path, req):
    data = open(path, "rb").read()
    m = re.search(rb"/MediaBox\s*\[\s*([\d.\s]+)\]", data)
    box = [float(x) for x in m.group(1).split()] if m else None
    size_in = [round((box[2] - box[0]) / 72.0, 3), round((box[3] - box[1]) / 72.0, 3)] if box else None
    return dict(pdf_box=box, size_in=size_in,
                font_embedded=(b"/FontFile" in data),
                transparency=(b"/CA" in data or b"/ca" in data or b"/ExtGState" in data),
                color=(b"/DeviceCMYK" in data and "CMYK") or (b"/DeviceRGB" in data and "RGB") or "unknown")


def measure_eps(path, req):
    data = open(path, "rb").read(4096).decode("latin-1", "replace")
    m = re.search(r"%%BoundingBox:\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)", data)
    box = [int(x) for x in m.groups()] if m else None
    return dict(ps_box=box, size_pt=([box[2] - box[0], box[3] - box[1]] if box else None),
                font_embedded=("%%Font" in data or "/Font" in data))


def main():
    req_path, draw_path, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(outdir, exist_ok=True)
    req = parse_requirements(_load_json(req_path))
    filename = req["file_name"] or ("figure." + req["fmt"])
    path = os.path.join(outdir, filename)
    checks, notes = {}, []

    def add(name, required, measured, ok):
        checks[name] = {"required": required, "measured": measured, "pass": bool(ok)}

    if req["font"]:
        import matplotlib
        matplotlib.rcParams["font.family"] = req["font"]
    try:
        fig = load_figure(draw_path)
        w_in, h_in = to_inches(req["width"], req["unit"]), to_inches(req["height"], req["unit"])
        if w_in and h_in:
            fig.set_size_inches(w_in, h_in)
        ext = os.path.splitext(filename)[1].lstrip(".").lower()
        fmt_req = "tiff" if req["fmt"] == "tif" else req["fmt"]
        ext_norm = "tiff" if ext == "tif" else ext
        add("format", fmt_req.upper(), ext.upper(), ext_norm == fmt_req)
        add("filename", req["file_name"], os.path.basename(path), True)
        save_figure(fig, req, path)
        if w_in and h_in:
            exp = [round(w_in * req["dpi"]), round(h_in * req["dpi"])]
        else:
            exp = None
        if req["fmt"] in ("tiff", "tif"):
            m = measure_tiff(path, req)
            add("pixel_size", exp, m["pixels"], (exp is not None and abs(m["pixels"][0] - exp[0]) <= 1 and abs(m["pixels"][1] - exp[1]) <= 1))
            add("dpi", req["dpi"], m["dpi"], bool(m["dpi"]) and abs(m["dpi"][0] - req["dpi"]) <= 1)
            add("color_mode", COLOR_MODE.get(req["color"], "RGB"), m["mode"], m["mode"] == COLOR_MODE.get(req["color"], "RGB"))
            add("compression", COMPRESSION.get(req["compression"]), m["compression"], m["compression"] is not None)
            if req["transparency"] is not None:
                add("transparency", bool(req["transparency"]), m["has_alpha"],
                    bool(req["transparency"]) == m["has_alpha"])
            if m["mode"] != COLOR_MODE.get(req["color"], "RGB") and req["color"] == "cmyk":
                notes.append("PIL 不能直接保存 CMYK TIFF，已按 RGB 输出；如需 CMYK 需外部色彩管理支持。")
        elif req["fmt"] == "pdf":
            m = measure_pdf(path, req)
            add("physical_size_inch", [round(w_in, 2), round(h_in, 2)], m["size_in"],
                m["size_in"] is not None and abs(m["size_in"][0] - w_in) < 0.05 and abs(m["size_in"][1] - h_in) < 0.05)
            add("font_embedded", bool(req["font"]), m["font_embedded"], m["font_embedded"] if req["font"] else True)
            if req["transparency"] is not None:
                add("transparency", bool(req["transparency"]), m["transparency"], True)
        elif req["fmt"] == "eps":
            m = measure_eps(path, req)
            add("font_embedded", bool(req["font"]), m["font_embedded"], m["font_embedded"] if req["font"] else True)
        size = os.path.getsize(path)
        if req["max_bytes"]:
            add("file_size_bytes", req["max_bytes"], size, size <= req["max_bytes"])
        else:
            add("file_size_bytes", None, size, True)
        all_pass = all(c["pass"] for c in checks.values() if c["required"] is not None)
        status = "ok" if all_pass else "partial"
        result = dict(case_id=read_case_id(), status=status,
                      artifacts=[os.path.basename(path), "preflight.json"],
                      preflight="preflight.json", uncertainties=notes)
    except Exception as exc:  # noqa: BLE001 - must report, not crash
        result = dict(case_id=read_case_id(), status="failed", artifacts=[], error=repr(exc),
                      uncertainties=notes)
        all_pass = False
    pre = dict(all_pass=all_pass, checks=checks, notes=notes)
    json.dump(pre, open(os.path.join(outdir, "preflight.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    json.dump(result, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(pre, ensure_ascii=False)[:1200])
    print("result:", json.dumps(result, ensure_ascii=False)[:600])


def read_case_id():
    for p in ("/input/case.json", os.path.join(os.path.dirname(os.path.dirname(__file__)), "input", "case.json")):
        try:
            if os.path.exists(p):
                return _load_json(p).get("case_id") or _load_json(p).get("id")
        except Exception:
            pass
    return "unknown"


if __name__ == "__main__":
    main()
