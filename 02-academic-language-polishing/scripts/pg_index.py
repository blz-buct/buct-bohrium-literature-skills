"""Index the case materials into citation-grade anchors (standard library only).

Every figure, table, paragraph and number a note cites must resolve to one anchor
produced here, so downstream claims can be checked mechanically instead of being
asserted.

    python3 scripts/pg_index.py build /input --out /app/work/index.json
    python3 scripts/pg_index.py show /app/work/index.json --grep "efficiency" --limit 20
    python3 scripts/pg_index.py show /app/work/index.json --source paper --section Methods
"""

import argparse
import hashlib
import json
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
import unicodedata
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MAX_ANCHOR_CHARS = 1600
TEXT_EXT = {"md", "markdown", "txt", "rst", "tex"}
SKIP_NAMES = {"case.json", "task.md", "result.json", "index.json", "index.json.bak"}


def norm(text):
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def sha(text):
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def clip(text, limit=MAX_ANCHOR_CHARS):
    if len(text) <= limit:
        return text, False
    cut = text.rfind(". ", 0, limit)
    if cut < limit // 2:
        cut = limit
    return text[:cut], True


class Index(object):
    def __init__(self, root):
        self.root = root
        self.sources = []
        self.sections = []
        self.anchors = []
        self.warnings = []
        self._seen = {}

    def add(self, source, kind, locator, section, text, extra=None):
        text = norm(text)
        if not text:
            return None
        body, truncated = clip(text)
        key = (source, body)
        if key in self._seen:  # identical passage repeated (running headers etc.)
            return self._seen[key]
        aid = "%s-%04d" % (source, len([a for a in self.anchors if a["source"] == source]) + 1)
        item = {
            "id": aid,
            "source": source,
            "kind": kind,
            "locator": locator,
            "section": section or "",
            "text": body,
            "chars": len(text),
            "sha": sha(text),
        }
        if truncated:
            item["truncated"] = True
        if extra:
            item.update(extra)
        self.anchors.append(item)
        self._seen[key] = aid
        return aid

    def to_dict(self):
        return {
            "root": self.root,
            "sources": self.sources,
            "sections": self.sections,
            "anchors": self.anchors,
            "warnings": self.warnings,
            "counts": {
                "sources": len(self.sources),
                "anchors": len(self.anchors),
                "sections": len(self.sections),
            },
        }


def index_pdf(idx, source, path):
    try:
        import pdfmini
    except ImportError:
        idx.warnings.append("pdfmini missing; cannot read %s" % path)
        return
    try:
        doc = pdfmini.parse(path)
    except Exception as exc:  # noqa: BLE001 - report instead of guessing
        idx.warnings.append("pdf parse failed for %s: %s" % (path, exc))
        return

    n_anchor = 0
    for sec in doc.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        title = norm(sec.get("title"))
        if title:
            idx.sections.append({"source": source, "title": title,
                                 "level": sec.get("level"), "page": sec.get("page")})
            n_anchor += 1 if idx.add(source, "heading", "p.%s" % sec.get("page"), title, title) else 0
    for para in doc.get("paragraphs") or []:
        if not isinstance(para, dict):
            continue
        page = para.get("page")
        loc = "p.%s %s" % (page, para.get("block_id") or "")
        n_anchor += 1 if idx.add(source, "paragraph", loc.strip(), para.get("section"), para.get("text")) else 0
    for cap in doc.get("captions") or []:
        if not isinstance(cap, dict):
            continue
        loc = "p.%s %s" % (cap.get("page"), cap.get("block_id") or "")
        n_anchor += 1 if idx.add(source, cap.get("kind") or "caption", loc.strip(),
                                 cap.get("kind"), cap.get("text")) else 0
    for tab in doc.get("tables") or []:
        if not isinstance(tab, dict):
            continue
        # pdfmini exposes the row grid as `cells`; older shapes use `rows`
        rows = tab.get("cells")
        if not isinstance(rows, (list, tuple)) or not rows:
            rows = tab.get("rows")
        if not isinstance(rows, (list, tuple)):
            rows = []
        if rows:
            header = " | ".join(norm(str(c)) for c in rows[0]) if isinstance(rows[0], (list, tuple)) else norm(str(rows[0]))
            for r_i, row in enumerate(rows, start=1):
                cells = row if isinstance(row, (list, tuple)) else [row]
                line = " | ".join(norm(str(c)) for c in cells)
                loc = "t.%s row %d" % (tab.get("number") or tab.get("page"), r_i)
                extra = {"table_header": header, "row": r_i}
                n_anchor += 1 if idx.add(source, "table-row", loc, "table", line, extra) else 0
        else:
            loc = "t.%s" % (tab.get("number") or tab.get("page"))
            n_anchor += 1 if idx.add(source, "table", loc, "table", tab.get("text")) else 0
    for eq in doc.get("equations") or []:
        if not isinstance(eq, dict):
            continue
        loc = "p.%s eq(%s)" % (eq.get("page"), eq.get("number") or "?")
        n_anchor += 1 if idx.add(source, "equation", loc, "equation", eq.get("text")) else 0
    for fn in doc.get("footnotes") or []:
        if not isinstance(fn, dict):
            continue
        loc = "p.%s footnote %s" % (fn.get("page"), fn.get("block_id") or "")
        n_anchor += 1 if idx.add(source, "footnote", loc.strip(), "footnote", fn.get("text")) else 0

    for miss in doc.get("missing") or []:
        idx.warnings.append("pdf missing content in %s: %s" % (path, miss))
    for page in doc.get("pages_inventory") or []:
        if not isinstance(page, dict):
            continue
        if not page.get("has_text_layer", True):
            idx.warnings.append("%s page %s has no text layer; OCR/visual check required"
                                % (source, page.get("page")))

    idx.sources.append({"source_id": source, "path": os.path.basename(path), "kind": "pdf",
                        "pages": len(doc.get("pages_inventory") or []),
                        "paragraphs": len(doc.get("paragraphs") or []),
                        "tables": len(doc.get("tables") or []),
                        "equations": len(doc.get("equations") or []),
                        "anchors": n_anchor})


