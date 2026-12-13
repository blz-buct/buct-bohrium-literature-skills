#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the research-data-viz skill (Python 3.9+, stdlib only).

This module deliberately has no third-party dependencies. It provides:

* UTF-8 / GB18030 tolerant text and table loading (CSV, TSV, JSON, SQLite);
* column type inference and missing-value bookkeeping;
* descriptive statistics, quartiles, Pearson r, OLS and Student-t tail
  probabilities implemented from scratch;
* "nice" axis ticks, number formatting and an approximate text width metric;
* a colour-vision-deficiency simulation used by the figure checker.

Everything is deterministic: no randomness, no network, no timestamps in the
data path (timestamps only go into run logs when a caller asks for them).
"""

from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

VERSION = "1.0.0"
SKILL_NAME = "research-data-viz"

MISSING_TOKENS = {
    "", "na", "n/a", "n.a.", "nan", "null", "none", "nil", "-", "--", "---",
    "?", "missing", "无", "缺失", "空", "未测", "未记录",
}

DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%d/%m/%Y", "%m/%d/%Y",
    "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
    "%Y%m%d", "%Y-%m", "%Y年%m月%d日",
)


class SkillError(Exception):
    """A user-facing, actionable failure (bad input, failed check, ...)."""


# ---------------------------------------------------------------------------
# small I/O helpers
# ---------------------------------------------------------------------------

def ensure_dir(path: os.PathLike | str) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def read_text(path: os.PathLike | str) -> Tuple[str, str]:
    """Read a text file trying UTF-8 (BOM tolerant) then GB18030 then latin-1."""
    p = Path(path)
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise SkillError(f"cannot decode text file: {p}")


def read_json(path: os.PathLike | str) -> Any:
    text, _ = read_text(path)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise SkillError(f"invalid JSON in {path}: {exc}") from exc


def write_json(path: os.PathLike | str, obj: Any) -> None:
    p = Path(path)
    ensure_dir(p.parent)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(tmp, p)


def write_text(path: os.PathLike | str, text: str) -> None:
    p = Path(path)
    ensure_dir(p.parent)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, p)


def sha256_file(path: os.PathLike | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def rel_posix(path: os.PathLike | str, start: os.PathLike | str) -> str:
    try:
        return Path(os.path.relpath(str(path), str(start))).as_posix()
    except ValueError:
        return Path(path).as_posix()


def die(msg: str, code: int = 2) -> "None":
    raise SkillError(msg)


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise SkillError(msg)


def as_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        f = float(value)
        return None if math.isnan(f) or math.isinf(f) else f
    s = str(value).strip()
    if s.lower() in MISSING_TOKENS:
        return None
    s = s.replace(",", "").replace("，", "").replace("%", "")
    try:
        f = float(s)
    except ValueError:
        return None
    return None if math.isnan(f) or math.isinf(f) else f


# ---------------------------------------------------------------------------
# table model
# ---------------------------------------------------------------------------

@dataclass
class Column:
    name: str
    kind: str                      # "int" | "float" | "date" | "string" | "empty"
    values: List[Any] = field(default_factory=list)      # float/date/str/None
    missing: int = 0
    invalid_numeric: int = 0       # numeric column: non-numeric non-missing cells
    raw: List[str] = field(default_factory=list)

    @property
    def n(self) -> int:
        return len(self.values)

    @property
    def present(self) -> int:
        return self.n - self.missing

    @property
    def is_numeric(self) -> bool:
        return self.kind in ("int", "float")

    def numbers(self) -> List[float]:
        return [float(v) for v in self.values if isinstance(v, (int, float))]

    def categories(self) -> List[str]:
        out = []
        for v in self.values:
            if v is None:
                continue
            out.append(format_category(v))
        return out


@dataclass
class Table:
    path: str
    name: str
    columns: List[Column]
    rows: List[Dict[str, Any]]
    notes: List[str] = field(default_factory=list)
    encoding: str = "utf-8"
    delimiter: str = ","
    sqlite_table: Optional[str] = None

    @property
    def n_rows(self) -> int:
        return len(self.rows)

    @property
    def n_cols(self) -> int:
        return len(self.columns)

    def column(self, name: str) -> Column:
        for c in self.columns:
            if c.name == name:
                return c
        raise SkillError(
            f"column {name!r} not found in {self.path}; available: "
            + ", ".join(c.name for c in self.columns)
        )

    def has(self, name: Optional[str]) -> bool:
        return bool(name) and any(c.name == name for c in self.columns)

    def numeric_columns(self) -> List[Column]:
        return [c for c in self.columns if c.is_numeric and c.present > 0]

    def categorical_columns(self) -> List[Column]:
        out = []
        for c in self.columns:
            if c.is_numeric:
                continue
            uniq = {format_category(v) for v in c.values if v is not None}
            if 1 < len(uniq) <= 30:
                out.append(c)
        return out


def format_category(value: Any) -> str:
    if isinstance(value, _dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, _dt.date):
        return value.isoformat()
    if isinstance(value, float):
        return format_number(value)
    return str(value)


def parse_date(s: str) -> Optional[_dt.date]:
    s = s.strip()
    for fmt in DATE_FORMATS:
        try:
            return _dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def infer_kind(values: Sequence[str]) -> Tuple[str, List[Any], int, int]:
    """Return (kind, coerced_values, missing, invalid_numeric)."""
    present = []
    missing = 0
    for v in values:
        s = "" if v is None else str(v).strip()
        if s.lower() in MISSING_TOKENS:
            missing += 1
        else:
            present.append(s)
    if not present:
        return "empty", [None] * len(values), missing, 0

    def all_match(fn) -> bool:
        return all(fn(v) is not None for v in present)

    numeric_vals = [as_float(v) for v in present]
    n_numeric = sum(1 for x in numeric_vals if x is not None)
    if n_numeric == len(present) or (n_numeric >= 3 and n_numeric / len(present) >= 0.9):
        coerced = []
        ints = True
        invalid = 0
        for v in values:
            s = "" if v is None else str(v).strip()
            if s.lower() in MISSING_TOKENS:
                coerced.append(None)
                continue
            f = as_float(s)
            if f is None:
                invalid += 1
                coerced.append(None)
                continue
            coerced.append(f)
            if abs(f - round(f)) > 1e-12:
                ints = False
        return ("int" if ints else "float"), coerced, missing + invalid, invalid
    if all_match(parse_date):
        coerced = []
        for v in values:
            s = "" if v is None else str(v).strip()
            coerced.append(None if s.lower() in MISSING_TOKENS else parse_date(s))
        return "date", coerced, missing, 0
    # mixed strings: count cells that look numeric although the column is text
    invalid = 0
    coerced = []
    for v in values:
        s = "" if v is None else str(v).strip()
        if s.lower() in MISSING_TOKENS:
            coerced.append(None)
        else:
            coerced.append(s)
    return "string", coerced, missing, invalid


def _dedupe_headers(headers: Sequence[str]) -> Tuple[List[str], List[str]]:
    notes = []
    seen: Dict[str, int] = {}
    out = []
    for i, h in enumerate(headers):
        name = (h or "").strip().lstrip("\ufeff")
        if not name:
            name = f"col_{i + 1}"
            notes.append(f"empty header at column {i + 1} renamed to {name}")
        if name in seen:
            seen[name] += 1
            new = f"{name}_{seen[name]}"
            notes.append(f"duplicate header {name!r} renamed to {new!r}")
            name = new
        else:
            seen[name] = 1
        out.append(name)
    return out, notes


def load_table(path: os.PathLike | str, table: Optional[str] = None) -> Table:
    p = Path(path)
    require(p.exists(), f"data file not found: {p}")
    suffix = p.suffix.lower()
    if suffix in (".csv", ".tsv", ".txt", ".dat"):
        return _load_delimited(p, table)
    if suffix in (".json", ".jsonl"):
        return _load_json_table(p)
    if suffix in (".db", ".sqlite", ".sqlite3"):
        return _load_sqlite(p, table)
    raise SkillError(
        f"unsupported data format {suffix!r} for {p.name}; supported: "
        ".csv/.tsv/.txt/.dat, .json, .db/.sqlite/.sqlite3 "
        "(convert .xlsx to CSV first; see SKILL.md limitations)"
    )


def _load_delimited(p: Path, table: Optional[str]) -> Table:
    text, enc = read_text(p)
    lines = text.splitlines()
    sample = "\n".join(lines[:20])
    delimiter = ","
    if p.suffix.lower() == ".tsv":
        delimiter = "\t"
    else:
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = "\t" if "\t" in sample and sample.count("\t") > sample.count(",") else ","
    rows_raw = list(csv.reader(lines, delimiter=delimiter))
    rows_raw = [r for r in rows_raw if any((c or "").strip() for c in r)]
    require(len(rows_raw) >= 2, f"expected a header and at least one data row in {p}")
    headers, notes = _dedupe_headers(rows_raw[0])
    ncol = len(headers)
    body = rows_raw[1:]
    cols_raw = [[None] * len(body) for _ in range(ncol)]
    ragged = 0
    for ri, row in enumerate(body):
        if len(row) != ncol:
            ragged += 1
        for ci in range(ncol):
            cols_raw[ci][ri] = row[ci] if ci < len(row) else ""
    if ragged:
        notes.append(f"{ragged} row(s) had a different field count; padded/truncated")
    columns: List[Column] = []
    for ci, name in enumerate(headers):
        kind, values, missing, invalid = infer_kind(cols_raw[ci])
        columns.append(Column(name=name, kind=kind, values=values, missing=missing,
                              invalid_numeric=invalid, raw=cols_raw[ci]))
    rows = []
    for ri in range(len(body)):
        rows.append({columns[ci].name: columns[ci].values[ri] for ci in range(ncol)})
    notes.append(f"encoding={enc}; delimiter={delimiter!r}")
    return Table(path=str(p), name=p.stem, columns=columns, rows=rows, notes=notes,
                 encoding=enc, delimiter=delimiter)


def _load_json_table(p: Path) -> Table:
    obj = read_json(p)
    if isinstance(obj, dict):
        if isinstance(obj.get("rows"), list):
            rows = obj["rows"]
            headers = obj.get("columns") or list(rows[0].keys())
            if rows and isinstance(rows[0], dict):
                headers = list(rows[0].keys())
                body = [[r.get(h) for h in headers] for r in rows]
            else:
                body = rows
        elif isinstance(obj.get("data"), list):
            data = obj["data"]
            if data and isinstance(data[0], dict):
                headers = list(data[0].keys())
                body = [[r.get(h) for h in headers] for r in data]
            else:
                headers = [f"col_{i+1}" for i in range(len(data[0]) if data else 0)]
                body = data
        else:
            raise SkillError("JSON object must contain 'rows' or 'data' arrays")
    elif isinstance(obj, list):
        require(len(obj) > 0, "empty JSON array")
        if isinstance(obj[0], dict):
            headers = list(obj[0].keys())
            body = [[r.get(h) for h in headers] for r in obj]
        else:
            headers = [f"col_{i+1}" for i in range(len(obj[0]))]
            body = obj
    else:
        raise SkillError("unsupported JSON table shape")
    headers, notes = _dedupe_headers([str(h) for h in headers])
    cols_raw = [[("" if row[ci] is None else row[ci]) for row in body] for ci in range(len(headers))]
    columns: List[Column] = []
    for ci, name in enumerate(headers):
        kind, values, missing, invalid = infer_kind([str(x) for x in cols_raw[ci]])
        # keep native numbers when available
        for ri, x in enumerate(cols_raw[ci]):
            if isinstance(x, (int, float)) and not isinstance(x, bool):
                values[ri] = float(x)
        columns.append(Column(name=name, kind=kind, values=values, missing=missing,
                              invalid_numeric=invalid, raw=[str(x) for x in cols_raw[ci]]))
    rows = [{columns[ci].name: columns[ci].values[ri] for ci in range(len(columns))}
            for ri in range(len(body))]
    return Table(path=str(p), name=p.stem, columns=columns, rows=rows,
                 notes=notes + ["encoding=json"], encoding="utf-8")


def _load_sqlite(p: Path, table: Optional[str]) -> Table:
    try:
        con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise SkillError(f"cannot open SQLite database {p}: {exc}") from exc
    try:
        cur = con.cursor()
        names = [r[0] for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        require(names, f"no user tables found in {p}")
        if table:
            require(table in names, f"table {table!r} not found; available: {names}")
            chosen = table
        else:
            best = None
            for t in names:
                q = '"' + t.replace('"', '""') + '"'
                cnt = cur.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0]
                if best is None or cnt > best[1]:
                    best = (t, cnt)
            chosen = best[0]
        q = '"' + chosen.replace('"', '""') + '"'
        cur.execute(f"SELECT * FROM {q}")
        headers = [d[0] for d in cur.description]
        body = cur.fetchall()
    except sqlite3.Error as exc:
        raise SkillError(f"SQLite query failed: {exc}") from exc
    finally:
        con.close()
    headers, notes = _dedupe_headers(headers)
    cols_raw = [["" if row[ci] is None else row[ci] for row in body] for ci in range(len(headers))]
    columns: List[Column] = []
    for ci, name in enumerate(headers):
        kind, values, missing, invalid = infer_kind([str(x) for x in cols_raw[ci]])
        for ri, x in enumerate(cols_raw[ci]):
            if isinstance(x, (int, float)) and not isinstance(x, bool):
                values[ri] = float(x)
        columns.append(Column(name=name, kind=kind, values=values, missing=missing,
                              invalid_numeric=invalid, raw=[str(x) for x in cols_raw[ci]]))
    rows = [{columns[ci].name: columns[ci].values[ri] for ci in range(len(columns))}
            for ri in range(len(body))]
    return Table(path=str(p), name=p.stem, columns=columns, rows=rows,
                 notes=notes + [f"sqlite table={chosen}"], sqlite_table=chosen)


def write_table(path: os.PathLike | str, columns: Sequence[str],
                rows: Iterable[Sequence[Any]]) -> None:
    p = Path(path)
    ensure_dir(p.parent)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(columns)
        for row in rows:
            cells = []
            for v in row:
                if v is None:
                    cells.append("")
                elif isinstance(v, _dt.datetime):
                    cells.append(v.strftime("%Y-%m-%d %H:%M:%S"))
                elif isinstance(v, _dt.date):
                    # a date on the x axis must round-trip through the CSV as ISO text
                    cells.append(v.isoformat())
                else:
                    cells.append(v)
            w.writerow(cells)


# ---------------------------------------------------------------------------
# case.json handling
# ---------------------------------------------------------------------------

def load_case(path: os.PathLike | str) -> Tuple[Dict[str, Any], Path]:
    p = Path(path)
    if p.is_dir():
        p = p / "case.json"
    require(p.exists(), f"case.json not found: {p}")
    case = read_json(p)
    require(isinstance(case, dict), f"case.json must be an object: {p}")
    case.setdefault("case_id", p.parent.name)
    require(bool(str(case["case_id"]).strip()), "case_id must be a non-empty string")
    return case, p.resolve()


def data_file_from_case(case: Dict[str, Any], case_path: Path) -> Tuple[Path, Optional[str]]:
    """Resolve the primary data file and optional SQLite table name."""
    candidates: List[Tuple[Any, Optional[str]]] = []
    for key in ("data_files", "dataset", "data", "inputs"):
        if key in case:
            val = case[key]
            if isinstance(val, list):
                for item in val:
                    candidates.append((item, None))
            else:
                candidates.append((val, None))
    for key in ("data_file", "data_path", "file"):
        if key in case:
            candidates.append((case[key], None))

    def norm(item: Any) -> Tuple[Optional[str], Optional[str]]:
        if isinstance(item, str):
            return item, None
        if isinstance(item, dict):
            for k in ("path", "file", "uri", "name"):
                if isinstance(item.get(k), str):
                    return item[k], item.get("table") or item.get("sheet")
        return None, None

    tried = []
    for item, _ in candidates:
        raw, table = norm(item)
        if not raw:
            continue
        if raw.startswith(("http://", "https://", "s3://", "gs://")):
            raise SkillError(
                f"data reference {raw!r} is remote; this skill runs offline and "
                "only reads files already present under the input directory"
            )
        cand = Path(raw)
        if not cand.is_absolute():
            cand = case_path.parent / cand
        tried.append(str(cand))
        if cand.exists() and cand.is_file():
            return cand.resolve(), table
    if not tried:
        # last resort: single tabular file next to case.json
        exts = {".csv", ".tsv", ".txt", ".dat", ".json", ".db", ".sqlite", ".sqlite3"}
        found = [q for q in sorted(case_path.parent.iterdir())
                 if q.is_file() and q.suffix.lower() in exts and q.name != "case.json"]
        if len(found) == 1:
            return found[0].resolve(), None
        raise SkillError(
            "case.json declares no usable data file. Add 'data_files': "
            "[{'path': 'data.csv'}] next to case.json. Looked for: "
            + (", ".join(tried) if tried else "(no candidates)")
        )
    raise SkillError("declared data file(s) do not exist: " + ", ".join(tried))


# ---------------------------------------------------------------------------
# statistics
# ---------------------------------------------------------------------------

def mean(xs: Sequence[float]) -> float:
    require(len(xs) > 0, "mean() of empty sequence")
    return sum(xs) / len(xs)


def variance(xs: Sequence[float]) -> float:
    n = len(xs)
    require(n >= 2, "sample variance needs n >= 2")
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (n - 1)


def sd(xs: Sequence[float]) -> float:
    return math.sqrt(variance(xs)) if len(xs) >= 2 else 0.0


def sem(xs: Sequence[float]) -> float:
    return sd(xs) / math.sqrt(len(xs)) if len(xs) >= 2 else 0.0


def quantile(sorted_xs: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile (R type 7 / numpy default)."""
    n = len(sorted_xs)
    require(n > 0, "quantile() of empty sequence")
    if n == 1:
        return float(sorted_xs[0])
    h = (n - 1) * q
    lo = int(math.floor(h))
    hi = min(lo + 1, n - 1)
    frac = h - lo
    return float(sorted_xs[lo]) * (1 - frac) + float(sorted_xs[hi]) * frac


