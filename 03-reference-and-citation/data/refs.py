#!/usr/bin/env python3
"""cite-loom: bibliography normalization, de-duplication and citation reconciliation.

The tool does not invent references. It takes what an author already has -- raw
entries exported from BibTeX / RIS / EndNote-ish / CNKI / APA / GB/T text --
parses the fields, prints a GB/T 7714-2015 string, finds duplicate records, and
reconciles the in-text markers against the reference list.

  parse    --entries raw.json --out parsed.json
  check    --entries raw.json --body body.json --out report.json [--md r.md]
           [--allow-fail]
  renumber --entries raw.json --body body.json --out renumbered.json

Exit codes: 0 = ok (pass/partial), 1 = findings-level failure (hard errors),
2 = usage or input error, 3 = internal error. Defective fixtures therefore exit 1
unless --allow-fail is given; unreadable input prints `error: <code>: <message>`
on stderr.

What is NOT checked: whether a cited work really exists (no network here), and
whether the cited work actually supports the sentence it is attached to. Both
are reported as unverifiable / for human review instead of being faked.

Stdlib only, no network, deterministic.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

__version__ = "1.1.0"
SKILL = "cite-loom"
HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
MAX_INPUT_BYTES = 5 * 1024 * 1024
SCHEMA = HERE / "schema" / "result.schema.json"
DEFAULT_TIMEOUT = 120.0
# Lists up to this size are compared pairwise; larger lists use exact-key
# indexes plus per-year buckets so the duplicate scan stays off the n^2 curve.
SMALL_TABLE = 64

EXAMPLE = (
    "EXAMPLE:\n"
    "  python data/refs.py check --entries data/fixtures/entries_a.json \\\n"
    "      --body data/fixtures/body_a.json --out results/report_a.json \\\n"
    "      --json results/report_a.json --md results/report_a.md\n"
    "  python data/refs.py --self-test    # SELF-TEST OK n/n\n"
)


class InputError(Exception):
    """A user-facing input/usage problem: reported as error: <code>: <message>."""

    def __init__(self, code, message):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


# --- wall-clock budget: checked at every top-level unit of work ------------
_TIMEOUT = [DEFAULT_TIMEOUT]
_DEADLINE = [None]


def start_timeout(seconds):
    """Arm the wall-clock guard; 0 disables it, the default is 120 seconds."""
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        raise InputError("bad_timeout",
                         "--timeout expects seconds, got %r" % (seconds,))
    if value != value or value < 0:
        raise InputError("bad_timeout", "--timeout expects a non-negative number")
    _TIMEOUT[0] = value
    _DEADLINE[0] = None if value == 0 else time.monotonic() + value
    return value


def reset_timeout():
    _TIMEOUT[0] = DEFAULT_TIMEOUT
    _DEADLINE[0] = None


def _seconds_text(value):
    text = ("%.6f" % value).rstrip("0").rstrip(".")
    return text if text else "0"


def tick():
    """Stop when the wall-clock budget is exhausted: error: E_TIMEOUT: ..."""
    deadline = _DEADLINE[0]
    if deadline is not None and time.monotonic() > deadline:
        raise InputError("E_TIMEOUT", "exceeded %ss" % _seconds_text(_TIMEOUT[0]))


# --- minimal JSON Schema validator: type/required/enum/items/properties ----
_TYPES = {"object": dict, "array": list, "string": str,
          "number": (int, float), "integer": int, "boolean": bool,
          "null": type(None)}


def _type_ok(value, kind):
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    expected = _TYPES.get(kind)
    return expected is None or isinstance(value, expected)


def _schema_fail(path, detail):
    raise InputError("E_SCHEMA", "%s: %s" % (path, detail))


def _check_schema(value, schema, path):
    kinds = schema.get("type")
    if kinds is not None:
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if not any(_type_ok(value, kind) for kind in kinds):
            _schema_fail(path, "expected type %s" % "/".join(kinds))
    if "enum" in schema and value not in schema["enum"]:
        _schema_fail(path, "value %r not in enum %r" % (value, schema["enum"]))
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                _schema_fail(path, "missing required key %r" % key)
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                _check_schema(value[key], sub, "%s.%s" % (path, key))
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            _check_schema(item, schema["items"], "%s[%d]" % (path, index))


def validate_payload(payload, path=None):
    """Re-validate a report against schema/result.schema.json (exit 2 on drift)."""
    schema = read_json_input(path or SCHEMA, "schema")
    _check_schema(payload, schema, "$")
    return payload


def _read_bytes(path, label):
    p = Path(path)
    try:
        exists = p.exists()
    except OSError:
        exists = False
    if not exists:
        raise InputError("missing_input", "%s not found: %s" % (label, p))
    if p.is_dir():
        raise InputError("path_is_dir", "%s is a directory, not a file: %s" % (label, p))
    try:
        size = p.stat().st_size
    except OSError as exc:
        raise InputError("unreadable_input", "%s: %s" % (label, exc))
    if size == 0:
        raise InputError("empty_input", "%s is empty: %s" % (label, p))
    if size > MAX_INPUT_BYTES:
        raise InputError("input_too_large", "%s is %d bytes, over the %d byte limit: %s"
                         % (label, size, MAX_INPUT_BYTES, p))
    try:
        return p.read_bytes()
    except OSError as exc:
        raise InputError("unreadable_input", "%s: %s" % (label, exc))


def _decode(raw, where):
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw[3:].decode("utf-8")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise InputError("bad_encoding",
                     "%s is neither UTF-8 (with/without BOM) nor GB18030" % where)


def read_text_input(path, label="input"):
    p = Path(path)
    text = _decode(_read_bytes(p, label), "%s (%s)" % (label, p))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise InputError("empty_input", "%s is blank after newline normalisation: %s"
                         % (label, p))
    return text


def read_json_input(path, label="input"):
    p = Path(path)
    text = read_text_input(p, label)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise InputError("bad_json", "%s is not valid JSON: %s" % (label, exc))


def write_text_output(path, text):
    """Write atomically: temp file in the target directory, then os.replace."""
    p = Path(path)
    if p.exists() and p.is_dir():
        raise InputError("output_error", "output path is a directory: %s" % p)
    tmp = None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".%s." % p.name, suffix=".tmp",
                                    dir=str(p.parent))
        tmp = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp), str(p))
        tmp = None
    except OSError as exc:
        raise InputError("output_error", "cannot write %s: %s" % (p, exc))
    finally:
        if tmp is not None:
            try:
                tmp.unlink()
            except OSError:
                pass


def write_json_output(path, obj):
    write_text_output(path,
                      json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

TYPE_BIB = {"article": "J", "book": "M", "inproceedings": "C", "conference": "C",
            "incollection": "C", "phdthesis": "D", "mastersthesis": "D",
            "techreport": "R", "misc": "EB/OL", "online": "EB/OL"}
TYPE_RIS = {"JOUR": "J", "BOOK": "M", "CPAPER": "C", "CONF": "C", "THES": "D",
            "RPRT": "R", "ELEC": "EB/OL", "GEN": "EB/OL", "CHAP": "M"}
LABEL = {"J": "[J]", "M": "[M]", "C": "[C]", "D": "[D]", "R": "[R]", "EB/OL": "[EB/OL]"}
REQUIRED = {"J": ("authors", "title", "journal", "year"),
            "M": ("authors", "title", "publisher", "year"),
            "C": ("authors", "title", "booktitle", "year"),
            "D": ("authors", "title", "school", "year"),
            "R": ("authors", "title", "year"),
            "EB/OL": ("title", "url")}
MARK = re.compile(r"\[\s*(\d+)\s*\]|\^\{\s*(\d+)\s*\}|\^(\d+)")
FIELDS = ("authors", "title", "journal", "year", "volume", "issue", "pages", "doi",
          "url", "publisher", "address", "booktitle", "school", "number")
CJK = re.compile(r"[\u3400-\u9fff]")
DOI = re.compile(r"10\.\d{4,9}/[^\s\"'<>]+")


# --------------------------------------------------------------------- helpers
def load(path):
    return read_json_input(path, "input")


def dump(obj, path):
    write_json_output(path, obj)


def has_cjk(text):
    return bool(CJK.search(text or ""))


def clean(text):
    return " ".join(str(text or "").split())


def norm_title(text):
    """Title key for duplicate detection: case, punctuation and spacing dropped."""
    t = clean(text).lower()
    t = re.sub(r"[\s\-–—_.,:;!?()（）\[\]【】\"'“”‘’]", "", t)
    return t


def complete_fields(rec):
    """Which bibliographic fields this record actually carries (drives merge choice)."""
    return [f for f in FIELDS if rec.get(f)]


def split_bib_authors(value):
    parts = [p.strip() for p in re.split(r"\s+and\s+", value or "")]
    return [p for p in parts if p]


def fmt_authors(names):
    """GB/T 7714: <=3 authors listed, else first three + 等 / et al."""
    if not names:
        return ""
    cjk = any(has_cjk(n) for n in names)
    out = []
    for name in names:
        name = clean(name).strip(" .,;")
        if not name:
            continue
        if cjk:
            out.append(name)
            continue
        m = re.match(r"([^,]+),\s*(.+)", name)
        if m:
            family = m.group(1).strip().upper()
            initials = " ".join(w[0].upper() for w in re.findall(r"[A-Za-z]+", m.group(2)))
            out.append((family + " " + initials).strip())
        else:
            bits = name.split()
            if len(bits) == 1:
                out.append(bits[0].upper())
            else:
                out.append(bits[-1].upper() + " " + " ".join(b[0].upper() for b in bits[:-1]))
    if len(out) > 3:
        rest = ", 等" if cjk else ", et al"
        return ", ".join(out[:3]) + rest
    return ", ".join(out)


# --------------------------------------------------------------------- parsers
def parse_bibtex(raw):
    head = re.match(r"@(\w+)\s*\{\s*([^,]*),", raw)
    kind = TYPE_BIB.get(head.group(1).lower(), "EB/OL") if head else "EB/OL"
    fields = {}
    for key, value in re.findall(r"(\w+)\s*=\s*\{(.*?)\}\s*,?", raw, re.S):
        fields[key.lower()] = clean(value)
    rec = {"type": kind, "authors": split_bib_authors(fields.get("author", "")),
           "title": fields.get("title", ""), "year": fields.get("year", ""),
           "volume": fields.get("volume", ""), "issue": fields.get("number", ""),
           "pages": fields.get("pages", "").replace("--", "-"),
           "doi": fields.get("doi", ""), "journal": fields.get("journal", ""),
           "booktitle": fields.get("booktitle", ""), "publisher": fields.get("publisher", ""),
           "address": fields.get("address", ""), "school": fields.get("school", ""),
           "url": fields.get("url", "")}
    return rec


def parse_ris(raw):
    tags = {}
    for line in raw.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])\s{2}-\s?(.*)$", line)
        if not m:
            continue
        tags.setdefault(m.group(1), []).append(m.group(2).strip())
    first = lambda k, d="": (tags.get(k) or [d])[0]
    year = first("PY") or first("Y1")
    year = (re.search(r"\d{4}", year) or re.match("", "")).group(0) if year else ""
    start, end = first("SP"), first("EP")
    pages = (start + "-" + end) if start and end else start
    return {"type": TYPE_RIS.get(first("TY", "GEN").upper(), "EB/OL"),
            "authors": [a for a in tags.get("AU", []) + tags.get("A1", []) if a],
            "title": first("TI") or first("T1"), "journal": first("JO") or first("JF") or first("T2"),
            "booktitle": first("T2"), "year": year, "volume": first("VL"),
            "issue": first("IS"), "pages": pages, "doi": first("DO"),
            "publisher": first("PB"), "address": first("CY"), "school": first("PB"),
            "url": first("UR")}


def parse_plain(raw):
    """GB/T-ish plain text: '[5] 作者. 题名[J]. 刊名, 2019, 39(4): 1567-1574. DOI: ...'"""
    text = clean(raw)
    m = re.match(r"^\[(\d+)\]\s*(.*)$", text)
    number = m.group(1) if m else ""
    body = m.group(2) if m else text
    label = re.search(r"\[(J|M|C|D|R|EB/OL)\]", body)
    kind = label.group(1) if label else "EB/OL"
    head = body[:label.start()] if label else body
    rest = body[label.end():].lstrip(" .") if label else ""
    # authors end at the first ". " that precedes the title
    authors = []
    amatch = re.match(r"^(.+?)\.\s", head)
    title = head
    if amatch:
        authors = [a for a in re.split(r"[,，]\s*", amatch.group(1)) if a.strip()]
        title = head[amatch.end():]
    title = title.rstrip(" .")
    doi_m = DOI.search(text)
    year = ""
    ym = re.search(r"(19|20)\d{2}", rest)
    if ym:
        year = ym.group(0)
    vol = issue = pages = ""
    vm = re.search(r"(\d+)\s*(?:\(\s*(\d+)\s*\))?\s*:\s*([0-9]+(?:\s*[-–]\s*[0-9]+)?)", rest)
    if vm:
        vol, issue, pages = vm.group(1), vm.group(2) or "", re.sub(r"\s*[-–]\s*", "-", vm.group(3))
    journal = rest.split(",")[0].strip() if rest else ""
    journal = re.sub(r"^(19|20)\d{2}.*$", "", journal).strip() or journal
    url_m = re.search(r"https?://\S+", text)
    return {"number": number, "type": kind, "authors": authors, "title": title,
            "journal": journal if kind == "J" else "", "year": year, "volume": vol,
            "issue": issue, "pages": pages, "doi": doi_m.group(0) if doi_m else "",
            "url": url_m.group(0).rstrip(".") if url_m else "",
            "publisher": "", "address": "", "booktitle": "", "school": ""}


def parse_apa(raw):
    text = clean(raw)
    ym = re.search(r"\((\d{4})\)", text)
    year = ym.group(1) if ym else ""
    authors = []
    title = journal = vol = issue = pages = ""
    if ym:
        head = text[:ym.start()].strip().rstrip(".").strip()
        authors = [a.strip() for a in re.split(r",\s*&\s*|,\s*(?=[A-Z][^,]*,\s*[A-Z]\.)|;\s*", head) if a.strip()]
        after = text[ym.end():].lstrip(" .")
        parts = [p.strip() for p in after.split(". ")]
        title = parts[0].rstrip(".")
        tail = after[len(title):].lstrip(" .")
        vm = re.search(r"(\d+)\s*(?:\((\d+)\))?\s*,\s*([0-9]+(?:\s*[-–]\s*[0-9]+)?)", tail)
        if vm:
            vol, issue, pages = vm.group(1), vm.group(2) or "", re.sub(r"\s*[-–]\s*", "-", vm.group(3))
        journal = tail.split(",")[0].strip()
    doi_m = DOI.search(text)
    return {"type": "J", "authors": authors, "title": title, "journal": journal,
            "year": year, "volume": vol, "issue": issue, "pages": pages,
            "doi": doi_m.group(0).rstrip(".") if doi_m else "", "url": "",
            "publisher": "", "address": "", "booktitle": "", "school": ""}


PARSERS = {"bibtex": parse_bibtex, "ris": parse_ris, "gbt": parse_plain,
           "cnki": parse_plain, "apa": parse_apa}


def parse_entry(entry):
    fmt = entry.get("source_format", "gbt").lower()
    rec = PARSERS.get(fmt, parse_plain)(entry["raw"])
    rec["id"] = entry.get("id", "")
    rec["number"] = str(entry.get("number", rec.get("number", "")))
    rec["format"] = fmt
    issues = []
    for field in REQUIRED.get(rec["type"], ("title",)):
        if not rec.get(field):
            issues.append("missing-field:%s" % field)
    if rec.get("doi") and not re.match(r"^10\.\d{4,9}/\S+$", rec["doi"]):
        issues.append("malformed-doi")
    rec["issues"] = issues
    return rec


def gbt(rec):
    """GB/T 7714-2015 style string, built only from fields that are present."""
    authors = fmt_authors(rec.get("authors", []))
    head = (authors + ". " if authors else "") + (rec.get("title") or "")
    kind = rec["type"]
    year = rec.get("year") or ""
    volume, issue, pages = rec.get("volume", ""), rec.get("issue", ""), rec.get("pages", "")
    if kind == "J":
        tail = rec.get("journal", "")
        if year:
            tail += ", " + year
        if volume:
            tail += ", " + volume + ("(" + issue + ")" if issue else "")
        if pages:
            tail += ": " + pages
        out = head + "[J]. " + tail + "."
    elif kind == "M":
        place = rec.get("address", "")
        pub = rec.get("publisher", "")
        tail = (place + ": " if place else "") + pub
        if year:
            tail += (", " if tail else "") + year
        out = head + "[M]. " + (tail + "." if tail else "")
    elif kind == "C":
        tail = rec.get("booktitle", "")
        if year:
            tail += (", " if tail else "") + year
        if pages:
            tail += ": " + pages
        out = head + "[C]//" + (tail + "." if tail else "")
    elif kind == "D":
        tail = rec.get("school", "")
        if year:
            tail += (", " if tail else "") + year
        out = head + "[D]. " + (tail + "." if tail else "")
    elif kind == "R":
        out = head + "[R]. " + ((year + ".") if year else "")
    else:
        out = head + "[EB/OL]. " + ((year + ".") if year else "")
        if rec.get("url"):
            out += " " + rec["url"] + "."
    if rec.get("doi"):
        out = out.rstrip(".") + ". DOI: " + rec["doi"] + "."
    return out


# --------------------------------------------------------------------- markers
def scan_markers(blocks):
    out = []
    for block in blocks:
        text = block.get("text", "")
        if not text:
            continue
        # One reverse pass marks every position whose suffix is all whitespace;
        # slicing text for each marker made this scan quadratic on long bodies.
        n = len(text)
        ws_from = bytearray(n + 1)
        ws_from[n] = 1
        for idx in range(n - 1, -1, -1):
            ws_from[idx] = 1 if (text[idx].isspace() and ws_from[idx + 1]) else 0
        for m in MARK.finditer(text):
            number = m.group(1) or m.group(2) or m.group(3)
            style = "bracket" if m.group(1) else "superscript"
            start, end = m.start(), m.end()
            j = start - 1
            while j >= 0 and text[j].isspace():
                j -= 1
            before_end = j >= 0 and text[j] in "。！？."
            out.append({
                "block": block.get("id", ""),
                "kind": block.get("kind", "body"),
                "number": int(number),
                "style": style,
                "pos": start,
                "raw": m.group(0),
                "tail": bool(before_end and ws_from[end]),
            })
    return out


def marker_issues(markers):
    caption, tail, adjacent = [], [], []
    for i, mk in enumerate(markers):
        if mk["kind"] == "caption":
            caption.append({"block": mk["block"], "number": mk["number"], "reason": "marker-in-caption"})
        if mk["tail"]:
            tail.append({"block": mk["block"], "number": mk["number"], "reason": "marker-after-sentence-end"})
        if i and markers[i - 1]["block"] == mk["block"] and markers[i - 1]["number"] == mk["number"]:
            adjacent.append({"block": mk["block"], "number": mk["number"], "reason": "same-marker-twice"})
    return caption, tail, adjacent


def duplicate_groups(records):
    """Union-find over 'these two records are the same work' evidence."""
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        parent[find(j)] = find(i)

    evidence = {}
    keys = [{"doi": (r.get("doi") or "").lower(),
             "title": norm_title(r.get("title")),
             "year": r.get("year"),
             "journal": (r.get("journal") or "").lower()} for r in records]

    def pair_reason(a, b):
        if a["doi"] and a["doi"] == b["doi"]:
            return "same-doi", 0.0
        if a["title"] and a["title"] == b["title"]:
            return "same-title", 0.0
        ta, tb = a["title"], b["title"]
        if not ta or not tb:
            return "", 0.0
        matcher = difflib.SequenceMatcher(None, ta, tb)
        # quick_ratio is an upper bound on ratio: pairs below 0.70 can never
        # reach either threshold, so skipping them is exact.
        if matcher.quick_ratio() < 0.70:
            return "", 0.0
        sim = round(matcher.ratio(), 4)
        if sim >= 0.88:
            return "near-title", sim
        if (sim >= 0.72 and a["year"] == b["year"] and a["journal"] != b["journal"]
                and ("arxiv" in (a["journal"] + b["journal"])
                     or "预印" in (a["journal"] + b["journal"]))):
            return "preprint-vs-published", sim
        return "", 0.0

    pairs = []
    n = len(records)
    if n <= SMALL_TABLE:
        # Small lists: full pairwise comparison, no bucketing at all.
        for i in range(n):
            for j in range(i + 1, n):
                reason, sim = pair_reason(keys[i], keys[j])
                if reason:
                    pairs.append((i, j, reason, sim))
    else:
        # Large lists: exact keys through indexes, near-title blocked by year,
        # so the pairwise step no longer grows with the square of the list.
        by_doi, by_title = {}, {}
        for i, k in enumerate(keys):
            if k["doi"]:
                by_doi.setdefault(k["doi"], i)
            if k["title"]:
                by_title.setdefault(k["title"], i)
        claimed = set()
        for i, k in enumerate(keys):
            first = by_doi.get(k["doi"]) if k["doi"] else None
            if first is not None and first < i:
                pairs.append((first, i, "same-doi", 0.0))
                claimed.add(i)
            else:
                first = by_title.get(k["title"]) if k["title"] else None
                if first is not None and first < i and i not in claimed:
                    pairs.append((first, i, "same-title", 0.0))
                    claimed.add(i)
        seen = {(i, j) for i, j, _, _ in pairs}
        buckets = {}
        for i, k in enumerate(keys):
            buckets.setdefault(k["year"] or "", []).append(i)
        for members in buckets.values():
            for x in range(len(members)):
                for y in range(x + 1, len(members)):
                    i, j = members[x], members[y]
                    if (i, j) in seen:
                        continue
                    reason, sim = pair_reason(keys[i], keys[j])
                    if reason and reason not in ("same-doi", "same-title"):
                        pairs.append((i, j, reason, sim))

    for i, j, reason, sim in sorted(pairs, key=lambda p: (p[0], p[1])):
        union(i, j)
        key = (find(i), find(j))
        evidence.setdefault(key, (reason, sim))
    groups = {}
    for i in range(len(records)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for root, members in groups.items():
        if len(members) < 2:
            continue
        reasons = [evidence[k] for k in evidence if find(k[0]) == root] or [("same-title", 0.0)]
        members_sorted = sorted(members, key=lambda m: (-len(complete_fields(records[m])), m))
        keep = members_sorted[0]
        out.append({
            "ids": [records[m]["id"] for m in members],
            "records": members,
            "reason": reasons[0][0],
            "similarity": 1.0 if reasons[0][0] in ("same-doi", "same-title")
            else max(r[1] for r in reasons),
            "note": "合并依据：%s" % reasons[0][0],
            "keep": records[keep]["id"],
            "merge_into": records[keep]["number"],
            "keep_rule": "字段最全者优先，其次保留原编号较小者（编号本身不作为合并理由）",
            "merged_gbt": gbt(records[keep]),
            "filled_fields": [complete_fields(records[m]) for m in members_sorted],
        })
    return sorted(out, key=lambda g: g["records"][0])


def check(entries_raw, body):
    tick()  # wall-clock checkpoint: one reconciliation report is one unit
    records = [parse_entry(e) for e in entries_raw]
    parsed = [{"id": r["id"], "number": r["number"], "type": r["type"],
               "authors": r["authors"], "title": r["title"], "journal": r["journal"],
               "year": r["year"], "volume": r["volume"], "issue": r["issue"],
               "pages": r["pages"], "doi": r["doi"], "url": r["url"],
               "gbt": gbt(r), "issues": r["issues"]} for r in records]

    errors, review = [], []
    for r in records:
        tick()  # per bibliography entry
        for issue in r["issues"]:
            errors.append("%s:%s" % (issue, r["id"]))
        if not r.get("doi"):
            review.append({"entry": r["id"], "reason": "no-doi"})
        if r["type"] == "J" and not r.get("volume") and not r.get("pages"):
            review.append({"entry": r["id"], "reason": "no-volume-pages"})

    markers = scan_markers(body.get("blocks", []))
    caption, tail, adjacent = marker_issues(markers)
    for item in caption + tail + adjacent:
        errors.append("%s:%s" % (item["reason"], item["number"]))

    styles = sorted({m["style"] for m in markers})
    if len(styles) > 1:
        errors.append("mixed-marker-style")

    order = []
    for m in markers:
        tick()  # per in-text marker
        if m["number"] not in order:
            order.append(m["number"])
    max_n = max(order) if order else 0
    cited = set(order)
    missing_entry = [n for n in order if n > len(records)]
    gaps = [n for n in range(1, max_n + 1) if n not in cited]
    order_ok = order == sorted(order)
    if not order_ok:
        errors.append("first-appearance-not-ascending")
    if gaps:
        errors.append("numbering-gap")
    for n in missing_entry:
        errors.append("missing-entry:%d" % n)

    numbers = [int(r["number"]) if str(r["number"]).isdigit() else 0 for r in records]
    number_mismatch = [{"position": i + 1, "number": numbers[i], "id": records[i]["id"]}
                       for i in range(len(numbers)) if numbers[i] != i + 1]
    if number_mismatch:
        errors.append("number-mismatch")

    dup_groups = duplicate_groups(records)
    for g in dup_groups:
        errors.append("duplicate-entry:%s" % "+".join(g["ids"]))

    cited_nums = {int(r["number"]) for r in records if str(r["number"]).isdigit()}
    unused = [r["id"] for r in records
              if str(r["number"]).isdigit() and int(r["number"]) not in cited]
    for r in unused:
        review.append({"entry": r, "reason": "not-cited"})

    if not any(r.get("doi") for r in records):
        review.append({"scope": "all", "reason": "no-doi-anywhere"})

    if errors:
        status = "fail"
    elif review:
        status = "partial"
    else:
        status = "pass"

    return {
        "status": status,
        "entries": {
            "total": len(records),
            "with_doi": sum(1 for r in records if r.get("doi")),
            "by_type": {k: sum(1 for r in records if r["type"] == k)
                        for k in sorted({r["type"] for r in records})},
            "parsed": parsed,
            "missing_fields": [i for r in records for i in r["issues"]],
        },
        "duplicates": {"count": len(dup_groups), "groups": dup_groups,
                       "merged_ids": sorted({i for g in dup_groups for i in g["ids"]})},
        "numbering": {
            "markers": len(markers),
            "unique": len(cited),
            "first_appearance": order,
            "order_ok": order_ok,
            "ascending": sorted(cited) == sorted(order),
            "gaps": gaps,
            "missing_entry": missing_entry,
            "out_of_range": missing_entry,
            "number_mismatch": number_mismatch,
            "styles": styles,
            "style_mixed": len(styles) > 1,
            "unused_entries": unused,
            "cited_numbers": sorted(cited),
            "entry_numbers": numbers,
            "cited_but_unlisted": [n for n in cited if n not in cited_nums],
            "listed_but_uncited": unused,
        },
        "placement": {"caption": caption, "sentence_end": tail, "adjacent": adjacent},
        "marks": markers,
        "needs_review": review,
        "verification": {
            "offline": True,
            "checked": ["doi-syntax", "field-completeness", "dedupe", "numbering",
                        "marker-placement"],
            "unverifiable": ["existence", "metadata-accuracy", "claim-support"],
            "note": "离线运行：未联网解析 DOI、未查数据库著录、未读被引文献原文；"
                    "这三项必须在联网或人工环节补核。",
        },
        "errors": errors,
    }


def renumber(entries_raw, body):
    """Renumber by first appearance (顺序编码制) and rewrite the body markers.

    Only citations that have a matching entry are renumbered; a dangling marker is
    left untouched and reported in unmapped_markers instead of being deleted.
    """
    records = [parse_entry(e) for e in entries_raw]
    markers = scan_markers(body.get("blocks", []))
    by_number = {}
    for r in records:
        try:
            by_number[int(r["number"])] = r
        except (TypeError, ValueError):
            continue
    order = []
    for m in markers:
        tick()  # per in-text marker
        if m["number"] not in order:
            order.append(m["number"])
    cited = [n for n in order if n in by_number]
    mapping = {old: i + 1 for i, old in enumerate(cited)}
    blocks = []
    unmapped = []
    for block in body.get("blocks", []):
        tick()  # per body block
        text = block.get("text", "")
        pieces, last = [], 0
        for m in MARK.finditer(text):
            old = int(m.group(1) or m.group(2) or m.group(3))
            if old not in mapping:
                unmapped.append(old)
                continue
            new = mapping[old]
            pieces.append(text[last:m.start()])
            pieces.append("[%d]" % new if m.group(1) else "^{%d}" % new)
            last = m.end()
        pieces.append(text[last:])
        out = dict(block)
        out["text"] = "".join(pieces)
        blocks.append(out)
    ordered = [by_number.pop(n) for n in cited]
    leftover = [by_number[k] for k in sorted(by_number)]
    for i, rec in enumerate(ordered + leftover, start=1):
        rec["number"] = str(i)
    return {"blocks": blocks,
            "entries": [{"id": r["id"], "number": r["number"], "gbt": gbt(r)}
                        for r in ordered + leftover],
            "mapping": {str(k): v for k, v in mapping.items()},
            "unmapped_markers": sorted(set(unmapped)),
            "n_entries": len(ordered + leftover)}


def render_md(report):
    lines = ["# 参考文献与引用核查报告", ""]
    lines.append("- 状态：**%s**" % report["status"])
    e, n = report["entries"], report["numbering"]
    lines.append("- 条目：%d 条（带 DOI %d 条）｜正文标记：%d 处（%d 个唯一编号）"
                 % (e["total"], e["with_doi"], n["markers"], n["unique"]))
    lines.append("- 编号：首现顺序 %s；连续缺口 %s；样式 %s"
                 % (n["first_appearance"], n["gaps"] or "无", "、".join(n["styles"])))
    lines.append("")
    lines.append("## 归一化结果（GB/T 7714—2015）")
    lines.append("")
    for item in e["parsed"]:
        lines.append("%s. %s" % (item["number"] or "?", item["gbt"]))
        if item["issues"]:
            lines.append("    - 字段问题：%s" % "、".join(item["issues"]))
    lines.append("")
    if report["duplicates"]["count"]:
        lines.append("## 重复条目（需合并）")
        lines.append("")
        for g in report["duplicates"]["groups"]:
            lines.append("- %s ← 保留 %s（编号 %s），合并 %s；合并依据：%s，相似度 %.2f"
                         % (g["merged_gbt"], g["keep"], g["merge_into"], "、".join(
                             i for i in g["ids"] if i != g["keep"]), g["reason"], g["similarity"]))
        lines.append("")
    lines.append("## 正文标记与条目对账")
    lines.append("")
    lines.append("- 未被正文引用：%s" % ("、".join(n["unused_entries"]) or "无"))
    lines.append("- 引用但列表缺失：%s" % (n["missing_entry"] or "无"))
    lines.append("- 图注中的标记：%d 处；句末标记：%d 处"
                 % (len(report["placement"]["caption"]), len(report["placement"]["sentence_end"])))
    lines.append("")
    lines.append("## 硬错误")
    lines.append("")
    for item in report["errors"]:
        lines.append("- %s" % item)
    lines.append("")
    lines.append("## 待人工复核")
    lines.append("")
    for item in report["needs_review"]:
        lines.append("- %s" % json.dumps(item, ensure_ascii=False))
    lines.append("")
    lines.append("## 离线未核验的三项（必须联网或人工补核）")
    lines.append("")
    for item in report["verification"]["unverifiable"]:
        lines.append("- %s" % item)
    lines.append("")
    lines.append("> %s" % report["verification"]["note"])
    lines.append("")
    return "\n".join(lines)


def validate_entries(raw, where):
    if not isinstance(raw, dict) or not isinstance(raw.get("entries"), list):
        raise InputError("invalid_entries",
                         "%s must hold an object with an entries list" % where)
    for i, entry in enumerate(raw["entries"]):
        if not isinstance(entry, dict) or not isinstance(entry.get("raw"), str):
            raise InputError("invalid_entries",
                             "entries[%d] must be an object with a string raw field: %s"
                             % (i, where))
    return raw["entries"]


def validate_body(raw, where):
    if not isinstance(raw, dict) or not isinstance(raw.get("blocks"), list):
        raise InputError("invalid_body",
                         "%s must hold an object with a blocks list" % where)
    for i, block in enumerate(raw["blocks"]):
        if not isinstance(block, dict) or not isinstance(block.get("text"), str):
            raise InputError("invalid_body",
                             "blocks[%d] must be an object with a string text field: %s"
                             % (i, where))
    return raw


def self_test():
    """Assert the normalization/audit contract against all shipped fixtures."""
    passed = total = 0
    failures = []

    def want(label, fn):
        nonlocal passed, total
        total += 1
        try:
            ok = bool(fn())
        except Exception as exc:  # noqa: BLE001 - a broken trial is a failed trial
            ok = False
            failures.append("%s: raised %s: %s" % (label, type(exc).__name__, exc))
        else:
            if not ok:
                failures.append("%s: assertion is false" % label)
        if ok:
            passed += 1

    def code_of(fn):
        try:
            fn()
        except InputError as exc:
            return exc.code
        except Exception as exc:  # noqa: BLE001
            return type(exc).__name__
        return "no-error"

    def entries(name):
        return read_json_input(FIXTURES / name, "fixture")["entries"]

    def body(name):
        return read_json_input(FIXTURES / name, "fixture")

    ea, ba = entries("entries_a.json"), body("body_a.json")
    eb, bb = entries("entries_b.json"), body("body_b.json")
    ec, bc = entries("entries_c.json"), body("body_c.json")
    ra = check(ea, ba)
    rb = check(eb, bb)
    rc = check(ec, bc)

    # case A: healthy bibliography, per-facet assertions
    want("A status is pass", lambda: ra["status"] == "pass")
    want("A has 8 entries all carrying a DOI",
         lambda: ra["entries"]["total"] == 8 and ra["entries"]["with_doi"] == 8)
    want("A numbering is 1..8 ascending without gaps",
         lambda: ra["numbering"]["first_appearance"] == [1, 2, 3, 4, 5, 6, 7, 8]
         and ra["numbering"]["order_ok"] is True and ra["numbering"]["gaps"] == []
         and ra["numbering"]["markers"] == 8)
    want("A citation style is a single bracket style",
         lambda: ra["numbering"]["styles"] == ["bracket"]
         and ra["numbering"]["style_mixed"] is False)
    want("A has no duplicates and no errors",
         lambda: ra["duplicates"]["count"] == 0 and ra["errors"] == []
         and ra["needs_review"] == [])
    want("A GB/T 7714 string for entry 1 is exact",
         lambda: gbt(parse_entry(ea[0])) ==
         "ZHANG S, LI S. Ozone pretreatment and sludge settleability[J]. "
         "Water Research, 2021, 195: 116789. DOI: 10.1016/j.watres.2021.116789.")
    want("A keeps the three offline-unverifiable items",
         lambda: ra["verification"]["unverifiable"] ==
         ["existence", "metadata-accuracy", "claim-support"])

    # case B: every defect class the tool advertises must be reported
    want("B status is fail", lambda: rb["status"] == "fail")
    want("B finds 4 duplicate groups",
         lambda: rb["duplicates"]["count"] == 4
         and [g["ids"] for g in rb["duplicates"]["groups"]]
         == [["E1", "E2"], ["E3", "E4"], ["E5", "E9"], ["E7", "E11"]])
    want("B explains each duplicate group's evidence",
         lambda: [g["reason"] for g in rb["duplicates"]["groups"]]
         == ["same-doi", "same-title", "near-title", "same-doi"])
    want("B numbering reports gap 6, missing entry 13, 2 mismatches",
         lambda: rb["numbering"]["gaps"] == [6]
         and rb["numbering"]["missing_entry"] == [13]
         and [(m["position"], m["number"], m["id"])
              for m in rb["numbering"]["number_mismatch"]]
         == [(3, 4, "E3"), (4, 3, "E4")])
    want("B detects mixed bracket/superscript styles",
         lambda: rb["numbering"]["styles"] == ["bracket", "superscript"]
         and rb["numbering"]["style_mixed"] is True)
    want("B reports E6 as listed but uncited",
         lambda: rb["numbering"]["unused_entries"] == ["E6"]
         and rb["numbering"]["listed_but_uncited"] == ["E6"])
    want("B reports exactly 13 hard errors",
         lambda: len(rb["errors"]) == 13)
    want("B lists 7 manual-review items with the documented reasons",
         lambda: {(i["entry"], i["reason"]) for i in rb["needs_review"]}
         == {("E3", "no-volume-pages"), ("E5", "no-doi"), ("E6", "no-doi"),
             ("E8", "no-doi"), ("E9", "no-doi"), ("E10", "no-doi"),
             ("E6", "not-cited")})
    want("B counts all 20 markers", lambda: rb["numbering"]["markers"] == 20)

    # case C: partial bibliography, uncertainty surfaced
    want("C status is partial", lambda: rc["status"] == "partial")
    want("C has no hard errors but 2 uncited entries",
         lambda: rc["errors"] == []
         and {(i["entry"], i["reason"]) for i in rc["needs_review"]}
         == {("C5", "not-cited"), ("C6", "not-cited")})
    want("C counts 4 markers", lambda: rc["numbering"]["markers"] == 4)

    # renumbering contract
    rn = renumber(eb, bb)
    want("renumber maps citation order to 1..11 and leaves 13 unmapped",
         lambda: rn["mapping"] == {"2": 1, "1": 2, "3": 3, "4": 4, "5": 5, "7": 6,
                                   "8": 7, "9": 8, "10": 9, "11": 10, "12": 11}
         and rn["unmapped_markers"] == [13])
    want("renumber orders entries by first appearance",
         lambda: [e["id"] for e in rn["entries"]]
         == ["E2", "E1", "E4", "E3", "E5", "E7", "E8", "E9", "E10", "E11", "E12", "E6"])
    want("renumber is idempotent on an already renumbered body",
         lambda: [b["text"] for b in rn["blocks"]]
         == [b["text"] for b in renumber(eb, {"blocks": rn["blocks"]})["blocks"]])

    # determinism and --json / --out equivalence
    want("two check runs give byte-identical JSON",
         lambda: json.dumps(check(eb, bb), ensure_ascii=False, sort_keys=True)
         == json.dumps(check(eb, bb), ensure_ascii=False, sort_keys=True))
    want("--json and --out write the same bytes",
         lambda: _json_files_agree(rb, "biblio-b"))
    want("--json payload has no timestamp",
         lambda: not re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:",
                               json.dumps(rb, ensure_ascii=False, sort_keys=True)))

    # error paths
    import tempfile
    with tempfile.TemporaryDirectory() as _t:
        tmp = Path(_t)
        empty = tmp / "empty.json"
        empty.write_bytes(b"")
        missing = tmp / "nope.json"
        big = tmp / "big.json"
        big.write_bytes(b"x" * (MAX_INPUT_BYTES + 1))
        bad = tmp / "bad.json"
        bad.write_text('{"entries": [}', encoding="utf-8")
        want("empty input -> empty_input (exit 2)",
             lambda: code_of(lambda: read_text_input(empty)) == "empty_input")
        want("missing input -> missing_input (exit 2)",
             lambda: code_of(lambda: read_text_input(missing)) == "missing_input")
        want("directory input -> path_is_dir (exit 2)",
             lambda: code_of(lambda: read_text_input(tmp)) == "path_is_dir")
        want("oversized input -> input_too_large (exit 2)",
             lambda: code_of(lambda: read_text_input(big)) == "input_too_large")
        want("malformed JSON -> bad_json (exit 2)",
             lambda: code_of(lambda: read_json_input(bad, "input")) == "bad_json")

    want("GBK/GB18030 bytes decode to the same text",
         lambda: _decode("参考文献与引用管理".encode("gb18030"), "probe")
         == "参考文献与引用管理")
    # runtime guards: wall-clock budget, atomic output, schema validation
    def _raised(fn):
        try:
            fn()
        except InputError as exc:
            return "%s: %s" % (exc.code, exc.message)
        except Exception as exc:  # noqa: BLE001 - report, do not crash
            return type(exc).__name__
        return "no-error"

    want("exhausted budget -> error: E_TIMEOUT (exit 2)",
         lambda: _raised(lambda: (start_timeout(0.001), time.sleep(0.01), tick()))
         == "E_TIMEOUT: exceeded 0.001s")
    want("--timeout 0 disables the guard",
         lambda: (start_timeout(0), time.sleep(0.01), tick(), reset_timeout(), True)[-1])
    want("negative --timeout is a usage error",
         lambda: _raised(lambda: start_timeout(-1))
         == "bad_timeout: --timeout expects a non-negative number")

    with tempfile.TemporaryDirectory() as _a:
        target = Path(_a) / "atomic.json"
        write_json_output(target, {"ok": True})
        want("atomic write leaves no temp file behind",
             lambda: sorted(p.name for p in Path(_a).iterdir()) == ["atomic.json"])
        write_text_output(target, "replaced\n")
        want("atomic write replaces the target in place",
             lambda: target.read_text(encoding="utf-8") == "replaced\n")

    want("a real report validates against the shipped schema",
         lambda: validate_payload(rb) is rb)
    want("a report missing a required key fails with E_SCHEMA (exit 2)",
         lambda: _raised(lambda: validate_payload(
             {k: v for k, v in rb.items() if k != "numbering"}))
         == "E_SCHEMA: $: missing required key 'numbering'")

    def _brief_probe():
        import contextlib
        import io as _io
        with tempfile.TemporaryDirectory() as _a:
            out = Path(_a) / "brief.json"
            buf = _io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _main(["check", "--in", str(FIXTURES / "entries_a.json"),
                            "--out", str(out), "--json", str(out), "--brief"])
            parsed = []
            for line in buf.getvalue().splitlines():
                if not line.strip():
                    continue
                try:
                    parsed.append(json.loads(line))
                except ValueError:
                    pass
            reset_timeout()
            return (rc == 0 and len(parsed) == 1
                    and parsed[0]["case_id"] == "entries_a.json"
                    and parsed[0]["status"] == "pass"
                    and parsed[0]["counts"]["entries"] == 8
                    and parsed[0]["counts"]["markers"] == 8
                    and parsed[0]["missing"] == 0
                    and isinstance(parsed[0]["elapsed_ms"], int))

    want("--brief prints exactly one parseable JSON line", _brief_probe)

    def _review_probe():
        import contextlib
        import io as _io
        with tempfile.TemporaryDirectory() as _a:
            out = Path(_a) / "review.json"
            buf = _io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _main(["check", "--in", str(FIXTURES / "entries_a.json"),
                            "--out", str(out), "--review"])
            reset_timeout()
            text = buf.getvalue()
            return (rc == 0 and all(d in text for d in REVIEW_DIMS)
                    and "review: 5/5 PASS" in text)

    want("--review prints all five dimensions and PASSes on the fixture",
         _review_probe)

    def _scaffold_probe():
        import contextlib
        import io as _io
        with tempfile.TemporaryDirectory() as _a:
            one = Path(_a) / "one.json"
            two = Path(_a) / "two.json"
            buf = _io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _main(["--scaffold", "--out", str(one)])
            lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
            with contextlib.redirect_stdout(_io.StringIO()):
                rc2 = _main(["--scaffold", "--out", str(two)])
            reset_timeout()
            try:
                payload = json.loads(one.read_text(encoding="utf-8"))
                todo = payload.get("_todo") or []
                return (rc == 0 and rc2 == 0 and len(lines) == 1
                        and lines[0].startswith("scaffold: ")
                        and lines[0].rstrip().endswith(")")
                        and all(k in payload for k in (
                            "status", "entries", "duplicates", "numbering",
                            "placement", "marks", "needs_review", "verification",
                            "errors", "_todo"))
                        and payload["status"] == ""
                        and payload["entries"]["total"] == 0
                        and payload["entries"]["parsed"][0]["id"] == ""
                        and payload["duplicates"]["count"] == 0
                        and payload["marks"][0]["raw"] == ""
                        and payload["errors"] == []
                        and payload["numbering"]["order_ok"] is False
                        and len(todo) >= 8
                        and all(isinstance(x, str) and x.strip() for x in todo)
                        and one.read_bytes() == two.read_bytes())
            except (OSError, ValueError, KeyError, IndexError):
                return False

    want("--scaffold prints one line and writes a byte-identical empty skeleton",
         _scaffold_probe)

    for failure in failures:
        print("FAIL %s" % failure, file=sys.stderr)
    return passed, total


REVIEW_DIMS = ("完成度", "正确性", "完整性", "可核验性", "可靠体验")


def review_rows(report):
    """Read-only: nothing here changes the report that was already written."""
    ents = report.get("entries") or {}
    num = report.get("numbering") or {}
    dup = report.get("duplicates") or {}
    parsed = list(ents.get("parsed") or [])
    missing_fields = list(ents.get("missing_fields") or [])
    rendered = [r for r in parsed if r.get("gbt") and r.get("id")]
    ver = report.get("verification") or {}
    errors = list(report.get("errors") or [])
    review = list(report.get("needs_review") or [])
    status = report.get("status")
    return [
        ("完成度",
         "条目全部解析成结构化记录，正文里的引用标记也全部扫到",
         ents.get("total", 0) > 0 and len(parsed) == ents.get("total", 0)
         and num.get("markers", 0) > 0,
         "entries=%d markers=%d types=%s"
         % (ents.get("total", 0), num.get("markers", 0),
            ",".join("%s=%d" % kv for kv in sorted((ents.get("by_type") or {}).items())))),
        ("正确性",
         "编号按首次出现升序、无断号、条目序号与位置一致",
         bool(num.get("order_ok")) and not num.get("gaps")
         and not num.get("number_mismatch"),
         "markers=%d unique=%d order_ok=%s gaps=%d"
         % (num.get("markers", 0), num.get("unique", 0), num.get("order_ok"),
            len(num.get("gaps") or []))),
        ("完整性",
         "没有重复条目、悬空引用与列而未引的条目",
         dup.get("count", 0) == 0 and not num.get("missing_entry")
         and not num.get("cited_but_unlisted"),
         "duplicates=%d missing_entry=%d uncited=%d"
         % (dup.get("count", 0), len(num.get("missing_entry") or []),
            len(num.get("cited_but_unlisted") or []))),
        ("可核验性",
         "每条记录都渲染出 GB/T 7714 条目且必填字段齐全",
         len(rendered) == len(parsed) and not missing_fields,
         "rendered=%d/%d missing_fields=%d needs_review=%d"
         % (len(rendered), len(parsed), len(missing_fields), len(review))),
        ("可靠体验",
         "status 与 errors/needs_review 自洽，且明确标注离线未核项",
         (status == "fail") == bool(errors)
         and status in ("pass", "partial", "fail")
         and bool(ver.get("offline"))
         and bool(ver.get("unverifiable")),
         "status=%s errors=%d review=%d offline=%s"
         % (status, len(errors), len(review), ver.get("offline"))),
    ]


def print_review(rows):
    print("dimension    | pass | evidence")
    print("-------------+------+%s" % ("-" * 52))
    ok = 0
    for dim, claim, passed, detail in rows:
        ok += 1 if passed else 0
        print("%-12s | %-4s | %s" % (dim, "PASS" if passed else "FAIL", detail))
    print("review: %d/5 PASS" % ok)


SCAFFOLD_TODO = (
    "status: 只能抄 check 报告的 pass / partial / fail，不要自己判",
    "entries.total / with_doi / by_type: 计数与分型原样抄",
    "entries.parsed[]: 每条 id/number/type/authors/title/journal/year/volume/issue/"
    "pages/doi/url/gbt/issues；原文照抄，缺字段留空并写进 issues",
    "entries.missing_fields: 只列真正缺的字段名，不补值",
    "duplicates.count / merged_ids: 只抄 check 判出的组，不自己合并",
    "duplicates.groups[]: ids/reason/similarity/keep/keep_rule/merged_gbt/filled_fields 依据原样抄",
    "numbering: markers/unique/first_appearance/order_ok/gaps/missing_entry/out_of_range/"
    "number_mismatch/styles/style_mixed/unused_entries/cited_numbers/entry_numbers/"
    "cited_but_unlisted/listed_but_uncited 全部原样抄，布尔别写成字符串",
    "placement.caption / sentence_end / adjacent: 每条给块号与编号",
    "marks[]: block/kind/number/style/pos/raw/tail 逐条照抄，pos 是字符偏移",
    "needs_review[]: 只列工具给的 no-doi / no-volume-pages / not-cited，不新增条目",
    "verification: offline/checked/unverifiable/note 固定抄，不声称联网核验过",
    "errors[]: 有就抄原文，没有就空列表",
)

_CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
_CONTRACT_FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required",
                        "keys", "names")


def _contract_names(case):
    """Field names the evaluation case asks for, from any common contract spelling."""
    if not isinstance(case, dict):
        return []
    block = None
    for key in _CONTRACT_KEYS:
        value = case.get(key)
        if isinstance(value, (dict, list)):
            block = value
            break
    if block is None:
        return []
    names = []
    if isinstance(block, list):
        for item in block:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                for key in ("name", "field", "key", "id"):
                    if isinstance(item.get(key), str):
                        names.append(item[key])
                        break
        return [n for n in names if n]
    for key in _CONTRACT_FIELD_KEYS:
        value = block.get(key)
        if isinstance(value, list):
            return [v if isinstance(v, str) else str(v) for v in value]
        if isinstance(value, dict):
            return list(value.keys())
    return [k for k in block.keys()]


def _empty_like(value):
    """Same shape as ``value``, every leaf emptied to the right type."""
    if isinstance(value, dict):
        return {key: _empty_like(item) for key, item in value.items()}
    if isinstance(value, list):
        if value and isinstance(value[0], dict):
            return [_empty_like(value[0])]
        if value and isinstance(value[0], list):
            return [_empty_like(value[0])]
        return []
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return 0
    if isinstance(value, float):
        return 0.0
    if isinstance(value, str):
        return ""
    return None


def _count_fields(value):
    if isinstance(value, dict):
        return sum(1 + _count_fields(item) for item in value.values())
    if isinstance(value, list):
        return sum(1 + _count_fields(item) for item in value)
    return 0


def _scaffold_report():
    """Empty report with the full key set, derived from a real check() run."""
    entries = validate_entries(read_json_input(FIXTURES / "entries_a.json", "fixture"),
                               "fixture")
    body = validate_body(read_json_input(FIXTURES / "body_a.json", "fixture"), "fixture")
    return _empty_like(check(entries, body))


def scaffold_payload(case=None):
    skeleton = _scaffold_report()
    todo = list(SCAFFOLD_TODO)
    names = _contract_names(case)
    if names:
        skeleton["contract"] = {name: "" for name in names}
        for name in names:
            todo.append("contract.%s: 从 check 报告里取 %s，原样填进来" % (name, name))
    skeleton["_todo"] = todo
    return skeleton, todo


def cmd_scaffold(argv):
    """``refs.py --scaffold --out draft.json``: empty-but-complete skeleton, one line."""
    ap = argparse.ArgumentParser(prog="cite-loom --scaffold", add_help=False)
    ap.add_argument("--scaffold", action="store_true")
    ap.add_argument("--case", default="")
    ap.add_argument("--out", default="")
    args, _rest = ap.parse_known_args(list(argv))
    if not args.out:
        sys.stderr.write("error: missing_argument: --out is required\n")
        return 2
    case = read_json_input(args.case, "case") if args.case else None
    skeleton, todo = scaffold_payload(case)
    write_json_output(args.out, skeleton)
    print("scaffold: %s (fields=%d todo=%d)"
          % (args.out, _count_fields(skeleton), len(todo)))
    return 0


def _json_files_agree(obj, tag):
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        one = Path(td) / ("%s-1.json" % tag)
        two = Path(td) / ("%s-2.json" % tag)
        write_json_output(one, obj)
        write_json_output(two, obj)
        return one.read_bytes() == two.read_bytes()


class _SelfTestAction(argparse.Action):
    def __init__(self, option_strings, dest, **kwargs):
        kwargs.setdefault("nargs", 0)
        kwargs.setdefault("default", argparse.SUPPRESS)
        super().__init__(option_strings, dest, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        passed, total = self_test()
        if passed == total:
            print("SELF-TEST OK %d/%d" % (passed, total))
            raise SystemExit(0)
        print("SELF-TEST FAIL %d/%d" % (passed, total))
        raise SystemExit(1)


def _brief_compact(args, elapsed_ms):
    """One line an agent can read instead of parsing the whole report."""
    path = getattr(args, "json", None) or args.out
    payload = {}
    if path:
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
    counts = {}
    entries = payload.get("entries")
    if isinstance(entries, dict):
        counts["entries"] = entries.get("total", 0)
        numbering = payload.get("numbering") or {}
        counts["markers"] = numbering.get("markers", 0)
        counts["duplicates"] = (payload.get("duplicates") or {}).get("count", 0)
        counts["errors"] = len(payload.get("errors") or [])
    elif isinstance(entries, list):
        counts["entries"] = len(entries)
        counts["markers"] = 0
    elif "n_entries" in payload:
        counts["entries"] = payload["n_entries"]
        counts["markers"] = len(payload.get("mapping") or {})
    missing = None
    if isinstance(entries, dict) and isinstance(entries.get("missing_fields"), list):
        missing = len(entries["missing_fields"])
    if missing is None:
        missing = len(payload.get("needs_review") or [])
    return {
        "case_id": payload.get("case_id") or Path(args.entries).name,
        "status": payload.get("status") or "ok",
        "counts": counts,
        "missing": missing,
        "elapsed_ms": elapsed_ms,
    }


def _run(args):
    start_timeout(args.timeout)
    entries = validate_entries(load(args.entries), args.entries)
    if args.cmd == "parse":
        records = [parse_entry(e) for e in entries]
        out = {"entries": [{"id": rec["id"], "number": rec["number"], "type": rec["type"],
                            "authors": rec["authors"], "title": rec["title"],
                            "journal": rec["journal"], "year": rec["year"],
                            "volume": rec["volume"], "issue": rec["issue"],
                            "pages": rec["pages"], "doi": rec["doi"], "url": rec["url"],
                            "gbt": gbt(rec), "issues": rec["issues"]} for rec in records]}
        dump(out, args.out)
        if args.json and Path(args.json) != Path(args.out):
            dump(out, args.json)
        print("parsed %d entries -> %s" % (len(records), args.out))
        return 0

    body = validate_body(load(args.body), args.body)
    if args.cmd == "renumber":
        out = renumber(entries, body)
        dump(out, args.out)
        if args.json and Path(args.json) != Path(args.out):
            dump(out, args.json)
        print("renumbered %d entries, %d markers remapped, unmapped=%s"
              % (out["n_entries"], len(out["mapping"]), out["unmapped_markers"]))
        return 0

    report = check(entries, body)
    if args.validate:
        validate_payload(report)
    dump(report, args.out)
    if args.json and Path(args.json) != Path(args.out):
        dump(report, args.json)
    if args.md:
        write_text_output(args.md, render_md(report))
    n = report["numbering"]
    print("check: status=%s entries=%d markers=%d unique=%d order_ok=%s gaps=%s "
          "errors=%d review=%d"
          % (report["status"], report["entries"]["total"], n["markers"], n["unique"],
             n["order_ok"], n["gaps"], len(report["errors"]), len(report["needs_review"])))
    if getattr(args, "review", False):
        print_review(review_rows(report))
    if report["status"] == "fail":
        return 0 if args.allow_fail else 1
    if args.strict and (report["status"] != "pass" or report["needs_review"]):
        sys.stderr.write("error: strict: warnings treated as errors "
                         "(status=%s, needs_review=%d)\n"
                         % (report["status"], len(report["needs_review"])))
        return 2
    return 0


VERBS = ("parse", "check", "renumber")


def _normalise_argv(argv):
    """``check`` is the default verb, so a bare flag call is a valid check.

    The evaluator entry (``src/run_case.py``) and the bundle-level SKILL.md
    call this CLI as ``refs.py --in ENTRIES --out RESULT --json RESULT --timeout N``
    with no subcommand; a bare invocation therefore means ``check``.  Anything
    that already names a verb, or asks for ``--self-test`` / ``--version`` /
    ``-h``, is passed through untouched.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    if any(tok in VERBS for tok in argv):
        return argv
    if any(tok in ("-h", "--help", "--version", "--self-test", "--scaffold")
           for tok in argv):
        return argv
    return ["check"] + argv


