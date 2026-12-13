#!/usr/bin/env python3
"""dataio.py — input discovery and loading for CSV / TSV / JSON / SQLite.

Rules enforced here (the seven failure modes this skill exists to prevent):
  * missing tokens are recognized explicitly and counted, never read as 0;
  * numeric coercion failures are logged per cell, never silently dropped;
  * exact duplicate rows are counted and reported (dedupe is a logged,
    reversible decision made by profile_data.py, not hidden here);
  * SQLite inputs are introspected (tables, columns, declared types, row
    counts) before any query, and queries are read-only SELECTs;
  * every load records source path, size, sha256 and row/column counts so a
    second run can prove it read the same bytes.
Standard library only.
"""
import csv
import hashlib
import io
import json
import os
import re
import sqlite3

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", ".", "-", "--",
                  "missing", "unknown", "?", "nil", "n.a.", "#n/a"}

_UNIT_HINTS = [
    (r"(?i)(^|_)(ug|µg|mcg)(_|$)", "microgram (ug)"),
    (r"(?i)(^|_)mg(_|$)", "milligram (mg)"),
    (r"(?i)(^|_)kg(_|$)", "kilogram (kg)"),
    (r"(?i)(^|_)g(_|$)", "gram (g) — ambiguous, confirm"),
    (r"(?i)(^|_)(mm|cm|m|km)(_|$)", "length unit in name"),
    (r"(?i)(^|_)(ml|l)(_|$)", "volume unit in name"),
    (r"(?i)(pct|percent|%)", "percent"),
    (r"(?i)(^|_)(mpa|kpa|pa)(_|$)", "pressure (MPa/kPa/Pa)"),
    (r"(?i)(days?|age)", "days / age — confirm unit and reference date"),
    (r"(?i)(usd|cny|eur|price|cost)", "currency — confirm which"),
]


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_missing(raw):
    if raw is None:
        return True
    if isinstance(raw, float) and raw != raw:  # NaN
        return True
    return str(raw).strip().lower() in MISSING_TOKENS


def coerce_number(raw):
    """Return (value, status): status in ok/missing/coercion_failed.
    Handles thousands separators, trailing %, parentheses-negatives, and
    unit suffixes like '12.3 mg' (suffix recorded by caller via raw value)."""
    if is_missing(raw):
        return None, "missing"
    if isinstance(raw, (int, float)):
        return float(raw), "ok"
    s = str(raw).strip()
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1].strip()
    s_nocomma = s.replace(",", "").replace(" ", "")
    m = re.match(r"^([+-]?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)(%|[a-zA-Zµ°/]+)?$", s_nocomma)
    if not m:
        return None, "coercion_failed"
    val = float(m.group(1))
    if m.group(2) == "%":
        val = val / 100.0
    return (-val if neg else val), "ok"


def unit_hint(column_name):
    for pattern, hint in _UNIT_HINTS:
        if re.search(pattern, column_name):
            return hint
    return None


def load_table(path, table=None):
    """Load a tabular file into (columns, rows-as-dicts, source_info).
    Supports .csv/.tsv/.txt(delimited)/.json (list of objects or
    {columns, rows})/.sqlite/.db (requires table= or picks the largest
    user table and says so)."""
    ext = os.path.splitext(path)[1].lower()
    info = {"source_path": os.path.abspath(path), "format": ext.lstrip("."),
            "size_bytes": os.path.getsize(path), "sha256": sha256_of(path)}
    if ext in (".sqlite", ".sqlite3", ".db"):
        return _load_sqlite(path, table, info)
    if ext == ".json":
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        if isinstance(data, dict) and "rows" in data:
            columns = data.get("columns") or (list(data["rows"][0].keys()) if data["rows"] else [])
            rows = [{c: r.get(c) for c in columns} for r in data["rows"]]
        elif isinstance(data, list) and data and isinstance(data[0], dict):
            columns = []
            for r in data:
                for k in r:
                    if k not in columns:
                        columns.append(k)
            rows = [{c: r.get(c) for c in columns} for r in data]
        else:
            raise ValueError("JSON input must be a list of objects or {columns, rows}")
        info.update({"n_rows_raw": len(rows), "n_columns": len(columns)})
        return columns, rows, info
    # delimited text: sniff delimiter from the first non-empty lines
    with open(path, encoding="utf-8-sig", newline="") as f:
        text = f.read()
    sample = "\n".join(text.splitlines()[:20])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = "\t" if ext == ".tsv" else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    raw_rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not raw_rows:
        raise ValueError(f"no rows found in {path}")
    header = [h.strip() for h in raw_rows[0]]
    # header detection: if every header cell coerces to a number, there is no header
    if all(coerce_number(h)[1] == "ok" for h in header):
        columns = [f"col_{i+1}" for i in range(len(header))]
        body = raw_rows
        info["header_row"] = "absent (synthesized col_1..col_n)"
    else:
        columns, body = header, raw_rows[1:]
        info["header_row"] = "present"
    # de-duplicate column names deterministically
    seen, uniq = {}, []
    for c in columns:
        seen[c] = seen.get(c, 0) + 1
        uniq.append(c if seen[c] == 1 else f"{c}__{seen[c]}")
    rows = []
    ragged = 0
    for r in body:
        if len(r) != len(uniq):
            ragged += 1
            r = (r + [""] * len(uniq))[:len(uniq)]
        rows.append({c: r[i] for i, c in enumerate(uniq)})
    info.update({"delimiter": delimiter, "n_rows_raw": len(rows),
                 "n_columns": len(uniq), "ragged_rows_padded_or_truncated": ragged})
    return uniq, rows, info


