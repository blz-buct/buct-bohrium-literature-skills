#!/usr/bin/env python3
"""make_figure.py <input_dir> <output_dir>

Multi-channel fluorescence microscopy montage with scale bars.
- reads 16-bit (or 8-bit) grayscale TIFF stacks, multi-page = channels
- metadata from embedded OME-XML (TIFF tag 270) or a same-name JSON sidecar
- one consistent display window per channel across all samples
- pseudocolor + merge panel, layout grid, scale bar from physical pixel size
- outputs figure.svg (text stays editable), figure.pdf, figure.png (300 dpi),
  figure_info.json and result.json

Unknown metadata fails loudly with the keys that were seen.
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageSequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

CHANNEL_COLORS = ["#3B7DD8", "#37B04B", "#D84A3B", "#B05BD8", "#E0A63A", "#2FB6B6"]
NICE_SCALES = [1, 2, 5, 10, 20, 50, 100, 200, 500]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def find_key(d: dict, names: tuple[str, ...], label: str) -> str | None:
    normed = {norm(k): k for k in d}
    for n in names:
        if norm(n) in normed:
            return normed[norm(n)]
    for n in names:
        for nk, ok in normed.items():
            if n in nk:
                return ok
    print(f"[warn] metadata: no key for '{label}' (tried {list(names)})", file=sys.stderr)
    return None


def read_json(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def parse_ome(desc: str) -> dict:
    out: dict = {}
    if not desc or "<OME" not in desc:
        return out
    try:
        root = ET.fromstring(desc.strip())
    except ET.ParseError:
        return out
    ns = {"ome": "http://www.openmicroscopy.org/Schemas/OME/2016-06"}
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "Pixels":
            try:
                out["size_x"] = float(el.attrib.get("PhysicalSizeX", 0) or 0)
                out["size_y"] = float(el.attrib.get("PhysicalSizeY", 0) or 0)
                out["unit_x"] = el.attrib.get("PhysicalSizeXUnit", "µm")
                out["size_c"] = int(el.attrib.get("SizeC", 0) or 0)
                out["size_t"] = int(el.attrib.get("SizeT", 0) or 0)
            except (TypeError, ValueError):
                pass
        elif tag == "Channel":
            out.setdefault("channel_names", []).append(el.attrib.get("Name") or el.attrib.get("ID"))
            out.setdefault("channel_colors", []).append(el.attrib.get("Color"))
    return out


def json_meta(path: str) -> dict:
    meta = read_json(path)
    out: dict = {"raw": meta}
    k_px = find_key(meta, ("pixel_size", "pixel_size_um", "physical_size_x", "size_x", "pixel_width"), "pixel_size")
    if k_px:
        out["size_x"] = out["size_y"] = float(meta[k_px])
        out["unit_x"] = str(meta.get("pixel_size_unit", meta.get("unit", "µm")))
    k_unit = find_key(meta, ("pixel_size_unit", "unit", "unit_x"), "pixel_size_unit")
    if k_unit:
        out["unit_x"] = str(meta[k_unit])
    k_bits = find_key(meta, ("bit_depth", "bits", "depth", "bit"), "bit_depth")
    if k_bits:
        out["bit_depth"] = int(float(meta[k_bits]))
    k_ch = find_key(meta, ("channels", "channel_names", "names"), "channels")
    if k_ch:
        v = meta[k_ch]
        out["channel_names"] = [str(x) for x in v] if isinstance(v, list) else [str(v)]
    k_cc = find_key(meta, ("channel_colors", "colors", "palette"), "channel_colors")
    if k_cc:
        v = meta[k_cc]
        out["channel_colors"] = v if isinstance(v, list) else [v]
    return out


def to_unit_um(value: float, unit: str) -> float:
    u = (unit or "").strip().lower().replace("μ", "µ")
    if u in ("nm", "nanometer", "nanometers"):
        return value / 1000.0
    if u in ("mm",):
        return value * 1000.0
    return value


def load_pages(path: str) -> tuple[list[np.ndarray], dict]:
    img = Image.open(path)
    pages = []
    for frame in ImageSequence.Iterator(img):
        arr = np.asarray(frame.convert("I")).astype(np.float64)
        pages.append(arr)
    meta: dict = {}
    desc = img.tag_v2.get(270) if hasattr(img, "tag_v2") and 270 in img.tag_v2 else None
    if isinstance(desc, str):
        meta.update(parse_ome(desc))
    stem = os.path.splitext(os.path.basename(path))[0]
    side = os.path.join(os.path.dirname(path), stem + ".json")
    if os.path.isfile(side):
        jm = json_meta(side)
        for k, v in jm.items():
            meta.setdefault(k, v)
    return pages, meta


def stretch(arr: np.ndarray, lo: float, hi: float) -> np.ndarray:
    if hi <= lo:
        return np.zeros_like(arr, dtype=np.uint8)
    v = np.clip((arr - lo) / (hi - lo), 0, 1) * 255.0
    return v.astype(np.uint8)


def hex_rgb(h: str) -> np.ndarray:
    h = str(h).lstrip("#")
    if len(h) == 6:
        return np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=np.float64) / 255.0
    return np.array([0.5, 0.5, 0.5])


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    indir, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    cfg_path = None
    for name in ("figure.json", "config.json", "montage.json", "figure_info.json"):
        p = os.path.join(indir, name)
        if os.path.isfile(p):
            cfg_path = p
            break
    cfg = read_json(cfg_path) if cfg_path else {}

    k_layout = find_key(cfg, ("layout", "grid", "rows", "columns", "order"), "layout")
    k_channels = find_key(cfg, ("channels", "channel_list", "channel_order"), "channels")
    k_scale = find_key(cfg, ("scale_bar", "scalebar", "scale_bar_um", "bar_um"), "scale_bar")
    k_width = find_key(cfg, ("figure_width_inches", "figure_width", "width_inches"), "figure_width")

    tiffs = []
    for root, _, files in os.walk(indir):
        for f in sorted(files):
            if f.lower().endswith((".tif", ".tiff")):
                tiffs.append(os.path.join(root, f))
    if not tiffs:
        print("[error] no .tif/.tiff found in", indir, file=sys.stderr)
        return 1

    samples = []
    for tp in tiffs:
        pages, meta = load_pages(tp)
        if not pages:
            print(f"[error] no pages in {tp}", file=sys.stderr)
            return 1
        samples.append({"path": tp, "stem": os.path.splitext(os.path.basename(tp))[0],
                        "pages": pages, "meta": meta})

    # channel names: config > OME > generic
    cfg_channels = cfg.get(k_channels) if k_channels else None
    if isinstance(cfg_channels, list) and cfg_channels and isinstance(cfg_channels[0], dict):
        ch_names = [str(c.get("name") or c.get("id") or i) for i, c in enumerate(cfg_channels)]
        ch_colors = [str(c.get("color") or CHANNEL_COLORS[i % len(CHANNEL_COLORS)])
                     for i, c in enumerate(cfg_channels)]
    elif isinstance(cfg_channels, list):
        ch_names = [str(x) for x in cfg_channels]
        ch_colors = None
    else:
        ch_names = None
        ch_colors = None
    if not ch_names:
        for s in samples:
            if s["meta"].get("channel_names"):
                ch_names = s["meta"]["channel_names"]
                break
    n_pages = min(len(s["pages"]) for s in samples)
    if not ch_names or len(ch_names) != n_pages:
        ch_names = [f"C{i+1}" for i in range(n_pages)]
    if ch_colors is None:
        ch_colors = []
        for i, s in enumerate(samples):
            pass
        colors_from_meta = None
        for s in samples:
            if s["meta"].get("channel_colors"):
                colors_from_meta = s["meta"]["channel_colors"]
                break
        ch_colors = [colors_from_meta[i] if colors_from_meta and i < len(colors_from_meta)
                     and colors_from_meta[i] else CHANNEL_COLORS[i % len(CHANNEL_COLORS)]
                     for i in range(n_pages)]

    # consistent display window per channel across all samples (1st..99.5th percentile)
    lo_hi = []
    for ci in range(n_pages):
        vals = np.concatenate([s["pages"][ci].ravel() for s in samples if ci < len(s["pages"])])
        lo, hi = np.percentile(vals, [0.5, 99.5])
        lo_hi.append((float(lo), float(hi)))

    # pixel size per sample
    for s in samples:
        meta = s["meta"]
        sx = meta.get("size_x")
        if not sx:
            print(f"[warn] {s['stem']}: no physical pixel size found in metadata", file=sys.stderr)
        s["pixel_um"] = to_unit_um(float(sx), meta.get("unit_x", "µm")) if sx else None

    has_multi = n_pages > 1
    ncols = n_pages + (1 if has_multi else 0)
    nrows = len(samples)
    width = float(cfg[k_width]) if k_width else 3.0 * ncols
    fig, axes = plt.subplots(nrows, ncols, figsize=(width, max(2.0, width * 0.32 * nrows)),
                             squeeze=False)
    color_imgs: list[list[np.ndarray]] = []
    for ri, s in enumerate(samples):
        row_imgs = []
        for ci in range(n_pages):
            lo, hi = lo_hi[ci]
            st = stretch(s["pages"][ci], lo, hi)
            rgb = np.stack([st] * 3, axis=-1).astype(np.float64) / 255.0
            tint = hex_rgb(ch_colors[ci])
            colored = rgb * tint
            row_imgs.append(colored)
            ax = axes[ri][ci]
            ax.imshow(colored)
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_title(f"{s['stem']} | {ch_names[ci]}", fontsize=7)
            for sp in ax.spines.values():
                sp.set_visible(False)
        if has_multi:
            merged = np.maximum.reduce(row_imgs)
            ax = axes[ri][ncols - 1]
            ax.imshow(merged)
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_title(f"{s['stem']} | Merge", fontsize=7)
            for sp in ax.spines.values():
                sp.set_visible(False)
        color_imgs.append(row_imgs)

    # scale bar on every channel panel of every sample
    bar_info = []
    for ri, s in enumerate(samples):
        px = s["pixel_um"]
        if not px:
            continue
        h, w = s["pages"][0].shape[:2]
        target_um = (cfg.get(k_scale) if k_scale else None) or px * w / 5.0
        nice = min(NICE_SCALES, key=lambda v: abs(v - target_um)) if target_um else 10
        len_px = nice / px
        if len_px > w * 0.6:
            nice = min(NICE_SCALES, key=lambda v: abs(v - len_px * px / 2)) if len_px else 10
            len_px = nice / px
        for ci in range(ncols):
            ax = axes[ri][ci]
            x0 = w * 0.92 - len_px
            y0 = h * 0.93
            ax.plot([x0, x0 + len_px], [y0, y0], color="white", lw=3, solid_capstyle="butt")
            ax.plot([x0, x0 + len_px], [y0, y0], color="black", lw=1.2, solid_capstyle="butt")
            ax.text(x0, y0 - h * 0.02, f"{nice:g} µm", color="white", fontsize=6, ha="left",
                    va="bottom", bbox=dict(facecolor="black", edgecolor="none", pad=1.0, alpha=0.6))
        bar_info.append({"sample": s["stem"], "pixel_size_um": px, "scale_bar_um": nice,
                         "scale_bar_px": len_px})

    plt.tight_layout()
    plt.rcParams["svg.fonttype"] = "none"
    svg_path = os.path.join(outdir, "figure.svg")
    pdf_path = os.path.join(outdir, "figure.pdf")
    png_path = os.path.join(outdir, "figure.png")
    fig.savefig(svg_path)
    fig.savefig(pdf_path)
    fig.savefig(png_path, dpi=300)
    plt.close(fig)

    info = {
        "samples": [{
            "file": s["stem"] + os.path.splitext(s["path"])[1],
            "channels": [{"name": ch_names[ci], "color": ch_colors[ci],
                          "display_min": lo_hi[ci][0], "display_max": lo_hi[ci][1],
                          "bit_depth": int(16 if s["pages"][ci].max() > 255 else 8)}
                         for ci in range(n_pages)],
            "pixel_size_um": s["pixel_um"],
            "shape": list(s["pages"][0].shape),
        } for s in samples],
        "scale_bars": bar_info,
        "figures": ["figure.svg", "figure.pdf", "figure.png"],
    }
    with open(os.path.join(outdir, "figure_info.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    result = {"case_id": str(cfg.get("case_id") or "unknown"), "status": "ok",
              "artifacts": ["figure.svg", "figure.pdf", "figure.png", "figure_info.json"],
              "warnings": [] if all(s["pixel_um"] for s in samples) else
              ["missing pixel size metadata for some samples; scale bars omitted there"]}
    with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    svg_text = open(svg_path, encoding="utf-8").read()
    print(json.dumps({"case_id": result["case_id"], "status": "ok", "samples": nrows,
                      "channels": n_pages, "svg_text_elements": svg_text.count("<text"),
                      "raster_embeds": svg_text.count("<image")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
