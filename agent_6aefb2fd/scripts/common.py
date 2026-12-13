#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared, dependency-free helpers for the multistep scientific analysis skill.

Everything in this module is pure Python 3.8+ standard library.  pandas/numpy are
deliberately *not* imported: the numbers must be recomputable on a bare runtime,
and every algorithm here is written out explicitly so a reviewer can audit it.

Contents
--------
* deterministic JSON/CSV/SVG writers (stable ordering, no timestamps by default)
* case loading (case.json / task.md) and output-contract parsing
* table discovery and loading: CSV/TSV, JSON, SQLite
* cell parsing (numbers, missing-value tokens, censored values, unit suffixes)
* descriptive statistics and hypothesis tests implemented from their formulas:
  Welch t, one-way ANOVA, Brown-Forsythe, chi-square, Pearson, Spearman,
  Cohen's d / Hedges g, Holm correction, t/F/chi-square/normal quantiles.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import sys

VERSION = "1.0.0"
SCHEMA_VERSION = "1.0"

# Encodings tried in order when a text table is not valid UTF-8.
TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1")

MISSING_TOKENS = {
    "", "na", "n/a", "n.a.", "nan", "null", "none", "missing", "nd", "-", "--",
    "?", "无", "缺失", "空", "未测", "未记录", "not available",
}

# Common sentinel codes for "not measured".  They are *not* silently converted:
# they are counted separately so the report can say why a row was excluded.
SENTINEL_TOKENS = {
    "-999", "-9999", "-999.0", "-9999.0", "9999", "99999", "-1.#ind", "inf", "-inf",
}

NUMERIC_STATUSES = ("ok", "censored", "plusminus", "unit_suffix")

# Units accepted from a header suffix such as "length (cm)" or "mass_g".
# Only used for parsing; the case dictionary always wins when both are present.
UNIT_TOKENS = {
    "mg", "g", "kg", "ug", "µg", "μg", "ng", "pg", "t",
    "mm", "cm", "m", "km", "um", "µm", "μm", "nm", "in", "ft",
    "s", "sec", "ms", "us", "min", "h", "hr", "hour", "hours", "day", "days", "d",
    "k", "c", "°c", "℃", "f", "°f", "kelvin",
    "%", "pct", "percent", "ppm", "ppb",
    "mol/l", "mmol/l", "umol/l", "µmol/l", "μmol/l", "m", "mm", "μm",
    "m/l", "mg/l", "g/l", "ug/l", "ng/l", "mg/ml", "ug/ml", "ng/ml", "g/ml",
    "ml", "l", "ul", "µl", "μl", "dl", "cl",
    "pa", "kpa", "mpa", "gpa", "bar", "atm", "psi",
    "n", "kn", "j", "kj", "w", "kw", "v", "mv", "a", "ma", "hz", "khz", "mhz",
    "rpm", "da", "kda", "bp", "kb", "mb", "gb",
    "u/ml", "u/l", "iu/l", "iu/ml", "miu/l", "copies/ml",
    "ohm", "ω", "deg", "°", "rad", "au", "ri", "riu", "index", "ratio",
    "kg/m3", "kg/m^3", "g/cm3", "g/cm^3", "n/mm2", "n/m2", "mpa",
    "mm2", "mm^2", "cm2", "cm^2", "m2", "m^2", "ml/min", "l/min",
}

ID_LIKE = re.compile(
    r"(^|[_\W])(id|no|num|index|idx|code|sample|specimen|编号|序号|样本号|样品号)([_\W]|$)",
    re.IGNORECASE,
)
GROUP_WORDS = re.compile(
    r"(group|treatment|class|species|condition|site|batch|type|category|label|"
    r"组|处理|类别|分类|品种|物种|站点|批次)",
    re.IGNORECASE,
)
OUTCOME_WORDS = re.compile(
    r"(strength|activity|response|outcome|yield|score|result|target|value|"
    r"measure|length|width|height|weight|mass|concentration|rate|content|level|"
    r"强度|活性|产率|响应|得分|结果|含量|浓度|速率|长度|宽度|高度|重量|指标)",
    re.IGNORECASE,
)
COVARIATE_WORDS = re.compile(
    r"(temperature|temp|time|age|date|year|day|hour|index|batch|温度|时间|年龄|日期)",
    re.IGNORECASE,
)

