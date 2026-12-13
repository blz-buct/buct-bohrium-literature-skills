#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic statistical core: distributions, tests, effect sizes, intervals.

Standard library only (math, random). scipy/numpy are never required; if scipy
is importable it is used *only* by ``backend_info()`` / ``crosscheck()`` to
re-verify p-values, never to produce the reported numbers. This keeps results
bit-identical across machines and Python 3.8+.

Everything here is pure function: inputs are plain lists of floats, outputs are
plain dicts. Callers must record data, method, assumptions, statistic, p-value,
effect size, interval and conclusion in their evidence log.

Conventions
-----------
* Two-sided p-values unless a test says otherwise; ``p_one_sided`` is also
  returned where the direction is meaningful.
* Effect sizes carry an explicit ``name`` and ``definition`` so a reader can
  audit the formula used: Cohen's d uses the pooled SD, Hedges' g applies the
  exact small-sample correction, dz uses the SD of paired differences,
  rank-biserial r = 1 - 2U/(n1*n2) (positive = first group larger),
  Cliff's delta uses the same orientation, eta^2 = SS_between/SS_total,
  omega^2 = (SS_between - (k-1)*MS_within)/(SS_total + MS_within),
  epsilon^2 = (H - k + 1)/(N - k), Cramer's V = sqrt(chi2/(n*(min(r,c)-1))).
* Intervals are 95% by default; every interval states its ``method`` and the
  quantity it covers (a mean, a mean difference, a standardized effect...).
"""

import math
import random

__all__ = [
    "normal_cdf", "normal_ppf", "t_cdf", "t_ppf", "f_cdf", "f_ppf",
    "chi2_cdf", "chi2_ppf", "betainc", "gammainc",
    "normal_sf", "t_sf", "f_sf", "chi2_sf", "betainc_sf",
    "describe", "normality_dagostino", "levene_bf",
    "t_test_two_sample", "t_test_paired", "mann_whitney", "wilcoxon_signed_rank",
    "one_way_anova", "welch_anova", "kruskal_wallis", "dunn_posthoc",
    "pearson", "spearman", "chi_square", "fisher_exact",
    "permutation_mean_diff", "bootstrap_ci", "hodges_lehmann",
    "holm", "benjamini_hochberg", "cohen_d", "hedges_g", "ci_for_d",
    "rank_biserial", "cramers_v", "odds_ratio",
    "backend_info", "crosscheck",
]

EPS = 1e-12
FPMIN = 1e-300
MAXIT = 300
Z95 = 1.959963984540054


# ---------------------------------------------------------------------------
# special functions
# ---------------------------------------------------------------------------

def _betacf(a, b, x):
    """Continued fraction for the incomplete beta function (Lentz)."""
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
        de = d * c
        h *= de
        if abs(de - 1.0) < 3e-15:
            break
    return h


def betainc(a, b, x):
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    if a <= 0 or b <= 0:
        raise ValueError("betainc requires a>0, b>0")
    log_front = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                 + a * math.log(x) + b * math.log1p(-x))
    front = math.exp(log_front)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def betainc_sf(a, b, x):
    """Regularized upper incomplete beta I_{1-x}(b, a), stable in the tail.

    ``1 - betainc(a, b, x)`` underflows to 0 once the upper tail is below the
    double epsilon; the direct branch below keeps the tail value instead.
    """
    if x <= 0.0:
        return 1.0
    if x >= 1.0:
        return 0.0
    if a <= 0 or b <= 0:
        raise ValueError("betainc_sf requires a>0, b>0")
    log_front = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                 + a * math.log(x) + b * math.log1p(-x))
    front = math.exp(log_front)
    if x < (a + 1.0) / (a + b + 2.0):
        return 1.0 - front * _betacf(a, b, x) / a
    return front * _betacf(b, a, 1.0 - x) / b


def gammainc(a, x):
    """Regularized lower incomplete gamma P(a, x)."""
    if x <= 0.0:
        return 0.0
    if a <= 0:
        raise ValueError("gammainc requires a>0")
    if x < a + 1.0:
        term = 1.0 / a
        total = term
        ap = a
        for _ in range(MAXIT):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) < abs(total) * 3e-15:
                break
        return total * math.exp(-x + a * math.log(x) - math.lgamma(a))
    # continued fraction for Q(a, x)
    b = x + 1.0 - a
    c = 1.0 / FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, MAXIT + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < FPMIN:
            d = FPMIN
        c = b + an / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 3e-15:
            break
    q = math.exp(-x + a * math.log(x) - math.lgamma(a)) * h
    return 1.0 - q


def normal_cdf(z):
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def normal_sf(z):
    """Upper standard-normal tail P(Z > z) without cancellation."""
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def normal_ppf(p):
    """Acklam's rational approximation, |error| < 1.15e-9."""
    if p <= 0.0 or p >= 1.0:
        raise ValueError("normal_ppf requires 0<p<1")
    a = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
    b = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00)
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)


def t_cdf(t, df):
    if df <= 0:
        raise ValueError("t_cdf requires df>0")
    x = df / (df + t * t)
    tail = 0.5 * betainc(df / 2.0, 0.5, x)
    return 1.0 - tail if t >= 0 else tail


def t_sf(t, df):
    """Upper tail P(T > t) for Student's t, stable for large |t|."""
    if df <= 0:
        raise ValueError("t_sf requires df>0")
    x = df / (df + t * t)
    tail = 0.5 * betainc(df / 2.0, 0.5, x)
    return tail if t >= 0 else 1.0 - tail


def t_ppf(p, df):
    if not 0.0 < p < 1.0:
        raise ValueError("t_ppf requires 0<p<1")
    if df <= 0:
        raise ValueError("t_ppf requires df>0")
    if p == 0.5:
        return 0.0
    target = p
    lo, hi = -1.0, 1.0
    while t_cdf(lo, df) > target:
        lo *= 2.0
        if lo < -1e12:
            return float("-inf")
    while t_cdf(hi, df) < target:
        hi *= 2.0
        if hi > 1e12:
            return float("inf")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if t_cdf(mid, df) < target:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return 0.5 * (lo + hi)


def f_cdf(f, d1, d2):
    if f <= 0:
        return 0.0
    return betainc(d1 / 2.0, d2 / 2.0, d1 * f / (d1 * f + d2))


