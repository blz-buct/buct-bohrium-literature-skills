#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared I/O, case parsing and table profiling for the statistics skill.

Standard library only. No network, no writes outside the directories passed on
the command line, no absolute paths baked in.

The contract this module implements:

* read ``/input/case.json`` (utf-8) plus the data files it names and any CSV /
  TSV / JSON / SQLite files found under ``/input``;
* expose a single flat table schema so the analysis scripts do not care whether
  the bytes came from CSV, JSON or SQLite;
* classify columns (numeric / categorical / date / id) with explicit reasons;
* flag -- never silently drop -- missing values, duplicate records and
  distribution outliers, so the evidence log can account for every row.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import sys

DATA_SUFFIXES = (".csv", ".tsv", ".txt", ".json", ".jsonl", ".ndjson",
                 ".db", ".sqlite", ".sqlite3")
SKIP_NAMES = {
    "case.json", "task.md", "readme.md", "skill.md", "submission.md",
    "manifest.json", "result.json", "evidence.json", "report.md", "plan.json",
    "analysis.json", "explore.json", "checks.json",
}
MISSING_TOKENS = {
    "", "na", "n/a", "n.a.", "nan", "null", "none", "nil", "-", "--", "---",
    "nd", "n.d.", "missing", "?", ".", "not available", "not measured",
    "无", "缺失", "未测", "空",
}
ID_NAME_RE = re.compile(r"(^|[_\-\s])(id|uid|guid|uuid|no|number|code|index|row)([_\-\s]|$)",
                        re.IGNORECASE)
DATE_NAME_RE = re.compile(r"(date|time|day|month|year|visit|timestamp|日期|时间)",
                          re.IGNORECASE)
NUM_UNIT_RE = re.compile(
    r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*"
    r"(mmhg|mm\s*hg|mg/dl|mg/l|mmol/l|µg/l|ug/l|ng/ml|pg/ml|kg|g|mg|cm|mm|m|"
    r"ml|l|%|°c|c|bpm|years?|岁|次/分)?\s*$", re.IGNORECASE)


# ---------------------------------------------------------------------------
# basic io
# ---------------------------------------------------------------------------

def now_iso():
    from datetime import datetime
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ensure_parent(path):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)


def write_json(path, obj):
    _ensure_parent(path)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, allow_nan=False)
        fh.write("\n")
    os.replace(tmp, path)


def write_text(path, text):
    _ensure_parent(path)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def write_csv(path, headers, rows):
    _ensure_parent(path)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(headers)
        for row in rows:
            w.writerow(row)
    os.replace(tmp, path)


def relpath(path, start):
    try:
        return os.path.relpath(path, start).replace(os.sep, "/")
    except ValueError:  # different drive on Windows
        return path.replace(os.sep, "/")