SIGNIFICANT_WORDS = re.compile(r"(显著|significant)", re.IGNORECASE)
NEGATION_WORDS = re.compile(r"(不显著|无显著|没有显著|未达显著|not\s+significant|no\s+significant|n\.s\.)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# small utilities
# ---------------------------------------------------------------------------

def setup_stdout():
    """Make console output safe on Windows code pages; never raises."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001 - older interpreters / redirected streams
        pass


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_bytes(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _round_floats(obj, ndigits=10):
    """Round floats so JSON output is stable and free of 0.30000000000000004."""
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        value = round(obj, ndigits)
        return 0.0 if value == 0 else value
    if isinstance(obj, dict):
        return {key: _round_floats(value, ndigits) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_round_floats(value, ndigits) for value in obj]
    return obj


def write_json(path, payload):
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(_round_floats(payload), fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return path


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001 - callers decide whether it matters
        return default


def write_text(path, text):
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        if not text.endswith("\n"):
            fh.write("\n")
    return path


def write_csv(path, headers, rows, extras=None):
    """Write a CSV with LF endings and a UTF-8 BOM-free encoding."""
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(headers), extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def read_csv_dicts(path, encoding=None):
    """Read a CSV file into (headers, list-of-dicts). Tries common encodings."""
    last_error = None
    for enc in ([encoding] if encoding else TEXT_ENCODINGS):
        try:
            with open(path, "r", encoding=enc, newline="") as fh:
                sample = fh.read(8192)
                fh.seek(0)
                dialect = _sniff_dialect(sample)
                reader = csv.DictReader(fh, dialect=dialect)
                headers = list(reader.fieldnames or [])
                rows = [dict(row) for row in reader]
            return headers, rows, enc
        except (UnicodeDecodeError, csv.Error) as exc:  # try the next encoding
            last_error = exc
    raise ValueError("cannot decode %s: %s" % (path, last_error))


def _sniff_dialect(sample):
    try:
        return csv.Sniffer().sniff(sample, delimiters=",\t;|")
    except csv.Error:
        counts = {sep: sample.count(sep) for sep in (",", "\t", ";", "|")}
        sep = max(counts, key=counts.get) if any(counts.values()) else ","
        return csv.excel_tab if sep == "\t" else csv.excel


def is_sqlite(path):
    try:
        with open(path, "rb") as fh:
            return fh.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def norm_space(value):
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).replace("\u3000", " ").replace("\xa0", " ")).strip()


def dedupe_headers(headers):
    """Make header names unique and non-empty; returns (names, renames)."""
    out, seen, renames = [], {}, []
    for index, raw in enumerate(headers):
        name = norm_space(raw) or "col_%d" % (index + 1)
        base = name
        if name in seen:
            seen[base] += 1
            name = "%s__%d" % (base, seen[base])
            renames.append({"index": index, "from": base, "to": name})
        else:
            seen[name] = 1
        out.append(name)
    return out, renames


# ---------------------------------------------------------------------------
# numbers and units
# ---------------------------------------------------------------------------

def parse_number(cell):
    """Parse one cell into (float|None, status).

    status is one of: ok, missing, sentinel, censored, plusminus, unit_suffix,
    unparseable.  The *raw* cell is never modified; only this parsed view is used
    for arithmetic, so the original snapshot stays intact.
    """
    if cell is None:
        return None, "missing"
    text = str(cell).strip()
    if text == "":
        return None, "missing"
    low = text.lower()
    if low in MISSING_TOKENS:
        return None, "missing"
    if low in SENTINEL_TOKENS:
        return None, "sentinel"
    if re.fullmatch(r"<\s*[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text):
        return float(re.sub(r"^<\s*", "", text)), "censored"
    # "1,234.5" -> 1234.5 only when the grouping looks like thousands
    grouped = re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", text)
    plain = text.replace(",", "") if grouped else text
    match = re.fullmatch(
        r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\s*%?", plain
    )
    if match:
        return float(match.group(1)), "ok"
    match = re.fullmatch(
        r"([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s*(?:±|\+/-|\+-)\s*"
        r"([-+]?(?:\d+(?:\.\d*)?|\.\d+))", text
    )
    if match:
        return float(match.group(1)), "plusminus"
    # trailing unit, e.g. "12.3 MPa", "7.5U/mL" (unit is kept in the header/dictionary)
    match = re.match(
        r"^([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\s*"
        r"([A-Za-zµμ°%][A-Za-z0-9µμ°%/^.\- ]*)$", text
    )
    if match:
        return float(match.group(1)), "unit_suffix"
    return None, "unparseable"


def is_unit(token):
    token = norm_space(token).lower()
    if not token:
        return False
    if token in UNIT_TOKENS:
        return True
    return bool(re.fullmatch(r"[a-zµμ°%/^0-9.\-]{1,12}", token)) and not ID_LIKE.search(token)


def _unit_like(text):
    """True for 'U/mL', 'kg in a m^3 mixture', 'component 1' -> False."""
    if is_unit(text):
        return True
    words = re.findall(r"[A-Za-zµμ°%]+", text)
    return any(word.lower() in UNIT_TOKENS for word in words)


def split_unit(header):
    """Split 'activity (U/mL)' -> ('activity', 'U/mL'); 'mass_g' -> ('mass', 'g').

    When a header has several parenthetical groups (UCI style,
    'Cement (component 1)(kg in a m^3 mixture)') the *last unit-like* group is
    the unit; descriptive groups stay in the name.
    """
    text = norm_space(header)
    matches = list(re.finditer(r"[\(\[\{]\s*([^\)\]\}]+?)\s*[\)\]\}]", text))
    for match in reversed(matches):
        unit = norm_space(match.group(1))
        if _unit_like(unit):
            name = norm_space((text[:match.start()] + " " + text[match.end():]))
            return name or text, unit
    match = re.match(r"^(.+?)[_/]([A-Za-zµμ°%][A-Za-z0-9µμ°%/^.\-]*)$", text)
    if match and is_unit(match.group(2)):
        return norm_space(match.group(1)), match.group(2)
    return text, ""


def infer_type(values):
    """Infer numeric/date/boolean/categorical/empty from raw cell strings."""
    total = numeric = dates = booleans = 0
    for value in values:
        text = norm_space(value)
        if text == "" or text.lower() in MISSING_TOKENS:
            continue
        total += 1
        parsed, status = parse_number(text)
        if parsed is not None and status in NUMERIC_STATUSES:
            numeric += 1
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?", text):
            dates += 1
        elif text.lower() in ("true", "false", "yes", "no", "y", "n"):
            booleans += 1
    if total == 0:
        return "empty"
    if numeric / total >= 0.95:
        return "numeric"
    if dates / total >= 0.95:
        return "date"
    if booleans / total >= 0.95:
        return "boolean"
    return "categorical"


def numeric_column(values):
    """Return (parsed values, statuses, parse_rate) for a list of raw cells."""
    parsed, statuses, ok = [], [], 0
    for value in values:
        number, status = parse_number(value)
        parsed.append(number)
        statuses.append(status)
        if number is not None and status in NUMERIC_STATUSES:
            ok += 1
    return parsed, statuses, (ok / len(values) if values else 0.0)


# ---------------------------------------------------------------------------
# statistics: descriptive
# ---------------------------------------------------------------------------

def mean(values):
    return sum(values) / len(values)


def variance(values, ddof=1):
    n = len(values)
    if n - ddof <= 0:
        return None
    mu = mean(values)
    return sum((x - mu) ** 2 for x in values) / (n - ddof)


def sd(values, ddof=1):
    var = variance(values, ddof=ddof)
    return math.sqrt(var) if var is not None else None


def quantile(values, q):
    """Linear-interpolation quantile (the R/numpy 'type 7' default)."""
    data = sorted(values)
    n = len(data)
    if n == 0:
        return None
    if n == 1:
        return data[0]
    h = (n - 1) * q
    lo = int(math.floor(h))
    hi = min(lo + 1, n - 1)
    return data[lo] + (h - lo) * (data[hi] - data[lo])


def median(values):
    return quantile(values, 0.5)


def skewness(values):
    n = len(values)
    if n < 3:
        return None
    mu = mean(values)
    m2 = sum((x - mu) ** 2 for x in values) / n
    if m2 == 0:
        return 0.0
    m3 = sum((x - mu) ** 3 for x in values) / n
    return m3 / (m2 ** 1.5)


def excess_kurtosis(values):
    n = len(values)
    if n < 4:
        return None
    mu = mean(values)
    m2 = sum((x - mu) ** 2 for x in values) / n
    if m2 == 0:
        return 0.0
    m4 = sum((x - mu) ** 4 for x in values) / n
    return m4 / (m2 * m2) - 3.0


def describe(values):
    """Descriptive block used everywhere; keys are stable and documented."""
    n = len(values)
    if n == 0:
        return {"n": 0}
    out = {
        "n": n,
        "mean": mean(values),
        "sd": sd(values),
        "median": median(values),
        "q1": quantile(values, 0.25),
        "q3": quantile(values, 0.75),
        "min": min(values),
        "max": max(values),
        "skewness": skewness(values),
        "excess_kurtosis": excess_kurtosis(values),
    }
    out["se"] = (out["sd"] / math.sqrt(n)) if out["sd"] is not None else None
    if n >= 2:
        half = t_critical(0.05, n - 1) * out["se"]
        out["ci95_mean"] = [out["mean"] - half, out["mean"] + half]
    else:
        out["ci95_mean"] = None
    out["iqr"] = out["q3"] - out["q1"] if out["q1"] is not None else None
    return out


# ---------------------------------------------------------------------------
# special functions (incomplete beta / gamma, normal quantile)
# ---------------------------------------------------------------------------

def _betacf(a, b, x):
    """Continued fraction for the incomplete beta function (Numerical Recipes)."""
    max_iter, eps, fpmin = 300, 3e-14, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a, b, x):
    """Regularized incomplete beta I_x(a,b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    if a <= 0 or b <= 0:
        raise ValueError("betainc requires a>0 and b>0")
    log_bt = (
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + a * math.log(x) + b * math.log1p(-x)
    )
    bt = math.exp(log_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _gammainc_series(a, x):
    if x == 0:
        return 0.0
    ap, total, delta = a, 1.0 / a, 1.0 / a
    for _ in range(1000):
        ap += 1.0
        delta *= x / ap
        total += delta
        if abs(delta) < abs(total) * 1e-15:
            break
    return total * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gammainc_cf(a, x):
    fpmin, eps = 1e-300, 1e-15
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gammainc_upper(a, x):
    """Regularized upper incomplete gamma Q(a,x)."""
    if x < 0 or a <= 0:
        raise ValueError("gammainc requires a>0 and x>=0")
    if x == 0:
        return 1.0
    if x < a + 1.0:
        return 1.0 - _gammainc_series(a, x)
    return _gammainc_cf(a, x)


def norm_cdf(value):
    return 0.5 * (1.0 + math.erf(value / math.sqrt(2.0)))


def norm_ppf(prob):
    """Acklam's rational approximation of the normal quantile (|err|<1.15e-9)."""
    if prob <= 0.0 or prob >= 1.0:
        raise ValueError("norm_ppf requires 0<p<1")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1.0 - 0.02425
    if prob < plow:
        q = math.sqrt(-2.0 * math.log(prob))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if prob > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - prob))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    q = prob - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)


