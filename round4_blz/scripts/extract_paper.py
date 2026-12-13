#!/usr/bin/env python3
"""Extract a paper (PDF/text/Markdown) into source.txt + paper_inventory.json.

The inventory is the evidence ground truth for slide building: section
headings, figure/table references with caption lines, and every
number+unit pair, each with its page. Slide numbers must trace back to
this inventory (validate_outline.py / verify_pptx.py enforce it).

Exit codes: 0 ok; 2 no extractable text (scanned/encrypted PDF) with a
NO_TEXT_LAYER marker on stdout; 1 usage/IO error.
"""
import argparse, json, re, subprocess, sys
from pathlib import Path

FIG_RE = re.compile(r"\b(Fig\.?|Figure|图)\s*(\d+[A-Za-z]?)\b")
TAB_RE = re.compile(r"\b(Table|表)\s*(\d+[A-Za-z]?)\b")
NUM_RE = re.compile(
    r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:\s*[×x]\s*10[-−]?\d+)?"
    r"(?:\s*(?:%|mg/L|g/L|mg|kg|g|mL|L|mol/L|mmol|µmol|nm|µm|mm|cm|m|"
    r"°C|K|h|min|s|ms|kPa|MPa|Pa|V|mV|A|mA|W|kW|Hz|kHz|MHz|rpm|"
    r"mg/g|mmol/g|µmol/g|m2/g|cm3/g|eV|ppm|ppb|fold|times))?(?![\w])")
HEADING_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{2,80}|Abstract|Introduction|"
    r"Methods?|Materials and [Mm]ethods|Results(?: and [Dd]iscussion)?|"
    r"Discussion|Conclusions?|References|Acknowledg\w+|摘要|引言|方法|"
    r"结果|讨论|结论|参考文献)\s*$")


def extract_pdf(path: Path) -> str:
    try:
        r = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout
        err = r.stderr.strip()[:200]
    except OSError:
        err = "pdftotext not installed"
    # Fallbacks if poppler is absent: pypdf / PyPDF2 / PyMuPDF, if present.
    for mod in ("pypdf", "PyPDF2"):
        try:
            reader = __import__(mod).PdfReader(str(path))
            return "\f".join((pg.extract_text() or "") for pg in reader.pages)
        except Exception:
            pass
    try:
        import fitz
        with fitz.open(path) as doc:
            return "\f".join(pg.get_text() for pg in doc)
    except Exception:
        pass
    print(f"NO_TEXT_LAYER PDF extraction failed ({err}); no pypdf/PyMuPDF "
          "fallback available — route to OCR or record status=partial")
    sys.exit(2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    src = Path(a.input)
    if not src.exists():
        print(f"ERROR input not found: {src}"); return 1
    if src.suffix.lower() == ".pdf":
        raw = extract_pdf(src)
    else:
        raw = src.read_text(encoding="utf-8", errors="replace")
    pages = raw.split("\f")
    if len(pages) > 1 and not pages[-1].strip():
        pages = pages[:-1]
    text = "\n".join(pages)
    if len(re.sub(r"\s", "", text)) < 200:
        print("NO_TEXT_LAYER fewer than 200 non-space characters extracted; "
              "route to OCR or record status=partial")
        return 2
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    marked = "\n".join(f"=== PAGE {i+1} ===\n{p}" for i, p in enumerate(pages))
    (out / "source.txt").write_text(marked, encoding="utf-8")

    sections, figures, tables, numbers = [], {}, {}, []
    for pi, page in enumerate(pages, 1):
        for line in page.splitlines():
            s = line.strip()
            if HEADING_RE.match(s) and len(s) < 90:
                sections.append({"heading": s, "page": pi})
            for m in FIG_RE.finditer(line):
                key = f"Fig. {m.group(2)}"
                e = figures.setdefault(key, {"ref": key, "pages": [],
                                             "caption": ""})
                if pi not in e["pages"]:
                    e["pages"].append(pi)
                # A caption line usually starts with the label.
                if s.lower().startswith(("fig", "figure", "图")) and len(s) > len(e["caption"]):
                    e["caption"] = s[:400]
            for m in TAB_RE.finditer(line):
                key = f"Table {m.group(2)}"
                e = tables.setdefault(key, {"ref": key, "pages": [],
                                            "caption": ""})
                if pi not in e["pages"]:
                    e["pages"].append(pi)
                if s.lower().startswith(("table", "表")) and len(s) > len(e["caption"]):
                    e["caption"] = s[:400]
        for m in NUM_RE.finditer(page):
            tok = re.sub(r"\s+", " ", m.group(0)).strip()
            if re.fullmatch(r"\d{4}", tok):  # likely a year
                continue
            numbers.append({"token": tok, "page": pi})
    inv = {
        "source_file": src.name, "pages": len(pages),
        "characters": len(text),
        "sections": sections,
        "figures": sorted(figures.values(), key=lambda e: e["ref"]),
        "tables": sorted(tables.values(), key=lambda e: e["ref"]),
        "numbers": numbers,
        "unique_number_tokens": sorted({n["token"] for n in numbers}),
    }
    (out / "paper_inventory.json").write_text(
        json.dumps(inv, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK pages={len(pages)} sections={len(sections)} "
          f"figures={len(figures)} tables={len(tables)} "
          f"numbers={len(numbers)} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
