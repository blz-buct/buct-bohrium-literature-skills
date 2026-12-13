"""Render optional PNG previews from delivered SVGs.

A preview is produced only by a real renderer (cairosvg, rsvg-convert or
inkscape).  If none is installed the script writes a SKIPPED manifest and a
honest limitation; it never renames or fabricates a PNG.

Usage:
    python render_preview.py --input /app/output --output /app/output/preview
    python render_preview.py --input DIR --require   # fail if no renderer
"""

import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
RENDERERS = ("cairosvg", "rsvg-convert", "inkscape")


def detect_renderer():
    for name in ("rsvg-convert", "inkscape"):
        if shutil.which(name):
            return name
    try:
        import cairosvg  # noqa: F401
    except Exception:
        return None
    return "cairosvg"


def render_svg(renderer, source, target, width):
    if renderer == "cairosvg":
        import cairosvg
        cairosvg.svg2png(url=source, write_to=target, output_width=width)
    elif renderer == "rsvg-convert":
        subprocess.run(["rsvg-convert", "-w", str(width), "-o", target,
                        source], check=True, capture_output=True)
    elif renderer == "inkscape":
        subprocess.run(["inkscape", source, "--export-type=png",
                        "--export-filename=" + target,
                        "--export-width=" + str(width)],
                       check=True, capture_output=True)
    else:
        raise RuntimeError("unknown renderer %r" % renderer)
    with open(target, "rb") as handle:
        header = handle.read(8)
    if header != PNG_SIGNATURE:
        raise RuntimeError("renderer did not produce a PNG")
    if os.path.getsize(target) < 100:
        raise RuntimeError("rendered PNG is empty")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render PNG previews.")
    parser.add_argument("--input", default=".")
    parser.add_argument("--output", default=None)
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--require", action="store_true",
                        help="exit 2 when no renderer is available")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    input_dir = os.path.abspath(args.input)
    output_dir = os.path.abspath(args.output or
                                 os.path.join(input_dir, "preview"))
    svgs = sorted(f for f in os.listdir(input_dir)
                  if f.lower().endswith(".svg") and
                  os.path.isfile(os.path.join(input_dir, f)))
    renderer = detect_renderer()
    manifest = {
        "renderer": renderer,
        "width": args.width,
        "status": "PENDING",
        "previews": [],
        "limitations": [],
    }
    if renderer is None:
        message = ("No SVG renderer (cairosvg, rsvg-convert, inkscape) is "
                   "available. PNG previews were not generated; the SVG "
                   "figures are the deliverable and no PNG was fabricated.")
        manifest["status"] = "SKIPPED"
        manifest["limitations"].append(message)
        print("SKIPPED: " + message)
    else:
        common.ensure_dir(output_dir)
        failures = 0
        for name in svgs:
            source = os.path.join(input_dir, name)
            target = os.path.join(output_dir,
                                  os.path.splitext(name)[0] + ".png")
            try:
                render_svg(renderer, source, target, args.width)
            except Exception as exc:
                failures += 1
                manifest["previews"].append({
                    "source": name, "output": None, "status": "FAILED",
                    "error": str(exc)})
                print("FAIL  %s: %s" % (name, exc))
            else:
                manifest["previews"].append({
                    "source": name,
                    "output": "preview/" + os.path.basename(target),
                    "status": "OK",
                    "bytes": os.path.getsize(target)})
                if not args.quiet:
                    print("ok    %s -> %s" % (name, target))
        manifest["status"] = "PASS" if failures == 0 else "PARTIAL"
        if failures:
            manifest["limitations"].append(
                "%d preview(s) failed to render; see previews entries." %
                failures)
    manifest_path = os.path.join(output_dir, "preview_manifest.json")
    try:
        common.ensure_dir(output_dir)
        common.write_json(manifest_path, manifest)
    except OSError:
        print("WARN: cannot write preview manifest to %s" % manifest_path)
        manifest_path = None
    if args.require and renderer is None:
        return 2
    if svgs and renderer is not None and manifest["status"] == "PARTIAL":
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