# ---------------------------------------------------------------------------
# distributions used by the tests
# ---------------------------------------------------------------------------

def t_p_two_sided(t_stat, df):
    """Two-sided p-value of Student's t."""
    if df is None or df <= 0:
        return None
    x = df / (df + t_stat * t_stat)
    return betainc(df / 2.0, 0.5, x)


def t_critical(alpha, df):
    """Upper critical value t such that P(|T| > t) = alpha."""
    if df is None or df <= 0:
        return None
    if not (0.0 < alpha < 1.0):
        raise ValueError("alpha must be in (0,1)")
    lo, hi = 0.0, 1.0
    while t_p_two_sided(hi, df) > alpha:
        hi *= 2.0
        if hi > 1e8:
            break
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if t_p_two_sided(mid, df) > alpha:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def f_sf(f_stat, df1, df2):
    """Upper-tail p-value of the F distribution."""
    if f_stat is None or f_stat <= 0:
        return 1.0
    x = df2 / (df2 + df1 * f_stat)
    return betainc(df2 / 2.0, df1 / 2.0, x)


def chi2_sf(value, df):
    if value is None or value <= 0:
        return 1.0
    return gammainc_upper(df / 2.0, value / 2.0)


# ---------------------------------------------------------------------------
# hypothesis tests
# ---------------------------------------------------------------------------