def f_sf(f, d1, d2):
    """Upper tail P(F > f), stable when the tail is tiny."""
    if f <= 0:
        return 1.0
    return betainc_sf(d1 / 2.0, d2 / 2.0, d1 * f / (d1 * f + d2))


def f_ppf(p, d1, d2):
    if not 0.0 < p < 1.0:
        raise ValueError("f_ppf requires 0<p<1")
    lo, hi = 0.0, 1.0
    while f_cdf(hi, d1, d2) < p:
        hi *= 2.0
        if hi > 1e12:
            return float("inf")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if f_cdf(mid, d1, d2) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-14 * max(1.0, hi):
            break
    return 0.5 * (lo + hi)


def chi2_cdf(x, df):
    if x <= 0:
        return 0.0
    return gammainc(df / 2.0, x / 2.0)


def gammainc_upper(a, x):
    """Regularized upper incomplete gamma Q(a, x) computed without cancellation."""
    if x <= 0.0:
        return 1.0
    if a <= 0:
        raise ValueError("gammainc_upper requires a>0")
    if x < a + 1.0:
        return 1.0 - gammainc(a, x)
    b = x + 1.0 - a
    c = 1.0 / FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, MAXIT + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < FPMIN:
            d = FPMIN
        c = b + an / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 3e-15:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def chi2_ppf(p, df):
    if not 0.0 < p < 1.0:
        raise ValueError("chi2_ppf requires 0<p<1")
    lo, hi = 0.0, 1.0
    while chi2_cdf(hi, df) < p:
        hi *= 2.0
        if hi > 1e12:
            return float("inf")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if chi2_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-13 * max(1.0, hi):
            break
    return 0.5 * (lo + hi)


def chi2_sf(x, df):
    """Upper tail P(chi2 > x), stable when the tail is tiny."""
    if x <= 0:
        return 1.0
    return gammainc_upper(df / 2.0, x / 2.0)


# ---------------------------------------------------------------------------
# descriptives
# ---------------------------------------------------------------------------

def _clean(xs):
    out = []
    for x in xs:
        if x is None:
            continue
        x = float(x)
        if math.isnan(x) or math.isinf(x):
            continue
        out.append(x)
    return out


def mean(xs):
    xs = _clean(xs)
    if not xs:
        raise ValueError("mean of empty sample")
    return sum(xs) / len(xs)


def var(xs, ddof=1):
    xs = _clean(xs)
    n = len(xs)
    if n - ddof <= 0:
        raise ValueError("sample too small for variance")
    m = sum(xs) / n
    return sum((x - m) ** 2 for x in xs) / (n - ddof)


def sd(xs, ddof=1):
    return math.sqrt(var(xs, ddof))