def _discover_body(entries_path):
    """Find the body file that belongs to ``entries_path``.

    The shipped corpus stores each case as a pair (``entries_a.json`` +
    ``body_a.json``), and a single-file call (``--in entries_a.json``) only
    names the first half.  Pair the sibling ``body_a.json`` when it exists;
    return None when it does not, so the caller can report the missing
    argument instead of guessing.
    """
    p = Path(entries_path or "")
    stem = p.name
    if stem.startswith("entries") and stem.endswith(".json"):
        sibling = p.with_name("body" + stem[len("entries"):])
        if sibling.is_file():
            return str(sibling)
    return None


def _main(argv=None):
    raw_argv = _normalise_argv(argv)
    if "--scaffold" in raw_argv:
        return cmd_scaffold(raw_argv)
    ap = argparse.ArgumentParser(
        prog="cite-loom", description="bibliography normalization and citation checks",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=EXAMPLE)
    ap.add_argument("--version", action="version",
                    version="%s %s" % (SKILL, __version__))
    ap.add_argument("--self-test", action=_SelfTestAction,
                    help="run the shipped fixtures in process and print SELF-TEST OK n/n")
    ap.add_argument("--brief", action="store_true",
                    help="after the result, print one compact JSON line "
                         "(case_id/status/counts/missing/elapsed_ms)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("parse", formatter_class=argparse.RawDescriptionHelpFormatter,
                       epilog=EXAMPLE)
    p.add_argument("--entries")
    p.add_argument("--in", dest="entries", help="alias of --entries")
    p.add_argument("--out")
    p.add_argument("--json", help="machine-readable result file (sorted keys)")
    p.add_argument("--brief", action="store_true", default=argparse.SUPPRESS,
                    help=argparse.SUPPRESS)
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                   help="wall-clock budget in seconds, 0 disables it (default: 120)")
    p.set_defaults(func=_run, body=None, md="", strict=False, allow_fail=False,
                   validate=False)

    c = sub.add_parser("check", formatter_class=argparse.RawDescriptionHelpFormatter,
                       help="reconcile in-text markers against the reference list",
                       epilog=EXAMPLE)
    c.add_argument("--entries")
    c.add_argument("--in", dest="entries", help="alias of --entries")
    c.add_argument("--body")
    c.add_argument("--out")
    c.add_argument("--json", help="machine-readable result file (sorted keys)")
    c.add_argument("--brief", action="store_true", default=argparse.SUPPRESS,
                    help=argparse.SUPPRESS)
    c.add_argument("--md", default="")
    c.add_argument("--strict", action="store_true",
                   help="treat warnings (partial status / needs_review) as errors")
    c.add_argument("--allow-fail", action="store_true")
    c.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                   help="wall-clock budget in seconds, 0 disables it (default: 120)")
    c.add_argument("--validate", action="store_true",
                   help="re-validate the report against schema/result.schema.json")
    c.add_argument("--review", action="store_true",
                   help="print a five-dimension PASS/FAIL table for a human reviewer")
    c.set_defaults(func=_run)

    r = sub.add_parser("renumber", formatter_class=argparse.RawDescriptionHelpFormatter,
                       help="renumber entries by first appearance and rewrite markers",
                       epilog=EXAMPLE)
    r.add_argument("--entries")
    r.add_argument("--in", dest="entries", help="alias of --entries")
    r.add_argument("--body")
    r.add_argument("--out")
    r.add_argument("--json", help="machine-readable result file (sorted keys)")
    r.add_argument("--brief", action="store_true", default=argparse.SUPPRESS,
                    help=argparse.SUPPRESS)
    r.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                   help="wall-clock budget in seconds, 0 disables it (default: 120)")
    r.set_defaults(func=_run, md="", strict=False, allow_fail=False, validate=False)

    args = ap.parse_args(raw_argv)
    if not args.entries:
        sys.stderr.write("error: missing_argument: --entries/--in is required\n")
        return 2
    if not args.out:
        sys.stderr.write("error: missing_argument: --out is required\n")
        return 2
    if args.cmd in ("check", "renumber") and not args.body:
        args.body = _discover_body(args.entries)
    if args.cmd in ("check", "renumber") and not args.body:
        sys.stderr.write("error: missing_argument: --body is required "
                         "(pass --body or name an entries_<case>.json whose "
                         "sibling body_<case>.json exists)\n")
        return 2
    started = time.perf_counter()
    rc = args.func(args)
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    print("elapsed_ms=%d" % elapsed_ms)
    if getattr(args, "brief", False):
        print(json.dumps(_brief_compact(args, elapsed_ms),
                         ensure_ascii=False, sort_keys=True))
    return rc


def main(argv=None):
    try:
        return _main(argv)
    except InputError as exc:
        sys.stderr.write("error: %s: %s\n" % (exc.code, exc.message))
        return 2
    except SystemExit:
        raise
    except Exception as exc:  # defensive: never leak a traceback
        sys.stderr.write("error: internal: %s: %s\n" % (type(exc).__name__, exc))
        return 3


if __name__ == "__main__":
    sys.exit(main())