def five_number(xs: Sequence[float]) -> Dict[str, float]:
    s = sorted(float(x) for x in xs)
    q1 = quantile(s, 0.25)
    med = quantile(s, 0.5)
    q3 = quantile(s, 0.75)
    iqr = q3 - q1
    lo_fence, hi_fence = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = [x for x in s if lo_fence <= x <= hi_fence]
    return {
        "n": len(s), "min": s[0], "q1": q1, "median": med, "q3": q3,
        "max": s[-1], "iqr": iqr,
        "whisker_lo": min(inside) if inside else s[0],
        "whisker_hi": max(inside) if inside else s[-1],
        "outliers": [x for x in s if x < lo_fence or x > hi_fence],
    }


def pearson(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    require(len(xs) == len(ys), "pearson(): length mismatch")
    n = len(xs)
    if n < 3:
        return None
    mx, my = mean(xs), mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def ols(xs: Sequence[float], ys: Sequence[float]) -> Dict[str, float]:
    """Ordinary least squares y = a + b x, with r, r2, t and two-sided p."""
    n = len(xs)
    require(n >= 3, "OLS needs at least 3 complete pairs")
    mx, my = mean(xs), mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    require(sxx > 0, "OLS needs variation in x")
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    ss_res = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    ss_tot = sum((y - my) ** 2 for y in ys)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    r = pearson(xs, ys) or 0.0
    df = n - 2
    if abs(r) >= 1.0:
        t = float("inf")
        p = 0.0
    else:
        t = r * math.sqrt(df / (1 - r * r))
        p = student_t_two_sided_p(t, df)
    return {"slope": slope, "intercept": intercept, "r": r, "r2": r2,
            "n": n, "t": t, "df": df, "p": p}


# --- Student t (regularized incomplete beta) -------------------------------

def _betacf(a: float, b: float, x: float) -> float:
    MAXIT, EPS, FPMIN = 200, 3e-14, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < EPS:
            break
    return h


def betai(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a,b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1 - x) / b


def student_t_two_sided_p(t: float, df: float) -> float:
    if df <= 0:
        return 1.0
    if math.isinf(t):
        return 0.0
    x = df / (df + t * t)
    return betai(df / 2.0, 0.5, x)


_T975 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
    8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145,
    15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056,
    27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}


