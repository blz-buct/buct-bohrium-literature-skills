#!/usr/bin/env python3
"""Extract a source-grounded specification (spec.json) from the case input.

Reads /input/case.json, /input/task.md and the materials they point at, then
writes a machine-readable model of the paper: sections, paragraphs, sentences,
figures, tables, measured values, narrative cues and hard constraints.

Every later step only uses this spec. Nothing is invented here: the spec keeps
verbatim quotes plus locators so that build/check can prove traceability.

Exit codes: 0 ok/partial, 2 usage or missing input, 3 no usable source text.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
import zlib
import xml.etree.ElementTree as ET

from _common import (
    SCHEMA_VERSION, SKILL_VERSION, clamp, deep_find, die, ensure_dir,
    extract_number_tokens, file_size, fmt_locator, now_iso, norm_ws, parse_int,
    read_json, read_text, sha256_file, shorten, split_sentences, squeeze, warn,
    write_json,
)

DEFAULT_REQUIRED_FIELDS = [
    "case_id", "status", "main_result", "evidence_map", "render_record",
    "uncertainty",
]
MATERIAL_EXTS = {".md", ".markdown", ".txt", ".text", ".docx", ".pdf", ".json"}
HEADING_WORDS = (
    "abstract", "introduction", "related work", "background", "method",
    "methods", "methodology", "approach", "experiment", "experiments",
    "evaluation", "results", "discussion", "limitation", "limitations",
    "conclusion", "conclusions", "references", "acknowledg", "appendix",
    "摘要", "引言", "背景", "相关工作", "方法", "实验", "结果", "讨论",
    "局限", "结论", "参考文献", "致谢", "附录",
)
ROLE_KEYWORDS = {
    "problem": ("problem", "motivation", "introduction", "背景", "引言", "问题"),
    "approach": ("contribution", "approach", "overview", "贡献", "方法"),
    "method": ("method", "methodology", "model", "framework", "方法", "模型", "设计"),
    "setup": ("experiment", "evaluation", "setup", "dataset", "实验", "评测", "数据"),
    "results": ("result", "evaluation", "finding", "结果", "评估"),
    "limitations": ("limitation", "discussion", "threat", "局限", "讨论", "不足"),
    "conclusion": ("conclusion", "summary", "结论", "总结"),
    "future": ("future work", "open question", "未来", "展望"),
}
CUE_PROBLEM = re.compile(
    r"however|challenge|remains?|difficult|bottleneck|limitation|lack(?:s|ing)?|"
    r"problem|unsolved|gap|不足|挑战|问题|难以|瓶颈|尚未|缺乏", re.I)
CUE_APPROACH = re.compile(
    r"we (?:propose|present|introduce|develop|design|build)|this (?:paper|work)|"
    r"our (?:method|approach|framework|model)|本文|我们(?:提出|设计|构建|开发)", re.I)
CUE_RESULT = re.compile(
    r"(?:improv|reduc|outperform|achiev|increase|decreas|surpass|gain|"
    r"提升|降低|优于|达到|提高|减少)", re.I)
CUE_LIMIT = re.compile(
    r"limitation|future work|remains? (?:open|unclear)|do not|cannot|only|"
    r"局限|不足|未来|尚不|仅|无法", re.I)
CUE_SETUP = re.compile(
    r"dataset|benchmark|metric|baseline|evaluat|数据集|基准|指标|基线|评测", re.I)
CUE_FUTURE = re.compile(r"future work|next step|open question|未来工作|下一步|展望", re.I)

FIG_RE = re.compile(
    r"^\s*(?:(fig(?:ure)?\.?)|图)\s*([0-9]+[a-z]?)\s*[.:：、]?\s*(.*)$", re.I)
TAB_RE = re.compile(
    r"^\s*(?:(table)|表)\s*([0-9]+[a-z]?)\s*[.:：、]?\s*(.*)$", re.I)
REF_RE = re.compile(
    r"(?:fig(?:ure)?\.?|图)\s*([0-9]+[a-z]?)|(?:table|表)\s*([0-9]+[a-z]?)", re.I)
MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
NUMBERED_HEADING_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)[.)]?\s+(\S.{0,98})$")


# ---------------------------------------------------------------------------
# generic helpers
# ---------------------------------------------------------------------------


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="extract_spec.py",
        description="Extract sections, quotes, figures, tables and constraints "
                    "from the case input into spec.json.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--input-dir", default=None,
                   help="directory holding case.json/task.md/materials (/input in the platform)")
    p.add_argument("--case", default=None, help="case.json path (overrides --input-dir)")
    p.add_argument("--task", default=None, help="task.md path (overrides --input-dir)")
    p.add_argument("--material", action="append", default=[],
                   help="extra material file; may be repeated")
    p.add_argument("--out", default=None, help="spec.json output path")
    p.add_argument("--work-dir", default=None, help="working directory (default /app/work or ./work)")
    p.add_argument("--language", default="auto", choices=["auto", "en", "zh"],
                   help="deck language; auto detects from the source")
    p.add_argument("--audience", default=None, help="override the audience")
    p.add_argument("--duration", type=int, default=None, help="override talk length in minutes")
    p.add_argument("--min-slides", type=int, default=None, help="override minimum slide count")
    p.add_argument("--max-slides", type=int, default=None, help="override maximum slide count")
    p.add_argument("--template", default=None, help="override the .pptx template path")
    p.add_argument("--max-source-chars", type=int, default=300000,
                   help="cap the number of characters read per material")
    p.add_argument("--no-external-tools", action="store_true",
                   help="do not call pdftotext even when it is installed")
    p.add_argument("--strict", action="store_true",
                   help="exit 4 when the spec is partial (unparsed material, missing template)")
    p.add_argument("--quiet", action="store_true", help="only print the output path")
    return p.parse_args(argv)


def default_work_dir(explicit=None):
    if explicit:
        return explicit
    # "/app/work" is the container convention; on Windows it would resolve to
    # C:\app\work and silently write outside the task sandbox, so only honour
    # it on POSIX.
    if os.name != "nt" and os.path.isdir("/app/work") and os.access("/app/work", os.W_OK):
        return "/app/work"
    return "work"


def read_case(path):
    if not path or not os.path.isfile(path):
        return {}, None
    return read_json(path), path


def rel_path(path, root):
    try:
        return os.path.relpath(path, root).replace(os.sep, "/")
    except ValueError:
        return path


def line_loc(mid, start, end=None):
    return {"material_id": mid, "kind": "line", "start": start,
            "end": end if end is not None else start}


def para_loc(mid, index):
    return {"material_id": mid, "kind": "paragraph", "start": index, "end": index}


def page_loc(mid, page):
    return {"material_id": mid, "kind": "page", "start": page, "end": page}


def offset_loc(mid, start, end):
    return {"material_id": mid, "kind": "text_offset", "start": start, "end": end}


# ---------------------------------------------------------------------------
# material parsing
# ---------------------------------------------------------------------------


def strip_bullet(line):
    m = re.match(r"^\s*(?:[-*+•·]|\d+[.)]|\(\d+\))\s+(.*)$", line)
    return m.group(1).strip() if m else line.strip()


def looks_like_heading(line):
    raw = line.strip()
    if not raw or len(raw) > 110:
        return None
    low = raw.lower()
    for word in HEADING_WORDS:
        if low == word or low.startswith(word + " ") or low.startswith(word + ":") \
                or low.startswith(word + "：") or re.match(r"^%s\s+\d" % re.escape(word), low):
            if len(raw) <= 80:
                return raw
    m = NUMBERED_HEADING_RE.match(raw)
    if m and not raw.endswith(".") and len(m.group(2).split()) <= 12:
        # "1 Introduction", "2.1 Dataset"; avoid a numbered list item.
        if re.match(r"^\d+(\.\d+)*[.)]?$", m.group(1)) and m.group(1).count(".") <= 2:
            return raw
    if raw.isupper() and 3 <= len(raw) <= 60 and any(c.isalpha() for c in raw):
        return raw
    return None


def heading_level(heading):
    m = re.match(r"^\s*(\d+(?:\.\d+)*)", heading)
    if m:
        return min(3, m.group(1).count(".") + 1)
    return 1


def classify_heading(heading):
    low = (heading or "").lower()
    for role, words in ROLE_KEYWORDS.items():
        if any(w in low for w in words):
            return role
    return None


def parse_markdown(text, mid):
    lines = text.splitlines()
    sections, diags = [], []
    title = None
    cur = {"heading": None, "level": 0, "paras": [], "start": 1}
    buf, buf_start = [], None

    def flush(end_line):
        nonlocal buf, buf_start
        if not buf:
            return
        raw = "\n".join(buf).strip()
        if raw:
            is_bullet = all(re.match(r"^\s*(?:[-*+•]|\d+[.)])\s+", b) for b in buf if b.strip())
            cur["paras"].append({
                "text": norm_ws(raw) if not is_bullet else norm_ws("\n".join(
                    strip_bullet(b) for b in buf if b.strip())),
                "line_start": buf_start if buf_start is not None else end_line,
                "line_end": end_line,
                "is_bullet": is_bullet,
            })
        buf, buf_start = [], None

    def close(level=0):
        nonlocal cur
        if cur["paras"] or cur["heading"]:
            cur["id"] = "sec%03d" % (len(sections) + 1)
            cur["level"] = cur.get("level", level)
            sections.append(cur)
        cur = {"heading": None, "level": 0, "paras": [], "start": 1}

    for idx, line in enumerate(lines, start=1):
        hm = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if hm:
            flush(idx - 1)
            close()
            level, heading = len(hm.group(1)), norm_ws(hm.group(2))
            if title is None and level == 1:
                title = heading
            cur = {"heading": heading, "level": level, "paras": [], "start": idx}
            continue
        # setext headings (=== / ---) under a short line
        if idx < len(lines) and re.match(r"^\s*(=+|-{3,})\s*$", lines[idx]) and len(line.strip()) <= 90 \
                and line.strip() and not line.strip().startswith(("-", "*", "|")):
            flush(idx - 1)
            close()
            level = 1 if "=" in lines[idx] else 2
            heading = norm_ws(line)
            if title is None and level == 1:
                title = heading
            cur = {"heading": heading, "level": level, "paras": [], "start": idx}
            continue
        if not line.strip():
            flush(idx - 1)
            continue
        if re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", line):
            flush(idx - 1)
            cur["paras"].append({"text": norm_ws(strip_bullet(line)),
                                 "line_start": idx, "line_end": idx, "is_bullet": True})
            continue
        if buf_start is None:
            buf_start = idx
        buf.append(line)
        # A markdown table row is kept as one paragraph.
        if line.strip().startswith("|"):
            flush(idx)
    flush(len(lines) or 1)
    close()
    if not any(s["paras"] for s in sections):
        diags.append({"code": "empty_markdown", "severity": "error",
                      "message": "no paragraphs found in %s" % mid})
    return {"title": title, "sections": sections, "figures": [], "tables": [],
            "diagnostics": diags, "kind": "markdown"}


def parse_plain_text(text, mid, locator_factory=None, start_index=1):
    """Plain text with light heading detection (used for .txt and PDF text)."""
    lines = text.splitlines()
    sections, diags = [], []
    title = None
    cur = {"heading": None, "level": 0, "paras": [], "start": start_index}
    buf, buf_start = [], None

    def flush(end_line):
        nonlocal buf, buf_start
        if not buf:
            return
        raw = "\n".join(buf).strip()
        if raw:
            loc = locator_factory(buf_start, end_line) if locator_factory else line_loc(mid, buf_start, end_line)
            cur["paras"].append({"text": norm_ws(raw), "locator": loc,
                                 "is_bullet": False})
        buf, buf_start = [], None

    def close():
        nonlocal cur
        if cur["paras"] or cur["heading"]:
            cur["id"] = "sec%03d" % (len(sections) + 1)
            sections.append(cur)
        cur = {"heading": None, "level": 0, "paras": [], "start": start_index}

    for idx, line in enumerate(lines, start=start_index):
        if not line.strip():
            flush(idx - 1)
            continue
        heading = looks_like_heading(line)
        if heading and not buf:
            flush(idx - 1)
            close()
            if title is None and heading_level(heading) == 1:
                title = heading
            cur = {"heading": heading, "level": heading_level(heading), "paras": [], "start": idx}
            continue
        if heading and buf and len(" ".join(buf).split()) > 25:
            flush(idx - 1)
        if re.match(r"^\s*(?:[-*+•]|\d+[.)])\s+", line):
            flush(idx - 1)
            loc = locator_factory(idx, idx) if locator_factory else line_loc(mid, idx)
            cur["paras"].append({"text": norm_ws(strip_bullet(line)), "locator": loc,
                                 "is_bullet": True})
            continue
        if buf_start is None:
            buf_start = idx
        buf.append(line)
    flush(start_index + len(lines) - 1)
    close()
    return {"title": title, "sections": sections, "figures": [], "tables": [],
            "diagnostics": diags, "kind": "text"}


def parse_docx(path, mid, limit):
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    sections, diags = [], []
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile, OSError) as exc:
        return {"title": None, "sections": [], "figures": [], "tables": [],
                "diagnostics": [{"code": "docx_unreadable", "severity": "error",
                                 "message": "%s: %s" % (mid, exc)}], "kind": "docx"}
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        return {"title": None, "sections": [], "figures": [], "tables": [],
                "diagnostics": [{"code": "docx_xml_invalid", "severity": "error",
                                 "message": "%s: %s" % (mid, exc)}], "kind": "docx"}

    cur = {"heading": None, "level": 0, "paras": [], "start": 1}
    title = None
    p_index = 0
    for para in root.iter("{%s}p" % ns["w"]):
        p_index += 1
        texts = []
        for node in para.iter():
            tag = node.tag.split("}")[-1]
            if tag == "t" and node.text:
                texts.append(node.text)
            elif tag == "tab":
                texts.append("\t")
            elif tag in ("br", "cr"):
                texts.append("\n")
        raw = norm_ws("".join(texts))
        if not raw:
            continue
        style = ""
        ppr = para.find("w:pPr", ns)
        if ppr is not None:
            ps = ppr.find("w:pStyle", ns)
            if ps is not None:
                style = (ps.get("{%s}val" % ns["w"]) or "").lower()
        is_heading = style.startswith("heading") or style in ("title", "subtitle") \
            or bool(looks_like_heading(raw))
        if is_heading and len(raw) <= 120:
            if cur["paras"] or cur["heading"]:
                cur["id"] = "sec%03d" % (len(sections) + 1)
                sections.append(cur)
            level = 1
            m = re.search(r"(\d+)", style)
            if m:
                level = clamp(int(m.group(1)), 1, 3)
            elif style == "title":
                level = 1
                if title is None:
                    title = raw
            cur = {"heading": raw, "level": level, "paras": [], "start": p_index}
            if title is None and level == 1:
                title = raw
            continue
        cur["paras"].append({"text": raw, "locator": para_loc(mid, p_index),
                             "is_bullet": False})
    if cur["paras"] or cur["heading"]:
        cur["id"] = "sec%03d" % (len(sections) + 1)
        sections.append(cur)
    if not any(s["paras"] for s in sections):
        diags.append({"code": "docx_no_text", "severity": "error",
                      "message": "no text paragraphs found in %s" % mid})
    return {"title": title, "sections": sections, "figures": [], "tables": [],
            "diagnostics": diags, "kind": "docx"}


def _pdf_strings(data):
    out = []
    for m in re.finditer(rb"\((?:[^()\\]|\\.)*\)", data):
        raw = m.group(0)[1:-1]
        raw = raw.replace(b"\\(", b"(").replace(b"\\)", b")").replace(b"\\\\", b"\\")
        raw = re.sub(rb"\\[nrt]", b" ", raw)
        raw = re.sub(rb"\\[0-7]{1,3}", b" ", raw)
        try:
            out.append(raw.decode("utf-8", errors="replace"))
        except Exception:
            out.append(raw.decode("latin-1", errors="replace"))
    return out


def extract_pdf_heuristic(path, max_chars):
    with open(path, "rb") as fh:
        raw = fh.read(max_chars * 4)
    if b"/Encrypt" in raw[:200000]:
        return "", {"code": "pdf_encrypted", "severity": "error",
                    "message": "PDF is encrypted; text extraction is not possible"}
    chunks = []
    total = 0
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
        data = m.group(1).strip(b"\r\n")
        decoded = None
        for wbits in (15, -15):
            try:
                decoded = zlib.decompress(data, wbits)
                break
            except zlib.error:
                continue
        if decoded is None:
            decoded = data
        if b"BT" not in decoded and b"Tj" not in decoded and b"TJ" not in decoded:
            continue
        text = " ".join(_pdf_strings(decoded))
        if text.strip():
            chunks.append(text)
            total += len(text)
            if total >= max_chars:
                break
    return "\n".join(chunks), None


def extract_pdf_via_tool(path):
    tool = shutil.which("pdftotext")
    if not tool:
        return None
    try:
        proc = subprocess.run([tool, "-layout", "-enc", "UTF-8", path, "-"],
                              capture_output=True, timeout=90)
        if proc.returncode == 0:
            return proc.stdout.decode("utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def parse_pdf(path, mid, limit, allow_tool=True):
    diags = []
    text, tool_used = None, None
    if allow_tool:
        text = extract_pdf_via_tool(path)
        if text:
            tool_used = "pdftotext"
    if not text:
        text, err = extract_pdf_heuristic(path, limit)
        tool_used = "internal_zlib_heuristic"
        if err:
            diags.append(err)
    if not text or len(text.strip()) < 80:
        diags.append({"code": "pdf_text_layer_unavailable", "severity": "error",
                      "message": "no usable text layer in %s; OCR is not available" % mid})
        return {"title": None, "sections": [], "figures": [], "tables": [],
                "diagnostics": diags, "kind": "pdf", "text_tool": tool_used}
    pages = text.split("\f")
    sections = []
    for page_no, page in enumerate(pages, start=1):
        if not page.strip():
            continue
        parsed = parse_plain_text(
            page, mid, locator_factory=lambda s, e, p=page_no: page_loc(mid, p),
            start_index=page_no)
        for sec in parsed["sections"]:
            sec["section_page"] = page_no
            sections.append(sec)
        if parsed.get("title") and not sections[0].get("heading"):
            pass
    # Re-id sections globally and keep page locators.
    for i, sec in enumerate(sections, start=1):
        sec["id"] = "sec%03d" % i
    title = None
    if sections and sections[0].get("heading"):
        title = sections[0]["heading"]
    diags.append({"code": "pdf_text_heuristic", "severity": "warning",
                  "message": "PDF text extracted with %s; verify quotes before trusting layout"
                             % tool_used})
    return {"title": title, "sections": sections, "figures": [], "tables": [],
            "diagnostics": diags, "kind": "pdf", "text_tool": tool_used}


def parse_json_material(path, mid):
    data = read_json(path, default=None)
    texts = []
    title = None
    if isinstance(data, dict):
        title = data.get("title") or data.get("name")
        for key in ("abstract", "text", "content", "body", "markdown", "full_text"):
            if isinstance(data.get(key), str):
                texts.append(data[key])
        if not texts:
            texts.append("")
    elif isinstance(data, str):
        texts = [data]
    text = "\n\n".join(t for t in texts if t)
    parsed = parse_markdown(text, mid)
    parsed["title"] = title or parsed.get("title")
    return parsed


# ---------------------------------------------------------------------------
# source model assembly
# ---------------------------------------------------------------------------


def resolve_material_paths(case, input_dir, extra):
    paths = []
    root = input_dir or (os.path.dirname(os.path.abspath(case.get("__path__", "."))) if case else ".")
    mats = case.get("materials") or case.get("source_files") or case.get("files") or []
    if isinstance(mats, str):
        mats = [mats]
    for item in mats:
        if isinstance(item, str):
            paths.append({"path": item, "id": None, "kind": None})
        elif isinstance(item, dict):
            p = item.get("path") or item.get("file") or item.get("source")
            if p:
                paths.append({"path": p, "id": item.get("id") or item.get("name"),
                              "kind": item.get("kind") or item.get("type")})
    for p in extra:
        paths.append({"path": p, "id": None, "kind": None})
    resolved = []
    for entry in paths:
        raw = entry["path"]
        candidates = [raw] if os.path.isabs(raw) else [
            os.path.join(root, raw), os.path.join(input_dir or ".", raw), raw,
        ]
        found = next((c for c in candidates if os.path.isfile(c)), None)
        if not found:
            resolved.append({"path": raw, "resolved": None, "id": entry.get("id"),
                             "kind": entry.get("kind")})
            continue
        resolved.append({"path": found, "resolved": found, "id": entry.get("id"),
                         "kind": entry.get("kind")})
    return resolved


def discover_materials(input_dir, resolved, skip_paths):
    seen = {os.path.abspath(x["resolved"]) for x in resolved if x.get("resolved")}
    found = []
    if input_dir and os.path.isdir(input_dir):
        for name in sorted(os.listdir(input_dir)):
            path = os.path.join(input_dir, name)
            if not os.path.isfile(path):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in MATERIAL_EXTS or ext == ".json":
                continue
            if os.path.abspath(path) in seen or os.path.abspath(path) in skip_paths:
                continue
            found.append({"path": path, "resolved": path, "id": None, "kind": None})
    return found


def material_kind(path, declared):
    ext = os.path.splitext(path)[1].lower()
    if declared:
        return str(declared).lower()
    return {".md": "markdown", ".markdown": "markdown", ".txt": "text",
            ".docx": "docx", ".pdf": "pdf", ".json": "json"}.get(ext, "text")


def build_source(materials, lang, input_dir, max_chars, allow_tool):
    sections, figures, tables, diagnostics, material_records = [], [], [], [], []
    seen_ids = set()

    for index, mat in enumerate(materials, start=1):
        mid = (mat.get("id") or "").strip() or "m%02d" % index
        base = re.sub(r"[^A-Za-z0-9_-]+", "-", mid).strip("-") or "m%02d" % index
        while mid in seen_ids:
            mid += "_"
        seen_ids.add(mid)
        path = mat.get("resolved")
        declared = mat.get("kind")
        rec = {"id": mid, "path": rel_path(mat.get("path", ""), input_dir) if input_dir else mat.get("path"),
               "kind": material_kind(path or "", declared), "bytes": file_size(path) if path else -1,
               "sha256": sha256_file(path) if path else None, "parse_status": "missing",
               "diagnostics": []}
        if not path:
            rec["parse_status"] = "missing"
            rec["diagnostics"].append({"code": "material_missing", "severity": "error",
                                       "message": "material not found: %s" % mat.get("path")})
            diagnostics.extend(rec["diagnostics"])
            material_records.append(rec)
            continue
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext in (".md", ".markdown"):
                parsed = parse_markdown(read_text(path, max_chars * 2)[:max_chars], mid)
            elif ext in (".txt", ".text"):
                parsed = parse_plain_text(read_text(path, max_chars * 2)[:max_chars], mid)
            elif ext == ".docx":
                parsed = parse_docx(path, mid, max_chars)
            elif ext == ".pdf":
                parsed = parse_pdf(path, mid, max_chars, allow_tool=allow_tool)
            elif ext == ".json":
                parsed = parse_json_material(path, mid)
            else:
                parsed = {"title": None, "sections": [], "figures": [], "tables": [],
                          "diagnostics": [{"code": "material_unsupported", "severity": "warning",
                                           "message": "unsupported material type: %s" % ext}]}
        except (OSError, ValueError, UnicodeError) as exc:
            parsed = {"title": None, "sections": [], "figures": [], "tables": [],
                      "diagnostics": [{"code": "material_unreadable", "severity": "error",
                                       "message": "%s" % exc}]}
        rec["diagnostics"] = parsed.get("diagnostics", [])
        rec["text_tool"] = parsed.get("text_tool")
        diagnostics.extend(rec["diagnostics"])
        has_text = any(sec.get("paras") for sec in parsed.get("sections", []))
        rec["parse_status"] = "parsed" if has_text else "empty"
        if rec["text_tool"]:
            rec["parse_method"] = rec["text_tool"]
        elif ext in (".docx", ".pdf"):
            rec["parse_method"] = "stdlib"
        material_records.append(rec)

        for sec in parsed.get("sections", []):
            sec["material_id"] = mid
            sec.setdefault("locator", line_loc(mid, sec.get("start", 1),
                                               max([p.get("line_end", 0) for p in sec["paras"]] or
                                                   [sec.get("start", 1)])))
            sec["heading"] = norm_ws(sec.get("heading") or "")
            sec["level"] = int(sec.get("level") or 1)
            sec["id"] = "sec%03d" % (len(sections) + 1)
            sec["paragraphs"] = []
            for p_idx, para in enumerate(sec.pop("paras", []), start=1):
                if not para.get("text"):
                    continue
                ploc = para.get("locator") or line_loc(mid, para.get("line_start", 0),
                                                       para.get("line_end", 0))
                p = {"id": "p%04d" % (sum(len(s["paragraphs"]) for s in sections) + p_idx),
                     "text": norm_ws(para["text"]),
                     "locator": ploc,
                     "locator_text": fmt_locator(ploc),
                     "is_bullet": bool(para.get("is_bullet"))}
                sec["paragraphs"].append(p)
            sec["locator_text"] = fmt_locator(sec["locator"])
            sec["role"] = classify_heading(sec["heading"])
            sections.append(sec)

        # figures / tables declared by the material (none yet) plus captions found later
        for fig in parsed.get("figures", []) or []:
            fig["material_id"] = mid
            figures.append(fig)
        for tab in parsed.get("tables", []) or []:
            tab["material_id"] = mid
            tables.append(tab)

    return sections, figures, tables, diagnostics, material_records


def attach_sentences(sections):
    sentences = []
    for sec in sections:
        for para in sec["paragraphs"]:
            para["sentences"] = []
            for text in split_sentences(para["text"]):
                if len(text) < 3:
                    continue
                sid = "sent%04d" % (len(sentences) + 1)
                sent = {"id": sid, "text": text, "paragraph_id": para["id"],
                        "section_id": sec["id"], "section_heading": sec["heading"],
                        "locator": para["locator"], "locator_text": para.get("locator_text", ""),
                        "refs": [normalize_ref(m.group(0)) for m in REF_RE.finditer(text)]}
                para["sentences"].append(sent)
                sentences.append(sent)
    return sentences


def normalize_ref(raw):
    m = REF_RE.search(raw)
    if not m:
        return norm_ws(raw)
    if m.group(1):
        return "Figure %s" % m.group(1)
    return "Table %s" % m.group(2)


def detect_captions(sections, material_records, input_dir):
    figures, tables, diagnostics = [], [], []
    for sec in sections:
        for para in sec["paragraphs"]:
            text = para["text"]
            fm = FIG_RE.match(text)
            tm = TAB_RE.match(text)
            if fm:
                label = "Figure %s" % fm.group(2)
                figures.append({
                    "id": "fig%03d" % (len(figures) + 1), "label": label,
                    "caption": norm_ws(fm.group(3)) or label,
                    "source_id": para["id"], "locator": para["locator"],
                    "locator_text": para["locator_text"], "section_id": sec["id"],
                    "image_path": None,
                })
            elif tm:
                label = "Table %s" % tm.group(2)
                tables.append({
                    "id": "tab%03d" % (len(tables) + 1), "label": label,
                    "caption": norm_ws(tm.group(3)) or label,
                    "source_id": para["id"], "locator": para["locator"],
                    "locator_text": para["locator_text"], "section_id": sec["id"],
                    "table_text": text[:2000],
                })
            for m in MD_IMG_RE.finditer(text):
                alt, rel = norm_ws(m.group(1)), m.group(2)
                mat = next((r for r in material_records if r["id"] == sec["material_id"]), None)
                base_dir = input_dir or ""
                if mat and mat.get("path"):
                    base_dir = os.path.dirname(os.path.join(input_dir or "", mat["path"]))
                candidate = rel if os.path.isabs(rel) else os.path.join(base_dir, rel)
                image_path = candidate if os.path.isfile(candidate) else None
                fig = next((f for f in figures if f["source_id"] == para["id"]), None)
                if fig is None:
                    figures.append({
                        "id": "fig%03d" % (len(figures) + 1),
                        "label": "Figure %d" % (len(figures) + 1), "caption": alt or "figure",
                        "source_id": para["id"], "locator": para["locator"],
                        "locator_text": para["locator_text"], "section_id": sec["id"],
                        "image_path": image_path,
                    })
                elif image_path:
                    fig["image_path"] = image_path
                if not image_path:
                    diagnostics.append({"code": "figure_image_missing", "severity": "warning",
                                        "message": "image referenced but not found: %s" % rel})
    return figures, tables, diagnostics


def collect_numbers(sentences):
    numbers, seen = [], set()
    for sent in sentences:
        for tok in extract_number_tokens(sent["text"]):
            key = (tok["canonical"], sent["id"])
            if key in seen:
                continue
            seen.add(key)
            numbers.append({
                "canonical": tok["canonical"], "raw": tok["raw"],
                "value": tok["value"], "unit": tok["unit"],
                "context": sent["text"], "sentence_id": sent["id"],
                "locator": sent["locator"], "locator_text": sent["locator_text"],
                "section_id": sent["section_id"],
            })
    return numbers


def add_unique(target, seen, sent, extra=None):
    key = squeeze(sent["text"])[:180]
    if not key or key in seen:
        return False
    seen.add(key)
    item = {"sentence_id": sent["id"], "text": sent["text"],
            "locator": sent["locator"], "locator_text": sent["locator_text"],
            "section_id": sent["section_id"], "section_heading": sent["section_heading"],
            "refs": sent["refs"]}
    if extra:
        item.update(extra)
    target.append(item)
    return True


def build_narrative(sections, sentences, numbers):
    by_role, seen = {}, {}
    for role in ("problem", "approach", "method", "setup", "results",
                 "limitations", "conclusion", "future"):
        by_role[role] = []
        seen[role] = set()
    nums_by_sent = {}
    for n in numbers:
        nums_by_sent.setdefault(n["sentence_id"], []).append(n)

    for sec in sections:
        role = sec["role"]
        for para in sec["paragraphs"]:
            for sent in para["sentences"]:
                text = sent["text"]
                if role in by_role:
                    add_unique(by_role[role], seen[role], sent)
                if role in (None, "problem") and CUE_PROBLEM.search(text):
                    add_unique(by_role["problem"], seen["problem"], sent)
                if CUE_APPROACH.search(text):
                    add_unique(by_role["approach"], seen["approach"], sent)
                if role in ("results", "setup") and CUE_RESULT.search(text):
                    add_unique(by_role["results"], seen["results"], sent)
                if CUE_LIMIT.search(text):
                    add_unique(by_role["limitations"], seen["limitations"], sent)
                if CUE_SETUP.search(text):
                    add_unique(by_role["setup"], seen["setup"], sent)
                if CUE_FUTURE.search(text):
                    add_unique(by_role["future"], seen["future"], sent)
    # Numeric sentences first in results.
    by_role["results"].sort(key=lambda item: 0 if nums_by_sent.get(item["sentence_id"]) else 1)
    # Fallbacks keep the narrative complete enough for a short talk.
    abstract_sents = [s for sec in sections if re.search(r"abstract|摘要", sec["heading"], re.I)
                      for p in sec["paragraphs"] for s in p["sentences"]]
    if not by_role["problem"]:
        pool = abstract_sents or sentences[:8]
        for sent in pool[:3]:
            add_unique(by_role["problem"], seen["problem"], sent)
    if not by_role["approach"]:
        pool = abstract_sents or sentences[:12]
        for sent in pool:
            if CUE_APPROACH.search(sent["text"]):
                add_unique(by_role["approach"], seen["approach"], sent)
    if not by_role["conclusion"]:
        pool = [s for sec in sections if sec["role"] == "conclusion"
                for p in sec["paragraphs"] for s in p["sentences"]]
        if not pool:
            pool = sentences[-6:]
        for sent in pool[-4:]:
            add_unique(by_role["conclusion"], seen["conclusion"], sent)
    if not by_role["limitations"]:
        for sent in sentences:
            if re.search(r"however|but|only|cannot|assum|局限|不足|仅|无法", sent["text"], re.I):
                add_unique(by_role["limitations"], seen["limitations"], sent)
    if not by_role["method"]:
        for sent in sentences:
            if re.search(r"\b(?:we|our)\b|方法|模型|框架", sent["text"], re.I):
                add_unique(by_role["method"], seen["method"], sent)
    for role in by_role:
        by_role[role] = by_role[role][:14]
    return by_role


def detect_language(texts, explicit="auto"):
    if explicit in ("en", "zh"):
        return explicit
    sample = " ".join(texts)[:8000]
    cjk = sum(1 for c in sample if "\u4e00" <= c <= "\u9fff")
    letters = sum(1 for c in sample if c.isalpha())
    return "zh" if letters and cjk / max(1, letters) > 0.18 else "en"


def parse_slide_range(case, task_text, overrides):
    prov = {}
    min_s = max_s = None
    raw = deep_find(case, ["slide_count", "slides", "num_slides", "page_count", "pages"])
    if isinstance(raw, dict):
        min_s = parse_int(raw.get("min"))
        max_s = parse_int(raw.get("max"))
        target = parse_int(raw.get("target"))
        if min_s is None and target:
            min_s = target
        if max_s is None and target:
            max_s = target
        if min_s is not None:
            prov["min"] = "case.json"
        if max_s is not None:
            prov["max"] = "case.json"
    elif isinstance(raw, (int, str)):
        min_s = max_s = parse_int(raw)
        if min_s:
            prov["min"] = prov["max"] = "case.json"
    elif isinstance(raw, list) and len(raw) == 2:
        min_s, max_s = parse_int(raw[0]), parse_int(raw[1])
        prov["min"] = prov["max"] = "case.json:range"
    if not min_s and not max_s:
        for key in ("min_slides", "min_pages"):
            val = deep_find(case, [key])
            if val:
                min_s = parse_int(val)
                prov["min"] = "case.json:" + key
        for key in ("max_slides", "max_pages"):
            val = deep_find(case, [key])
            if val:
                max_s = parse_int(val)
                prov["max"] = "case.json:" + key
    if not min_s and not max_s and task_text:
        m = re.search(r"(\d{1,2})\s*(?:[-–~至到]\s*(\d{1,2}))?\s*(?:页|张|slides?|pages?)",
                      task_text, re.I)
        if m:
            min_s = int(m.group(1))
            max_s = int(m.group(2)) if m.group(2) else int(m.group(1))
            prov["min"] = prov["max"] = "task.md:regex"
    if overrides.get("min_slides") is not None:
        min_s = overrides["min_slides"]
        prov["min"] = "cli"
    if overrides.get("max_slides") is not None:
        max_s = overrides["max_slides"]
        prov["max"] = "cli"
    if min_s is None and max_s is None:
        min_s, max_s = 5, 12
        prov["min"] = prov["max"] = "default"
    min_s = clamp(min_s or max_s or 5, 1, 60)
    max_s = clamp(max_s or min_s, min_s, 60)
    return {"min": min_s, "max": max_s, "target": clamp(round((min_s + max_s) / 2), min_s, max_s),
            "_provenance": prov}


def parse_constraints(case, task_text, args):
    constraints = {}
    prov = {}
    lang_case = deep_find(case, ["language", "lang", "locale"])
    constraints["language"] = detect_language([task_text or ""], args.language if args.language != "auto"
                                              else (lang_case if lang_case in ("en", "zh") else "auto"))
    prov["language"] = "cli" if args.language != "auto" else ("case.json" if lang_case else "auto")
    constraints["audience"] = (args.audience or deep_find(
        case, ["audience", "target_audience", "target"]) or "academic peers")
    if not args.audience and not deep_find(case, ["audience", "target_audience", "target"]):
        m = re.search(r"(?:audience|面向|听众)[:：]?\s*([^\n。;；]{2,60})", task_text or "", re.I)
        if m:
            constraints["audience"] = m.group(1).strip()
            prov["audience"] = "task.md:regex"
    duration = args.duration or parse_int(deep_find(
        case, ["duration_minutes", "duration", "minutes", "talk_minutes"]))
    if not duration and task_text:
        m = re.search(r"(\d{1,3})\s*(?:分钟|minutes?|min\b)", task_text, re.I)
        if m:
            duration = int(m.group(1))
            prov["duration_minutes"] = "task.md:regex"
    constraints["duration_minutes"] = clamp(duration or 10, 1, 240)
    if "duration_minutes" not in prov:
        prov["duration_minutes"] = "cli" if args.duration else "default"

    slide_count = parse_slide_range(case, task_text, {
        "min_slides": args.min_slides, "max_slides": args.max_slides})
    constraints["slide_count"] = {k: v for k, v in slide_count.items() if k != "_provenance"}
    prov["slide_count"] = slide_count["_provenance"]

    constraints["max_bullets"] = clamp(parse_int(deep_find(
        case, ["max_bullets", "bullets_per_slide"])) or 4, 2, 6)
    constraints["max_chars_per_bullet"] = clamp(parse_int(deep_find(
        case, ["max_chars_per_bullet", "bullet_chars"])) or 110, 40, 220)
    constraints["require_notes"] = True
    constraints["require_evidence"] = True
    constraints["budget"] = {"model_requests": 64, "seconds": 900,
                             "tokens_per_response": 16384}

    template = args.template or deep_find(
        case, ["template", "template_path", "deck_template", "master"])
    if isinstance(template, dict):
        template = template.get("path") or template.get("file")
    constraints["template"] = {"path": template or None, "exists": bool(template and os.path.isfile(template)),
                               "name": os.path.basename(template) if template else "builtin-academic-16x9"}
    if template and not os.path.isfile(template):
        prov["template"] = "case.json (missing on disk)"

    contract = case.get("output_contract") or {}
    required = contract.get("required_fields") if isinstance(contract, dict) else None
    if not required:
        required = deep_find(case, ["required_fields", "fields"])
    names = []
    if isinstance(required, list):
        for item in required:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                names.append(item.get("name") or item.get("field") or item.get("key"))
    names = [n for n in names if n]
    constraints["output_contract"] = {
        "required_fields": names or list(DEFAULT_REQUIRED_FIELDS),
        "declared_in_case": bool(names),
    }
    constraints["_provenance"] = prov
    return constraints


def build_case_meta(case, case_path, input_dir):
    case_id = str(deep_find(case, ["case_id", "id", "task_id", "slug"]) or
                  (os.path.splitext(os.path.basename(case_path))[0] if case_path else "case"))
    case_id = re.sub(r"[^A-Za-z0-9._-]+", "-", case_id)[:80]
    return case_id


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main(argv=None):
    args = parse_args(argv)
    case_path = args.case
    task_path = args.task
    input_dir = args.input_dir
    if input_dir:
        case_path = case_path or os.path.join(input_dir, "case.json")
        task_path = task_path or os.path.join(input_dir, "task.md")
    elif not case_path and not args.material:
        candidate = "/input"
        if os.path.isdir(candidate):
            input_dir = candidate
            case_path = os.path.join(input_dir, "case.json")
            task_path = os.path.join(input_dir, "task.md")
        else:
            die("no input given; pass --input-dir, --case or --material")
    if not input_dir and case_path:
        input_dir = os.path.dirname(os.path.abspath(case_path))
    work_dir = default_work_dir(args.work_dir)
    out_path = args.out or os.path.join(work_dir, "spec.json")
    ensure_dir(os.path.dirname(os.path.abspath(out_path)))

    case, case_path = read_case(case_path)
    task_text = read_text(task_path, 100000) if task_path and os.path.isfile(task_path) else ""
    diagnostics = []
    if case_path is None:
        diagnostics.append({"code": "case_json_missing", "severity": "warning",
                            "message": "case.json not found; using defaults and discovered materials"})
    elif not case:
        diagnostics.append({"code": "case_json_unreadable", "severity": "warning",
                            "message": "case.json could not be parsed"})
    if not task_text:
        diagnostics.append({"code": "task_md_missing", "severity": "warning",
                            "message": "task.md not found; constraints come from case.json/defaults"})

    resolved = resolve_material_paths(case, input_dir, args.material)
    skip = {os.path.abspath(p) for p in (case_path, task_path) if p}
    resolved += discover_materials(input_dir, resolved, skip)
    if not resolved:
        diagnostics.append({"code": "no_materials", "severity": "error",
                            "message": "no material files found next to case.json/task.md"})
        empty_spec = {
            "schema_version": SCHEMA_VERSION, "skill_version": SKILL_VERSION,
            "generated_at": now_iso(), "status": "failed",
            "case": {"case_id": build_case_meta(case, case_path, input_dir),
                     "materials": [], "output_contract": {"required_fields": list(DEFAULT_REQUIRED_FIELDS)}},
            "constraints": {"output_contract": {"required_fields": list(DEFAULT_REQUIRED_FIELDS)}},
            "source": {"title": None, "sections": [], "sentences": [], "figures": [],
                       "tables": [], "numbers": []},
            "narrative": {}, "diagnostics": diagnostics, "stats": {},
        }
        write_json(out_path, empty_spec)
        print("wrote %s (status=failed)" % out_path)
        raise SystemExit(3)

    constraints = parse_constraints(case, task_text, args)
    sections, figures, tables, parse_diags, material_records = build_source(
        resolved, constraints["language"], input_dir, args.max_source_chars,
        allow_tool=not args.no_external_tools)
    diagnostics.extend(parse_diags)
    sentences = attach_sentences(sections)

    # Resolve figure/table ids after global sections exist; keep only referenced captions.
    cap_figures, cap_tables, cap_diags = detect_captions(sections, material_records, input_dir)
    diagnostics.extend(cap_diags)
    # Merge caption entries with any declared ones while keeping one id per paragraph.
    figures = cap_figures
    tables = cap_tables
    for fig in figures:
        fig["kind"] = "figure"
    for tab in tables:
        tab["kind"] = "table"

    # Attach figure/table ids to sentences that mention them.
    fig_by_label = {f["label"].lower(): f for f in figures}
    tab_by_label = {t["label"].lower(): t for t in tables}
    for sent in sentences:
        sent["evidence_ids"] = []
        for ref in sent["refs"]:
            low = ref.lower()
            if low in fig_by_label:
                sent["evidence_ids"].append(fig_by_label[low]["id"])
            elif low in tab_by_label:
                sent["evidence_ids"].append(tab_by_label[low]["id"])

    numbers = collect_numbers(sentences)
    narrative = build_narrative(sections, sentences, numbers)

    title = None
    for sec in sections:
        if sec["heading"] and sec["level"] == 1:
            title = sec["heading"]
            break
    if not title:
        title = (case.get("title") if isinstance(case, dict) else None) or \
            next((m["path"] for m in material_records if m.get("parse_status") == "parsed"), "Untitled")
        if title and title.endswith((".md", ".txt", ".pdf", ".docx")):
            title = os.path.splitext(os.path.basename(title))[0]
    abstract_text = ""
    for sec in sections:
        if re.search(r"abstract|摘要", sec["heading"] or "", re.I):
            abstract_text = " ".join(p["text"] for p in sec["paragraphs"])
            break
    if not abstract_text:
        first = next((sec for sec in sections if sec["paragraphs"]), None)
        if first:
            abstract_text = " ".join(p["text"] for p in first["paragraphs"][:2])

    parse_failures = [m for m in material_records if m["parse_status"] != "parsed"]
    if parse_failures:
        for m in parse_failures:
            if m["parse_status"] == "missing":
                continue
    if constraints["template"]["path"] and not constraints["template"]["exists"]:
        diagnostics.append({"code": "template_missing", "severity": "error",
                            "message": "template not found: %s; built-in academic layout will be used"
                                       % constraints["template"]["path"]})
    for role in ("results", "limitations"):
        if not narrative.get(role):
            diagnostics.append({"code": "narrative_role_empty", "severity": "warning",
                                "message": "no source sentence mapped to '%s'; slide may be omitted" % role})

    usable = [s for s in sentences if len(s["text"]) >= 8]
    status = "ok"
    if not usable:
        status = "failed"
    elif parse_failures or any(d["severity"] == "error" for d in diagnostics):
        status = "partial"

    spec = {
        "schema_version": SCHEMA_VERSION,
        "skill_version": SKILL_VERSION,
        "generated_at": now_iso(),
        "status": status,
        "case": {
            "case_id": build_case_meta(case, case_path, input_dir),
            "language": constraints["language"],
            "title": title,
            "audience": constraints["audience"],
            "duration_minutes": constraints["duration_minutes"],
            "slide_count": constraints["slide_count"],
            "template": constraints["template"],
            "output_contract": constraints["output_contract"],
            "input_dir": input_dir,
            "task_path": rel_path(task_path, input_dir) if task_path and input_dir else task_path,
            "materials": material_records,
        },
        "constraints": {k: v for k, v in constraints.items() if k != "_provenance"},
        "source": {
            "title": title,
            "abstract": abstract_text,
            "sections": sections,
            "sentences": sentences,
            "figures": figures,
            "tables": tables,
            "numbers": numbers,
            "materials": material_records,
        },
        "narrative": narrative,
        "diagnostics": diagnostics,
        "stats": {
            "materials": len(material_records),
            "sections": len(sections),
            "paragraphs": sum(len(s["paragraphs"]) for s in sections),
            "sentences": len(sentences),
            "figures": len(figures),
            "tables": len(tables),
            "numbers": len(numbers),
            "usable_sentences": len(usable),
        },
    }
    write_json(out_path, spec)
    summary = "wrote %s (status=%s, sections=%d, sentences=%d, figures=%d, tables=%d)" % (
        out_path, status, len(sections), len(sentences), len(figures), len(tables))
    if args.quiet:
        print(out_path)
    else:
        print(summary)
    if not usable:
        die("no usable source text; spec saved as failed", 3)
    if args.strict and status != "ok":
        die("spec is %s under --strict" % status, 4)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # keep the CLI contract: non-zero on any failure
        die("unexpected failure: %s: %s" % (type(exc).__name__, exc), 1)