def _load_sqlite(path, table, info):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)  # read-only, never writes
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view') "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        schema = {}
        for t in tables:
            cols = con.execute(f'PRAGMA table_info("{t}")').fetchall()
            count = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            schema[t] = {"columns": [{"name": c[1], "declared_type": c[2],
                                      "not_null": bool(c[3]), "pk": bool(c[5])}
                                     for c in cols],
                         "row_count": count}
        info["sqlite_schema"] = schema
        if table is None:
            if not tables:
                raise ValueError("SQLite file contains no user tables")
            table = max(tables, key=lambda t: schema[t]["row_count"])
            info["table_selection"] = (f"no table specified; chose largest table "
                                       f"'{table}' ({schema[table]['row_count']} rows) "
                                       f"of {tables} — confirm this is intended")
        elif table not in tables:
            raise ValueError(f"table '{table}' not in {tables}")
        cur = con.execute(f'SELECT * FROM "{table}"')
        columns = [d[0] for d in cur.description]
        rows = [dict(zip(columns, r)) for r in cur.fetchall()]
        info.update({"table": table, "n_rows_raw": len(rows), "n_columns": len(columns),
                     "query": f'SELECT * FROM "{table}" (read-only connection)'})
        return columns, rows, info
    finally:
        con.close()


def column_profile(rows, col):
    """Type inference + missing/coercion accounting for one column."""
    raw = [r.get(col) for r in rows]
    n = len(raw)
    n_missing = sum(1 for v in raw if is_missing(v))
    numeric, failed = [], []
    for i, v in enumerate(raw):
        val, status = coerce_number(v)
        if status == "ok":
            numeric.append(val)
        elif status == "coercion_failed":
            failed.append({"row_index": i, "raw_value": str(v)[:80]})
    non_missing = n - n_missing
    numeric_rate = len(numeric) / non_missing if non_missing else 0.0
    distinct_raw = {str(v).strip() for v in raw if not is_missing(v)}
    if non_missing == 0:
        kind = "empty"
    elif numeric_rate >= 0.95 and len(distinct_raw) > 10:
        kind = "numeric_continuous"
    elif numeric_rate >= 0.95:
        kind = "numeric_few_distinct (check: ordinal/binary/code?)"
    elif len(distinct_raw) <= 20:
        kind = "categorical"
    else:
        kind = "text_or_id"
    prof = {"column": col, "inferred_kind": kind, "n": n, "n_missing": n_missing,
            "missing_pct": round(100 * n_missing / n, 3) if n else None,
            "n_numeric_coercible": len(numeric),
            "n_coercion_failed": len(failed),
            "coercion_failures_sample": failed[:10],
            "n_distinct_nonmissing": len(distinct_raw),
            "unit_hint_from_name": unit_hint(col)}
    if kind.startswith("numeric") and numeric:
        prof["numeric_min"] = min(numeric)
        prof["numeric_max"] = max(numeric)
    if kind == "categorical":
        counts = {}
        for v in raw:
            if not is_missing(v):
                counts[str(v).strip()] = counts.get(str(v).strip(), 0) + 1
        prof["category_counts"] = dict(sorted(counts.items(), key=lambda kv: -kv[1]))
    return prof


def find_duplicates(rows, columns, key_columns=None):
    """Exact duplicate rows (all columns, or key columns if given).
    Returns (duplicate_groups, n_duplicate_rows_beyond_first)."""
    seen = {}
    for i, r in enumerate(rows):
        cols = key_columns or columns
        key = tuple("" if is_missing(r.get(c)) else str(r.get(c)).strip() for c in cols)
        seen.setdefault(key, []).append(i)
    groups = [{"row_indices": idxs, "count": len(idxs)}
              for idxs in seen.values() if len(idxs) > 1]
    groups.sort(key=lambda g: -g["count"])
    return groups, sum(g["count"] - 1 for g in groups)