def read_text(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "gb18030", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1"


# ---------------------------------------------------------------------------
# cli
# ---------------------------------------------------------------------------

class CliError(Exception):
    """User-facing error: printed as one line, exits with code 2."""


def build_parser(description, epilog=None):
    p = argparse.ArgumentParser(
        description=description,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--input", default="/input",
                   help="case directory holding case.json / task.md / data "
                        "(default: /input)")
    p.add_argument("--work", default="/app/work",
                   help="directory for intermediate artifacts (default: /app/work)")
    p.add_argument("--output", default="/app/output",
                   help="directory for deliverables (default: /app/output)")
    p.add_argument("--case", default=None,
                   help="explicit path to case.json (default: <input>/case.json)")
    p.add_argument("--seed", type=int, default=None,
                   help="random seed for permutation/bootstrap (default: case seed or 20240101)")
    p.add_argument("--alpha", type=float, default=None,
                   help="significance level (default: case alpha or 0.05)")
    p.add_argument("--quiet", action="store_true", help="only print warnings and errors")
    p.add_argument("--strict", action="store_true",
                   help="treat assumption violations and data-quality warnings as hard errors")
    p.add_argument("--version", action="version", version="stats-skill 1.0.0")
    return p


def prepare(args):
    """Validate directories, create work/output, return (input, work, output)."""
    inp = os.path.abspath(args.input)
    if not os.path.isdir(inp):
        raise CliError("input directory not found: %s (pass --input)" % inp)
    work = os.path.abspath(args.work)
    out = os.path.abspath(args.output)
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    if args.alpha is not None and not 0.0 < args.alpha < 1.0:
        raise CliError("--alpha must be between 0 and 1, got %r" % args.alpha)
    return inp, work, out


def run_main(fn):
    """Run a script body, mapping CliError to exit code 2 and crashes to 1."""
    try:
        return fn()
    except CliError as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 2
    except KeyboardInterrupt:
        sys.stderr.write("interrupted\n")
        return 130
    except Exception as exc:  # noqa: BLE001 - deliberate: report, do not traceback-dump
        import traceback
        sys.stderr.write("error: unexpected failure: %s\n" % exc)
        traceback.print_exc(file=sys.stderr)
        return 1


def log(args, msg):
    if not getattr(args, "quiet", False):
        sys.stdout.write(msg + "\n")


# ---------------------------------------------------------------------------
# case parsing
# ---------------------------------------------------------------------------

def _expand_files(value):
    out = []
    if not value:
        return out
    items = value if isinstance(value, list) else [value]
    for item in items:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict):
            for key in ("path", "file", "filename", "name", "files"):
                if key in item:
                    out.extend(_expand_files(item[key]))
                    break
    return out


def load_case(input_dir, case_path=None):
    """Read case.json (or fall back to an empty spec) and resolve data files."""
    path = case_path or os.path.join(input_dir, "case.json")
    raw = {}
    warnings = []
    if os.path.isfile(path):
        text, enc = read_text(path)
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise CliError("case.json is not valid JSON (%s): %s" % (enc, exc))
        if not isinstance(raw, dict):
            raise CliError("case.json must contain a JSON object")
    else:
        warnings.append("case.json not found at %s: using data-driven defaults" % path)

    candidates = []
    for key in ("data_files", "data", "files", "dataset", "datasets", "inputs"):
        candidates.extend(_expand_files(raw.get(key)))
    resolved = []
    for rel in candidates:
        p = rel if os.path.isabs(rel) else os.path.join(input_dir, rel)
        if os.path.isfile(p):
            resolved.append(os.path.abspath(p))
        else:
            warnings.append("case.json names a missing file: %s" % rel)

    contract = raw.get("output_contract") or {}
    files = contract.get("files") if isinstance(contract, dict) else None
    required = []
    if isinstance(contract, dict):
        required = contract.get("required_fields") or raw.get("result_fields") or []
    if not isinstance(required, list):
        required = []

    design = raw.get("design") if isinstance(raw.get("design"), dict) else {}
    comparisons = raw.get("comparisons") or raw.get("analyses") or []
    if isinstance(comparisons, dict):
        comparisons = [comparisons]
    if not isinstance(comparisons, list):
        comparisons = []
        warnings.append("case.json comparisons must be a list: ignored")

    spec = {
        "path": os.path.abspath(path) if os.path.isfile(path) else None,
        "raw": raw,
        "case_id": raw.get("case_id") or raw.get("id") or "case",
        "title": raw.get("title") or "",
        "task_text": _read_task_text(input_dir),
        "data_files": resolved,
        "design": design,
        "comparisons": comparisons,
        "dictionary": raw.get("dictionary") if isinstance(raw.get("dictionary"), dict) else {},
        "contract_files": files if isinstance(files, list) else [],
        "required_fields": required,
        "seed": int(raw.get("seed") or 20240101),
        "alpha": float(raw.get("alpha") or 0.05),
        "notes": raw.get("notes") or "",
        "warnings": warnings,
        "sha256": sha256_file(path) if os.path.isfile(path) else None,
        "loaded_at": now_iso(),
    }
    if not spec["data_files"]:
        spec["data_files"] = discover_data_files(input_dir)
    return spec