def welch_ttest(sample_a, sample_b, alpha=0.05):
    """Welch's unequal-variance t-test, two-sided, with CI and effect size."""
    n1, n2 = len(sample_a), len(sample_b)
    if n1 < 2 or n2 < 2:
        return {"ok": False, "reason": "each group needs at least 2 usable values"}
    m1, m2 = mean(sample_a), mean(sample_b)
    v1, v2 = variance(sample_a), variance(sample_b)
    se = math.sqrt(v1 / n1 + v2 / n2)
    if se == 0:
        return {"ok": False, "reason": "zero standard error (both groups constant)"}
    t_stat = (m1 - m2) / se
    df = (v1 / n1 + v2 / n2) ** 2 / (
        (v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1)
    )
    p_value = t_p_two_sided(t_stat, df)
    t_crit = t_critical(alpha, df)
    diff = m1 - m2
    pooled_sd = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2))
    d = diff / pooled_sd if pooled_sd else None
    g = d * (1.0 - 3.0 / (4.0 * (n1 + n2) - 9.0)) if d is not None else None
    return {
        "ok": True,
        "test": "welch_t",
        "statistic_name": "t",
        "statistic": t_stat,
        "df": df,
        "p_value": p_value,
        "alpha": alpha,
        "mean_a": m1, "mean_b": m2, "n_a": n1, "n_b": n2,
        "mean_difference": diff,
        "se_difference": se,
        "ci95_difference": [diff - t_crit * se, diff + t_crit * se],
        "effect_size": {"name": "cohens_d", "value": d,
                        "hedges_g": g,
                        "magnitude": effect_magnitude(d)},
        "decision": "reject_h0" if p_value < alpha else "fail_to_reject_h0",
    }


