#!/usr/bin/env python3
"""Create the runnable example input tree from checked-in text sources.

Why generate instead of checking in a PNG?  The submission package is
text-only (no binary files), so the example figure is drawn at setup time by
the same minimal PNG writer the deck renderer uses.  Everything else is copied
verbatim.

Usage:
  python setup_example.py --out "%TEMP%/ppt710-example/input" --force
"""

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import pptx_io as IO  # noqa: E402


def draw_pipeline(path, width=960, height=540):
    """Draw a flat four-box pipeline with band header; returns the PNG path."""
    bg = (250, 251, 253)
    band = (31, 78, 121)
    box = (46, 117, 182)
    soft = (222, 235, 247)
    ink = (30, 30, 30)
    pixels = [[bg for _ in range(width)] for _ in range(height)]
    for y in range(86):
        for x in range(width):
            pixels[y][x] = band
    for y in range(86, 106):
        for x in range(width):
            pixels[y][x] = band
    for bx, by, bw, bh in ((60, 180, 190, 120), (275, 180, 190, 120), (490, 180, 190, 120), (705, 180, 190, 120)):
        for y in range(by, min(by + bh, height)):
            for x in range(bx, min(bx + bw, width)):
                edge = x in (bx, bx + bw - 1) or y in (by, by + bh - 1)
                pixels[y][x] = box if edge else soft
    for start in (250, 465, 680):
        for x in range(start, min(start + 25, width)):
            for y in range(238, 242):
                pixels[y][x] = ink
    flat = [px for row in pixels for px in row]
    return IO.write_png(Path(path), width, height, flat)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Materialize the example input tree (text + generated PNG)."
    )
    parser.add_argument("--out", default="input", help="target input directory")
    parser.add_argument("--force", action="store_true", help="overwrite an existing directory")
    args = parser.parse_args(argv)

    here = Path(__file__).resolve().parent
    target = Path(args.out).resolve()
    if target.exists():
        if not args.force:
            print(f"ERROR: {target} already exists (use --force)", file=sys.stderr)
            return 2
        shutil.rmtree(target)
    (target / "materials" / "tables").mkdir(parents=True)
    (target / "materials" / "figures").mkdir(parents=True)
    for name in ("case.json", "task.md", "outline.json", "template-spec.json"):
        shutil.copy(here / name, target / name)
    shutil.copy(here / "materials" / "paper.md", target / "materials" / "paper.md")
    shutil.copy(here / "materials" / "tables" / "results.csv", target / "materials" / "tables" / "results.csv")
    png = draw_pipeline(target / "materials" / "figures" / "pipeline.png")
    print(f"example input ready: {target}")
    print(f"figure: {png} ({png.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