def t_crit_975(df: int) -> float:
    if df <= 0:
        return float("nan")
    if df in _T975:
        return _T975[df]
    if df < 30:
        lo = max(k for k in _T975 if k < df)
        hi = min(k for k in _T975 if k > df)
        w = (df - lo) / (hi - lo)
        return _T975[lo] * (1 - w) + _T975[hi] * w
    if df <= 40:
        return 2.042 - (df - 30) * (2.042 - 2.021) / 10
    if df <= 60:
        return 2.021 - (df - 40) * (2.021 - 2.000) / 20
    if df <= 120:
        return 2.000 - (df - 60) * (2.000 - 1.980) / 60
    return 1.960


def error_bar(xs: Sequence[float], kind: str = "ci95") -> Dict[str, float]:
    """Return {kind, center, half, sd, sem, ci95, n} for a group."""
    n = len(xs)
    require(n >= 1, "error_bar() of empty group")
    m = mean(xs)
    s = sd(xs)
    se = sem(xs)
    if kind == "sd":
        half = s
    elif kind == "sem":
        half = se
    elif kind == "ci95":
        half = (t_crit_975(n - 1) if n > 1 else 0.0) * se
    else:
        raise SkillError(f"unknown error bar kind: {kind!r} (use sd|sem|ci95)")
    return {"kind": kind, "center": m, "half": half, "sd": s, "sem": se,
            "ci95": (t_crit_975(n - 1) if n > 1 else 0.0) * se, "n": n}


