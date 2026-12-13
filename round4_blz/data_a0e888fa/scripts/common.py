#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared I/O, parsing, unit and normalization helpers.

Python 3.8+, standard library only (no pandas / numpy required).
Every helper is deterministic: no randomness, no network, no global state.
Callers are responsible for recording each change in the evidence log.
"""

import csv
import hashlib
import io
import json
import os
import re
import unicodedata
import zipfile
from datetime import datetime, timedelta
from xml.etree import ElementTree as ET

DATA_SUFFIXES = (".csv", ".tsv", ".txt", ".json", ".xlsx")
SKIP_NAMES = {
    "case.json", "task.md", "readme.md", "skill.md", "submission.md",
    "manifest.json", "result.json", "evidence.json",
}

# --------------------------------------------------------------------------
# generic io
# --------------------------------------------------------------------------


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, obj):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def write_csv(path, headers, rows):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(headers)
        for row in rows:
            w.writerow(row)
    os.replace(tmp, path)


def relpath(path, start):
    try:
        return os.path.relpath(path, start)
    except ValueError:  # different drive on Windows
        return path


# --------------------------------------------------------------------------
# text decoding with encoding / mojibake repair
# --------------------------------------------------------------------------

_MOJIBAKE_MARKERS = ("Ã", "Â", "â€", "ï¼", "ðŸ", "å¤", "æ", "ç", "è", "é", "ä¸")
_MOJIBAKE_RE = re.compile("|".join(re.escape(m) for m in _MOJIBAKE_MARKERS))


def mojibake_score(text):
    if not text:
        return 0
    score = text.count("\ufffd") * 10
    score += len(_MOJIBAKE_RE.findall(text))
    score += sum(1 for ch in text if unicodedata.category(ch) in ("Cc", "Co", "Cn") and ch not in "\n\r\t")
    return score


def read_text(path):
    """Return (text, meta). Tries common encodings and repairs UTF-8-as-Latin-1."""
    with open(path, "rb") as fh:
        raw = fh.read()
    notes = []
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("utf-8-sig", errors="replace")
        return _repair_document(text, "utf-8-sig", notes)
    # A byte sequence that is valid UTF-8 is almost certainly UTF-8; only fall
    # back to legacy encodings when UTF-8 decoding fails outright.
    try:
        text = raw.decode("utf-8")
        return _repair_document(text, "utf-8", notes)
    except UnicodeDecodeError:
        pass
    for enc in ("gb18030", "cp1252", "latin-1"):
        try:
            return _repair_document(raw.decode(enc), enc, notes)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), {"encoding": "latin-1", "notes": notes}


def _repair_document(text, encoding, notes):
    if mojibake_score(text) > 0:
        try:
            fixed = text.encode("latin-1").decode("utf-8")
            if mojibake_score(fixed) < mojibake_score(text):
                text = fixed
                notes.append("mojibake_repaired")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return text, {"encoding": encoding, "notes": notes}


def repair_mojibake(value):
    """Repair a single cell that looks like UTF-8 decoded as Latin-1."""
    if not isinstance(value, str) or not _MOJIBAKE_RE.search(value):
        return value, False
    try:
        fixed = value.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return value, False
    if mojibake_score(fixed) < mojibake_score(value):
        return fixed, True
    return value, False


# --------------------------------------------------------------------------
# table readers
# --------------------------------------------------------------------------


def sniff_delimiter(text):
    lines = [ln for ln in text.splitlines() if ln.strip()][:30]
    best = None
    for order, delim in enumerate((",", "\t", ";", "|")):
        counts = [ln.count(delim) for ln in lines]
        if not counts:
            continue
        mode = max(set(counts), key=counts.count)
        if mode == 0:
            continue
        consistent = sum(1 for c in counts if c == mode)
        score = consistent * 10 + mode
        if best is None or score > best[0]:
            best = (score, -order, delim)
    return best[2] if best else ","


def _read_delimited(path):
    text, meta = read_text(path)
    delim = "\t" if path.lower().endswith(".tsv") else sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    raw_rows = [row for row in reader]
    while raw_rows and all(not str(c).strip() for c in raw_rows[0]):
        raw_rows.pop(0)
    if not raw_rows:
        return {"headers": [], "rows": [], "meta": dict(meta, delimiter=delim, ragged=0)}
    headers = [str(c).replace("\ufeff", "").strip() for c in raw_rows[0]]
    rows, ragged = [], 0
    width = len(headers)
    for row in raw_rows[1:]:
        if not any(str(c).strip() for c in row):
            continue
        if len(row) != width:
            ragged += 1
            if len(row) < width:
                row = list(row) + [""] * (width - len(row))
            else:
                row = row[:width]
        rows.append([str(c).strip() for c in row])
    meta.update({"delimiter": delim, "ragged": ragged})
    return {"headers": headers, "rows": rows, "meta": meta}


def _read_json_table(path):
    text, meta = read_text(path)
    obj = json.loads(text)
    if isinstance(obj, dict):
        picked = None
        for key in ("records", "rows", "data", "items", "table", "values", "dataset"):
            if isinstance(obj.get(key), list):
                picked = obj[key]
                break
        if picked is None:
            # single record or mapping of columns -> lists
            if all(isinstance(v, list) for v in obj.values()) and obj:
                length = max(len(v) for v in obj.values())
                rows = [[str(obj[k][i]) if i < len(obj[k]) else "" for k in obj] for i in range(length)]
                return {"headers": list(obj.keys()), "rows": rows, "meta": meta}
            picked = [obj]
        obj = picked
    if not isinstance(obj, list):
        raise ValueError("JSON is not a table")
    headers, seen = [], set()
    for rec in obj:
        if isinstance(rec, dict):
            for key in rec:
                if key not in seen:
                    seen.add(key)
                    headers.append(str(key))
    rows = []
    for rec in obj:
        row = []
        for key in headers:
            val = rec.get(key, "") if isinstance(rec, dict) else ""
            if val is None:
                val = ""
            elif isinstance(val, (dict, list)):
                val = json.dumps(val, ensure_ascii=False)
            row.append(str(val).strip())
        rows.append(row)
    meta["format"] = "json"
    return {"headers": headers, "rows": rows, "meta": meta}


def _xml_text(node):
    return "".join(node.itertext())


def _read_xlsx(path):
    """Minimal XLSX reader: first worksheet, shared/inline strings, raw values."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", ns):
                shared.append(_xml_text(si))
        sheet_path = None
        for candidate in ("xl/worksheets/sheet1.xml",):
            if candidate in names:
                sheet_path = candidate
        if sheet_path is None:
            sheets = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not sheets:
                raise ValueError("no worksheet in xlsx")
            sheet_path = sheets[0]
        root = ET.fromstring(zf.read(sheet_path))
        grid = {}
        max_col = 0
        for row_node in root.iter("{%s}row" % ns["m"]):
            for cell in row_node.findall("m:c", ns):
                ref = cell.get("r", "")
                m = re.match(r"([A-Z]+)(\d+)", ref)
                if not m:
                    continue
                col = 0
                for ch in m.group(1):
                    col = col * 26 + (ord(ch) - 64)
                col -= 1
                rnum = int(m.group(2))
                max_col = max(max_col, col)
                ctype = cell.get("t")
                val = ""
                if ctype == "inlineStr":
                    node = cell.find("m:is", ns)
                    val = _xml_text(node) if node is not None else ""
                else:
                    vnode = cell.find("m:v", ns)
                    if vnode is not None and vnode.text is not None:
                        val = vnode.text
                        if ctype == "s":
                            try:
                                val = shared[int(val)]
                            except (ValueError, IndexError):
                                pass
                        elif ctype == "b":
                            val = "TRUE" if val == "1" else "FALSE"
                grid[(rnum, col)] = str(val).strip()
        max_row = max((r for r, _ in grid), default=0)
        if not grid:
            return {"headers": [], "rows": [], "meta": {"format": "xlsx"}}
        headers = [grid.get((1, c), "") for c in range(max_col + 1)]
        rows = [[grid.get((r, c), "") for c in range(max_col + 1)] for r in range(2, max_row + 1)]
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    return {"headers": headers, "rows": rows, "meta": {"format": "xlsx", "encoding": "binary", "notes": []}}