def anova_oneway(groups, alpha=0.05):
    """One-way ANOVA over a list of samples (>=2 groups)."""
    k = len(groups)
    sizes = [len(g) for g in groups]
    total_n = sum(sizes)
    if k < 2 or total_n - k < 1 or any(n < 1 for n in sizes):
        return {"ok": False, "reason": "need >=2 groups and at least one within-group df"}
    grand = mean([value for group in groups for value in group])
    ss_between = sum(n * (mean(group) - grand) ** 2 for group, n in zip(groups, sizes))
    ss_within = sum(sum((x - mean(group)) ** 2 for x in group) for group in groups)
    df_between, df_within = k - 1, total_n - k
    if ss_within == 0:
        return {"ok": False, "reason": "zero within-group variance"}
    f_stat = (ss_between / df_between) / (ss_within / df_within)
    p_value = f_sf(f_stat, df_between, df_within)
    eta_sq = ss_between / (ss_between + ss_within)
    omega_sq = (ss_between - df_between * (ss_within / df_within)) / (
        ss_between + ss_within + ss_within / df_within
    )
    return {
        "ok": True,
        "test": "anova_oneway",
        "statistic_name": "F",
        "statistic": f_stat,
        "df": [df_between, df_within],
        "p_value": p_value,
        "alpha": alpha,
        "ss_between": ss_between,
        "ss_within": ss_within,
        "effect_size": {"name": "eta_squared", "value": eta_sq,
                        "omega_squared": omega_sq,
                        "magnitude": effect_magnitude(math.sqrt(eta_sq))},
        "decision": "reject_h0" if p_value < alpha else "fail_to_reject_h0",
        "group_means": [mean(group) for group in groups],
        "group_sizes": sizes,
    }


def brown_forsythe(groups):
    """Brown-Forsythe (median-based Levene) test of equal variances."""
    k = len(groups)
    if k < 2 or any(len(group) < 2 for group in groups):
        return {"ok": False, "reason": "need >=2 groups with n>=2"}
    z_groups = [[abs(x - median(group)) for x in group] for group in groups]
    total_n = sum(len(group) for group in groups)
    grand = mean([z for group in z_groups for z in group])
    ss_between = sum(len(group) * (mean(group) - grand) ** 2 for group in z_groups)
    ss_within = sum(sum((z - mean(group)) ** 2 for z in group) for group in z_groups)
    df1, df2 = k - 1, total_n - k
    if ss_within == 0:
        return {"ok": False, "reason": "zero within-group variance of absolute deviations"}
    f_stat = (ss_between / df1) / (ss_within / df2)
    return {
        "ok": True,
        "test": "brown_forsythe",
        "statistic": f_stat,
        "df": [df1, df2],
        "p_value": f_sf(f_stat, df1, df2),
    }


def chi_square_independence(table, alpha=0.05):
    """Pearson chi-square on a 2-D contingency table (list of lists of counts)."""
    rows = len(table)
    cols = len(table[0]) if rows else 0
    total = sum(sum(row) for row in table)
    if rows < 2 or cols < 2 or total == 0:
        return {"ok": False, "reason": "need a >=2x2 table with positive total"}
    row_sums = [sum(row) for row in table]
    col_sums = [sum(table[r][c] for r in range(rows)) for c in range(cols)]
    statistic = 0.0
    expected = []
    low_expected = 0
    for r in range(rows):
        exp_row = []
        for c in range(cols):
            exp = row_sums[r] * col_sums[c] / total
            exp_row.append(exp)
            if exp < 5:
                low_expected += 1
            if exp <= 0:
                return {"ok": False, "reason": "zero expected count in cell (%d,%d)" % (r, c)}
            statistic += (table[r][c] - exp) ** 2 / exp
        expected.append(exp_row)
    df = (rows - 1) * (cols - 1)
    p_value = chi2_sf(statistic, df)
    cramers_v = math.sqrt(statistic / (total * min(rows - 1, cols - 1)))
    return {
        "ok": True,
        "test": "chi_square",
        "statistic_name": "chi2",
        "statistic": statistic,
        "df": df,
        "p_value": p_value,
        "alpha": alpha,
        "effect_size": {"name": "cramers_v", "value": cramers_v,
                        "magnitude": effect_magnitude(cramers_v)},
        "decision": "reject_h0" if p_value < alpha else "fail_to_reject_h0",
        "expected": expected,
        "cells_with_expected_below_5": low_expected,
    }


