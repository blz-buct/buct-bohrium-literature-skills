#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract a presentation-ready outline (headings, points, figures, tables, numbers)
from .md / .txt / .docx / text-layer .pdf materials.

    python scripts/extract_outline.py --input /input/paper.md --out /app/work/outline.json
    python scripts/extract_outline.py --input /input --out /app/work/outline.json

Output outline.json (see resources/deck-plan-template.md for how it is consumed):

    {schema, source, kind, title, language, meta, sections[], figures[], tables[],
     citations[], stats, warnings[]}

Design rules
------------
* Everything is extracted verbatim. No sentence is rewritten here; the planner may
  only shorten at clause boundaries and keeps the full quote for evidence.
* Roles (`introduction`, `method`, `results`, ...) are inferred from headings with a
  bilingual keyword table, then corrected by document position when the paper uses
  unusual heading names.
* Extraction failure is reported in `warnings` instead of silently inventing content.
"""
import argparse
import json
import re
import sys
import zlib
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _util as U  # noqa: E402

SCHEMA = "academic-deck.outline/1.0"

W_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

ROLE_RULES = [
    ("references", r"^(references|bibliography|works cited|参考文献|引用文献)$"),
    ("appendix", r"^(appendix|supplementary|附录|补充材料)"),
    ("limitation", r"(limitation|threats? to validity|局限|不足|讨论与局限)"),
    ("conclusion", r"(conclusion|concluding|summary and conclusion|结论|总结|结语)"),
    ("discussion", r"^(discussion|讨论|分析与讨论)"),
    ("results", r"(results?|findings?|evaluation|empirical|结果|实验分析|研究发现|^实验$|实验与结果|实验及结果)"),
    ("experiment", r"(experiment|experimental setup|setup|dataset|benchmark|protocol|实验设置|数据集|评测设置)"),
    ("method", r"(method|methodology|approach|model|framework|architecture|algorithm|implementation|方法|模型|框架|算法|技术路线)"),
    ("related", r"(related work|prior work|literature review|background work|相关工作|文献综述)"),
    ("gap", r"(challenge|gap|motivation|problem statement|research question|问题|挑战|动机|研究问题)"),
    ("overview", r"(overview|contributions?|at a glance|概览|贡献)"),
    ("background", r"(introduction|background|引言|背景|绪论)"),
    ("agenda", r"^(outline|agenda|contents|目录|提纲)$"),
    ("abstract", r"^(abstract|摘要)$"),
]

FIG_CAPTION = re.compile(
    r"^\s*(?:\*\*)?\s*(figure|fig\.?|table|tab\.?|图|表)\s*([0-9]+[a-zA-Z]?)"
    r"\s*[.:：、)）]?\s*(?=\S)",
    re.I,
)
FIG_INLINE = re.compile(
    r"\b(figure|fig\.?|table|tab\.?)\s*([0-9]+[a-zA-Z]?)\b|(图|表)\s*([0-9]+[a-zA-Z]?)",
    re.I,
)
MD_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
NUM_CLAIM = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:%|％|×|x\b|ms\b|s\b|sec\b|GB\b|MB\b|TB\b|k\b|K\b|M\b|B\b|"
    r"points?\b|pp\b|times\b|fps\b|GB/s\b)",
    re.I,
)
IMPROVE_WORDS = re.compile(
    r"(improv|increase|decreas|reduc|outperform|achiev|gain|speedup|higher|lower|"
    r"提升|提高|降低|减少|优于|达到|加速)",
    re.I,
)
CITATION = re.compile(r"\[\s*\d{1,3}(?:\s*[,–-]\s*\d{1,3})*\s*\]|\([A-Z][A-Za-z.\-]+ et al\.,?\s*\d{4}\)")


# --------------------------------------------------------------------------- #
# DOCX
# --------------------------------------------------------------------------- #
def docx_text(path):
    """Extract paragraph/table text from word/document.xml (no python-docx needed)."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml")
    except Exception:
        return ""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return ""
    lines = []
    body = root.find("w:body", W_NS)
    if body is None:
        return ""
    for child in body:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            text = "".join(t.text or "" for t in child.iter("{%s}t" % W_NS["w"]))
            if text.strip():
                lines.append(text.strip())
        elif tag == "tbl":
            for row in child.iter("{%s}tr" % W_NS["w"]):
                cells = []
                for cell in row.iter("{%s}tc" % W_NS["w"]):
                    cells.append(" ".join(
                        "".join(t.text or "" for t in p.iter("{%s}t" % W_NS["w"])).strip()
                        for p in cell.iter("{%s}p" % W_NS["w"])
                    ).strip())
                cells = [c for c in cells if c]
                if cells:
                    lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def docx_blocks(path):
    """Return [{kind: 'heading'|'para'|'bullet', text, level}] for a .docx file."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml")
        root = ET.fromstring(xml)
    except Exception:
        return []
    blocks = []
    body = root.find("w:body", W_NS)
    if body is None:
        return blocks
    for child in body:
        tag = child.tag.split("}")[-1]
        if tag == "tbl":
            for row in child.iter("{%s}tr" % W_NS["w"]):
                cells = []
                for cell in row.iter("{%s}tc" % W_NS["w"]):
                    txt = " ".join("".join(t.text or "" for t in p.iter("{%s}t" % W_NS["w"])).strip()
                                   for p in cell.iter("{%s}p" % W_NS["w"])).strip()
                    if txt:
                        cells.append(txt)
                if cells:
                    blocks.append({"kind": "para", "text": " | ".join(cells), "level": 0})
            continue
        if tag != "p":
            continue
        text = "".join(t.text or "" for t in child.iter("{%s}t" % W_NS["w"])).strip()
        if not text:
            continue
        ppr = child.find("w:pPr", W_NS)
        level, is_heading, is_bullet = 0, False, False
        if ppr is not None:
            style = ppr.find("w:pStyle", W_NS)
            style_val = (style.get("{%s}val" % W_NS["w"]) if style is not None else "") or ""
            m = re.search(r"(?:heading|标题)\s*([1-6])", style_val, re.I)
            if m:
                level, is_heading = int(m.group(1)), True
            elif style_val.lower() in ("title", "subtitle", "标题"):
                level, is_heading = 1, True
            lvl = ppr.find("w:outlineLvl", W_NS)
            if lvl is not None:
                try:
                    level, is_heading = int(lvl.get("{%s}val" % W_NS["w"])) + 1, True
                except Exception:
                    pass
            num = ppr.find("w:numPr", W_NS)
            if num is not None:
                is_bullet = True
        blocks.append({"kind": "heading" if is_heading else ("bullet" if is_bullet else "para"),
                       "text": text, "level": max(1, min(6, level))})
    return blocks


# --------------------------------------------------------------------------- #
# PDF (text layer only)
# --------------------------------------------------------------------------- #
def _pdf_unescape(raw):
    out = bytearray()
    i = 0
    while i < len(raw):
        c = raw[i:i + 1]
        if c == b"\\" and i + 1 < len(raw):
            n = raw[i + 1:i + 2]
            mapping = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f",
                       b"(": b"(", b")": b")", b"\\": b"\\"}
            if n in mapping:
                out += mapping[n]
                i += 2
                continue
            m = re.match(rb"[0-7]{1,3}", raw[i + 1:i + 4])
            if m:
                out.append(int(m.group(0), 8) & 0xFF)
                i += 1 + len(m.group(0))
                continue
            i += 2
            continue
        out += c
        i += 1
    return bytes(out)


def _decode_pdf_string(raw):
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            txt = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        txt = raw.decode("latin-1", errors="replace")
    # UTF-16BE BOM inside a PDF string literal
    if txt.startswith("\xfe\xff"):
        try:
            return txt[2:].encode("latin-1").decode("utf-16-be", errors="replace")
        except Exception:
            pass
    return txt


def pdf_text(path):
    """Extract visible text from a PDF with a text layer.

    Supports FlateDecode content streams and simple (not CID/Identity-H) font
    encodings. Scanned PDFs, custom-encoded CJK fonts and encrypted files will
    yield little or no text - callers must surface that as a limitation.
    """
    try:
        data = Path(path).read_bytes()
    except Exception:
        return ""
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = m.group(1)
        try:
            dec = zlib.decompress(raw)
        except Exception:
            dec = raw
        if b"BT" not in dec:
            continue
        for block in re.findall(rb"BT(.*?)ET", dec, re.S):
            line = []
            for tok in re.finditer(rb"\[(.*?)\]\s*TJ|\((?:[^()\\]|\\.)*\)\s*Tj|T\*|\bTd\b|\bTD\b|\bTm\b", block, re.S):
                text = tok.group(0)
                if text.startswith(b"["):
                    inner = tok.group(1)
                    parts = re.findall(rb"\((?:[^()\\]|\\.)*\)", inner, re.S)
                    line.append("".join(_decode_pdf_string(_pdf_unescape(p[1:-1])) for p in parts))
                elif text.startswith(b"("):
                    body = text[:text.rfind(b")")] if b")" in text else text
                    line.append(_decode_pdf_string(_pdf_unescape(body[1:])))
                else:
                    if line:
                        chunks.append("".join(line))
                        line = []
            if line:
                chunks.append("".join(line))
    text = "\n".join(c.strip() for c in chunks if c.strip())
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text


# --------------------------------------------------------------------------- #
# Markdown / plain text parsing
# --------------------------------------------------------------------------- #
def md_tables_to_bullets(text):
    """Turn Markdown pipe tables into readable comparison bullets.

    A slide is not a spreadsheet: ``| 引用一致率 | 96% | 92% |`` becomes
    ``引用一致率 — 人工基线 96%；本文流程 92%``. The header row supplies the row
    labels, the separator line is dropped, and non-table lines pass through
    untouched so captions and surrounding prose keep their place.
    """
    lines = text.splitlines()
    out = []
    i = 0
    while i < len(lines):
        if re.match(r"^\s*\|.*\|\s*$", lines[i]):
            rows = []
            while i < len(lines) and re.match(r"^\s*\|.*\|\s*$", lines[i]):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                rows.append(cells)
                i += 1
            parsed = [r for r in rows
                      if not all(re.match(r"^:?-{2,}:?$", c) for c in r if c)]
            if len(parsed) >= 2:
                head = parsed[0]
                for row in parsed[1:]:
                    label = row[0] if row else ""
                    pairs = []
                    for j in range(1, min(len(head), len(row))):
                        if row[j]:
                            pairs.append("%s %s" % (head[j], row[j]))
                    if label:
                        out.append("- " + (("%s — %s" % (label, "；".join(pairs)))
                                           if pairs else label))
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def blocks_from_markdown(text):
    """Turn md/txt into [{kind, text, level, line}] blocks with headings + bullets."""
    blocks = []
    lines = text.splitlines()
    for i, raw in enumerate(lines, 1):
        line = raw.rstrip()
        if not line.strip():
            continue
        if re.match(r"^\s*```", line):
            continue
        m = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
        if m:
            blocks.append({"kind": "heading", "text": m.group(2).strip(),
                           "level": len(m.group(1)), "line": i})
            continue
        if re.match(r"^\s*(?:[-*+]|\d+[.)])\s+\S", line):
            txt = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line).strip()
            blocks.append({"kind": "bullet", "text": txt, "level": 1, "line": i})
            continue
        if re.match(r"^\s*\|.*\|\s*$", line):
            blocks.append({"kind": "para", "text": line.strip(), "level": 0, "line": i})
            continue
        if re.match(r"^\s*(?:---+|\*\*\*+|___+)\s*$", line):
            continue
        blocks.append({"kind": "para", "text": line.strip(), "level": 0, "line": i})
    return blocks


def blocks_from_plaintext(text):
    """Heuristic heading detection for plain text / extracted PDF text.

    A heading is a short line followed by a blank line or a longer line, and either
    numbered ("2. Method", "3.1 Setup") or title-like (few words, no final period).
    """
    lines = text.splitlines()
    blocks = []
    for i, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        prev_blank = i == 1 or not lines[i - 2].strip()
        nxt = next((l.strip() for l in lines[i:] if l.strip()), "")
        numbered = re.match(r"^(\d{1,2}(?:\.\d{1,2}){0,2})[.)]?\s+(\S.{2,80})$", line)
        titleish = (len(line) <= 80 and not line.endswith((".", "。", ",", "，", ";", "；"))
                    and len(line.split()) <= 12 and prev_blank and len(nxt) > len(line))
        if numbered and len(nxt) > len(line):
            level = numbered.group(1).count(".") + 1
            blocks.append({"kind": "heading", "text": numbered.group(2).strip(),
                           "level": level, "line": i})
        elif titleish and not re.match(r"^(figure|table|fig\.|图|表)\s*\d", line, re.I):
            blocks.append({"kind": "heading", "text": line, "level": 1, "line": i})
        elif re.match(r"^\s*(?:[-*+•·]|\d+[.)])\s+\S", line):
            txt = re.sub(r"^\s*(?:[-*+•·]|\d+[.)])\s+", "", line)
            blocks.append({"kind": "bullet", "text": txt, "level": 1, "line": i})
        else:
            blocks.append({"kind": "para", "text": line, "level": 0, "line": i})
    return blocks


def role_of(heading, index, total):
    h = re.sub(r"^[\d.\s]+", "", (heading or "").strip()).lower()
    h = re.sub(r"[：:]\s*$", "", h)
    for role, pattern in ROLE_RULES:
        if re.search(pattern, h):
            return role
    # position fallback for non-standard headings
    if total <= 3:
        return ["background", "method", "conclusion"][min(index, 2)]
    if index == 0:
        return "background"
    if index >= total - 1:
        return "conclusion"
    return "content"


def extract(path, forced_title=None):
    p = Path(path)
    kind = p.suffix.lower().lstrip(".")
    warnings = []
    if kind == "docx":
        raw_blocks = docx_blocks(p)
        text = docx_text(p)
    elif kind == "pdf":
        text = pdf_text(p)
        raw_blocks = blocks_from_plaintext(text)
        if len(text.strip()) < 200:
            warnings.append("PDF text layer is empty or very short; the file may be scanned "
                            "or use custom font encodings. No data was invented to fill it.")
    else:
        text = U.read_text(p)
        if kind in ("md", "markdown"):
            text = md_tables_to_bullets(text)
            raw_blocks = blocks_from_markdown(text)
        else:
            raw_blocks = blocks_from_plaintext(text)

    title = forced_title or ""
    if not title:
        for b in raw_blocks[:6]:
            if b["kind"] == "heading":
                title = b["text"]
                break
    if not title:
        first = next((b["text"] for b in raw_blocks if b["kind"] in ("para", "bullet")), "")
        title = U.clip(first, 90) if first else p.stem

    # drop a leading title heading that is not followed by body text of its own
    blocks = list(raw_blocks)
    if blocks and blocks[0]["kind"] == "heading" and U.norm_space(blocks[0]["text"]) == U.norm_space(title):
        has_body = any(b["kind"] != "heading" for b in blocks[1:3])
        if not has_body:
            blocks = blocks[1:]

    sections = []
    current = {"id": "S0", "heading": "Preamble", "level": 0, "role": "background",
               "line": 0, "paragraphs": [], "bullets": []}
    heading_blocks = [b for b in blocks if b["kind"] == "heading"]
    for b in blocks:
        if b["kind"] == "heading":
            if current["paragraphs"] or current["bullets"] or current["level"] > 0:
                sections.append(current)
            current = {"id": "S%d" % (len(sections) + 1), "heading": b["text"],
                       "level": b.get("level", 1), "role": "content",
                       "line": b.get("line", 0), "paragraphs": [], "bullets": []}
        elif b["kind"] == "bullet":
            current["bullets"].append({"text": b["text"], "line": b.get("line", 0)})
        else:
            current["paragraphs"].append({"text": b["text"], "line": b.get("line", 0)})
    if current["paragraphs"] or current["bullets"]:
        sections.append(current)
    if not sections:
        sections = [{"id": "S1", "heading": title, "level": 1, "role": "background", "line": 0,
                     "paragraphs": [], "bullets": []}]
        warnings.append("No headings detected; the document is treated as one section.")

    total = len(sections)
    for i, s in enumerate(sections):
        if s["role"] == "content":
            s["role"] = role_of(s["heading"], i, total)
        s["sentences"] = []
        for para in s["paragraphs"]:
            for sent in U.sentences(para["text"]):
                s["sentences"].append({"text": sent, "line": para["line"]})
        for bul in s["bullets"]:
            for sent in U.sentences(bul["text"]):
                s["sentences"].append({"text": sent, "line": bul["line"], "from_bullet": True})

    # figures / tables: captions + inline references
    figures, tables = [], []
    for s in sections:
        s["figure_refs"], s["table_refs"], s["numbers"], s["citations"] = [], [], [], []
        for para in s["paragraphs"] + s["bullets"]:
            txt = para["text"]
            cap = FIG_CAPTION.match(txt)
            if cap:
                label = ("%s %s" % (cap.group(1), cap.group(2))).strip()
                entry = {"label": label, "caption": U.strip_speaker_notes_noise(txt),
                         "section": s["id"], "line": para["line"]}
                key = label.lower().replace(" ", "")
                bucket = figures if re.match(r"(figure|fig\.?|图)", cap.group(1), re.I) else tables
                if not any(x["label"].lower().replace(" ", "") == key for x in bucket):
                    bucket.append(entry)
            for m in FIG_INLINE.finditer(txt):
                label = m.group(0).strip()
                bucket = s["figure_refs"] if re.match(r"(figure|fig\.?|图)", label, re.I) else s["table_refs"]
                bucket.append({"label": label, "line": para["line"],
                               "context": U.clip(txt, 160)})
            if NUM_CLAIM.search(txt) or (IMPROVE_WORDS.search(txt) and re.search(r"\d", txt)):
                s["numbers"].append({"value": (NUM_CLAIM.search(txt).group(0).strip()
                                               if NUM_CLAIM.search(txt) else ""),
                                     "quote": U.clip(txt, 220), "line": para["line"]})
            for m in CITATION.finditer(txt):
                c = m.group(0).strip()
                if c not in s["citations"]:
                    s["citations"].append(c)

    # markdown images give real embeddable figure files
    for m in MD_IMAGE.finditer(text):
        alt, src = m.group(1).strip(), m.group(2).strip()
        if src.startswith(("http://", "https://", "data:")):
            continue
        cand = (p.parent / src).resolve()
        figures.append({"label": alt or "Figure", "caption": alt, "section": "",
                        "line": text[:m.start()].count("\n") + 1,
                        "image": str(cand) if cand.is_file() else src,
                        "image_exists": cand.is_file()})
    for fig in figures:
        if not fig.get("caption"):
            src = next((x["caption"] for x in figures if x.get("image") == fig.get("image")), "")
            fig["caption"] = src or fig["label"]

    all_text = text
    outline = {
        "schema": SCHEMA,
        "generated_at": U.now_iso(),
        "source": str(p),
        "source_name": p.name,
        "kind": kind,
        "title": U.norm_space(title),
        "language": U.detect_language(all_text),
        "meta": {
            "chars": len(all_text),
            "words": len(re.findall(r"[A-Za-z][A-Za-z'\-]+", all_text)),
            "headings": len(heading_blocks),
            "sections": len(sections),
            "figures": len(figures),
            "tables": len(tables),
            "citations": sum(len(s["citations"]) for s in sections),
        },
        "sections": sections,
        "figures": figures,
        "tables": tables,
        "citations": sorted({c for s in sections for c in s["citations"]}),
        "warnings": warnings,
    }
    return outline


def merge(outlines):
    """Merge several material outlines into one deck source (first doc wins the title)."""
    outlines = [o for o in outlines if o]
    if not outlines:
        return None
    base = dict(outlines[0])
    base["sources"] = [{"name": o["source_name"], "path": o["source"], "title": o["title"],
                        "kind": o["kind"], "meta": o["meta"], "warnings": o["warnings"]}
                       for o in outlines]
    if len(outlines) == 1:
        return base
    sections, figures, tables, citations, warnings = [], [], [], [], []
    for o in outlines:
        for s in o["sections"]:
            s = dict(s)
            s["source"] = o["source_name"]
            s["id"] = "%s-%s" % (o["source_name"], s["id"])
            sections.append(s)
        for f in o["figures"]:
            f = dict(f)
            f["source"] = o["source_name"]
            figures.append(f)
        for t in o["tables"]:
            t = dict(t)
            t["source"] = o["source_name"]
            tables.append(t)
        citations.extend(o["citations"])
        warnings.extend("%s: %s" % (o["source_name"], w) for w in o["warnings"])
    base["sections"] = sections
    base["figures"] = figures
    base["tables"] = tables
    base["citations"] = sorted(set(citations))
    base["warnings"] = warnings
    base["title"] = outlines[0]["title"]
    base["meta"] = dict(outlines[0]["meta"])
    base["meta"]["sections"] = len(sections)
    return base


def main(argv=None):
    U.setup_stdout()
    ap = argparse.ArgumentParser(description="Extract a deck outline from paper materials.")
    ap.add_argument("--input", required=True, help="material file or directory")
    ap.add_argument("--out", default="outline.json", help="output outline.json path")
    ap.add_argument("--title", default="", help="override deck title")
    a = ap.parse_args(argv)
    src = Path(a.input)
    if src.is_dir():
        mats = U.discover_materials(src)
        if not mats:
            print("[extract] no readable materials under %s" % src, file=sys.stderr)
            return 2
        outlines = [extract(m["path"]) for m in mats]
        outline = merge(outlines)
    elif src.is_file():
        outline = extract(src, forced_title=a.title)
    else:
        print("[extract] input not found: %s" % src, file=sys.stderr)
        return 2
    if a.title:
        outline["title"] = a.title
    U.write_json(a.out, outline)
    print("[extract] %s sections=%d figures=%d tables=%d warnings=%d -> %s" % (
        outline.get("source_name", src.name), len(outline["sections"]), len(outline["figures"]),
        len(outline["tables"]), len(outline["warnings"]), a.out))
    for w in outline["warnings"]:
        print("[extract] warning: %s" % w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