# ---------------------------------------------------------------------------
# ticks, formatting, layout metrics
# ---------------------------------------------------------------------------

def nice_ticks(lo: float, hi: float, target: int = 5) -> List[float]:
    """1/2/2.5/5/10-step ticks covering [lo, hi]."""
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise SkillError("non-finite axis domain")
    if hi < lo:
        lo, hi = hi, lo
    if hi == lo:
        pad = 1.0 if lo == 0 else abs(lo) * 0.1
        lo, hi = lo - pad, hi + pad
    span = hi - lo
    raw = span / max(1, target - 1)
    mag = 10 ** math.floor(math.log10(raw))
    for mult in (1, 2, 2.5, 5, 10):
        step = mult * mag
        if span / step <= target + 1:
            break
    start = math.floor(lo / step) * step
    stop = math.ceil(hi / step) * step
    ticks = []
    v = start
    # guard against float drift and pathological spans
    guard = 0
    while v <= stop + step * 1e-9 and guard < 200:
        ticks.append(round(v, 12))
        v = start + (len(ticks)) * step
        guard += 1
    return ticks


def decimals_for_step(step: float) -> int:
    if step <= 0 or not math.isfinite(step):
        return 0
    if step >= 1:
        base = 0
    else:
        base = int(math.ceil(-math.log10(step)))
    if abs(step / (10 ** math.floor(math.log10(step))) - 2.5) < 1e-9:
        base = max(base, 1)
    return min(base, 6)


