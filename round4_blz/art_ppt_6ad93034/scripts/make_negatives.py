#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build deliberately broken decks so check_deck.py can be tested negatively.

    python scripts/make_negatives.py OUT/deck.pptx /tmp/neg

Writes three files next to the target directory:

  empty_text.pptx    one slide has valid XML but no <a:t> text  -> "empty slides"
  bad_xml.pptx       one slide part is not well-formed         -> "XML parse error"
  missing_slide.pptx one slide part is missing                 -> "missing part"

Standard library only.
"""
import argparse
import re
import sys
import zipfile
from pathlib import Path


def _rewrite(src, dst, target_part, transform):
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for part in zin.namelist():
            data = zin.read(part)
            if part == target_part:
                data = transform(data)
            zout.writestr(part, data)


def _slide_count(src):
    with zipfile.ZipFile(src) as z:
        return len([n for n in z.namelist()
                    if re.match(r"ppt/slides/slide\d+\.xml$", n)])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Create broken decks for negative tests.")
    ap.add_argument("pptx")
    ap.add_argument("outdir")
    a = ap.parse_args(argv)
    src = Path(a.pptx)
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    total = _slide_count(src)
    if total < 3:
        print("[negatives] need at least 3 slides, got %d" % total, file=sys.stderr)
        return 1

    _rewrite(src, out / "empty_text.pptx", "ppt/slides/slide3.xml",
             lambda d: re.sub(rb"<a:t>[^<]*</a:t>", b"", d))
    _rewrite(src, out / "bad_xml.pptx", "ppt/slides/slide2.xml",
             lambda d: b"<p:sld><broken")
    with zipfile.ZipFile(src) as zin, \
            zipfile.ZipFile(out / "missing_slide.pptx", "w", zipfile.ZIP_DEFLATED) as zout:
        for part in zin.namelist():
            if part != "ppt/slides/slide5.xml":
                zout.writestr(part, zin.read(part))
    print("[negatives] wrote empty_text.pptx, bad_xml.pptx, missing_slide.pptx -> %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