def read_table(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        table = _read_json_table(path)
    elif ext == ".xlsx":
        table = _read_xlsx(path)
    else:
        table = _read_delimited(path)
    table["meta"]["format"] = table["meta"].get("format", ext.lstrip("."))
    table["meta"]["path"] = path
    return table


# --------------------------------------------------------------------------
# normalization and value parsing
# --------------------------------------------------------------------------

MISSING_TOKENS = {
    "", "-", "--", "---", "—", "–", "－", "−", ".", "?", "/", "／", "\\",
    "na", "n/a", "n.a.", "n.a", "na.", "nan", "none", "null", "nil", "missing",
    "缺失", "缺测", "无", "无数据", "空", "空值", "待测", "待定", "未测", "未测定",
    "未检测", "未分析", "未做", "不详", "unknown", "tbd", "not available",
    "not measured", "not applicable",
}
NOT_DETECTED_TOKENS = {
    "nd", "n.d.", "n.d", "n/d", "not detected", "not-detected", "未检出",
    "未检出（nd）", "未检出(nd)", "低于检出限", "＜检出限",
}
SENTINEL_VALUES = (-999.0, -9999.0, -99999.0, -999.0, 9999.0)
UNIT_SKIP = {"", "1", "-", "na", "n/a", "none", "null", "无量纲", "dimensionless", "unitless", "ratio"}


def nfkc(text):
    return unicodedata.normalize("NFKC", str(text))


_SUPERSCRIPT = {
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5",
    "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁺": "+", "⁻": "-",
}


def desup(text):
    """Turn unicode superscripts into explicit '^n' before NFKC eats them."""
    out = []
    for ch in str(text):
        if ch in _SUPERSCRIPT:
            out.append("^" + _SUPERSCRIPT[ch])
        else:
            out.append(ch)
    return "".join(out)


def norm_header(name):
    name = nfkc(name).replace("\ufeff", "")
    name = re.sub(r"\s+", " ", name).strip()
    return name


def norm_key_text(value):
    """Normalize a value for duplicate-key comparison (not for output)."""
    if value is None:
        return ""
    text = nfkc(value).strip()
    text = text.replace("\u00a0", " ").replace("\u2009", " ")
    text = re.sub(r"\s+", " ", text)
    text = text.casefold()
    unit = parse_unit(text)
    if unit and unit.get("canonical"):
        text = unit["canonical"]
    return text


def unique_headers(headers):
    seen, out = {}, []
    for h in headers:
        base = norm_header(h) or "column"
        count = seen.get(base, 0) + 1
        seen[base] = count
        out.append(base if count == 1 else "%s__%d" % (base, count))
    return out


ROLE_METRIC = {"metric", "analyte", "parameter", "measure", "measure_name", "indicator",
               "item", "variable", "test", "test_item", "指标", "项目", "参数", "检测项目",
               "分析物", "污染物", "测定项目", "变量"}
ROLE_UNIT = {"unit", "units", "uom", "unit_name", "单位", "计量单位"}
ROLE_VALUE = {"value", "result", "measurement", "concentration", "reading", "obs",
              "observation", "数值", "结果", "测定值", "浓度", "检测值", "测量值"}
KEY_HINTS = {"id", "sample_id", "sampleid", "record_id", "subject_id", "patient_id",
             "participant_id", "sample", "样品编号", "样本编号", "编号", "受试者编号",
             "记录编号", "code"}


def find_col(headers, names):
    lowered = {str(h).casefold(): h for h in headers}
    for name in names:
        if name.casefold() in lowered:
            return lowered[name.casefold()]
    for header in headers:
        base = str(header).casefold()
        for name in names:
            if base.startswith(name.casefold() + " ") or base.startswith(name.casefold() + "("):
                return header
    return None


def parse_number(value):
    """Return (float|None, info). Accepts thousands separators, unicode minus,
    parentheses negatives, percent sign and scientific notation."""
    if value is None:
        return None, {"kind": "missing"}
    s = nfkc(desup(value)).strip()
    if s == "":
        return None, {"kind": "missing"}
    s = s.replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    s = s.replace("−", "-").replace("–", "-").replace("—", "-")
    negative = False
    if re.fullmatch(r"\(.*\)", s):
        negative = True
        s = s[1:-1].strip()
    s = re.sub(r"(?i)(?:[x×]\s*10\s*\^?\s*([+-]?\d+))", r"e\1", s)
    s = re.sub(r"(?i)\b10\s*\^\s*([+-]?\d+)", r"e\1", s)
    s = s.replace("%", "").strip()
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    if re.fullmatch(r"-?\d{1,3}( \d{3})+(\.\d+)?", s):
        s = s.replace(" ", "")
    try:
        number = float(s)
    except ValueError:
        return None, {"kind": "text", "raw": str(value)}
    if negative:
        number = -number
    return number, {"kind": "number", "raw": str(value)}


def classify_cell(value, extra_missing=None):
    """Classify a raw cell as value / missing / missing_code / not_detected /
    below_lod / above_range. Never turns 'not detected' into 0."""
    if value is None:
        return {"category": "missing", "value": None, "raw": None, "note": "empty"}
    raw = str(value)
    s = nfkc(raw).strip()
    if s == "":
        return {"category": "missing", "value": None, "raw": raw, "note": "empty"}
    token = s.strip("\"'").strip().casefold()
    extra = {nfkc(str(x)).strip().casefold() for x in (extra_missing or [])}
    if token in extra:
        return {"category": "missing_code", "value": None, "raw": raw, "note": "declared missing code"}
    if token in NOT_DETECTED_TOKENS:
        return {"category": "not_detected", "value": None, "raw": raw, "note": "not detected / ND"}
    if token in MISSING_TOKENS:
        return {"category": "missing", "value": None, "raw": raw, "note": "missing token"}
    m = re.fullmatch(r"([<>≤≥])\s*=?\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([A-Za-zµμ/%^0-9\-]*)", s)
    if m:
        bound = float(m.group(2))
        if m.group(1) in ("<", "≤"):
            return {"category": "below_lod", "value": None, "raw": raw, "lod": bound,
                    "note": "below limit of detection"}
        return {"category": "above_range", "value": None, "raw": raw, "bound": bound,
                "note": "above upper reporting bound"}
    number, info = parse_number(s)
    if number is not None and number in SENTINEL_VALUES:
        return {"category": "missing_code", "value": None, "raw": raw, "note": "numeric sentinel"}
    if number is not None:
        return {"category": "value", "value": number, "raw": raw, "note": ""}
    return {"category": "text", "value": s, "raw": raw, "note": "non-numeric text"}


def fmt_num(value):
    if value is None:
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number == 0:
        return "0"
    if number.is_integer() and abs(number) < 1e15:
        return str(int(number))
    return "%.12g" % number


def _quantile(sorted_values, q):
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    pos = (len(sorted_values) - 1) * q
    low = int(pos)
    high = min(low + 1, len(sorted_values) - 1)
    frac = pos - low
    return float(sorted_values[low]) * (1 - frac) + float(sorted_values[high]) * frac


def numeric_summary(values):
    vals = sorted(float(v) for v in values if v is not None)
    n = len(vals)
    if n == 0:
        return {"n": 0}
    q1, q3 = _quantile(vals, 0.25), _quantile(vals, 0.75)
    median = _quantile(vals, 0.5)
    mad = _quantile(sorted(abs(v - median) for v in vals), 0.5)
    return {
        "n": n,
        "min": vals[0],
        "max": vals[-1],
        "mean": sum(vals) / n,
        "median": median,
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
        "mad": mad,
        "stdev": (sum((v - sum(vals) / n) ** 2 for v in vals) / (n - 1)) ** 0.5 if n > 1 else 0.0,
    }


def robust_bounds(values):
    """IQR fences and MAD-z threshold. Returns None when fewer than 8 values."""
    stat = numeric_summary(values)
    if stat.get("n", 0) < 8:
        return None
    iqr = stat["iqr"]
    mad = stat["mad"]
    return {
        "n": stat["n"],
        "median": stat["median"],
        "iqr_low": stat["q1"] - 1.5 * iqr,
        "iqr_high": stat["q3"] + 1.5 * iqr,
        "mad_limit": 3.5 * 1.4826 * mad if mad else None,
        "method": "IQR(1.5) + MAD z>3.5",
    }


_DATE_FORMATS = (
    ("%Y-%m-%d", "iso"),
    ("%Y/%m/%d", "ymd_slash"),
    ("%Y.%m.%d", "ymd_dot"),
    ("%Y年%m月%d日", "cn"),
    ("%Y%m%d", "compact"),
    ("%d-%b-%Y", "dmy_mon"),
    ("%b %d, %Y", "mdy_mon"),
    ("%d %b %Y", "dmy_mon"),
    ("%Y-%m-%d %H:%M:%S", "iso_dt"),
    ("%Y/%m/%d %H:%M:%S", "ymd_slash_dt"),
)


def parse_date(value):
    """Return (iso_string|None, format_name, ambiguous_bool)."""
    if value is None:
        return None, None, False
    s = nfkc(value).strip()
    if not s:
        return None, None, False
    for fmt, name in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d"), name, False
        except ValueError:
            continue
    m = re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", s)
    if m:
        first, second, year = int(m.group(1)), int(m.group(2)), m.group(3)
        if first > 12 >= second:
            return "%s-%02d-%02d" % (year, second, first), "dmy", False
        if second > 12 >= first:
            return "%s-%02d-%02d" % (year, first, second), "mdy", False
        # both <= 12: ambiguous, prefer day-first and flag it
        return "%s-%02d-%02d" % (year, second, first), "ambiguous_dmy", True
    if re.fullmatch(r"\d{5}(\.\d+)?", s):
        serial = float(s)
        if 20000 <= serial <= 80000:
            base = datetime(1899, 12, 30)
            return (base + timedelta(days=serial)).strftime("%Y-%m-%d"), "excel_serial", False
    return None, None, False


# --------------------------------------------------------------------------
# units
# --------------------------------------------------------------------------

_BASE_UNITS = {
    "g": ("mass", 1.0),
    "l": ("volume", 1.0),
    "m": ("length", 1.0),
    "s": ("time", 1.0),
    "mol": ("amount", 1.0),
    "pa": ("pressure", 1.0),
    "j": ("energy", 1.0),
    "cal": ("energy", 4.184),
    "bq": ("radioactivity", 1.0),
    "k": ("temperature", 1.0),
}
_PREFIXES = {
    "": 1.0, "y": 1e-24, "z": 1e-21, "a": 1e-18, "f": 1e-15, "p": 1e-12,
    "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "c": 1e-2,
    "d": 1e-1, "da": 1e1, "h": 1e2, "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12,
}
_MOLAR_PREFIX = {"M": 1.0, "mM": 1e-3, "uM": 1e-6, "µM": 1e-6, "μM": 1e-6,
                 "nM": 1e-9, "pM": 1e-12, "fM": 1e-15, "aM": 1e-18, "cM": 1e-2, "dM": 1e-1}
_DIMENSIONLESS = {"%": 1e-2, "ppm": 1e-6, "ppb": 1e-9, "ppt": 1e-12,
                  "percent": 1e-2, "百分比": 1e-2}
_TEMPERATURE = {"c": "C", "°c": "C", "℃": "C", "degc": "C", "celsius": "C",
                "f": "F", "°f": "F", "℉": "F", "degf": "F", "fahrenheit": "F",
                "k": "K", "kelvin": "K"}
_UNIT_ALIASES = {
    "min": ("time", 60.0), "mins": ("time", 60.0), "minute": ("time", 60.0),
    "h": ("time", 3600.0), "hr": ("time", 3600.0), "hrs": ("time", 3600.0),
    "hour": ("time", 3600.0), "d": ("time", 86400.0), "day": ("time", 86400.0),
    "wk": ("time", 604800.0), "week": ("time", 604800.0),
    "yr": ("time", 31557600.0), "year": ("time", 31557600.0),
}
_TARGET_DEFAULTS = {
    (("mass",), ("volume",)): "mg/L",
    (("mass",), ("mass",)): "mg/kg",
    (("amount",), ("volume",)): "mol/L",
    (("volume",), ("volume",)): "mL/L",
    (("mass",), ()): "mg",
    (("volume",), ()): "L",
    (("length",), ()): "m",
    (("time",), ()): "s",
    ((), ()): "1",
}


def _strip_scale(text):
    text = text.strip()
    m = re.fullmatch(r"(?:x|×)?\s*10\s*\^?\s*([+-]?\d+)", text)
    if m:
        return 10 ** int(m.group(1)), ""
    m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*(?:x|×)\s*10\s*\^?\s*([+-]?\d+)", text)
    if m:
        return float(m.group(1)) * (10 ** int(m.group(2))), ""
    return None, text


def parse_unit(unit):
    """Parse a unit string into {family, factor, text, special}. Returns None
    when the unit cannot be interpreted."""
    if unit is None:
        return None
    s = nfkc(desup(unit)).strip()
    if s.casefold() in UNIT_SKIP:
        return {"family": ((), ()), "factor": 1.0, "text": s, "special": None, "parts": [],
                "canonical": "dimensionless|1"}
    s = s.replace("−", "-").replace("–", "-").replace("—", "-")
    s = s.replace("·", " ").replace("⋅", " ").replace("*", " ").replace("×", "")
    s = s.replace("／", "/").replace("?", "/")
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\bper\b", "/", s)
    s = re.sub(r"\s+", " ", s).strip()
    if s.casefold() in _TEMPERATURE:
        scale = _TEMPERATURE[s.casefold()]
        return {"family": ("temperature",), "factor": 1.0, "text": s,
                "special": "temperature", "scale": scale, "parts": [],
                "canonical": "temperature|%s" % scale}
    if s in _MOLAR_PREFIX:
        return {"family": (("amount",), ("volume",)), "factor": _MOLAR_PREFIX[s],
                "text": s, "special": None, "parts": [],
                "canonical": "amount/volume|%r" % _MOLAR_PREFIX[s]}
    if s in _DIMENSIONLESS:
        return {"family": ((), ()), "factor": _DIMENSIONLESS[s], "text": s,
                "special": None, "parts": [],
                "canonical": "dimensionless|%r" % _DIMENSIONLESS[s]}
    numerator, denominator = [], []
    factor = 1.0
    for part_index, part in enumerate(s.split("/")):
        side = numerator if part_index == 0 else denominator
        part = part.strip()
        if not part:
            continue
        for term in part.split(" "):
            term = term.strip().strip("()")
            if not term:
                continue
            scale, remainder = _strip_scale(term)
            if scale is not None:
                factor *= scale
                continue
            term = remainder
            if term in _DIMENSIONLESS:
                factor *= _DIMENSIONLESS[term]
                continue
            m = re.fullmatch(r"([A-Za-zµμ°Ω]+)\^?([-+]?\d+)?", term)
            if not m:
                return None
            token, exponent = m.group(1), int(m.group(2) or "1")
            if token.casefold() in _TEMPERATURE:
                scale = _TEMPERATURE[token.casefold()]
                return {"family": ("temperature",), "factor": 1.0, "text": s,
                        "special": "temperature", "scale": scale, "parts": [],
                        "canonical": "temperature|%s" % scale}
            base, prefix = None, ""
            if token.lower() in _UNIT_ALIASES:
                family, base_factor = _UNIT_ALIASES[token.lower()]
                eff_exp = exponent if side is numerator else -exponent
                if eff_exp < 0:
                    denominator.append((family, -eff_exp))
                elif eff_exp > 0:
                    numerator.append((family, eff_exp))
                factor *= base_factor ** eff_exp
                continue
            for candidate in sorted(_BASE_UNITS, key=len, reverse=True):
                if token.lower() == candidate and len(token) == len(candidate):
                    base, prefix = candidate, ""
                    break
            if base is None and len(token) > 1:
                for cand_prefix in sorted(_PREFIXES, key=len, reverse=True):
                    if not cand_prefix:
                        continue
                    rest = token[len(cand_prefix):]
                    if token.startswith(cand_prefix) and rest.lower() in _BASE_UNITS:
                        base, prefix = rest.lower(), cand_prefix
                        break
            if base is None:
                return None
            family, base_factor = _BASE_UNITS[base]
            term_factor = base_factor * _PREFIXES.get(prefix, 1.0)
            eff_exp = exponent if side is numerator else -exponent
            if eff_exp < 0:
                denominator.append((family, -eff_exp))
            elif eff_exp > 0:
                numerator.append((family, eff_exp))
            factor *= term_factor ** eff_exp
    if not numerator and not denominator:
        return None
    def key(side):
        fams = []
        for fam, exp in side:
            fams.extend([fam] * exp)
        return tuple(sorted(fams))
    family = (key(numerator), key(denominator))
    return {"family": family, "factor": factor, "text": s, "special": None, "parts": [],
            "canonical": "%r|%r" % (family, factor)}


def same_unit(a, b):
    ua, ub = parse_unit(a), parse_unit(b)
    if not ua or not ub:
        return False
    return ua.get("canonical") == ub.get("canonical")


def unit_compatible(a, b):
    ua, ub = parse_unit(a), parse_unit(b)
    if not ua or not ub:
        return False
    if ua.get("special") or ub.get("special"):
        return ua.get("special") == ub.get("special") == "temperature"
    return ua["family"] == ub["family"]


def convert_value(value, from_unit, to_unit):
    """Return (converted|None, ratio|None, note). Temperature uses affine scale."""
    if value is None:
        return None, None, "no value"
    fu, tu = parse_unit(from_unit), parse_unit(to_unit)
    if not fu or not tu:
        return None, None, "unit_unparsed"
    if fu.get("special") or tu.get("special"):
        if fu.get("special") != tu.get("special"):
            return None, None, "incompatible"
        if fu["scale"] == tu["scale"]:
            return value, 1.0, ""
        if fu["scale"] == "C":
            celsius = value
        elif fu["scale"] == "F":
            celsius = (value - 32.0) * 5.0 / 9.0
        else:
            celsius = value - 273.15
        if tu["scale"] == "C":
            return celsius, None, ""
        if tu["scale"] == "F":
            return celsius * 9.0 / 5.0 + 32.0, None, ""
        return celsius + 273.15, None, ""
    if fu["family"] != tu["family"]:
        return None, None, "incompatible"
    ratio = fu["factor"] / tu["factor"]
    return value * ratio, ratio, ""


def unit_family_text(unit):
    parsed = parse_unit(unit)
    if not parsed:
        return "unknown"
    if parsed.get("special"):
        return parsed["special"]
    nums, dens = parsed["family"]
    if not nums and not dens:
        return "dimensionless"
    return "%s per %s" % ("*".join(nums) or "1", "*".join(dens) or "1")


# --------------------------------------------------------------------------
# case / contract / rules
# --------------------------------------------------------------------------


def get_any(mapping, keys, default=None):
    if not isinstance(mapping, dict):
        return default
    lowered = {str(k).casefold(): k for k in mapping}
    for key in keys:
        if key in mapping:
            return mapping[key]
        match = lowered.get(str(key).casefold())
        if match is not None:
            return mapping[match]
    return default


def looks_like_path(text):
    return isinstance(text, str) and text.lower().endswith(DATA_SUFFIXES)


def _contract_entry(value, key=None):
    if isinstance(value, str):
        if looks_like_path(value) or "/" in value or "\\" in value:
            return {"key": key, "path": value, "required": True}
        return None
    if isinstance(value, dict):
        path = get_any(value, ["path", "file", "filename", "name", "output", "target", "文件", "路径"])
        if not isinstance(path, str):
            return None
        entry = {
            "key": key or get_any(value, ["key", "id", "field", "字段"]),
            "path": path,
            "format": get_any(value, ["format", "type", "格式"]),
            "columns": get_any(value, ["columns", "fields", "schema", "列", "字段列表"]),
            "required": bool(get_any(value, ["required", "必需"], True)),
            "description": get_any(value, ["description", "desc", "说明", "title"]),
        }
        return entry
    return None


def parse_contract(case):
    """Normalize output_contract into a list of {key, path, format, columns, required}."""
    raw = get_any(case, ["output_contract", "outputContract", "outputs_contract", "contract",
                         "deliverables", "required_outputs", "输出契约", "输出要求"])
    entries = []
    if isinstance(raw, list):
        for item in raw:
            entry = _contract_entry(item)
            if entry:
                entries.append(entry)
    elif isinstance(raw, dict):
        if isinstance(raw.get("files"), list):
            for item in raw["files"]:
                entry = _contract_entry(item)
                if entry:
                    entries.append(entry)
        elif isinstance(raw.get("outputs"), list):
            for item in raw["outputs"]:
                entry = _contract_entry(item)
                if entry:
                    entries.append(entry)
        else:
            for key, value in raw.items():
                if key in ("fields", "result_fields", "schema"):
                    continue
                entry = _contract_entry(value, key=key)
                if entry:
                    entries.append(entry)
    elif isinstance(raw, str):
        for token in re.split(r"[\s,;，；]+", raw):
            if looks_like_path(token):
                entries.append({"key": None, "path": token, "required": True})
    # result.json fields declared directly
    result_fields = get_any(case, ["result_fields", "result_schema", "output_fields"])
    return entries, result_fields, raw


def extract_workorder(case, task_text=""):
    """Return (items, text). items may be structured rule dicts."""
    raw = get_any(case, ["workorder", "work_order", "cleaning_workorder", "cleaning_rules",
                         "rules", "requirements", "instructions", "steps", "task", "清洗要求", "清洗规则"])
    items = []
    if isinstance(raw, list):
        items = [item for item in raw if isinstance(item, dict)]
        text = "\n".join(str(get_any(item, ["text", "description", "rule", "instruction", "说明"]))
                         for item in raw if isinstance(item, dict))
        if not text:
            text = "\n".join(str(item) for item in raw if not isinstance(item, dict))
    elif isinstance(raw, dict):
        text = json.dumps(raw, ensure_ascii=False)
        if get_any(raw, ["steps", "rules", "items"]) is not None:
            items = [i for i in get_any(raw, ["steps", "rules", "items"]) if isinstance(i, dict)]
    else:
        text = str(raw or "")
    if task_text:
        text = (text + "\n" + task_text).strip()
    return items, text


def normalize_type(value):
    text = str(value or "").strip().casefold()
    if text in ("numeric", "number", "float", "double", "int", "integer", "decimal", "数值", "数字"):
        return "numeric"
    if text in ("date", "datetime", "timestamp", "日期", "时间"):
        return "date"
    if text in ("bool", "boolean", "布尔"):
        return "boolean"
    if text in ("text", "string", "str", "categorical", "category", "字符", "文本", "分类"):
        return "text"
    return text or "unknown"


def _first(mapping, keys, default=None):
    value = get_any(mapping, keys)
    return default if value is None else value


def normalize_spec(name, value):
    spec = {
        "name": name, "type": "unknown", "unit": None, "target_unit": None,
        "min": None, "max": None, "missing_codes": [], "required": False,
        "key": False, "description": None,
    }
    if isinstance(value, dict):
        spec["type"] = normalize_type(_first(value, ["type", "dtype", "data_type", "datatype", "类型", "数据类型"], "unknown"))
        unit = _first(value, ["unit", "units", "uom", "单位", "量纲"])
        spec["unit"] = str(unit) if unit not in (None, "") else None
        target = _first(value, ["target_unit", "canonical_unit", "standard_unit", "目标单位", "标准单位"])
        spec["target_unit"] = str(target) if target not in (None, "") else spec["unit"]
        rng = _first(value, ["range", "allowed_range", "valid_range", "physical_range", "范围"])
        if isinstance(rng, (list, tuple)) and len(rng) >= 2:
            spec["min"], spec["max"] = rng[0], rng[1]
        spec["min"] = _first(value, ["min", "minimum", "min_value", "lower", "下限", "最小值"], spec["min"])
        spec["max"] = _first(value, ["max", "maximum", "max_value", "upper", "上限", "最大值"], spec["max"])
        codes = _first(value, ["missing_codes", "missing", "na_values", "null_values", "missing_values",
                               "缺失值", "缺失码", "缺失标记"])
        if isinstance(codes, str):
            codes = [codes]
        spec["missing_codes"] = list(codes or [])
        spec["required"] = bool(_first(value, ["required", "mandatory", "必需", "必填"], False))
        spec["key"] = bool(_first(value, ["key", "primary_key", "is_key", "unique", "主键", "唯一"], False))
        spec["description"] = _first(value, ["description", "desc", "label", "说明", "描述"])
        spec["action"] = _first(value, ["action", "on_out_of_range", "处理", "动作"])
    elif isinstance(value, str):
        spec["type"] = normalize_type(value)
        spec["unit"] = None
    return spec


def extract_specs(case):
    raw = get_any(case, ["dictionary", "data_dictionary", "schema", "fields", "variables",
                         "columns", "field_specs", "metrics", "数据字典", "字段定义"])
    specs = {}
    if isinstance(raw, dict):
        for name, value in raw.items():
            specs[str(name)] = normalize_spec(str(name), value)
    elif isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = _first(item, ["name", "field", "column", "key", "字段", "名称", "变量"])
            if name:
                specs[str(name)] = normalize_spec(str(name), item)
    return specs


def case_keys(case):
    raw = get_any(case, ["primary_key", "primary_keys", "unique_key", "keys", "key_fields", "主键"])
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        return [str(x) for x in raw]
    return []


def discover_data_files(input_dir, case):
    explicit = get_any(case, ["data_files", "files", "datasets", "input_files", "数据文件"])
    paths = []
    if isinstance(explicit, list):
        for item in explicit:
            path = item if isinstance(item, str) else get_any(item, ["path", "file", "name", "路径"])
            if isinstance(path, str):
                candidate = path if os.path.isabs(path) else os.path.join(input_dir, path)
                if os.path.isfile(candidate) and candidate not in paths:
                    paths.append(candidate)
    if not paths:
        for root, dirs, files in os.walk(input_dir):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ("__pycache__", "work", "output"))
            depth = os.path.relpath(root, input_dir).count(os.sep)
            if depth > 2:
                continue
            for name in sorted(files):
                if name.startswith(".") or name.casefold() in SKIP_NAMES:
                    continue
                if name.lower().endswith(DATA_SUFFIXES):
                    paths.append(os.path.join(root, name))
    return sorted(paths)


def load_case(input_dir):
    """Load case.json (or the first case-like JSON) and task.md."""
    case_path = None
    for name in ("case.json", "case.JSON", "case.json".upper()):
        candidate = os.path.join(input_dir, name)
        if os.path.isfile(candidate):
            case_path = candidate
            break
    if case_path is None:
        for name in sorted(os.listdir(input_dir)) if os.path.isdir(input_dir) else []:
            low = name.lower()
            if low.startswith("case") and low.endswith(".json"):
                case_path = os.path.join(input_dir, name)
                break
    case = {}
    warnings = []
    if case_path:
        text, meta = read_text(case_path)
        try:
            case = json.loads(text)
        except ValueError as exc:
            warnings.append("case.json is not valid JSON: %s" % exc)
            case = {"_raw_text": text}
        case["_path"] = case_path
        case["_encoding"] = meta["encoding"]
    else:
        warnings.append("no case.json found")
    task_text = ""
    task_path = os.path.join(input_dir, "task.md")
    if os.path.isfile(task_path):
        task_text, _ = read_text(task_path)
    return case, task_text, warnings


def judge_status(hard_failures, limitations):
    if hard_failures:
        return "failed"
    if limitations:
        return "partial"
    return "ok"