def pearson(xs, ys, alpha=0.05):
    n = len(xs)
    if n < 3:
        return {"ok": False, "reason": "need at least 3 paired values"}
    mx, my = mean(xs), mean(ys)
    dx = [x - mx for x in xs]
    dy = [y - my for y in ys]
    sxx = sum(v * v for v in dx)
    syy = sum(v * v for v in dy)
    if sxx == 0 or syy == 0:
        return {"ok": False, "reason": "zero variance in one variable"}
    sxy = sum(a * b for a, b in zip(dx, dy))
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    df = n - 2
    if abs(r) >= 1.0:
        t_stat = math.copysign(float("inf"), r)
        p_value = 0.0
    else:
        t_stat = r * math.sqrt(df / (1.0 - r * r))
        p_value = t_p_two_sided(t_stat, df)
    z = math.atanh(r)
    half = norm_ppf(1.0 - alpha / 2.0) / math.sqrt(n - 3)
    return {
        "ok": True,
        "test": "pearson_r",
        "statistic_name": "r",
        "statistic": r,
        "df": df,
        "p_value": p_value,
        "alpha": alpha,
        "n": n,
        "ci95_r": [math.tanh(z - half), math.tanh(z + half)],
        "r_squared": r * r,
        "effect_size": {"name": "r", "value": r, "magnitude": effect_magnitude(abs(r))},
        "decision": "reject_h0" if p_value < alpha else "fail_to_reject_h0",
    }


