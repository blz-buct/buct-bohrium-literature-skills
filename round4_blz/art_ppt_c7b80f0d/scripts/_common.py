#!/usr/bin/env python3
"""Shared helpers for the paper-to-academic-deck skill.

Standard library only. No network access, no absolute machine paths and no
writes outside the directories passed on the command line.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
from datetime import datetime, timezone

SKILL_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0"
EMU_PER_INCH = 914400

# ---------------------------------------------------------------------------
# files / json
# ---------------------------------------------------------------------------


def die(message: str, code: int = 2) -> "NoReturn":
    """Print a single-line error to stderr and exit non-zero."""
    print("ERROR: %s" % message, file=sys.stderr)
    raise SystemExit(code)


def warn(message: str) -> None:
    print("WARNING: %s" % message, file=sys.stderr)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def ensure_dir(path: str) -> str:
    if path:
        os.makedirs(path, exist_ok=True)
    return path


def read_json(path: str, default=None):
    try:
        # utf-8-sig tolerates the BOM that Windows editors and PowerShell's
        # Set-Content -Encoding UTF8 add to JSON files.
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except FileNotFoundError:
        if default is not None:
            return default
        die("file not found: %s" % path)
    except (OSError, ValueError) as exc:
        die("cannot read JSON %s: %s" % (path, exc))


def write_json(path: str, obj, indent: int = 2) -> str:
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent, sort_keys=False)
        fh.write("\n")
    os.replace(tmp, path)
    return path


def read_text(path: str, limit: int = 400000) -> str:
    """Read UTF-8 with a small, explicit fallback ladder; never crash on BOM."""
    with open(path, "rb") as fh:
        raw = fh.read(limit)
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return -1


def zip_report(path: str) -> dict:
    """Structural report for an OOXML/zip container (used by checks + examples)."""
    import zipfile

    report = {"path": path, "valid_zip": False, "entries": 0, "bad_member": None,
              "bytes": file_size(path), "sha256": None}
    if not os.path.isfile(path):
        report["error"] = "missing file"
        return report
    try:
        with zipfile.ZipFile(path) as zf:
            bad = zf.testzip()
            names = zf.namelist()
            report["valid_zip"] = bad is None
            report["entries"] = len(names)
            report["bad_member"] = bad
            report["names_head"] = sorted(names)[:12]
    except (zipfile.BadZipFile, OSError) as exc:
        report["error"] = str(exc)
        return report
    report["sha256"] = sha256_file(path)
    return report


def unwrap_text(value) -> str:
    """Accept a string, a list of strings, or a dict carrying a text field."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return "\n".join(unwrap_text(v) for v in value)
    if isinstance(value, dict):
        for key in ("text", "content", "body", "value", "markdown"):
            if key in value:
                return unwrap_text(value[key])
    return ""


# ---------------------------------------------------------------------------
# text normalization / segmentation
# ---------------------------------------------------------------------------

_WS_RE = re.compile(r"[ \t\u00a0\u3000]+")
_SPACE_AROUND_PUNCT = re.compile(r"\s+([,.;:!?%)\]])")