def format_number(v: float, decimals: Optional[int] = None) -> str:
    if v is None:
        return "NA"
    if isinstance(v, int):
        return str(v)
    v = float(v)
    if not math.isfinite(v):
        return "NA"
    if decimals is None:
        if v == 0:
            return "0"
        av = abs(v)
        if av >= 10000 or av < 0.001:
            return f"{v:.3g}"
        if av >= 100:
            return f"{v:.1f}".rstrip("0").rstrip(".")
        if av >= 1:
            return f"{v:.2f}".rstrip("0").rstrip(".")
        return f"{v:.3f}".rstrip("0").rstrip(".")
    s = f"{v:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def fmt_p(p: float) -> str:
    if p is None:
        return "p = NA"
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.3f}"


# Approximate Helvetica text width in em units; good enough for margins.
_EM = {
    " ": 0.278, "!": 0.278, '"': 0.355, "#": 0.556, "$": 0.556, "%": 0.889,
    "&": 0.667, "'": 0.191, "(": 0.333, ")": 0.333, "*": 0.389, "+": 0.584,
    ",": 0.278, "-": 0.333, ".": 0.278, "/": 0.278, ":": 0.278, ";": 0.278,
    "<": 0.584, "=": 0.584, ">": 0.584, "?": 0.556, "@": 1.015,
    "[": 0.278, "\\": 0.278, "]": 0.278, "^": 0.469, "_": 0.556, "`": 0.333,
    "{": 0.334, "|": 0.260, "}": 0.334, "~": 0.584,
}