def index_markdown(idx, source, path):
    raw = open(path, "rb").read().decode("utf-8", "replace")
    lines = raw.splitlines()
    heading = []
    buf, start = [], 0
    n = 0

    def flush(end_line):
        nonlocal buf, start, n
        if not buf:
            return
        text = "\n".join(buf)
        loc = "lines %d-%d" % (start, end_line)
        n += 1 if idx.add(source, "paragraph", loc, "/".join(heading), text) else 0
        buf = []

    for i, line in enumerate(lines, start=1):
        m = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if m:
            flush(i - 1)
            level = len(m.group(1))
            heading = heading[: level - 1] + [m.group(2).strip()]
            idx.sections.append({"source": source, "title": m.group(2).strip(),
                                 "level": level, "page": None})
            idx.add(source, "heading", "line %d" % i, "/".join(heading), m.group(2))
        elif not line.strip():
            flush(i - 1)
        else:
            if not buf:
                start = i
            buf.append(line)
    flush(len(lines))
    idx.sources.append({"source_id": source, "path": os.path.basename(path), "kind": "text",
                        "lines": len(lines), "anchors": n})


def index_plain(idx, source, path):
    raw = open(path, "rb").read().decode("utf-8", "replace")
    lines = raw.splitlines()
    buf, start, n = [], 0, 0
    for i, line in enumerate(lines, start=1):
        if line.strip():
            if not buf:
                start = i
            buf.append(line)
        elif buf:
            n += 1 if idx.add(source, "paragraph", "lines %d-%d" % (start, i - 1), "", "\n".join(buf)) else 0
            buf = []
    if buf:
        n += 1 if idx.add(source, "paragraph", "lines %d-%d" % (start, len(lines)), "", "\n".join(buf)) else 0
    idx.sources.append({"source_id": source, "path": os.path.basename(path), "kind": "text",
                        "lines": len(lines), "anchors": n})


def index_jats_xml(idx, source, path):
    import xml.etree.ElementTree as ET
    try:
        root = ET.parse(path).getroot()
    except Exception as exc:  # noqa: BLE001
        idx.warnings.append("xml parse failed for %s: %s" % (path, exc))
        return
    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.rsplit("}", 1)[-1]
    n = 0
    for node in root.iter():
        if node.tag not in ("p", "caption", "title", "table"):
            continue
        text = norm("".join(node.itertext()))
        if not text:
            continue
        nid = node.get("id")
        loc = "JATS id=%s" % nid if nid else "JATS %s" % node.tag
        n += 1 if idx.add(source, node.tag, loc, "", text) else 0
    idx.sources.append({"source_id": source, "path": os.path.basename(path), "kind": "jats",
                        "anchors": n})


def index_json(idx, source, path):
    raw = open(path, "rb").read().decode("utf-8", "replace")
    try:
        data = json.loads(raw)
    except ValueError:
        for i, line in enumerate(raw.splitlines(), start=1):
            line = line.strip()
            if line:
                idx.add(source, "jsonl", "line %d" % i, "", line)
        idx.sources.append({"source_id": source, "path": os.path.basename(path), "kind": "jsonl"})
        return
    n = 0

    def walk(node, path_):
        nonlocal n
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, "%s.%s" % (path_, k) if path_ else str(k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, "%s[%d]" % (path_, i))
        elif isinstance(node, str) and node.strip():
            n += 1 if idx.add(source, "field", path_, "", node) else 0
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            n += 1 if idx.add(source, "field", path_, "", str(node)) else 0

    walk(data, "")
    idx.sources.append({"source_id": source, "path": os.path.basename(path), "kind": "json",
                        "anchors": n})