def _read_task_text(input_dir):
    for name in ("task.md", "TASK.md", "problem.md"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            text, _ = read_text(p)
            return text
    return ""


def discover_data_files(input_dir):
    found = []
    for root, dirs, files in os.walk(input_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in sorted(files):
            low = name.lower()
            if low in SKIP_NAMES or low.startswith("_"):
                continue
            if low.endswith(DATA_SUFFIXES):
                found.append(os.path.abspath(os.path.join(root, name)))
    return found


# ---------------------------------------------------------------------------
# table reading
# ---------------------------------------------------------------------------

def _sniff_delimiter(sample):
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
        best = max(counts, key=counts.get)
        return best if counts[best] > 0 else ","


def read_csv_table(path):
    text, enc = read_text(path)
    sample = text[:8192]
    delim = _sniff_delimiter(sample)
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = list(reader)
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        raise CliError("empty table: %s" % os.path.basename(path))
    header = [str(c).strip().lstrip("\ufeff") for c in rows[0]]
    # drop trailing all-empty header cells
    while header and header[-1] == "":
        header.pop()
    body = []
    for r in rows[1:]:
        if len(r) < len(header):
            r = list(r) + [""] * (len(header) - len(r))
        body.append({header[i]: r[i] for i in range(len(header))})
    return {
        "source": path, "kind": "csv", "delimiter": delim, "encoding": enc,
        "columns": header, "rows": body, "n_rows": len(body),
        "sha256": sha256_file(path), "bytes": os.path.getsize(path),
    }


def read_json_table(path):
    text, enc = read_text(path)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        # NDJSON fallback
        objs = []
        for line in text.splitlines():
            line = line.strip()
            if line:
                objs.append(json.loads(line))
        obj = objs
    records, columns = [], []
    if isinstance(obj, list):
        records = obj
    elif isinstance(obj, dict):
        for key in ("rows", "data", "records", "items", "observations", "values"):
            if isinstance(obj.get(key), list):
                records = obj[key]
                break
        if not records and isinstance(obj.get("columns"), list) and isinstance(obj.get("rows"), list):
            columns = [str(c) for c in obj["columns"]]
            records = [dict(zip(columns, r)) for r in obj["rows"]]
    if not records:
        raise CliError("JSON table has no row list: %s" % os.path.basename(path))
    if not columns:
        seen = []
        for rec in records:
            if isinstance(rec, dict):
                for k in rec:
                    if k not in seen:
                        seen.append(str(k))
        columns = seen
    rows = []
    for rec in records:
        if isinstance(rec, dict):
            rows.append({c: _cell(rec.get(c)) for c in columns})
        elif isinstance(rec, list):
            rows.append({c: _cell(v) for c, v in zip(columns, rec)})
    return {"source": path, "kind": "json", "delimiter": None, "encoding": enc,
            "columns": columns, "rows": rows, "n_rows": len(rows),
            "sha256": sha256_file(path), "bytes": os.path.getsize(path)}


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return ""
        if value == int(value):
            return str(int(value))
        return repr(value)
    return str(value)


def read_sqlite_tables(path):
    from urllib.parse import quote
    uri_path = quote(path.replace("\\", "/"), safe="/:")
    con = sqlite3.connect("file:%s?mode=ro" % uri_path, uri=True)
    con.row_factory = sqlite3.Row
    tables = []
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        for name in names:
            cur = con.execute('SELECT * FROM "%s"' % name.replace('"', '""'))
            cols = [d[0] for d in cur.description]
            rows = [{c: _cell(v) for c, v in zip(cols, tuple(r))} for r in cur.fetchall()]
            tables.append({"source": path, "kind": "sqlite", "delimiter": None,
                           "sqlite_table": name, "encoding": "n/a",
                           "columns": cols, "rows": rows, "n_rows": len(rows),
                           "sha256": sha256_file(path), "bytes": os.path.getsize(path)})
    finally:
        con.close()
    return tables


def read_tables(paths):
    """Read every data file into a flat list of tables; never raises for one bad file."""
    tables, errors = [], []
    for path in paths:
        low = path.lower()
        try:
            if low.endswith((".csv", ".tsv", ".txt")):
                tables.append(read_csv_table(path))
            elif low.endswith((".json", ".jsonl", ".ndjson")):
                tables.append(read_json_table(path))
            elif low.endswith((".db", ".sqlite", ".sqlite3")):
                tables.extend(read_sqlite_tables(path))
            else:
                errors.append({"file": path, "error": "unsupported suffix"})
        except Exception as exc:  # noqa: BLE001 - one bad file must not kill the run
            errors.append({"file": path, "error": "%s: %s" % (type(exc).__name__, exc)})
    return tables, errors


# ---------------------------------------------------------------------------
# cell typing
# ---------------------------------------------------------------------------

def is_missing(value):
    if value is None:
        return True
    return str(value).strip().lower() in MISSING_TOKENS


def to_number(value):
    """Parse a numeric cell; returns (float|None, reason). Never guesses units."""
    if is_missing(value):
        return None, "missing"
    s = str(value).strip().replace("\u00a0", " ").replace("\u2212", "-")
    s = s.replace(",", "")
    # censored values keep the numeric bound but are flagged by the caller
    low = s.lower()
    for prefix in ("<", "<=", ">", ">=", "≤", "≥", "~"):
        if low.startswith(prefix):
            s = s[len(prefix):].strip()
            break
    m = NUM_UNIT_RE.match(s)
    if m:
        try:
            return float(m.group(1)), None
        except ValueError:
            return None, "unparseable"
    try:
        return float(s), None
    except ValueError:
        return None, "not_numeric"


def infer_column(values):
    """Classify a column from its non-missing string values."""
    present = [str(v).strip() for v in values if not is_missing(v)]
    n = len(values)
    n_missing = n - len(present)
    info = {"n": n, "n_missing": n_missing, "n_present": len(present),
            "missing_rate": (n_missing / n) if n else 0.0,
            "n_unique": len(set(present)),
            "examples": present[:5], "type": "empty", "reason": ""}
    if not present:
        info["reason"] = "no non-missing values"
        return info
    nums = 0
    for v in present:
        val, _ = to_number(v)
        if val is not None:
            nums += 1
    numeric_ratio = nums / float(len(present))
    info["numeric_ratio"] = numeric_ratio
    date_hits = sum(1 for v in present[:200] if _looks_like_date(v))
    if numeric_ratio >= 0.95:
        info["type"] = "numeric"
        info["reason"] = "%d/%d values parse as numbers" % (nums, len(present))
    elif date_hits >= max(3, int(0.8 * min(len(present), 200))) and numeric_ratio < 0.5:
        info["type"] = "date"
        info["reason"] = "%d/%d sampled values look like dates" % (date_hits, min(len(present), 200))
    elif info["n_unique"] <= max(2, min(12, int(0.2 * len(present)))):
        info["type"] = "category"
        info["reason"] = "%d unique values over %d observations" % (info["n_unique"], len(present))
    else:
        info["type"] = "text"
        info["reason"] = "high-cardinality text (%d unique)" % info["n_unique"]
    if info["n_unique"] == len(present) and info["type"] in ("text", "category"):
        info["type"] = "text"
        info["reason"] += "; unique in every row (candidate identifier)"
    return info


def _looks_like_date(s):
    s = str(s).strip()
    return bool(re.match(r"^\d{4}[-/.]\d{1,2}([-/\.]\d{1,2})?([ T]\d{1,2}:\d{2}(:\d{2})?)?$", s)) \
        or bool(re.match(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}$", s))


def looks_like_id(name, info):
    if ID_NAME_RE.search(name):
        return True
    if info["type"] in ("text", "category") and info["n_present"]:
        return info["n_unique"] >= 0.98 * info["n_present"]
    return False


def column_numbers(table, column):
    """(values aligned to rows with None for missing, per-row parse reasons)."""
    out, reasons = [], []
    for row in table["rows"]:
        val, why = to_number(row.get(column))
        out.append(val)
        reasons.append(why)
    return out, reasons


# ---------------------------------------------------------------------------
# quality: duplicates, outliers, missing
# ---------------------------------------------------------------------------

def duplicate_rows(table):
    """Indices of exact duplicate records (all columns equal), keeping the first."""
    seen, dup = {}, []
    for idx, row in enumerate(table["rows"]):
        key = tuple(str(row.get(c, "")).strip() for c in table["columns"])
        if key in seen:
            dup.append({"row_index": idx, "duplicate_of": seen[key]})
        else:
            seen[key] = idx
    return dup


def outlier_flags(values):
    """Flag (never remove) values outside Tukey fences and above |MAD z|>3.5."""
    present = [(i, v) for i, v in enumerate(values) if v is not None]
    flags = []
    if len(present) < 8:
        return {"fences": None, "flagged": [], "n_flagged": 0,
                "note": "fewer than 8 numeric values: outlier scan skipped"}
    xs = [v for _, v in present]
    q1, q3 = _quantile(xs, 0.25), _quantile(xs, 0.75)
    iqr = q3 - q1
    lo_fence, hi_fence = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    lo_ext, hi_ext = q1 - 3.0 * iqr, q3 + 3.0 * iqr
    med = _quantile(xs, 0.5)
    mad = _quantile([abs(v - med) for v in xs], 0.5)
    scale = 1.4826 * mad if mad > 0 else None
    for i, v in present:
        reasons = []
        if v < lo_fence or v > hi_fence:
            reasons.append("outside 1.5*IQR fence")
        if v < lo_ext or v > hi_ext:
            reasons.append("extreme (>3*IQR)")
        if scale:
            z = (v - med) / scale
            if abs(z) > 3.5:
                reasons.append("robust z=%+.2f (>3.5)" % z)
        if reasons:
            flags.append({"row_index": i, "value": v,
                          "reasons": sorted(set(reasons))})
    return {"fences": {"q1": q1, "q3": q3, "iqr": iqr,
                       "low": lo_fence, "high": hi_fence,
                       "extreme_low": lo_ext, "extreme_high": hi_ext},
            "median": med, "mad": mad, "flagged": flags, "n_flagged": len(flags),
            "policy": "flag only; exclusion requires an explicit decision recorded in the report"}


def _quantile(xs, p):
    xs = sorted(xs)
    if not xs:
        raise ValueError("empty")
    if len(xs) == 1:
        return xs[0]
    h = (len(xs) - 1) * p
    lo = int(math.floor(h))
    if lo + 1 >= len(xs):
        return xs[-1]
    return xs[lo] + (h - lo) * (xs[lo + 1] - xs[lo])


# ---------------------------------------------------------------------------
# formatting helpers
# ---------------------------------------------------------------------------

def fmt_num(x, digits=4):
    if x is None:
        return "NA"
    if isinstance(x, float):
        if math.isnan(x):
            return "NA"
        if math.isinf(x):
            return "inf" if x > 0 else "-inf"
        if x != 0 and (abs(x) >= 1e6 or abs(x) < 1e-4):
            return "%.3e" % x
        return ("%." + str(digits) + "g") % x
    return str(x)


def fmt_p(p):
    if p is None:
        return "p = NA"
    if p < 0.001:
        return "p < 0.001"
    return "p = %.3f" % p


def fmt_ci(ci):
    if not ci or ci.get("low") is None:
        return "CI not estimable"
    return "%.4g to %.4g (95%% CI)" % (ci["low"], ci["high"])


def slugify(text, fallback="analysis"):
    s = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff]+", "_", str(text)).strip("_").lower()
    return s[:60] or fallback


def safe_div(a, b):
    return a / b if b else None


def round_sig(x, digits=6):
    if x is None or not isinstance(x, float) or x == 0 or not math.isfinite(x):
        return x
    return float("%.*g" % (digits, x))
