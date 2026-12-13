#!/usr/bin/env python3
"""Render a .pptx to PDF + PNG previews for visual inspection.

Uses LibreOffice headless (soffice) and pdftoppm when available.
The rendered preview is a runtime artifact for /app/output; it never
goes into the text-only submission package. If soffice is absent the
script says so and exits 2 — record that limit honestly instead of
claiming a render check that never happened.
"""
import argparse, json, shutil, subprocess, sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--dpi", type=int, default=110)
    a = ap.parse_args()
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    if not shutil.which("soffice"):
        print("RENDER_UNAVAILABLE soffice not found; record as limitation")
        return 2
    r = subprocess.run(["soffice", "--headless", "--convert-to", "pdf",
                        "--outdir", str(out), a.pptx],
                       capture_output=True, text=True, timeout=300)
    pdf = out / (Path(a.pptx).stem + ".pdf")
    if r.returncode != 0 or not pdf.exists():
        print(f"RENDER_UNAVAILABLE soffice rc={r.returncode} "
              f"{(r.stderr or r.stdout).strip()[:300]}")
        return 2
    pngs = []
    r2 = None
    if shutil.which("pdftoppm"):
        r2 = subprocess.run(["pdftoppm", "-png", "-r", str(a.dpi),
                         str(pdf), str(out / "slide")],
                        capture_output=True, text=True, timeout=300)
    if r2 is not None and r2.returncode == 0:
        pngs = sorted(str(p) for p in out.glob("slide-*.png"))
    report = {"pptx": a.pptx, "pdf": str(pdf), "png_previews": pngs,
              "renderer": "LibreOffice headless + pdftoppm",
              "note": "Inspect every PNG: overflow, overlap, placeholder "
                      "labels, footer legibility. Fix the outline, rebuild."}
    (out / "render_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK rendered {pdf} pngs={len(pngs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