def text_width(s: str, size_pt: float) -> float:
    total = 0.0
    for ch in s:
        o = ord(ch)
        if o < 128:
            if ch.isdigit():
                total += 0.556
            elif ch.isupper():
                total += 0.667
            elif ch.islower():
                total += 0.52
            else:
                total += _EM.get(ch, 0.55)
        elif 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x30FF or 0xFF00 <= o <= 0xFFEF:
            total += 1.0
        else:
            total += 0.6
    return total * size_pt


# ---------------------------------------------------------------------------
# colour helpers (WCAG relative luminance + deuteranopia simulation)
# ---------------------------------------------------------------------------

# Okabe & Ito (2008) colour-blind-safe qualitative palette.
PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9",
           "#8C6D31", "#000000"]
MARKERS = ["circle", "square", "triangle", "diamond", "cross", "triangle_down",
           "star", "plus"]


def hex_to_rgb(color: str) -> Tuple[int, int, int]:
    c = color.strip()
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", c):
        raise SkillError(f"expected #RRGGBB colour, got {color!r}")
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def rgb_to_hex(rgb: Sequence[float]) -> str:
    return "#" + "".join(f"{max(0, min(255, int(round(v)))):02X}" for v in rgb)


def _srgb_to_linear(v: float) -> float:
    v = v / 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def relative_luminance(color: str) -> float:
    r, g, b = hex_to_rgb(color)
    return (0.2126 * _srgb_to_linear(r) + 0.7152 * _srgb_to_linear(g)
            + 0.0722 * _srgb_to_linear(b))