def ranks(values):
    """Average ranks with ties handled (used by Spearman)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(values):
        j = i
        while j + 1 < len(values) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def spearman(xs, ys, alpha=0.05):
    result = pearson(ranks(xs), ranks(ys), alpha=alpha)
    if result.get("ok"):
        result["test"] = "spearman_rho"
        result["statistic_name"] = "rho"
        result["note"] = "p-value uses the t approximation with df=n-2 (ties reduce it to approximate)"
    return result


def effect_magnitude(value):
    if value is None:
        return "unknown"
    size = abs(value)
    if size < 0.2:
        return "negligible"
    if size < 0.5:
        return "small"
    if size < 0.8:
        return "medium"
    return "large"


def holm(pvalues):
    """Holm-Bonferroni adjusted p-values, preserving the input order."""
    indexed = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    m = len(pvalues)
    adjusted = [1.0] * m
    running = 0.0
    for rank, index in enumerate(indexed):
        candidate = (m - rank) * pvalues[index]
        running = max(running, candidate)
        adjusted[index] = min(1.0, running)
    return adjusted


# ---------------------------------------------------------------------------
# formatting
# ---------------------------------------------------------------------------

def fmt_value(value, digits=4):
    """Format a number for the report; returns 'NA' for None."""
    if value is None:
        return "NA"
    if isinstance(value, int):
        return str(value)
    if math.isnan(value) or math.isinf(value):
        return "NA"
    magnitude = abs(value)
    if magnitude != 0 and (magnitude < 1e-3 or magnitude >= 1e6):
        return "%.3e" % value
    if magnitude >= 1000:
        return "%.2f" % value
    return ("%." + str(digits) + "f") % value


def fmt_p(p_value):
    if p_value is None:
        return "NA"
    if p_value < 1e-4:
        return "%.3e" % p_value
    return "%.4f" % p_value


def now_iso():
    """Timestamp helper; only used when a caller explicitly asks for one."""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------------------
# case / contract
# ---------------------------------------------------------------------------

def load_case(input_dir):
    """Load case.json (tolerant to key aliases) plus task.md and warnings."""
    warnings = []
    case_path = os.path.join(input_dir, "case.json")
    case = read_json(case_path)
    if case is None:
        warnings.append("case.json not found or not valid JSON at %s" % case_path)
        case = {}
    elif not isinstance(case, dict):
        warnings.append("case.json is not a JSON object; using an empty specification")
        case = {}

    task_text = ""
    task_path = os.path.join(input_dir, "task.md")
    if os.path.isfile(task_path):
        try:
            with open(task_path, encoding="utf-8-sig", errors="replace") as fh:
                task_text = fh.read()
        except OSError as exc:
            warnings.append("task.md unreadable: %s" % exc)
    else:
        warnings.append("task.md not found at %s (continuing with case.json only)" % task_path)

    for alt in ("task.txt", "README.md", "readme.md"):
        if not task_text:
            alt_path = os.path.join(input_dir, alt)
            if os.path.isfile(alt_path):
                try:
                    with open(alt_path, encoding="utf-8-sig", errors="replace") as fh:
                        task_text = fh.read()
                except OSError:
                    pass
    return case, task_text, warnings


def case_id_of(case):
    for key in ("case_id", "caseId", "case", "id", "challenge_id", "challengeId",
                "案例编号", "案例id", "编号"):
        value = case.get(key)
        if value not in (None, ""):
            return str(value)
    return "unknown-case"


def get_any(mapping, keys, default=None):
    if not isinstance(mapping, dict):
        return default
    for key in keys:
        if key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    lowered = {str(k).lower(): v for k, v in mapping.items()}
    for key in keys:
        value = lowered.get(str(key).lower())
        if value not in (None, ""):
            return value
    return default


def parse_contract(case):
    """Return (file_entries, required_fields, raw_contract).

    file_entries: list of {"path", "required", "role"}
    required_fields: list of field names (strings)
    """
    contract = get_any(case, ["output_contract", "outputContract", "contract", "输出契约"], {})
    files, required_fields = [], []
    if isinstance(contract, dict):
        files = contract.get("files") or contract.get("required_files") or contract.get("outputs") or []
        required_fields = contract.get("required_fields") or contract.get("fields") or contract.get("result_fields") or []
    elif isinstance(contract, list):
        files = contract

    entries = []
    for item in files if isinstance(files, list) else []:
        if isinstance(item, str):
            entries.append({"path": item, "required": True, "role": None})
        elif isinstance(item, dict):
            path = get_any(item, ["path", "file", "name", "target", "output", "文件"])
            if path:
                entries.append({
                    "path": str(path),
                    "required": bool(item.get("required", True)),
                    "role": get_any(item, ["role", "description", "purpose", "用途"]),
                })

    field_names = []
    if isinstance(required_fields, dict):
        field_names = [str(key) for key in required_fields.keys()]
    elif isinstance(required_fields, list):
        for item in required_fields:
            if isinstance(item, str):
                field_names.append(item)
            elif isinstance(item, dict):
                name = get_any(item, ["name", "field", "key", "字段", "名称"])
                if name:
                    field_names.append(str(name))
    return entries, field_names, contract


def resolve_input_path(input_dir, candidate):
    """Resolve a case-declared path against /input, its subdirs and cwd."""
    if not candidate:
        return None
    text = str(candidate).strip()
    tries = [text]
    if not os.path.isabs(text):
        tries += [
            os.path.join(input_dir, text),
            os.path.join(input_dir, os.path.basename(text)),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", text),
        ]
    for path in tries:
        if os.path.isfile(path):
            return os.path.abspath(path)
    return None


def discover_tables(input_dir):
    """Find candidate data files under input_dir (CSV/TSV/JSON/SQLite)."""
    found = []
    for root, dirs, names in os.walk(input_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.startswith("."):
                continue
            path = os.path.join(root, name)
            ext = os.path.splitext(name)[1].lower()
            kind = None
            if ext in (".csv", ".tsv"):
                kind = "csv"
            elif ext == ".json" and name.lower() != "case.json":
                kind = "json"
            elif ext in (".sqlite", ".sqlite3", ".db"):
                kind = "sqlite"
            elif ext == ".txt" and name.lower() not in ("task.md", "readme.md"):
                kind = "csv"
            elif is_sqlite(path):
                kind = "sqlite"
            if kind:
                found.append({"path": path, "kind": kind,
                              "bytes": file_bytes(path),
                              "rel": os.path.relpath(path, input_dir)})
    found.sort(key=lambda item: (item["kind"] != "csv", item["rel"]))
    return found


def sqlite_tables(path):
    connection = sqlite3.connect("file:%s?mode=ro" % path.replace("\\", "/"), uri=True)
    try:
        cursor = connection.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view') ORDER BY name"
        )
        return [row[0] for row in cursor.fetchall()]
    finally:
        connection.close()


def load_sqlite(path, table=None, query=None, limit=None):
    connection = sqlite3.connect("file:%s?mode=ro" % path.replace("\\", "/"), uri=True)
    try:
        if query:
            statement = query.strip()
            if not re.match(r"(?is)^(select|with)\b", statement):
                raise ValueError("only SELECT/WITH queries are allowed, got: %s" % statement[:60])
            cursor = connection.execute(statement)
        else:
            tables = [name for name in sqlite_tables(path)]
            if not tables:
                raise ValueError("no tables in %s" % path)
            chosen = table if table in tables else tables[0]
            cursor = connection.execute('SELECT * FROM "%s"' % chosen.replace('"', '""'))
        headers = [item[0] for item in cursor.description]
        rows = [list(row) for row in cursor.fetchall()]
        if limit:
            rows = rows[:limit]
        return {
            "headers": headers,
            "rows": [dict(zip(headers, row)) for row in rows],
            "meta": {"table": table, "query": query, "tables": sqlite_tables(path)},
        }
    finally:
        connection.close()


def load_table(path, table=None, query=None, encoding=None, limit=None):
    """Load a supported table into (headers, rows, meta); rows are dicts of raw cells."""
    ext = os.path.splitext(path)[1].lower()
    if is_sqlite(path):
        loaded = load_sqlite(path, table=table, query=query, limit=limit)
        return loaded["headers"], loaded["rows"], dict(loaded["meta"], kind="sqlite", path=path)
    if ext == ".json":
        payload = read_json(path)
        if payload is None:
            raise ValueError("invalid JSON: %s" % path)
        if isinstance(payload, dict):
            for key in ("data", "rows", "records", "items", "table"):
                if isinstance(payload.get(key), list):
                    payload = payload[key]
                    break
        if isinstance(payload, list) and payload and isinstance(payload[0], dict):
            headers = []
            for record in payload:
                for key in record:
                    if key not in headers:
                        headers.append(key)
            rows = [{h: record.get(h, "") for h in headers} for record in payload]
        elif isinstance(payload, dict):
            keys = list(payload.keys())
            columns = [payload[key] for key in keys]
            if not all(isinstance(column, list) for column in columns):
                raise ValueError("unsupported JSON shape in %s" % path)
            length = max((len(column) for column in columns), default=0)
            headers = keys
            rows = [
                {key: (payload[key][i] if i < len(payload[key]) else "") for key in keys}
                for i in range(length)
            ]
        else:
            raise ValueError("unsupported JSON shape in %s" % path)
        if limit:
            rows = rows[:limit]
        return headers, rows, {"kind": "json", "path": path}
    headers, rows, used_encoding = read_csv_dicts(path, encoding=encoding)
    if limit:
        rows = rows[:limit]
    return headers, rows, {"kind": "csv", "path": path, "encoding": used_encoding}


# ---------------------------------------------------------------------------
# analysis.json contract (shared by analyze/check/assemble)
# ---------------------------------------------------------------------------

#: canonical result.json fields and the aliases a case contract may use for them
RESULT_ALIASES = {
    "case_id": ["case_id", "caseId", "id", "案例编号", "案例id"],
    "status": ["status", "运行状态", "状态"],
    "summary": ["summary", "abstract", "结论", "摘要", "conclusion", "findings"],
    "results": ["results", "result", "analysis", "主结果", "结果"],
    "statistics": ["statistics", "stats", "统计结果", "统计量"],
    "cleaning": ["cleaning", "cleaning_log", "清洗", "清洗记录"],
    "figure": ["figure", "figures", "chart", "plot", "图", "图表"],
    "figures": ["figure", "figures", "chart", "plot", "图", "图表"],
    "report": ["report", "report_path", "报告", "报告路径"],
    "evidence": ["evidence", "steps", "calculation_basis", "依据", "计算依据", "证据"],
    "steps": ["evidence", "steps", "calculation_basis", "依据", "计算依据", "证据"],
    "quality": ["quality", "verification", "checks", "质量", "校验"],
    "uncertainties": ["uncertainties", "uncertainty", "limitations", "不确定性", "限制"],
    "limitations": ["limitations", "uncertainties", "不确定性", "限制"],
    "sources": ["sources", "inputs", "data_source", "来源", "数据来源"],
    "method": ["method", "methods", "方法"],
    "reproduce": ["reproduce", "reproduction", "复现", "复现步骤"],
    "code": ["code", "scripts", "代码", "脚本"],
    "dataset": ["dataset", "data", "数据", "数据集"],
}

UNITLESS_NAMES = {
    "n", "p_value", "p", "t", "F", "chi2", "df", "r", "rho", "r_squared",
    "cohens_d", "hedges_g", "eta_squared", "omega_squared", "cramers_v",
    "mean_difference_p", "alpha",
}


def is_unitless(stat_name):
    name = str(stat_name)
    return name in UNITLESS_NAMES or name.startswith("p_") or name.startswith("df")


def require_file(path, label, errors):
    if not os.path.isfile(path):
        errors.append("%s not found: %s" % (label, path))
        return False
    return True


def load_json_required(path, label, errors):
    payload = read_json(path)
    if payload is None:
        errors.append("%s not found or not valid JSON: %s" % (label, path))
    return payload


def warn(message, quiet=False):
    if not quiet:
        print("  warning: %s" % message, file=sys.stderr)
