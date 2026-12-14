"""Shared utilities for the research-data-visualization skill.

Stdlib-only core: table IO (CSV/TSV/JSON/SQLite), type inference,
descriptive statistics, Welch t-test / Pearson r with exact p-values
(regularised incomplete beta), Okabe-Ito palette and grayscale checks.
Matplotlib is used by make_figure.py when available; nothing here needs it.
"""
import csv, json, math, os, re, sqlite3, statistics
from collections import Counter
from datetime import datetime

MISSING = {"", "na", "n/a", "nan", "null", "none", "-", "--", "?"}
# Okabe-Ito colourblind-friendly palette (Wong 2011, Nature Methods).
OKABE_ITO = ["#0072B2", "#E69F00", "#009E73", "#D55E00",
             "#CC79A7", "#56B4E9", "#F0E442", "#000000"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]  # shape coding: grayscale-safe
LINESTYLES = ["-", "--", "-.", ":", "-", "--", "-.", ":"]


def is_missing(v):
    return v is None or (isinstance(v, str) and v.strip().lower() in MISSING)


def to_float(v):
    if is_missing(v):
        return None
    try:
        return float(str(v).strip().replace(",", ""))
    except ValueError:
        return None


def read_table(path, table=None, query=None):
    """Return (columns, rows-as-dicts). Supports .csv/.tsv/.json/.db/.sqlite."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".db", ".sqlite", ".sqlite3"):
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        if query:
            cur = con.execute(query)
        else:
            if not table:
                names = [r[0] for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
                if not names:
                    raise ValueError(f"no tables in {path}")
                table = names[0]
            cur = con.execute(f'SELECT * FROM "{table}"')
        rows = [dict(r) for r in cur.fetchall()]
        con.close()
        cols = list(rows[0].keys()) if rows else []
        return cols, rows
    if ext == ".json":
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data = data.get("rows") or data.get("data") or [data]
        rows = [dict(r) for r in data]
        cols = []
        for r in rows:
            for k in r:
                if k not in cols:
                    cols.append(k)
        return cols, rows
    delim = "\t" if ext in (".tsv", ".tab") else None
    with open(path, encoding="utf-8-sig", newline="") as f:
        sample = f.read(8192)
        f.seek(0)
        if delim is None:
            try:
                delim = csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
            except csv.Error:
                delim = ","
        reader = csv.DictReader(f, delimiter=delim)
        rows = [dict(r) for r in reader]
        return list(reader.fieldnames or []), rows


def infer_type(values):
    """numeric | datetime | categorical | text | empty, from raw values."""
    vals = [v for v in values if not is_missing(v)]
    if not vals:
        return "empty"
    nums = sum(1 for v in vals if to_float(v) is not None)
    if nums / len(vals) >= 0.9:
        return "numeric"
    fmts = ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
            "%d/%m/%Y", "%m/%d/%Y", "%Y-%m")
    def is_date(v):
        for fmt in fmts:
            try:
                datetime.strptime(str(v).strip(), fmt)
                return True
            except ValueError:
                pass
        return False
    if sum(1 for v in vals if is_date(v)) / len(vals) >= 0.9:
        return "datetime"
    uniq = len(set(str(v) for v in vals))
    return "categorical" if uniq <= max(20, len(vals) // 2) else "text"


def unit_of(column):
    """Unit declared in a column name, e.g. 'strength (MPa)' -> 'MPa'."""
    m = re.search(r"[\(\[]\s*([^\)\]]{1,30})\s*[\)\]]\s*$", str(column))
    return m.group(1).strip() if m else None


def clean_label(column):
    """'cement (kg/m3)' -> 'cement (kg/m³)' style label; keep name + unit."""
    return str(column).strip()


def quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    pos = (len(sorted_vals) - 1) * q
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def describe(vals):
    """Descriptive stats for a list of floats (missing already removed)."""
    vals = sorted(vals)
    n = len(vals)
    if n == 0:
        return {"n": 0}
    mean = statistics.fmean(vals)
    sd = statistics.stdev(vals) if n > 1 else 0.0
    q1, med, q3 = quantile(vals, .25), quantile(vals, .5), quantile(vals, .75)
    iqr = q3 - q1
    outliers = sum(1 for v in vals if v < q1 - 1.5 * iqr or v > q3 + 1.5 * iqr)
    return {"n": n, "mean": mean, "sd": sd, "sem": sd / math.sqrt(n) if n else 0.0,
            "median": med, "q1": q1, "q3": q3, "iqr": iqr,
            "min": vals[0], "max": vals[-1], "n_outliers_iqr": outliers}


def error_value(desc, kind):
    """Half-width of the error bar for kind in {sd, sem, ci95}."""
    if kind == "sd":
        return desc["sd"]
    if kind == "sem":
        return desc["sem"]
    if kind == "ci95":
        # t_{0.975, n-1} via a Cornish-Fisher style approximation is risky for
        # tiny n; use exact critical values for df<=30, normal beyond.
        df = max(desc["n"] - 1, 1)
        tcrit = T975.get(df, 1.96)
        return tcrit * desc["sem"]
    raise ValueError(f"unknown error kind: {kind}")


T975 = {1:12.706,2:4.303,3:3.182,4:2.776,5:2.571,6:2.447,7:2.365,8:2.306,
        9:2.262,10:2.228,11:2.201,12:2.179,13:2.160,14:2.145,15:2.131,
        16:2.120,17:2.110,18:2.101,19:2.093,20:2.086,21:2.080,22:2.074,
        23:2.069,24:2.064,25:2.060,26:2.056,27:2.052,28:2.048,29:2.045,30:2.042}

ERROR_LABEL = {"sd": "standard deviation (SD)",
               "sem": "standard error of the mean (SEM)",
               "ci95": "95% confidence interval (CI)"}


def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < 1e-300:
        d = 1e-300
    d = 1.0 / d
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-7:
            break
    return h


def betainc(a, b, x):
    """Regularised incomplete beta I_x(a,b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return bt * _betacf(a, b, x) / a
    return 1 - bt * _betacf(b, a, 1 - x) / b


def t_two_sided_p(t, df):
    return betainc(df / 2, 0.5, df / (df + t * t))


def welch_t(a, b):
    """Welch's t-test + Cohen's d. Returns dict or None if not computable."""
    if len(a) < 2 or len(b) < 2:
        return None
    da, db = describe(a), describe(b)
    va, vb = da["sd"] ** 2 / da["n"], db["sd"] ** 2 / db["n"]
    if va + vb == 0:
        return None
    t = (da["mean"] - db["mean"]) / math.sqrt(va + vb)
    df = (va + vb) ** 2 / (va ** 2 / (da["n"] - 1) + vb ** 2 / (db["n"] - 1))
    pooled = math.sqrt(((da["n"] - 1) * da["sd"] ** 2 +
                        (db["n"] - 1) * db["sd"] ** 2) / (da["n"] + db["n"] - 2))
    return {"test": "Welch's two-sample t-test", "t": t, "df": df,
            "p": t_two_sided_p(t, df),
            "cohens_d": (da["mean"] - db["mean"]) / pooled if pooled else None,
            "mean_diff": da["mean"] - db["mean"]}


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    r = sxy / math.sqrt(sxx * syy)
    r = max(min(r, 0.999999), -0.999999)
    t = r * math.sqrt((n - 2) / (1 - r * r))
    # Fisher z 95% CI
    z, se = math.atanh(r), 1 / math.sqrt(n - 3) if n > 3 else None
    ci = [math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se)] if se else None
    slope = sxy / sxx
    return {"r": r, "p": t_two_sided_p(t, n - 2), "n": n, "ci95": ci,
            "slope": slope, "intercept": my - slope * mx}


