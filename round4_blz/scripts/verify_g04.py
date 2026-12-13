#!/usr/bin/env python3
"""Quantitative pixel & structural fidelity audit for G04 (original.png vs figure.png).

Pure PIL + numpy + scipy.ndimage (ZERO cv2).
Checks:
1. File existence, readability, non-blank image
2. Dimensions & aspect-ratio consistency
3. Global structural fidelity (64x64 low-frequency grid correlation + RGB histogram cosine similarity)
4. Changed-pixel ratio & clustered changed_regions bounding boxes
5. 2px edge clipping detection
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage


SCENARIO_THRESHOLDS = {
    "targeted_typo": {
        "min_grid_corr": 0.92,
        "min_color_cosine": 0.94,
        "max_changed_ratio": 0.20,
    },
    "formula_fix": {
        "min_grid_corr": 0.90,
        "min_color_cosine": 0.92,
        "max_changed_ratio": 0.25,
    },
    "long_title_and_delete": {
        "min_grid_corr": 0.88,
        "min_color_cosine": 0.90,
        "max_changed_ratio": 0.30,
    },
    "glossary_translate": {
        "min_grid_corr": 0.80,
        "min_color_cosine": 0.85,
        "max_changed_ratio": 0.45,
    },
}


def _grid_correlation(img_a: Image.Image, img_b: Image.Image, grid_size: int = 64) -> float:
    ga = np.asarray(img_a.convert("L").resize((grid_size, grid_size), Image.Resampling.BOX), dtype=np.float64).ravel()
    gb = np.asarray(img_b.convert("L").resize((grid_size, grid_size), Image.Resampling.BOX), dtype=np.float64).ravel()
    sa = float(np.std(ga))
    sb = float(np.std(gb))
    if sa < 1e-6 or sb < 1e-6:
        return 1.0 if np.allclose(ga, gb) else 0.0
    corr = float(np.corrcoef(ga, gb)[0, 1])
    if not np.isfinite(corr):
        return 0.0
    return round(corr, 5)


def _color_hist_cosine(arr_a: np.ndarray, arr_b: np.ndarray, bins: int = 8) -> float:
    def _hist(arr: np.ndarray) -> np.ndarray:
        q = np.clip((arr.astype(np.int32) * bins) // 256, 0, bins - 1)
        idx = q[:, :, 0] * (bins * bins) + q[:, :, 1] * bins + q[:, :, 2]
        h = np.bincount(idx.ravel(), minlength=bins ** 3).astype(np.float64)
        return h

    ha = _hist(arr_a)
    hb = _hist(arr_b)
    denom = float(np.linalg.norm(ha) * np.linalg.norm(hb))
    if denom < 1e-12:
        return 0.0
    return round(float(np.dot(ha, hb) / denom), 5)


def _edge_ink_ratio(arr: np.ndarray, border_px: int = 2) -> float:
    h, w = arr.shape[:2]
    b = max(1, min(border_px, h // 4, w // 4))
    ring = np.concatenate(
        [
            arr[:b, :, :].reshape(-1, 3),
            arr[-b:, :, :].reshape(-1, 3),
            arr[:, :b, :].reshape(-1, 3),
            arr[:, -b:, :].reshape(-1, 3),
        ],
        axis=0,
    ).astype(np.float32)
    bg = np.median(ring, axis=0)
    dist = np.linalg.norm(ring - bg, axis=1)
    return round(float(np.mean(dist > 40.0)), 5)


def _cluster_changed_regions(
    orig_arr: np.ndarray,
    cand_arr: np.ndarray,
    diff_threshold: int = 25,
    max_regions: int = 25,
) -> tuple[float, list[dict[str, Any]]]:
    h, w = orig_arr.shape[:2]
    diff = np.max(np.abs(orig_arr.astype(np.int16) - cand_arr.astype(np.int16)), axis=2)
    mask = diff > diff_threshold
    changed_ratio = float(np.mean(mask))

    # Downsample mask to max 512px for fast connected-component clustering
    scale = min(1.0, 512.0 / float(max(w, h)))
    if scale < 1.0:
        sw = max(1, int(round(w * scale)))
        sh = max(1, int(round(h * scale)))
        small_img = Image.fromarray((mask.astype(np.uint8) * 255)).resize((sw, sh), Image.Resampling.NEAREST)
        small_mask = np.asarray(small_img) > 0
    else:
        small_mask = mask
        sw, sh = w, h

    # Dilate slightly so characters of the same label merge into one bbox
    dilated = ndimage.binary_dilation(small_mask, iterations=2)
    labeled, num_features = ndimage.label(dilated)
    slices = ndimage.find_objects(labeled)

    regions: list[dict[str, Any]] = []
    inv_x = w / float(sw)
    inv_y = h / float(sh)
    for idx, slc in enumerate(slices, start=1):
        if slc is None:
            continue
        ys, xs = slc
        area_small = int(np.sum(small_mask[ys, xs]))
        if area_small < 4:
            continue
        x0 = max(0, int(np.floor(xs.start * inv_x)))
        y0 = max(0, int(np.floor(ys.start * inv_y)))
        x1 = min(w, int(np.ceil(xs.stop * inv_x)))
        y1 = min(h, int(np.ceil(ys.stop * inv_y)))
        regions.append({
            "id": f"R{idx:02d}",
            "bbox": [x0, y0, x1, y1],
            "width": x1 - x0,
            "height": y1 - y0,
            "approx_changed_pixels": int(round(area_small * inv_x * inv_y)),
        })

    regions.sort(key=lambda r: r["approx_changed_pixels"], reverse=True)
    return round(changed_ratio, 6), regions[:max_regions]


def verify_figures(
    original_path: Path,
    candidate_path: Path,
    scenario: str = "targeted_typo",
    diff_threshold: int = 25,
    min_changed_ratio: float = 0.00005,
) -> dict[str, Any]:
    issues: list[str] = []
    warnings: list[str] = []

    if not original_path.exists():
        return {"status": "FAIL", "issues": [f"original image missing: {original_path}"]}
    if not candidate_path.exists():
        return {"status": "FAIL", "issues": [f"candidate image missing: {candidate_path}"]}
    if candidate_path.stat().st_size == 0:
        return {"status": "FAIL", "issues": [f"candidate image is 0 bytes: {candidate_path}"]}

    try:
        with Image.open(original_path) as im_o:
            orig_rgb = im_o.convert("RGB")
            ow, oh = orig_rgb.size
    except Exception as exc:
        return {"status": "FAIL", "issues": [f"failed to open original image: {exc}"]}

    try:
        with Image.open(candidate_path) as im_c:
            cand_rgb = im_c.convert("RGB")
            cw, ch = cand_rgb.size
    except Exception as exc:
        return {"status": "FAIL", "issues": [f"failed to open candidate image: {exc}"]}

    orig_aspect = ow / float(oh) if oh else 0.0
    cand_aspect = cw / float(ch) if ch else 0.0
    aspect_diff = abs(orig_aspect - cand_aspect)
    exact_size_match = (ow == cw and oh == ch)

    if aspect_diff > 0.03:
        issues.append(f"aspect_ratio_mismatch: original={orig_aspect:.4f} ({ow}x{oh}) vs candidate={cand_aspect:.4f} ({cw}x{ch})")
    elif not exact_size_match:
        warnings.append(f"dimension_scaled: original={ow}x{oh} vs candidate={cw}x{ch} (aspect preserved)")

    cand_aligned = cand_rgb if exact_size_match else cand_rgb.resize((ow, oh), Image.Resampling.LANCZOS)
    orig_arr = np.asarray(orig_rgb, dtype=np.uint8)
    cand_arr = np.asarray(cand_aligned, dtype=np.uint8)

    cand_std = float(np.std(cand_arr))
    if cand_std < 2.0:
        issues.append(f"blank_or_uniform_image: pixel std={cand_std:.3f}")

    thresholds = SCENARIO_THRESHOLDS.get(scenario, SCENARIO_THRESHOLDS["targeted_typo"])
    grid_corr = _grid_correlation(orig_rgb, cand_aligned)
    color_cos = _color_hist_cosine(orig_arr, cand_arr)
    changed_ratio, changed_regions = _cluster_changed_regions(orig_arr, cand_arr, diff_threshold=diff_threshold)

    orig_edge_ink = _edge_ink_ratio(orig_arr, border_px=2)
    cand_edge_ink = _edge_ink_ratio(cand_arr, border_px=2)
    edge_ink_delta = round(cand_edge_ink - orig_edge_ink, 5)

    if grid_corr < 0.65 or (grid_corr < thresholds["min_grid_corr"] and changed_ratio > 0.08):
        issues.append(
            f"global_structure_drift: grid_corr={grid_corr:.4f} < {thresholds['min_grid_corr']:.2f} "
            f"(changed_pixel_ratio={changed_ratio:.4f}; figure may have been redrawn)"
        )
    if color_cos < thresholds["min_color_cosine"]:
        issues.append(
            f"color_palette_drift: color_hist_cosine={color_cos:.4f} < {thresholds['min_color_cosine']:.2f}"
        )
    if changed_ratio < min_changed_ratio:
        issues.append(
            f"no_visible_edit_detected: changed_pixel_ratio={changed_ratio:.6f} < {min_changed_ratio}"
        )
    if changed_ratio > thresholds["max_changed_ratio"]:
        issues.append(
            f"excessive_pixel_change: changed_pixel_ratio={changed_ratio:.4f} > {thresholds['max_changed_ratio']:.2f}"
        )
    if edge_ink_delta > 0.05:
        warnings.append(
            f"possible_2px_edge_clipping: border_ink_ratio rose from {orig_edge_ink:.4f} to {cand_edge_ink:.4f}"
        )

    status = "PASS" if not issues else "FAIL"
    return {
        "status": status,
        "scenario": scenario,
        "original": {"path": str(original_path), "width": ow, "height": oh},
        "candidate": {"path": str(candidate_path), "width": cw, "height": ch, "bytes": candidate_path.stat().st_size},
        "metrics": {
            "exact_size_match": exact_size_match,
            "aspect_ratio_diff": round(aspect_diff, 5),
            "candidate_pixel_std": round(cand_std, 3),
            "grid_corr": grid_corr,
            "color_hist_cosine": color_cos,
            "changed_pixel_ratio": changed_ratio,
            "changed_regions_count": len(changed_regions),
            "orig_2px_edge_ink": orig_edge_ink,
            "cand_2px_edge_ink": cand_edge_ink,
            "edge_ink_delta": edge_ink_delta,
        },
        "thresholds": thresholds,
        "changed_regions": changed_regions,
        "issues": issues,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify G04 edited figure against original (zero cv2).")
    parser.add_argument("--original", required=True, help="Path to /input/original.png")
    parser.add_argument("--candidate", required=True, help="Path to /app/output/figure.png")
    parser.add_argument("--scenario", default="targeted_typo", choices=list(SCENARIO_THRESHOLDS.keys()))
    parser.add_argument("--diff-threshold", type=int, default=25)
    parser.add_argument("--out", default=None, help="Optional path to save verify_report.json")
    parser.add_argument("--no-fail-exit", action="store_true", help="Always exit 0 even on FAIL")
    args = parser.parse_args()

    report = verify_figures(
        original_path=Path(args.original),
        candidate_path=Path(args.candidate),
        scenario=args.scenario,
        diff_threshold=args.diff_threshold,
    )
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    if report["status"] != "PASS" and not args.no_fail_exit:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