def _linear_to_srgb(v: float) -> float:
    v = max(0.0, min(1.0, v))
    s = 12.92 * v if v <= 0.0031308 else 1.055 * (v ** (1 / 2.4)) - 0.055
    return s * 255.0


def simulate_deuteranopia(color: str) -> str:
    """Vienot-style LMS approximation of deuteranopia (severity 1.0)."""
    r, g, b = hex_to_rgb(color)
    R, G, B = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
    L = 0.31399022 * R + 0.63951294 * G + 0.04649755 * B
    M = 0.15537241 * R + 0.75789446 * G + 0.08670142 * B
    S = 0.01775239 * R + 0.10944209 * G + 0.87256922 * B
    # deuteranopes have no M cone; approximate M from L and S
    M2 = 0.9513092 * L + 0.04866992 * S
    R2 = 1.05118294 * L - 0.05116099 * M2
    G2 = -0.05118294 * L + 1.05116099 * M2
    B2 = 0.0 * L + 0.0 * M2 + 1.0 * S
    return rgb_to_hex((_linear_to_srgb(R2), _linear_to_srgb(G2), _linear_to_srgb(B2)))


def _dist(a: str, b: str) -> float:
    ra, ga, ba = hex_to_rgb(a)
    rb, gb, bb = hex_to_rgb(b)
    return math.sqrt((ra - rb) ** 2 + (ga - gb) ** 2 + (ba - bb) ** 2) / 441.67