def fmt_p(p):
    if p is None:
        return "p = n/a"
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.3f}"


def luminance(hexcolor):
    h = hexcolor.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def grayscale_separation(colors):
    """Min pairwise |luminance difference|; <0.08 risks grayscale confusion
    unless shape/line-style coding also differs (this skill always adds it)."""
    lums = [luminance(c) for c in colors]
    diffs = [abs(a - b) for i, a in enumerate(lums) for b in lums[i + 1:]]
    return min(diffs) if diffs else 1.0


def profile_table(cols, rows):
    n = len(rows)
    seen, dup = set(), 0
    for r in rows:
        key = tuple(str(r.get(c)) for c in cols)
        if key in seen:
            dup += 1
        seen.add(key)
    columns = {}
    for c in cols:
        vals = [r.get(c) for r in rows]
        typ = infer_type(vals)
        info = {"type": typ, "unit": unit_of(c),
                "n_missing": sum(1 for v in vals if is_missing(v)),
                "n_unique": len(set(str(v) for v in vals if not is_missing(v)))}
        if typ == "numeric":
            nums = [to_float(v) for v in vals]
            nums = [v for v in nums if v is not None]
            info["stats"] = describe(nums)
            info["n_non_numeric"] = sum(
                1 for v in vals if not is_missing(v) and to_float(v) is None)
        elif typ in ("categorical", "text"):
            info["top_values"] = Counter(
                str(v) for v in vals if not is_missing(v)).most_common(12)
        columns[c] = info
    warnings = []
    if dup:
        warnings.append(f"{dup} exact duplicate row(s) detected; not removed "
                        "automatically - confirm whether they are replicates.")
    for c, info in columns.items():
        if info["n_missing"]:
            warnings.append(f"Column '{c}': {info['n_missing']}/{n} missing.")
        if info["type"] == "categorical" and info["n_unique"] > 12:
            warnings.append(f"Column '{c}' has {info['n_unique']} categories; "
                            "a single panel will be unreadable - facet or aggregate.")
        st = info.get("stats") or {}
        if st.get("n_outliers_iqr"):
            warnings.append(f"Column '{c}': {st['n_outliers_iqr']} IQR outlier(s); "
                            "shown, not deleted, unless the task says otherwise.")
    return {"n_rows": n, "n_columns": len(cols), "columns": columns,
            "n_duplicate_rows": dup, "warnings": warnings}
