"""OCR adapters for pdfmini's degradation ladder.

pdfmini itself stays dependency-free: it accepts an ``ocr`` callable of the
shape ``ocr(pdf_path, page_number) -> text`` and never imports a heavy engine.
This module builds that callable from whatever is available, in a fixed order,
and reports which engine answered so the caller can put it in the evidence.

Order of preference
-------------------
1. ``LITREVIEW_OCR_CMD`` — an operator-supplied command template. The tokens
   ``{pdf}`` and ``{page}`` are substituted, the command must print the page
   text to stdout. This is how the contest container's ``ocr-tool`` is wired
   without this module having to guess its flag names.
2. ``ocr-tool`` on PATH with the common ``--pdf/--page`` shape (the container
   resource of that name); only used when the template is not set.
3. ``rapidocr_onnxruntime`` (local, bundled ONNX models) when installed.
4. ``pytesseract`` + a tesseract binary when installed.

If nothing is available, ``resolve()`` returns ``(None, None)`` and the parser
reports the affected pages under ``missing`` instead of inventing text — the
whole point of the ladder is that a missing OCR never becomes a silent guess.
"""

import os
import shlex
import subprocess
import sys

_RENDER_NOTE = ("page rendering needs PyMuPDF (fitz) or the container's "
                "pdf-render-tool; without either the OCR hook cannot run")

#: render resolution used by every adapter; box heights are converted back to
#: points with this value, so text sizes stay comparable to the PDF's own
DPI = 200


def _render_page_png(pdf_path, page_number, dpi=200):
    """Render one 1-based page to PNG/JPEG bytes."""
    try:
        import fitz  # PyMuPDF
    except Exception:
        fitz = None
    if fitz is not None:
        with fitz.open(str(pdf_path)) as doc:
            if page_number < 1 or page_number > doc.page_count:
                raise ValueError("page %s out of range" % page_number)
            pix = doc[page_number - 1].get_pixmap(dpi=dpi)
            return pix.tobytes("png")
    raise RuntimeError(_RENDER_NOTE)


def _run(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", shell=False)
    if proc.returncode != 0:
        raise RuntimeError("ocr command failed (%s): %s"
                           % (proc.returncode, (proc.stderr or "").strip()[:200]))
    return proc.stdout or ""


def _engine_from_template(template, engine_name):
    def run(pdf_path, page_number):
        parts = shlex.split(template, posix=False)
        cmd = [p.replace("{pdf}", str(pdf_path)).replace("{page}", str(page_number))
               for p in parts]
        return _run(cmd).strip()
    run.engine = engine_name
    return run


def _engine_platform_tool():
    def run(pdf_path, page_number):
        return _run(["ocr-tool", "--pdf", str(pdf_path),
                     "--page", str(page_number)]).strip()
    run.engine = "ocr-tool"
    return run


def _engine_rapidocr():
    state = {}

    def reader():
        if "r" not in state:
            from rapidocr_onnxruntime import RapidOCR  # noqa: WPS433
            state["r"] = RapidOCR()
        return state["r"]

    def run(pdf_path, page_number):
        import io

        import numpy as np
        from PIL import Image

        png = _render_page_png(pdf_path, page_number)
        img = np.array(Image.open(io.BytesIO(png)).convert("RGB"))
        result, _ = reader()(img)
        if not result:
            return ""
        # result rows are [box, text, score]; keep reading order (top, left) and
        # report an estimated point size per line: the box height in pixels
        # converted back to points. Without a size every OCR line looks like
        # body text, so the parser can never see a heading.
        rows = sorted(result, key=lambda r: (r[0][0][1], r[0][0][0]))
        out = []
        for box, text, _score in rows:
            ys = [p[1] for p in box]
            height_pt = (max(ys) - min(ys)) * 72.0 / DPI
            out.append((text, max(6.0, round(height_pt, 1))))
        return out
    run.engine = "rapidocr"
    return run


def _engine_pytesseract():
    def run(pdf_path, page_number):
        import io

        import pytesseract
        from PIL import Image

        png = _render_page_png(pdf_path, page_number)
        return pytesseract.image_to_string(Image.open(io.BytesIO(png))).strip()
    run.engine = "pytesseract"
    return run


def _available(name):
    """Cheap availability probe: no engine is constructed here."""
    if name == "rapidocr":
        try:
            import importlib.util
            return importlib.util.find_spec("rapidocr_onnxruntime") is not None
        except Exception:
            return False
    if name == "pytesseract":
        try:
            from shutil import which
            import importlib.util
            return (importlib.util.find_spec("pytesseract") is not None
                    and which("tesseract") is not None)
        except Exception:
            return False
    return False


def resolve():
    """Return ``(engine_name, callable)`` or ``(None, None)``.

    The engine itself is built lazily on the first page that actually needs it,
    so a document with a full text layer never pays for OCR startup.
    """
    template = os.environ.get("LITREVIEW_OCR_CMD", "").strip()
    if template:
        return "template", _engine_from_template(template, "template")
    from shutil import which
    if which("ocr-tool"):
        return "ocr-tool", _engine_platform_tool()
    for name, factory in (("rapidocr", _engine_rapidocr),
                          ("pytesseract", _engine_pytesseract)):
        if _available(name):
            return name, factory()
    return None, None


def main(argv):
    pdf = argv[1] if len(argv) > 1 else None
    page = int(argv[2]) if len(argv) > 2 else 1
    name, fn = resolve()
    if not fn:
        print("no OCR engine available; install rapidocr-onnxruntime, "
              "pytesseract, or set LITREVIEW_OCR_CMD", file=sys.stderr)
        return 2
    if not pdf:
        print("usage: python -m litreview.ocr <pdf> [page]", file=sys.stderr)
        return 2
    print("engine=%s page=%d" % (name, page), file=sys.stderr)
    print(fn(pdf, page))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