# Diverging blue-white-red map for correlation heatmaps (ColorBrewer RdBu).
_DIVERGING = [
    (-1.0, (33, 102, 172)), (-0.6, (103, 169, 207)), (-0.25, (209, 229, 240)),
    (0.0, (247, 247, 247)), (0.25, (253, 219, 199)), (0.6, (244, 165, 130)),
    (1.0, (178, 24, 43)),
]


def diverging_color(value: float, vmin: float = -1.0, vmax: float = 1.0) -> str:
    if vmax <= vmin:
        t = 0.0
    else:
        t = max(0.0, min(1.0, (value - vmin) / (vmax - vmin)))
    v = vmin + t * (vmax - vmin)
    stops = _DIVERGING
    for i in range(len(stops) - 1):
        x0, c0 = stops[i]
        x1, c1 = stops[i + 1]
        if x0 <= v <= x1 or (i == 0 and v < x0) or (i == len(stops) - 2 and v > x1):
            w = 0.0 if x1 == x0 else (v - x0) / (x1 - x0)
            w = max(0.0, min(1.0, w))
            return rgb_to_hex([c0[k] * (1 - w) + c1[k] * w for k in range(3)])
    return "#F7F7F7"


def palette_report(colors: Sequence[str]) -> Dict[str, Any]:
    """Pairwise luminance / CVD separation report for a series palette."""
    rows = []
    for i in range(len(colors)):
        for j in range(i + 1, len(colors)):
            li = relative_luminance(colors[i])
            lj = relative_luminance(colors[j])
            rows.append({
                "pair": [i, j],
                "colors": [colors[i], colors[j]],
                "delta_luminance": abs(li - lj),
                "cvd_distance": _dist(simulate_deuteranopia(colors[i]),
                                      simulate_deuteranopia(colors[j])),
            })
    return {"pairs": rows,
            "min_delta_luminance": min((r["delta_luminance"] for r in rows), default=1.0),
            "min_cvd_distance": min((r["cvd_distance"] for r in rows), default=1.0)}


# ---------------------------------------------------------------------------
# misc
# ---------------------------------------------------------------------------

def file_inventory(root: os.PathLike | str) -> Dict[str, Any]:
    root = Path(root)
    files = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            files.append({"path": rel_posix(p, root), "bytes": p.stat().st_size})
    return {
        "root": str(root),
        "file_count": len(files),
        "total_bytes": sum(f["bytes"] for f in files),
        "files": files,
    }


def iso_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def truncate_text(s: str, max_pt: float, size_pt: float) -> str:
    if text_width(s, size_pt) <= max_pt:
        return s
    ell = "..."
    while s and text_width(s + ell, size_pt) > max_pt:
        s = s[:-1]
    return s + ell


def setup_stdout() -> None:
    """Make UTF-8 console output work on Windows cp936/cp1252 consoles."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def add_common_args(parser, default_out: str = "output") -> None:
    parser.add_argument("--out", default=default_out,
                        help=f"output directory (default: {default_out})")
    parser.add_argument("--quiet", action="store_true", help="only print the final JSON summary")


def check_required_args(args, mapping: Dict[str, Any]) -> None:
    missing = [name for name, val in mapping.items() if val is None or val == ""]
    if missing:
        raise SkillError("missing required argument(s): " + ", ".join(missing))