def norm_ws(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _WS_RE.sub(" ", text)
    return text.strip()


def squeeze(text: str) -> str:
    """Comparison form: whitespace-free, punctuation-light, case-folded."""
    text = norm_ws(text)
    text = _SPACE_AROUND_PUNCT.sub(r"\1", text)
    return text.replace(" ", "").lower()


ABBREVIATIONS = {
    "e.g.", "i.e.", "et al.", "fig.", "figs.", "eq.", "eqs.", "ref.", "refs.",
    "vs.", "etc.", "approx.", "sec.", "no.", "dr.", "prof.", "al.", "cf.",
    "u.s.", "u.k.", "inc.", "ltd.", "vol.", "pp.", "p.", "resp.",
}
_SENT_END = ".!?。！？"
_CLOSERS = "\"')]”’」』】"


def split_sentences(text: str) -> list:
    """Small, deterministic sentence splitter for EN + ZH prose."""
    text = norm_ws(text)
    if not text:
        return []
    out, buf = [], []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        buf.append(ch)
        if ch in _SENT_END:
            j = i + 1
            while j < n and text[j] in _CLOSERS:
                buf.append(text[j])
                j += 1
            # ASCII period: skip common abbreviations and decimals
            if ch == ".":
                tail = "".join(buf).lower()
                last_word = re.split(r"[\s(]", tail)[-1]
                if last_word in ABBREVIATIONS:
                    i = j
                    continue
                if i + 1 < n and text[i + 1].isdigit():
                    i = j
                    continue
                if j < n and text[j] not in " \n\t" and not is_cjk(text[j]):
                    i = j
                    continue
            candidate = "".join(buf).strip()
            if candidate:
                out.append(candidate)
            buf = []
            i = j
            while i < n and text[i] in " \n\t":
                i += 1
            continue
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def is_cjk(ch: str) -> bool:
    if not ch:
        return False
    o = ord(ch)
    return (
        0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0x3040 <= o <= 0x30FF
        or 0xAC00 <= o <= 0xD7AF
        or 0xF900 <= o <= 0xFAFF
    )


# ---------------------------------------------------------------------------
# approximate text metrics (used for overflow prediction on every code path)
# ---------------------------------------------------------------------------

_NARROW = set("iljI.,:;'!|()[]{}")
_WIDE = set("MW@%&QO")


def char_width_em(ch: str) -> float:
    if is_cjk(ch):
        return 1.0
    if ch == " ":
        return 0.28
    if ch in _NARROW:
        return 0.30
    if ch in _WIDE:
        return 0.86
    if ch.isdigit():
        return 0.55
    if ch.isupper():
        return 0.64
    return 0.52


def text_width_pt(text: str, size_pt: float) -> float:
    return sum(char_width_em(c) for c in text) * size_pt


def count_lines(text: str, size_pt: float, width_pt: float) -> int:
    """Greedy word/CJK wrap estimate. Never returns 0."""
    width_pt = max(24.0, float(width_pt))
    total = 0
    for para in (text or "").split("\n"):
        if not para.strip():
            total += 1
            continue
        line = 0.0
        lines = 1
        tokens = re.findall(r"[\u3000-\u9fff\uf900-\ufaff]|[^\s\u3000-\u9fff\uf900-\ufaff]+|\s+", para)
        for tok in tokens:
            w = text_width_pt(tok, size_pt)
            if line + w <= width_pt or line == 0:
                line += w
            else:
                lines += 1
                line = w if tok.strip() else 0
        total += lines
    return max(1, total)


def text_height_pt(paragraphs, width_pt: float, default_size: float = 18.0,
                   line_spacing: float = 1.18, space_after: float = 4.0) -> float:
    """paragraphs: list of dicts with text/size/space_after/bullet."""
    height = 0.0
    for para in paragraphs:
        text = para.get("text", "")
        size = float(para.get("size", default_size))
        lines = count_lines(text, size, width_pt)
        height += lines * size * line_spacing
        height += float(para.get("space_after", space_after))
    return height


# ---------------------------------------------------------------------------
# shortening that never mangles a measured value
# ---------------------------------------------------------------------------

UNIT_ALIASES = [
    # longest first so that "GHz" wins over "Hz"
    "percent", "percentage", "points", "point", "seconds", "second", "minutes",
    "minute", "hours", "hour", "tokens", "params", "layers", "pages", "page",
    "×", "％", "%", "ms", "µs", "us", "ns", "sec", "min", "hr", "GB", "TB",
    "MB", "KB", "dB", "kHz", "MHz", "GHz", "Hz", "mm", "cm", "km", "kg", "mg",
    "µg", "ug", "nm", "µm", "um", "mL", "ml", "mM", "µM", "nM", "bp", "kbp",
    "Gb", "Mb", "F1", "AUC", "BLEU", "ROUGE", "pp", "°C", "kPa", "MPa", "Pa",
    "kW", "MW", "mA", "kJ", "eV", "rpm", "fps", "atm", "mol", "mmol", "s",
    "h", "K", "W", "V", "A", "J", "L", "M", "m", "g", "x", "倍", "秒", "分钟",
    "小时", "页", "个", "层", "组", "次",
]
_UNIT_ALT = "|".join(re.escape(u) for u in sorted(UNIT_ALIASES, key=len, reverse=True))
NUM = r"[+\-−]?\d+(?:[.,]\d+)*"
_UNIT_HEAD_RE = re.compile(r"^\s*(" + _UNIT_ALT + r")(?![A-Za-z])")
_BOUNDARY = "，,；;：:、"


def _extends_to_unit(original: str, cut: str) -> str:
    rest = original[len(cut):]
    m = _UNIT_HEAD_RE.match(rest)
    if m and re.search(r"\d$", cut):
        return cut + rest[:m.end()]
    return cut


def shorten(text: str, limit: int = 110) -> str:
    """Clause-aware shortening. Keeps numbers with their units intact."""
    t = norm_ws(text)
    if len(t) <= limit:
        return t.rstrip()
    cut = t[:limit]
    floor = int(limit * 0.55)
    positions = [i for i, ch in enumerate(cut) if ch in _BOUNDARY and i >= floor]
    if positions:
        out = cut[: positions[-1]].rstrip(" " + _BOUNDARY)
    else:
        sp = cut.rfind(" ")
        out = cut[:sp] if sp > floor else cut
    out = _extends_to_unit(t, out)
    # Drop a dangling partial decimal (e.g. "23.") rather than ship it.
    if re.search(r"(?<![\w.])[+\-−]?\d+[.,]$", out):
        out = re.sub(r"[+\-−]?\d+[.,]$", "", out).rstrip(" ,;，；")
    out = out.rstrip()
    if out and out[-1] not in ".!?。！？…":
        out += "…"
    return out


# ---------------------------------------------------------------------------
# numeric evidence
# ---------------------------------------------------------------------------

_NUM_TOKEN_RE = re.compile(
    r"(?<![\w.])(" + NUM + r")(?:\s*(" + _UNIT_ALT + r")(?![A-Za-z]))?"
)
_UNIT_CANON = {
    "％": "%", "percent": "%", "percentage": "%", "seconds": "s", "second": "s",
    "sec": "s", "minutes": "min", "minute": "min", "hours": "h", "hour": "h",
    "hr": "h", "points": "pt", "point": "pt", "page": "pages", "pages": "pages",
    "倍": "x", "×": "x", "个": "count", "组": "groups", "次": "times",
    "层": "layers", "秒": "s", "分钟": "min", "小时": "h",
}


def canon_value(value: str) -> str:
    value = value.replace("−", "-").replace("，", ",")
    if "," in value and re.match(r"^[+-]?\d{1,3}(,\d{3})+$", value):
        value = value.replace(",", "")
    if value.startswith("+"):
        value = value[1:]
    return value


def canon_unit(unit) -> str:
    if not unit:
        return ""
    u = unit.strip()
    return _UNIT_CANON.get(u, _UNIT_CANON.get(u.lower(), u.lower()))


def extract_number_tokens(text: str) -> list:
    """Measured values only: a unit, a decimal, or a comma-grouped number.

    Plain small integers are deliberately ignored so that lists, years and
    figure numbers do not generate false positives.
    """
    out = []
    for m in _NUM_TOKEN_RE.finditer(text or ""):
        raw_num, unit = m.group(1), m.group(2)
        if not unit and "." not in raw_num and "," not in raw_num:
            continue
        val = canon_value(raw_num)
        if not unit and "." not in val:
            continue
        out.append({
            "raw": m.group(0).strip(),
            "value": val,
            "unit": canon_unit(unit),
            "canonical": val + canon_unit(unit),
            "start": m.start(),
        })
    return out


def numeric_canon_set(texts) -> set:
    out = set()
    for text in texts:
        for tok in extract_number_tokens(text):
            out.add(tok["canonical"])
    return out


# ---------------------------------------------------------------------------
# misc formatting
# ---------------------------------------------------------------------------


def fmt_locator(loc: dict) -> str:
    if not loc:
        return "unknown"
    material = loc.get("material_id") or "source"
    kind = loc.get("kind") or "text"
    start = loc.get("start")
    end = loc.get("end", start)
    if start is None:
        return "%s (%s)" % (material, kind)
    if kind == "line":
        return "%s L%s-L%s" % (material, start, end) if end != start else "%s L%s" % (material, start)
    if kind == "paragraph":
        return "%s ¶%s" % (material, start)
    if kind == "page":
        return "%s p.%s" % (material, start)
    return "%s offset %s-%s" % (material, start, end)


def clamp(value, low, high):
    return max(low, min(high, value))


def pct(part: float, whole: float) -> float:
    if not whole:
        return 0.0
    return round(100.0 * part / whole, 2)


def dedupe(items, key=None):
    seen, out = set(), []
    for item in items:
        k = key(item) if key else item
        if k in seen:
            continue
        seen.add(k)
        out.append(item)
    return out


def parse_int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def pick_first(mapping, keys, default=None):
    for key in keys:
        if isinstance(mapping, dict) and key in mapping and mapping[key] not in (None, "", []):
            return mapping[key]
    return default


def deep_find(node, keys, depth=0):
    """First non-empty value for any key anywhere in a nested dict/list."""
    if depth > 6:
        return None
    if isinstance(node, dict):
        for key in keys:
            if key in node and node[key] not in (None, "", []):
                return node[key]
        for value in node.values():
            found = deep_find(value, keys, depth + 1)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = deep_find(value, keys, depth + 1)
            if found is not None:
                return found
    return None


def shorten_path(path: str, root: str = "") -> str:
    """Keep output free of machine-specific absolute paths where possible."""
    if not path:
        return ""
    try:
        if root and os.path.abspath(path).startswith(os.path.abspath(root)):
            return os.path.relpath(path, root)
    except ValueError:
        pass
    return os.path.basename(path) if os.path.isabs(path) else path


def math_ceil(value: float) -> int:
    return int(math.ceil(value))