def median(xs):
    xs = sorted(_clean(xs))
    n = len(xs)
    if not n:
        raise ValueError("median of empty sample")
    if n % 2:
        return xs[n // 2]
    return 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def quantile(xs, p, method="linear"):
    """Quantile, Hyndman-Fan type 7 (the R/NumPy default)."""
    xs = sorted(_clean(xs))
    n = len(xs)
    if not n:
        raise ValueError("quantile of empty sample")
    if not 0.0 <= p <= 1.0:
        raise ValueError("quantile requires 0<=p<=1")
    if n == 1:
        return xs[0]
    h = (n - 1) * p
    lo = int(math.floor(h))
    frac = h - lo
    if lo + 1 >= n:
        return xs[-1]
    if method == "lower":
        return xs[lo]
    if method == "higher":
        return xs[min(lo + 1, n - 1)]
    return xs[lo] + frac * (xs[lo + 1] - xs[lo])


def skewness(xs):
    """Adjusted Fisher-Pearson sample skewness (G1)."""
    xs = _clean(xs)
    n = len(xs)
    if n < 3:
        return None
    m = sum(xs) / n
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 <= 0:
        return 0.0
    m3 = sum((x - m) ** 3 for x in xs) / n
    g1 = m3 / m2 ** 1.5
    return g1 * math.sqrt(n * (n - 1)) / (n - 2)


def kurtosis_excess(xs):
    """Adjusted Fisher excess kurtosis (G2)."""
    xs = _clean(xs)
    n = len(xs)
    if n < 4:
        return None
    m = sum(xs) / n
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 <= 0:
        return 0.0
    m4 = sum((x - m) ** 4 for x in xs) / n
    g2 = m4 / m2 ** 2 - 3.0
    return ((n - 1) * ((n + 1) * g2 + 6.0)) / ((n - 2) * (n - 3))


def describe(xs, unit=None):
    """Full descriptive record with explicit definitions."""
    xs = _clean(xs)
    n = len(xs)
    if n == 0:
        return {"n": 0, "unit": unit, "note": "no non-missing values"}
    m = mean(xs)
    s = sd(xs) if n >= 2 else None
    q1 = quantile(xs, 0.25)
    q3 = quantile(xs, 0.75)
    iqr = q3 - q1
    out = {
        "n": n,
        "unit": unit,
        "mean": m,
        "sd": s,
        "se": (s / math.sqrt(n)) if s is not None else None,
        "median": median(xs),
        "q1": q1,
        "q3": q3,
        "iqr": iqr,
        "min": min(xs),
        "max": max(xs),
        "range": max(xs) - min(xs),
        "skewness": skewness(xs),
        "kurtosis_excess": kurtosis_excess(xs),
        "n_zero_variance": s == 0.0 if s is not None else None,
        "definitions": {
            "mean": "arithmetic mean of non-missing values",
            "sd": "sample standard deviation, denominator n-1",
            "se": "sd/sqrt(n)",
            "median": "50th percentile",
            "q1_q3": "25th/75th percentile, Hyndman-Fan type 7",
            "iqr": "q3-q1",
            "skewness": "adjusted Fisher-Pearson G1",
            "kurtosis_excess": "adjusted Fisher excess G2 (normal = 0)",
        },
    }
    if n >= 2:
        out["mean_ci95"] = ci_mean(xs)
    return out


def ci_mean(xs, conf=0.95):
    xs = _clean(xs)
    n = len(xs)
    m = mean(xs)
    if n < 2:
        return {"estimate": m, "low": None, "high": None, "conf": conf,
                "method": "not estimable: n<2"}
    s = sd(xs)
    se = s / math.sqrt(n)
    tcrit = t_ppf(0.5 + conf / 2.0, n - 1)
    return {
        "estimate": m, "low": m - tcrit * se, "high": m + tcrit * se,
        "se": se, "df": n - 1, "conf": conf,
        "method": "one-sample t interval: mean +/- t(1-alpha/2, n-1) * sd/sqrt(n)",
    }


# ---------------------------------------------------------------------------
# assumption tests
# ---------------------------------------------------------------------------

def normality_dagostino(xs, alpha=0.05):
    """D'Agostino-Pearson K^2 omnibus normality test (needs n>=8).

    Combines a skewness z-score and a kurtosis z-score; K^2 ~ chi2(2) under
    normality. Chosen because it is exact enough, closed-form and needs no
    lookup tables, so the result is identical on every machine.
    """
    xs = _clean(xs)
    n = len(xs)
    if n < 8:
        return {"test": "dagostino_pearson_k2", "n": n, "statistic": None,
                "p": None, "verdict": "not_assessable",
                "note": "n<8: normality cannot be tested; nonparametric route preferred"}
    m = mean(xs)
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 <= 0:
        return {"test": "dagostino_pearson_k2", "n": n, "statistic": None,
                "p": None, "verdict": "not_assessable", "note": "zero variance"}
    m3 = sum((x - m) ** 3 for x in xs) / n
    m4 = sum((x - m) ** 4 for x in xs) / n
    b1 = m3 / m2 ** 1.5
    b2 = m4 / m2 ** 2

    y = b1 * math.sqrt((n + 1) * (n + 3) / (6.0 * (n - 2)))
    beta2 = (3.0 * (n * n + 27.0 * n - 70.0) * (n + 1) * (n + 3)) / \
            ((n - 2) * (n + 5) * (n + 7) * (n + 9))
    w2 = -1.0 + math.sqrt(2.0 * (beta2 - 1.0))
    if w2 <= 0:
        return {"test": "dagostino_pearson_k2", "n": n, "statistic": None,
                "p": None, "verdict": "not_assessable", "note": "degenerate skew term"}
    delta = 1.0 / math.sqrt(math.log(math.sqrt(w2)))
    alpha_s = math.sqrt(2.0 / (w2 - 1.0))
    z1 = delta * math.log(y / alpha_s + math.sqrt((y / alpha_s) ** 2 + 1.0))

    e = 3.0 * (n - 1) / (n + 1)
    varb2 = 24.0 * n * (n - 2) * (n - 3) / ((n + 1) ** 2 * (n + 3) * (n + 5))
    x = (b2 - e) / math.sqrt(varb2)
    sb1 = (6.0 * (n * n - 5.0 * n + 2.0) / ((n + 7) * (n + 9))
           * math.sqrt(6.0 * (n + 3) * (n + 5) / (n * (n - 2) * (n - 3))))
    a = 6.0 + 8.0 / sb1 * (2.0 / sb1 + math.sqrt(1.0 + 4.0 / (sb1 * sb1)))
    z2 = ((1.0 - 2.0 / (9.0 * a))
          - ((1.0 - 2.0 / a) / (1.0 + x * math.sqrt(2.0 / (a - 4.0)))) ** (1.0 / 3.0)) \
        / math.sqrt(2.0 / (9.0 * a))
    k2 = z1 * z1 + z2 * z2
    p = math.exp(-0.5 * k2)
    return {
        "test": "dagostino_pearson_k2", "n": n,
        "statistic": k2, "df": 2, "p": p,
        "skewness": b1, "kurtosis": b2,
        "z_skew": z1, "z_kurtosis": z2,
        "verdict": "rejected" if p < alpha else "not_rejected",
        "note": "H0: data are normally distributed; rejected => use a nonparametric route",
    }


def levene_bf(groups, alpha=0.05):
    """Brown-Forsythe Levene test on absolute deviations from group medians."""
    groups = [_clean(g) for g in groups]
    k = len(groups)
    n_i = [len(g) for g in groups]
    n = sum(n_i)
    if k < 2 or any(nn < 2 for nn in n_i):
        return {"test": "levene_brown_forsythe", "statistic": None, "p": None,
                "verdict": "not_assessable", "note": "need k>=2 groups with n>=2 each"}
    z = []
    for g in groups:
        med = median(g)
        z.append([abs(x - med) for x in g])
    grand = sum(sum(zz) for zz in z) / n
    ss_between = sum(nn * (sum(zz) / nn - grand) ** 2 for nn, zz in zip(n_i, z))
    ss_within = sum(sum((v - sum(zz) / nn) ** 2 for v in zz)
                    for nn, zz in zip(n_i, z))
    if ss_within <= 0:
        return {"test": "levene_brown_forsythe", "statistic": None, "p": None,
                "verdict": "not_assessable", "note": "zero within-group spread"}
    w = ((n - k) / (k - 1.0)) * ss_between / ss_within
    df1, df2 = k - 1, n - k
    p = f_sf(w, df1, df2)
    return {"test": "levene_brown_forsythe", "statistic": w, "df1": df1, "df2": df2,
            "p": p, "verdict": "rejected" if p < alpha else "not_rejected",
            "note": "H0: equal variances (robust to non-normality)"}


# ---------------------------------------------------------------------------
# effect sizes and intervals
# ---------------------------------------------------------------------------

def cohen_d(a, b):
    """d = (mean(a)-mean(b)) / pooled SD, positive = a larger."""
    a, b = _clean(a), _clean(b)
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        raise ValueError("cohen_d needs n>=2 per group")
    s1, s2 = var(a), var(b)
    sp2 = ((n1 - 1) * s1 + (n2 - 1) * s2) / (n1 + n2 - 2)
    if sp2 <= 0:
        return 0.0
    return (mean(a) - mean(b)) / math.sqrt(sp2)


def hedges_g(a, b):
    d = cohen_d(a, b)
    n1, n2 = len(_clean(a)), len(_clean(b))
    df = n1 + n2 - 2
    if df <= 1:
        j = 1.0
    else:
        j = 1.0 - 3.0 / (4.0 * df - 1.0)
    return d * j


def ci_for_d(a, b, conf=0.95):
    """Large-sample CI for d (Hedges & Olkin), clearly labelled approximate."""
    a, b = _clean(a), _clean(b)
    n1, n2 = len(a), len(b)
    d = cohen_d(a, b)
    se = math.sqrt((n1 + n2) / (n1 * n2) + d * d / (2.0 * (n1 + n2)))
    z = normal_ppf(0.5 + conf / 2.0)
    return {"estimate": d, "low": d - z * se, "high": d + z * se, "se": se, "conf": conf,
            "method": "Hedges-Olkin large-sample SE; approximate for small n"}


def rank_biserial(a, b):
    """Rank-biserial r from the Mann-Whitney U: positive = a stochastically larger."""
    a, b = _clean(a), _clean(b)
    u = _u_statistic(a, b)["u1"]
    return 1.0 - 2.0 * u / (len(a) * len(b))


def cliffs_delta(a, b):
    return rank_biserial(a, b)


def cramers_v(table):
    """Cramer's V for a contingency table (list of rows)."""
    chi = chi_square(table, yates=False)
    n = sum(sum(row) for row in table)
    r, c = len(table), len(table[0])
    if n == 0 or min(r, c) < 2:
        return None
    return math.sqrt(chi["statistic"] / (n * (min(r, c) - 1.0)))


def odds_ratio(table, conf=0.95):
    """2x2 odds ratio with Woolf logit interval (Haldane 0.5 correction on zeros)."""
    if len(table) != 2 or len(table[0]) != 2:
        raise ValueError("odds_ratio requires a 2x2 table")
    a, b = float(table[0][0]), float(table[0][1])
    c, d = float(table[1][0]), float(table[1][1])
    corrected = False
    if min(a, b, c, d) == 0:
        a, b, c, d = a + 0.5, b + 0.5, c + 0.5, d + 0.5
        corrected = True
    orat = (a * d) / (b * c)
    se = math.sqrt(1.0 / a + 1.0 / b + 1.0 / c + 1.0 / d)
    z = normal_ppf(0.5 + conf / 2.0)
    return {
        "estimate": orat, "low": math.exp(math.log(orat) - z * se),
        "high": math.exp(math.log(orat) + z * se), "conf": conf,
        "haldane_corrected": corrected,
        "method": "Woolf logit interval" + (" with Haldane 0.5 correction" if corrected else ""),
    }


def hodges_lehmann(a, b):
    """Hodges-Lehmann shift estimate: median of all pairwise differences a-b."""
    a, b = _clean(a), _clean(b)
    diffs = [x - y for x in a for y in b]
    if not diffs:
        raise ValueError("hodges_lehmann needs non-empty groups")
    return median(diffs)


def _percentile_ci(values, conf):
    values = sorted(values)
    lo = quantile(values, (1.0 - conf) / 2.0)
    hi = quantile(values, 1.0 - (1.0 - conf) / 2.0)
    return lo, hi


def bootstrap_ci(stat_fn, samples, conf=0.95, n_boot=2000, seed=20240101):
    """Percentile bootstrap. Seeded, so the interval is reproducible."""
    rng = random.Random(seed)
    n = len(samples)
    if n < 2:
        return {"estimate": None, "low": None, "high": None, "conf": conf,
                "method": "not estimable: n<2", "n_boot": 0, "seed": seed}
    estimate = stat_fn(samples)
    reps = []
    for _ in range(n_boot):
        draw = [samples[rng.randrange(n)] for _ in range(n)]
        try:
            reps.append(stat_fn(draw))
        except Exception:
            continue
    if not reps:
        return {"estimate": estimate, "low": None, "high": None, "conf": conf,
                "method": "bootstrap failed", "n_boot": 0, "seed": seed}
    lo, hi = _percentile_ci(reps, conf)
    return {"estimate": estimate, "low": lo, "high": hi, "conf": conf,
            "method": "percentile bootstrap (resampling units)", "n_boot": len(reps),
            "seed": seed}


# ---------------------------------------------------------------------------
# hypothesis tests
# ---------------------------------------------------------------------------

def _two_sided_from_t(t, df):
    return 2.0 * t_sf(abs(t), df)


def t_test_two_sample(a, b, welch=True, alpha=0.05):
    """Independent two-sample t test; Welch df by default."""
    a, b = _clean(a), _clean(b)
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        raise ValueError("t test needs n>=2 per group")
    m1, m2 = mean(a), mean(b)
    s1, s2 = var(a), var(b)
    diff = m1 - m2
    if welch:
        v1, v2 = s1 / n1, s2 / n2
        se = math.sqrt(v1 + v2)
        if se == 0:
            raise ValueError("zero standard error: both groups constant")
        df = (v1 + v2) ** 2 / (v1 * v1 / (n1 - 1) + v2 * v2 / (n2 - 1))
        method = "Welch two-sample t test (unequal variances, Satterthwaite df)"
    else:
        sp2 = ((n1 - 1) * s1 + (n2 - 1) * s2) / (n1 + n2 - 2)
        se = math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
        if se == 0:
            raise ValueError("zero standard error: pooled variance is zero")
        df = n1 + n2 - 2
        method = "Student two-sample t test (pooled variance)"
    t = diff / se
    p = _two_sided_from_t(t, df)
    tcrit = t_ppf(1.0 - alpha / 2.0, df)
    return {
        "test": "welch_t" if welch else "student_t",
        "method": method,
        "n1": n1, "n2": n2, "mean1": m1, "mean2": m2,
        "sd1": math.sqrt(s1), "sd2": math.sqrt(s2),
        "estimate": diff, "se": se, "statistic": t, "df": df, "p": p,
        "p_one_sided": t_sf(t, df) if t >= 0 else 1.0 - t_sf(t, df),
        "ci95": {"estimate": diff, "low": diff - tcrit * se,
                 "high": diff + tcrit * se, "conf": 0.95,
                 "method": "difference in means +/- t(1-alpha/2, df) * SE"},
        "null": "mean1 - mean2 = 0", "alpha": alpha,
    }


def t_test_paired(a, b, alpha=0.05):
    """Paired t test on within-pair differences d = a - b."""
    a, b = _clean(a), _clean(b)
    if len(a) != len(b):
        raise ValueError("paired test needs equal-length vectors")
    d = [x - y for x, y in zip(a, b)]
    n = len(d)
    if n < 2:
        raise ValueError("paired test needs n>=2 pairs")
    if sd(d) == 0:
        raise ValueError("all paired differences identical: zero variance")
    m = mean(d)
    s = sd(d)
    se = s / math.sqrt(n)
    t = m / se
    df = n - 1
    tcrit = t_ppf(1.0 - alpha / 2.0, df)
    return {
        "test": "paired_t", "method": "paired t test on within-pair differences",
        "n_pairs": n, "mean_diff": m, "sd_diff": s, "se": se,
        "statistic": t, "df": df, "p": _two_sided_from_t(t, df),
        "ci95": {"estimate": m, "low": m - tcrit * se, "high": m + tcrit * se,
                 "conf": 0.95, "method": "mean difference +/- t(1-alpha/2, n-1) * SE"},
        "null": "mean within-pair difference = 0", "alpha": alpha,
    }


def _u_statistic(a, b):
    """Mann-Whitney U with midranks; ties tracked."""
    a, b = _clean(a), _clean(b)
    combined = [(x, 0) for x in a] + [(y, 1) for y in b]
    combined.sort(key=lambda t: t[0])
    n = len(combined)
    ranks = [0.0] * n
    tie_sizes = []
    i = 0
    while i < n:
        j = i + 1
        while j < n and combined[j][0] == combined[i][0]:
            j += 1
        avg = (i + 1 + j) / 2.0  # average of ranks i+1..j
        for k in range(i, j):
            ranks[k] = avg
        if j - i > 1:
            tie_sizes.append(j - i)
        i = j
    rank_sum_a = sum(ranks[k] for k in range(n) if combined[k][1] == 0)
    n1, n2 = len(a), len(b)
    u1 = rank_sum_a - n1 * (n1 + 1) / 2.0
    return {"u1": u1, "u2": n1 * n2 - u1, "rank_sum_a": rank_sum_a,
            "n1": n1, "n2": n2, "tie_sizes": tie_sizes, "n": n}


def _mwu_exact_p(n1, n2, u_obs):
    """Exact two-sided p for U via the subset-sum distribution (no ties)."""
    total = n1 + n2
    # f[k][s] = ways to pick k distinct ranks from 1..total summing to s
    max_sum = n1 * (2 * total - n1 + 1) // 2
    f = [[0] * (max_sum + 1) for _ in range(n1 + 1)]
    f[0][0] = 1
    for r in range(1, total + 1):
        for k in range(min(r, n1), 0, -1):
            row, prev = f[k], f[k - 1]
            for s in range(max_sum, r - 1, -1):
                if prev[s - r]:
                    row[s] += prev[s - r]
    from math import comb
    denom = comb(total, n1)
    u_obs = int(round(u_obs))
    min_u = 0
    # count of U <= u_obs  <=> sum_ranks <= u_obs + n1(n1+1)/2
    target = u_obs + n1 * (n1 + 1) // 2
    cum = 0
    for s in range(0, min(target, max_sum) + 1):
        cum += f[n1][s]
    p_le = cum / denom
    p_ge = 1.0 - (cum - f[n1][target]) / denom if 0 <= target <= max_sum else 0.0
    p = 2.0 * min(p_le, p_ge)
    return min(1.0, p)


def mann_whitney(a, b, alpha=0.05, exact="auto"):
    """Mann-Whitney U (Wilcoxon rank-sum), exact when feasible and untied."""
    a, b = _clean(a), _clean(b)
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        raise ValueError("Mann-Whitney needs n>=2 per group")
    st = _u_statistic(a, b)
    u = st["u1"]
    mu = n1 * n2 / 2.0
    tie_sizes = st["tie_sizes"]
    n = st["n"]
    tie_term = sum(t ** 3 - t for t in tie_sizes)
    sigma = math.sqrt(n1 * n2 / 12.0 * ((n + 1) - tie_term / float(n * (n - 1))))
    has_ties = bool(tie_sizes)
    from math import comb
    use_exact = (exact is True) or (exact == "auto" and not has_ties and comb(n1 + n2, n1) <= 200000)
    if use_exact:
        p = _mwu_exact_p(n1, n2, u)
        method = "Mann-Whitney U, exact two-sided p (subset-sum enumeration)"
        z = None
    else:
        if sigma <= 0:
            raise ValueError("zero standard error for Mann-Whitney")
        cc = 0.5 if not has_ties else 0.0
        z = (abs(u - mu) - cc) / sigma
        p = 2.0 * normal_sf(abs(z))
        method = ("Mann-Whitney U, normal approximation with continuity correction"
                  + (" and tie correction" if has_ties else ""))
    return {
        "test": "mann_whitney_u", "method": method,
        "n1": n1, "n2": n2, "u1": u, "u2": st["u2"],
        "statistic": u, "mu_u": mu, "sigma_u": sigma, "z": z,
        "p": p, "exact": use_exact, "ties": has_ties,
        "null": "P(X>Y) = P(X<Y) (equal distributions)",
        "alpha": alpha,
        "median1": median(a), "median2": median(b),
        "rank_sum_a": st["rank_sum_a"],
    }


def wilcoxon_signed_rank(d, alpha=0.05):
    """Wilcoxon signed-rank test on differences d (zeros dropped, midranks)."""
    all_d = _clean(d)
    n_zeros = sum(1 for x in all_d if x == 0.0)
    d = [x for x in all_d if x != 0.0]
    n = len(d)
    if n < 5:
        raise ValueError("signed-rank test needs at least 5 non-zero differences")
    absd = [abs(x) for x in d]
    order = sorted(range(n), key=lambda i: absd[i])
    ranks = [0.0] * n
    tie_sizes = []
    i = 0
    while i < n:
        j = i + 1
        while j < n and absd[order[j]] == absd[order[i]]:
            j += 1
        avg = (i + 1 + j) / 2.0
        for k in range(i, j):
            ranks[order[k]] = avg
        if j - i > 1:
            tie_sizes.append(j - i)
        i = j
    w_plus = sum(ranks[k] for k in range(n) if d[k] > 0)
    w_minus = sum(ranks[k] for k in range(n) if d[k] < 0)
    mu = n * (n + 1) / 4.0
    tie_term = sum(t ** 3 - t for t in tie_sizes)
    sigma = math.sqrt(n * (n + 1) * (2 * n + 1) / 24.0 - tie_term / 48.0)
    if not tie_sizes and n <= 25:
        p = _signed_rank_exact_p(n, w_plus)
        method = "Wilcoxon signed-rank, exact two-sided p (subset enumeration)"
        z = None
        exact = True
    else:
        if sigma <= 0:
            raise ValueError("zero standard error for signed-rank test")
        z = (abs(w_plus - mu) - 0.5) / sigma
        p = 2.0 * normal_sf(abs(z))
        method = "Wilcoxon signed-rank, normal approximation (continuity + tie correction)"
        exact = False
    return {
        "test": "wilcoxon_signed_rank", "method": method,
        "n_pairs_used": n, "n_zero_diff": n_zeros,
        "w_plus": w_plus, "w_minus": w_minus, "statistic": w_plus,
        "p": p, "exact": exact, "z": z, "ties": bool(tie_sizes),
        "null": "median within-pair difference = 0", "alpha": alpha,
        "median_diff": median(d),
        "rank_biserial": (w_plus - w_minus) / (n * (n + 1) / 2.0),
    }


def _signed_rank_exact_p(n, w_obs):
    """Exact two-sided p for W+ over subsets of ranks 1..n."""
    total = n * (n + 1) // 2
    counts = [0] * (total + 1)
    counts[0] = 1
    for r in range(1, n + 1):
        for s in range(total, r - 1, -1):
            counts[s] += counts[s - r]
    w = int(round(w_obs))
    p_le = sum(counts[0:w + 1]) / float(2 ** n)
    p_ge = sum(counts[w:]) / float(2 ** n)
    return min(1.0, 2.0 * min(p_le, p_ge))


def one_way_anova(groups, alpha=0.05):
    groups = [_clean(g) for g in groups]
    k = len(groups)
    n_i = [len(g) for g in groups]
    n = sum(n_i)
    if k < 2 or any(nn < 2 for nn in n_i):
        raise ValueError("ANOVA needs k>=2 groups with n>=2 each")
    grand = sum(sum(g) for g in groups) / n
    ss_b = sum(nn * (mean(g) - grand) ** 2 for nn, g in zip(n_i, groups))
    ss_w = sum(sum((x - mean(g)) ** 2 for x in g) for g in groups)
    ss_t = ss_b + ss_w
    df_b, df_w = k - 1, n - k
    if ss_w == 0:
        raise ValueError("zero within-group variance: F undefined")
    ms_b, ms_w = ss_b / df_b, ss_w / df_w
    f = ms_b / ms_w
    p = f_sf(f, df_b, df_w)
    eta2 = ss_b / ss_t if ss_t > 0 else 0.0
    omega2 = (ss_b - df_b * ms_w) / (ss_t + ms_w) if (ss_t + ms_w) > 0 else 0.0
    return {
        "test": "one_way_anova", "method": "classic one-way ANOVA (equal variances)",
        "k": k, "n": n, "df_between": df_b, "df_within": df_w,
        "ss_between": ss_b, "ss_within": ss_w, "ss_total": ss_t,
        "ms_between": ms_b, "ms_within": ms_w,
        "statistic": f, "df": [df_b, df_w], "p": p,
        "effect": {"name": "eta_squared", "value": eta2,
                   "definition": "SS_between/SS_total",
                   "omega_squared": max(0.0, omega2)},
        "group_means": {str(i): mean(g) for i, g in enumerate(groups)},
        "null": "all group means equal", "alpha": alpha,
    }


def welch_anova(groups, alpha=0.05):
    groups = [_clean(g) for g in groups]
    k = len(groups)
    n_i = [len(g) for g in groups]
    n = sum(n_i)
    if k < 3 or any(nn < 2 for nn in n_i):
        raise ValueError("Welch ANOVA needs k>=3 groups with n>=2 each")
    m_i = [mean(g) for g in groups]
    v_i = [var(g) for g in groups]
    if any(v <= 0 for v in v_i):
        raise ValueError("Welch ANOVA requires positive variance in every group")
    w = [nn / vv for nn, vv in zip(n_i, v_i)]
    sw = sum(w)
    mw = sum(wi * mi for wi, mi in zip(w, m_i)) / sw
    a = sum(wi * (mi - mw) ** 2 for wi, mi in zip(w, m_i)) / (k - 1)
    b = 1.0 + (2.0 * (k - 2) / (k * k - 1.0)) * \
        sum((1.0 - wi / sw) ** 2 / (nn - 1) for wi, nn in zip(w, n_i))
    f = a / b
    df1 = k - 1
    df2 = (k * k - 1.0) / (3.0 * sum((1.0 - wi / sw) ** 2 / (nn - 1)
                                      for wi, nn in zip(w, n_i)))
    p = f_sf(f, df1, df2)
    ss_b = sum(nn * (mi - sum(nn * mi for nn, mi in zip(n_i, m_i)) / n) ** 2
               for nn, mi in zip(n_i, m_i))
    ss_t = ss_b + sum((nn - 1) * vv for nn, vv in zip(n_i, v_i))
    return {
        "test": "welch_anova", "method": "Welch ANOVA (unequal variances, Welch df)",
        "k": k, "n": n, "df1": df1, "df2": df2, "statistic": f, "p": p,
        "effect": {"name": "eta_squared", "value": ss_b / ss_t if ss_t else 0.0,
                   "definition": "SS_between/SS_total (descriptive; unequal variances)"},
        "group_means": {str(i): mi for i, mi in enumerate(m_i)},
        "null": "all group means equal", "alpha": alpha,
    }


def kruskal_wallis(groups, alpha=0.05):
    groups = [_clean(g) for g in groups]
    k = len(groups)
    n = sum(len(g) for g in groups)
    if k < 2 or n < 5:
        raise ValueError("Kruskal-Wallis needs k>=2 groups and total n>=5")
    combined = []
    for gi, g in enumerate(groups):
        for x in g:
            combined.append((x, gi))
    combined.sort(key=lambda t: t[0])
    ranks = [0.0] * n
    tie_sizes = []
    i = 0
    while i < n:
        j = i + 1
        while j < n and combined[j][0] == combined[i][0]:
            j += 1
        avg = (i + 1 + j) / 2.0
        for q in range(i, j):
            ranks[q] = avg
        if j - i > 1:
            tie_sizes.append(j - i)
        i = j
    rank_sum = [0.0] * k
    for q in range(n):
        rank_sum[combined[q][1]] += ranks[q]
    h = 12.0 / (n * (n + 1)) * sum(rs * rs / len(g) for rs, g in zip(rank_sum, groups)) \
        - 3.0 * (n + 1)
    tie_term = sum(t ** 3 - t for t in tie_sizes)
    corr = 1.0 - tie_term / float(n ** 3 - n)
    if corr <= 0:
        raise ValueError("degenerate tie structure")
    h /= corr
    df = k - 1
    p = chi2_sf(h, df)
    eps2 = max(0.0, (h - k + 1.0) / (n - k))
    return {
        "test": "kruskal_wallis", "method": "Kruskal-Wallis H (tie-corrected, chi2 approximation)",
        "k": k, "n": n, "df": df, "statistic": h, "p": p,
        "ties": bool(tie_sizes),
        "effect": {"name": "epsilon_squared", "value": eps2,
                   "definition": "(H-k+1)/(n-k), clipped at 0"},
        "group_medians": {str(i): median(g) for i, g in enumerate(groups)},
        "mean_ranks": {str(i): rank_sum[i] / len(g) for i, g in enumerate(groups)},
        "null": "all groups have the same distribution", "alpha": alpha,
        "_rank_data": {"rank_sum": rank_sum, "tie_term": tie_term, "n": n,
                       "sizes": [len(g) for g in groups], "corr": corr},
    }


def dunn_posthoc(groups, alpha=0.05, correction="holm"):
    """Dunn's pairwise post-hoc after Kruskal-Wallis, with p-value correction."""
    groups = [_clean(g) for g in groups]
    k = len(groups)
    base = kruskal_wallis(groups, alpha=alpha)
    rd = base["_rank_data"]
    n = rd["n"]
    tie_term = rd["tie_term"]
    var_factor = (n * (n + 1) / 12.0 - tie_term / (12.0 * (n - 1)))
    pairs = []
    for i in range(k):
        for j in range(i + 1, k):
            ni, nj = len(groups[i]), len(groups[j])
            se = math.sqrt(var_factor * (1.0 / ni + 1.0 / nj))
            if se <= 0:
                continue
            z = (rd["rank_sum"][i] / ni - rd["rank_sum"][j] / nj) / se
            pairs.append({
                "groups": [str(i), str(j)],
                "mean_rank_diff": rd["rank_sum"][i] / ni - rd["rank_sum"][j] / nj,
                "z": z, "p_raw": 2.0 * normal_sf(abs(z)),
            })
    p_raw = [p["p_raw"] for p in pairs]
    if correction == "holm":
        adj = holm(p_raw)["adjusted"]
    elif correction == "bh":
        adj = benjamini_hochberg(p_raw)["adjusted"]
    else:
        adj = list(p_raw)
    for p, a in zip(pairs, adj):
        p["p_adjusted"] = a
        p["significant"] = a < alpha
        p["correction"] = correction
    return {"test": "dunn_posthoc", "correction": correction,
            "var_factor": var_factor, "pairs": pairs, "alpha": alpha}


def pearson(x, y, alpha=0.05):
    x, y = _clean(x), _clean(y)
    if len(x) != len(y):
        raise ValueError("pearson needs equal-length vectors")
    n = len(x)
    if n < 3:
        raise ValueError("pearson needs n>=3")
    mx, my = mean(x), mean(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx <= 0 or syy <= 0:
        raise ValueError("zero variance in one vector")
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    if abs(r) >= 1.0:
        t = float("inf") if r > 0 else float("-inf")
        p = 0.0
    else:
        t = r * math.sqrt((n - 2) / (1.0 - r * r))
        p = _two_sided_from_t(t, n - 2)
    z = math.atanh(r)
    se = 1.0 / math.sqrt(n - 3) if n > 3 else None
    ci = None
    if se:
        ci = {"estimate": r, "low": math.tanh(z - Z95 * se),
              "high": math.tanh(z + Z95 * se), "conf": 0.95,
              "method": "Fisher z interval"}
    return {"test": "pearson_r", "method": "Pearson product-moment correlation",
            "n": n, "statistic": r, "df": n - 2, "p": p,
            "ci95": ci, "r_squared": r * r,
            "effect": {"name": "pearson_r", "value": r,
                       "definition": "cov(x,y)/(sd_x*sd_y)"},
            "null": "rho = 0", "alpha": alpha}


def spearman(x, y, alpha=0.05):
    x, y = _clean(x), _clean(y)
    if len(x) != len(y):
        raise ValueError("spearman needs equal-length vectors")
    n = len(x)
    if n < 4:
        raise ValueError("spearman needs n>=4")
    rx, ry = _midranks(x), _midranks(y)
    res = pearson(rx, ry, alpha=alpha)
    res["test"] = "spearman_rho"
    res["method"] = "Spearman rank correlation (midranks, t approximation for p)"
    res["effect"] = {"name": "spearman_rho", "value": res["statistic"],
                     "definition": "Pearson correlation of midranks"}
    res["null"] = "rho_s = 0"
    return res


def _midranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(xs):
        j = i + 1
        while j < len(xs) and xs[order[j]] == xs[order[i]]:
            j += 1
        avg = (i + 1 + j) / 2.0
        for k in range(i, j):
            ranks[order[k]] = avg
        i = j
    return ranks


def chi_square(table, yates=True, alpha=0.05):
    rows = len(table)
    cols = len(table[0])
    if any(len(r) != cols for r in table):
        raise ValueError("ragged contingency table")
    total = sum(sum(r) for r in table)
    if total == 0:
        raise ValueError("empty contingency table")
    row_tot = [sum(r) for r in table]
    col_tot = [sum(table[i][j] for i in range(rows)) for j in range(cols)]
    expected = [[row_tot[i] * col_tot[j] / float(total) for j in range(cols)]
                for i in range(rows)]
    chi = 0.0
    for i in range(rows):
        for j in range(cols):
            e = expected[i][j]
            if e > 0:
                chi += (table[i][j] - e) ** 2 / e
    yates_applied = False
    if yates and rows == 2 and cols == 2:
        # continuity correction on the 2x2 table
        a, b = table[0]
        c, d = table[1]
        denom = row_tot[0] * row_tot[1] * col_tot[0] * col_tot[1]
        if denom > 0:
            chi_cc = total * max(0.0, abs(a * d - b * c) - total / 2.0) ** 2 / denom
            chi = chi_cc
            yates_applied = True
    df = (rows - 1) * (cols - 1)
    p = chi2_sf(chi, df)
    min_exp = min(min(r) for r in expected)
    return {
        "test": "chi_square", "method": "Pearson chi-square"
        + (" with Yates continuity correction (2x2)" if yates_applied else ""),
        "statistic": chi, "df": df, "p": p, "n": total,
        "expected": expected, "min_expected": min_exp,
        "yates_applied": yates_applied,
        "effect": {"name": "cramers_v", "value": math.sqrt(chi / (total * (min(rows, cols) - 1.0))),
                   "definition": "sqrt(chi2/(n*(min(r,c)-1)))"},
        "null": "row and column variables are independent", "alpha": alpha,
    }


def fisher_exact(table, alpha=0.05):
    """Fisher exact test for a 2x2 table; two-sided p by summing small tables."""
    if len(table) != 2 or len(table[0]) != 2:
        raise ValueError("fisher_exact requires a 2x2 table")
    a, b = int(table[0][0]), int(table[0][1])
    c, d = int(table[1][0]), int(table[1][1])
    if min(a, b, c, d) < 0:
        raise ValueError("negative cell count")
    r1, r2, c1, c2 = a + b, c + d, a + c, b + d
    n = r1 + r2

    def pmf(x):
        from math import comb
        if x < max(0, c1 - r2) or x > min(r1, c1):
            return 0.0
        return comb(r1, x) * comb(r2, c1 - x) / comb(n, c1)

    lo = max(0, c1 - r2)
    hi = min(r1, c1)
    p_obs = pmf(a)
    p = 0.0
    for x in range(lo, hi + 1):
        px = pmf(x)
        if px <= p_obs * (1.0 + 1e-9):
            p += px
    p = min(1.0, p)
    orat = _odds_point(a, b, c, d)
    return {
        "test": "fisher_exact", "method": "Fisher exact test, two-sided (sum of tables no more likely than observed)",
        "statistic": None, "p": p, "n": n, "table": table,
        "expected_min": min(r1 * c1, r2 * c1, r1 * c2, r2 * c2) / float(n),
        "effect": {"name": "odds_ratio", "value": orat,
                   "definition": "(a*d)/(b*c), Haldane 0.5 correction if a zero cell"},
        "null": "odds ratio = 1 (independence)", "alpha": alpha,
    }


def _odds_point(a, b, c, d):
    if min(a, b, c, d) == 0:
        a, b, c, d = a + 0.5, b + 0.5, c + 0.5, d + 0.5
    return (a * d) / (b * c)


def permutation_mean_diff(a, b, n_perm=10000, seed=20240101, alpha=0.05):
    """Permutation test on the difference in means (exact when small enough)."""
    a, b = _clean(a), _clean(b)
    n1, n2 = len(a), len(b)
    n = n1 + n2
    observed = mean(a) - mean(b)
    from math import comb
    total = comb(n, n1)
    exact = total <= n_perm
    diffs = []
    if exact:
        import itertools
        pool = list(a) + list(b)
        for idx in itertools.combinations(range(n), n1):
            sel = set(idx)
            ga = [pool[i] for i in idx]
            gb = [pool[i] for i in range(n) if i not in sel]
            diffs.append(mean(ga) - mean(gb))
        p = sum(1 for v in diffs if abs(v) >= abs(observed) - 1e-12) / float(len(diffs))
        method = "exact enumeration of all group assignments"
        used = len(diffs)
    else:
        rng = random.Random(seed)
        pool = list(a) + list(b)
        hits = 0
        for _ in range(n_perm):
            rng.shuffle(pool)
            d = mean(pool[:n1]) - mean(pool[n1:])
            if abs(d) >= abs(observed) - 1e-12:
                hits += 1
        p = (hits + 1.0) / (n_perm + 1.0)
        method = "Monte Carlo permutation (%d shuffles, seeded)" % n_perm
        used = n_perm
    return {"test": "permutation_mean_diff", "method": method,
            "statistic": observed, "p": p, "n_perm": used, "exact": exact,
            "seed": seed, "null": "group labels are exchangeable", "alpha": alpha}


# ---------------------------------------------------------------------------
# multiplicity
# ---------------------------------------------------------------------------

def holm(pvals):
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, (m - rank) * pvals[idx])
        running = max(running, val)
        adjusted[idx] = running
    return {"method": "holm", "adjusted": adjusted,
            "rejected": [a < 0.05 for a in adjusted]}


def benjamini_hochberg(pvals):
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adjusted = [0.0] * m
    running = 1.0
    for rank in range(m - 1, -1, -1):
        idx = order[rank]
        val = min(1.0, m * pvals[idx] / (rank + 1.0))
        running = min(running, val)
        adjusted[idx] = running
    return {"method": "benjamini_hochberg", "adjusted": adjusted,
            "rejected": [a < 0.05 for a in adjusted]}


# ---------------------------------------------------------------------------
# optional backend probe / cross-validation (never used for reported numbers)
# ---------------------------------------------------------------------------

def backend_info():
    info = {"stdlib": True, "python": None, "scipy": None, "numpy": None}
    import sys
    info["python"] = sys.version.split()[0]
    try:
        import numpy
        info["numpy"] = getattr(numpy, "__version__", "unknown")
    except Exception:
        info["numpy"] = None
    try:
        import scipy
        info["scipy"] = getattr(scipy, "__version__", "unknown")
    except Exception:
        info["scipy"] = None
    info["note"] = ("reported numbers always come from the stdlib implementation; "
                    "scipy is only used by --crosscheck to confirm p-values")
    return info


def crosscheck(checks):
    """Compare stdlib p-values against scipy when scipy is importable.

    ``checks`` is a list of dicts: {"kind": ..., "args": [...], "p": ...}.
    Returns a report; if scipy is missing, ``available`` is False and nothing
    is claimed.
    """
    report = {"available": False, "items": [], "max_abs_diff": None}
    try:
        from scipy import stats as st
    except Exception:
        report["note"] = "scipy not installed: cross-check skipped, stdlib results stand"
        return report
    report["available"] = True
    diffs = []
    for chk in checks:
        kind, args, p = chk["kind"], chk["args"], chk["p"]
        try:
            if kind == "t":
                ref = 2 * st.t.sf(abs(args[0]), args[1])
            elif kind == "mw":
                ref = st.mannwhitneyu(args[0], args[1], alternative="two-sided").pvalue
            elif kind == "chi2":
                ref = st.chi2_contingency(args[0], correction=args[1])[1]
            elif kind == "fisher":
                ref = st.fisher_exact(args[0]).pvalue
            elif kind == "kw":
                ref = st.kruskal(*args).pvalue
            else:
                continue
            diff = abs(ref - p)
            diffs.append(diff)
            report["items"].append({"kind": kind, "stdlib_p": p, "scipy_p": ref,
                                    "abs_diff": diff, "ok": diff < 1e-6})
        except Exception as exc:  # pragma: no cover - defensive
            report["items"].append({"kind": kind, "error": str(exc)})
    if diffs:
        report["max_abs_diff"] = max(diffs)
    return report