def index_docx(idx, source, path):
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        idx.warnings.append("docx parse failed for %s: %s" % (path, exc))
        return
    n = 0
    for i, para in enumerate(re.findall(r"<w:p[ >].*?</w:p>", xml, re.S), start=1):
        text = norm("".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", para, re.S)))
        text = (text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
                .replace("&quot;", '"').replace("&apos;", "'"))
        if text:
            n += 1 if idx.add(source, "paragraph", "para %d" % i, "", text) else 0
    idx.sources.append({"source_id": source, "path": os.path.basename(path), "kind": "docx",
                        "anchors": n})


def index_csv(idx, source, path):
    import csv
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        return
    header = " | ".join(rows[0])
    n = 0
    for i, row in enumerate(rows[1:], start=2):
        line = " | ".join(row)
        if line.strip():
            n += 1 if idx.add(source, "table-row", "row %d" % i, "", line, {"table_header": header}) else 0
    idx.sources.append({"source_id": source, "path": os.path.basename(path), "kind": "csv",
                        "rows": len(rows) - 1, "anchors": n})


def build(root, out_path, only=None):
    root = os.path.abspath(root)
    idx = Index(root)
    files = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in {"__pycache__", ".git", "node_modules"}]
        for name in sorted(names):
            if name in SKIP_NAMES or name.startswith("."):
                continue
            files.append(os.path.join(base, name))
    files.sort()
    for path in files:
        rel = os.path.relpath(path, root).replace("\\", "/")
        if only and not any(rel.startswith(o) for o in only):
            continue
        source = re.sub(r"[^0-9A-Za-z_-]+", "-", os.path.splitext(rel)[0]).strip("-").lower() or "material"
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        try:
            if ext == "pdf":
                index_pdf(idx, source, path)
            elif ext in TEXT_EXT:
                index_markdown(idx, source, path)
            elif ext in ("xml", "nxml"):
                index_jats_xml(idx, source, path)
            elif ext == "json":
                index_json(idx, source, path)
            elif ext == "jsonl":
                idx.warnings.append("%s: jsonl indexed as text" % rel)
                index_plain(idx, source, path)
            elif ext == "docx":
                index_docx(idx, source, path)
            elif ext == "csv":
                index_csv(idx, source, path)
            else:
                idx.sources.append({"source_id": source, "path": rel, "kind": ext or "other",
                                    "skipped": True})
        except Exception as exc:  # noqa: BLE001
            idx.warnings.append("%s failed: %s" % (rel, exc))
    data = idx.to_dict()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    print("indexed %d sources -> %d anchors (%s)"
          % (len(data["sources"]), len(data["anchors"]), out_path))
    for src in data["sources"]:
        if src.get("skipped"):
            print("  skipped (unsupported): %s" % src["path"])
    for warn in data["warnings"][:10]:
        print("  WARN %s" % warn)
    return 0


def show(path, grep=None, source=None, section=None, limit=30):
    data = json.loads(open(path, encoding="utf-8").read())
    rows = data["anchors"]
    if source:
        rows = [a for a in rows if a["source"] == source]
    if section:
        needle = section.lower()
        rows = [a for a in rows if needle in (a.get("section") or "").lower()]
    if grep:
        needle = grep.lower()
        rows = [a for a in rows if needle in a["text"].lower()]
    print("%d matching anchors (showing %d)" % (len(rows), min(limit, len(rows))))
    for a in rows[:limit]:
        head = a["text"][:220].replace("\n", " ")
        print("[%s] %-10s %-22s %s" % (a["id"], a["kind"], a["locator"], head))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Index case materials into citation-grade anchors.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("root")
    b.add_argument("--out", required=True)
    b.add_argument("--only", nargs="*", default=None)
    s = sub.add_parser("show")
    s.add_argument("index")
    s.add_argument("--grep", default=None)
    s.add_argument("--source", default=None)
    s.add_argument("--section", default=None)
    s.add_argument("--limit", type=int, default=30)
    args = ap.parse_args(argv)
    if args.cmd == "build":
        return build(args.root, args.out, args.only)
    return show(args.index, args.grep, args.source, args.section, args.limit)


if __name__ == "__main__":
    raise SystemExit(main())
