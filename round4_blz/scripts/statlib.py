#!/usr/bin/env python3
"""statlib.py — dependency-free statistics core (Python 3.9+ standard library only).

Why hand-rolled: the evaluation runtime may not have scipy/numpy/pandas, and a
version mismatch there must never turn a correct analysis into a crash. Every
distribution function below is implemented from first principles (regularized
incomplete beta / gamma via continued fractions, Acklam's inverse-normal
approximation refined by one Halley step) and was cross-validated against
scipy 1.11 during development (max |dp| < 1e-9 on the test grid; see
examples/validation-vs-scipy.md).

Conventions used everywhere in this skill:
  * sample SD/variance use ddof=1 (Bessel), stated in every output;
  * quantiles use linear interpolation (type 7, the numpy/R default);
  * two-sided p-values unless a one-sided alternative is explicitly requested;
  * effect sizes always ship with a confidence interval, never alone.
"""
import math
import random

__version__ = "1.0.0"

# --------------------------------------------------------------------------
# Special functions
# --------------------------------------------------------------------------

def _betacf(a, b, x):
    """Continued fraction for the incomplete beta function (Numerical Recipes)."""
    MAXIT, EPS, FPMIN = 300, 3e-14, 1e-300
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


def betainc(a, b, x):
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def gammainc_lower(a, x):
    """Regularized lower incomplete gamma P(a, x)."""
    if x <= 0.0:
        return 0.0
    if x < a + 1.0:  # series
        ap, s, delta = a, 1.0 / a, 1.0 / a
        for _ in range(1000):
            ap += 1.0
            delta *= x / ap
            s += delta
            if abs(delta) < abs(s) * 1e-15:
                break
        return s * math.exp(-x + a * math.log(x) - math.lgamma(a))
    # continued fraction for Q, then P = 1 - Q
    FPMIN = 1e-300
    b, c = x + 1.0 - a, 1.0 / FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < FPMIN:
            d = FPMIN
        c = b + an / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    q = math.exp(-x + a * math.log(x) - math.lgamma(a)) * h
    return 1.0 - q


def norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def norm_ppf(p):
    """Inverse normal CDF: Acklam approximation + one Halley refinement."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0,1)")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285984469534e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    elif p <= phigh:
        q = p - 0.5
        r = q * q
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
            (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
    else:
        q = math.sqrt(-2 * math.log(1 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    # Halley refinement
    e = norm_cdf(x) - p
    u = e * math.sqrt(2 * math.pi) * math.exp(x * x / 2)
    return x - u / (1 + x * u / 2)


def t_cdf(t, df):
    x = df / (df + t * t)
    ib = betainc(df / 2.0, 0.5, x)
    return 1.0 - 0.5 * ib if t >= 0 else 0.5 * ib


def t_sf(t, df):
    return t_cdf(-t, df)


def t_ppf(p, df):
    """Inverse t CDF by bisection on t_cdf (robust for any df > 0)."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0,1)")
    lo, hi = -1.0, 1.0
    while t_cdf(lo, df) > p:
        lo *= 2
    while t_cdf(hi, df) < p:
        hi *= 2
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return 0.5 * (lo + hi)


def chi2_cdf(x, df):
    return gammainc_lower(df / 2.0, x / 2.0)


def chi2_sf(x, df):
    return 1.0 - chi2_cdf(x, df)


def f_cdf(f, d1, d2):
    if f <= 0:
        return 0.0
    return betainc(d1 / 2.0, d2 / 2.0, (d1 * f) / (d1 * f + d2))


def f_sf(f, d1, d2):
    if f <= 0:
        return 1.0
    return betainc(d2 / 2.0, d1 / 2.0, d2 / (d2 + d1 * f))


# --------------------------------------------------------------------------
# Descriptive statistics
# --------------------------------------------------------------------------

def mean(xs):
    return sum(xs) / len(xs)


def variance(xs, ddof=1):
    n = len(xs)
    if n - ddof <= 0:
        return float("nan")
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (n - ddof)


def sd(xs, ddof=1):
    v = variance(xs, ddof)
    return math.sqrt(v) if v == v else float("nan")


def quantile(sorted_xs, q):
    """Type-7 linear-interpolation quantile of an already-sorted list."""
    n = len(sorted_xs)
    if n == 0:
        return float("nan")
    if n == 1:
        return sorted_xs[0]
    h = (n - 1) * q
    lo = int(math.floor(h))
    frac = h - lo
    if lo + 1 >= n:
        return sorted_xs[-1]
    return sorted_xs[lo] + frac * (sorted_xs[lo + 1] - sorted_xs[lo])


def median(xs):
    return quantile(sorted(xs), 0.5)


def skewness(xs):
    """Adjusted Fisher-Pearson standardized moment coefficient (scipy bias=False)."""
    n = len(xs)
    if n < 3:
        return float("nan")
    m, s = mean(xs), sd(xs)
    if s == 0:
        return 0.0
    g1 = sum(((x - m) / s) ** 3 for x in xs) * n / ((n - 1) * (n - 2))
    return g1


def kurtosis_excess(xs):
    """Adjusted excess kurtosis (scipy fisher=True, bias=False)."""
    n = len(xs)
    if n < 4:
        return float("nan")
    m, s = mean(xs), sd(xs)
    if s == 0:
        return 0.0
    m4 = sum((x - m) ** 4 for x in xs) / n
    m2 = sum((x - m) ** 2 for x in xs) / n
    g2 = m4 / (m2 * m2) - 3.0
    return ((n - 1) / ((n - 2) * (n - 3))) * ((n + 1) * g2 + 6)


def describe(xs, alpha=0.05):
    """Full descriptive summary. xs must contain only finite numbers."""
    xs = [float(x) for x in xs]
    n = len(xs)
    if n == 0:
        return {"n": 0}
    sxs = sorted(xs)
    m, s = mean(xs), (sd(xs) if n > 1 else 0.0)
    q1, med, q3 = quantile(sxs, 0.25), quantile(sxs, 0.5), quantile(sxs, 0.75)
    out = {
        "n": n, "mean": m, "sd_ddof1": s, "variance_ddof1": variance(xs) if n > 1 else 0.0,
        "min": sxs[0], "q1": q1, "median": med, "q3": q3, "max": sxs[-1],
        "iqr": q3 - q1, "range": sxs[-1] - sxs[0],
        "p5": quantile(sxs, 0.05), "p95": quantile(sxs, 0.95),
        "skewness_adj": skewness(xs), "kurtosis_excess_adj": kurtosis_excess(xs),
        "cv": (s / m) if m != 0 else None,
        "sum": sum(xs),
        "n_distinct": len(set(xs)),
        "n_zero": sum(1 for x in xs if x == 0),
    }
    if n > 1 and s > 0:
        se = s / math.sqrt(n)
        tcrit = t_ppf(1 - alpha / 2, n - 1)
        out["mean_se"] = se
        out["mean_ci"] = [m - tcrit * se, m + tcrit * se]
        out["mean_ci_level"] = 1 - alpha
    else:
        out["mean_se"] = 0.0 if n > 0 else None
        out["mean_ci"] = [m, m] if n > 0 else None
        out["mean_ci_level"] = 1 - alpha
    # MAD-based robust scale
    med_abs = median([abs(x - med) for x in xs])
    out["mad"] = med_abs
    out["mad_scaled_1.4826"] = 1.4826 * med_abs
    return out


def outliers(xs, ids=None):
    """Flag (never delete) outliers by two rules: 1.5*IQR fences and |robust z|>3.5
    using median/MAD. Returns list of dicts with index/id/value/rules."""
    n = len(xs)
    if n < 4:
        return []
    sxs = sorted(xs)
    q1, q3 = quantile(sxs, 0.25), quantile(sxs, 0.75)
    iqr = q3 - q1
    lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    med = quantile(sxs, 0.5)
    mad = median([abs(x - med) for x in xs])
    out = []
    for i, x in enumerate(xs):
        rules = []
        if iqr > 0 and (x < lo_f or x > hi_f):
            rules.append("iqr_1.5_fence")
        if mad > 0:
            rz = 0.6745 * (x - med) / mad
            if abs(rz) > 3.5:
                rules.append("mad_robust_z>3.5")
        else:
            rz = None
        if rules:
            out.append({"index": i, "id": ids[i] if ids else i, "value": x,
                        "rules": rules,
                        "robust_z": (0.6745 * (x - med) / mad) if mad > 0 else None})
    return out


# --------------------------------------------------------------------------
# Assumption checks
# --------------------------------------------------------------------------

def anderson_darling_normal(xs):
    """Anderson-Darling test for normality with estimated mean/SD.
    Stephens (1974) adjusted statistic and piecewise p-value approximation."""
    n = len(xs)
    if n < 8:
        return {"test": "anderson_darling_normal", "n": n, "statistic": None,
                "p_value": None, "note": "n<8: AD not computed; rely on skew/kurtosis and plots"}
    m, s = mean(xs), sd(xs)
    if s == 0:
        return {"test": "anderson_darling_normal", "n": n, "statistic": None,
                "p_value": None, "note": "zero variance: normality undefined"}
    z = sorted((x - m) / s for x in xs)
    total = 0.0
    for i, zi in enumerate(z, start=1):
        p_i = min(max(norm_cdf(zi), 1e-15), 1 - 1e-15)
        p_rev = min(max(norm_cdf(z[n - i]), 1e-15), 1 - 1e-15)
        total += (2 * i - 1) * (math.log(p_i) + math.log(1 - p_rev))
    a2 = -n - total / n
    a2_adj = a2 * (1 + 0.75 / n + 2.25 / (n * n))
    if a2_adj < 0.2:
        p = 1 - math.exp(-13.436 + 101.14 * a2_adj - 223.73 * a2_adj ** 2)
    elif a2_adj < 0.34:
        p = 1 - math.exp(-8.318 + 42.796 * a2_adj - 59.938 * a2_adj ** 2)
    elif a2_adj < 0.6:
        p = math.exp(0.9177 - 4.279 * a2_adj - 1.38 * a2_adj ** 2)
    else:
        p = math.exp(1.2937 - 5.709 * a2_adj + 0.0186 * a2_adj ** 2)
    return {"test": "anderson_darling_normal", "n": n, "statistic": a2,
            "statistic_adj": a2_adj, "p_value": min(max(p, 0.0), 1.0),
            "note": "H0: data from a normal distribution (mean/SD estimated)"}


def jarque_bera(xs):
    n = len(xs)
    if n < 8:
        return {"test": "jarque_bera", "n": n, "statistic": None, "p_value": None,
                "note": "n<8: JB not computed"}
    m = mean(xs)
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 == 0:
        return {"test": "jarque_bera", "n": n, "statistic": None, "p_value": None,
                "note": "zero variance"}
    m3 = sum((x - m) ** 3 for x in xs) / n
    m4 = sum((x - m) ** 4 for x in xs) / n
    g1 = m3 / m2 ** 1.5
    g2 = m4 / (m2 * m2) - 3
    jb = n / 6.0 * (g1 * g1 + g2 * g2 / 4.0)
    return {"test": "jarque_bera", "n": n, "statistic": jb, "df": 2,
            "p_value": chi2_sf(jb, 2), "skewness_moment": g1, "kurtosis_excess_moment": g2,
            "note": "H0: skewness=0 and excess kurtosis=0"}


def normality_assessment(xs, alpha=0.05):
    """Combine AD + JB + skew/kurtosis into one auditable verdict.
    Large-n caveat: with n>200 formal tests reject trivial departures, so the
    verdict then rests mainly on |skew| and |kurtosis| magnitude."""
    n = len(xs)
    ad = anderson_darling_normal(xs)
    jb = jarque_bera(xs)
    sk, ku = skewness(xs), kurtosis_excess(xs)
    reasons = []
    if n < 8:
        verdict = "undetermined_small_n"
        reasons.append(f"n={n}<8: formal normality tests unreliable; prefer rank-based "
                       "methods or report both and compare")
    else:
        ad_reject = ad["p_value"] is not None and ad["p_value"] < alpha
        jb_reject = jb["p_value"] is not None and jb["p_value"] < alpha
        shape_bad = (sk == sk and abs(sk) > 1.0) or (ku == ku and abs(ku) > 3.0)
        if n > 200:
            verdict = "approximately_normal" if not shape_bad else "non_normal"
            reasons.append(f"n={n}>200: formal tests overpowered for trivial departures; "
                           f"verdict based on |skew|={abs(sk):.3f} (<=1) and "
                           f"|excess kurtosis|={abs(ku):.3f} (<=3)")
            if ad_reject or jb_reject:
                reasons.append("formal test(s) reject, recorded but not decisive at this n")
        elif ad_reject or jb_reject or shape_bad:
            verdict = "non_normal"
            if ad_reject:
                reasons.append(f"Anderson-Darling p={ad['p_value']:.4g} < {alpha}")
            if jb_reject:
                reasons.append(f"Jarque-Bera p={jb['p_value']:.4g} < {alpha}")
            if shape_bad:
                reasons.append(f"|skew|={abs(sk):.3f} or |excess kurtosis|={abs(ku):.3f} large")
        else:
            verdict = "approximately_normal"
            reasons.append("AD and JB do not reject; skew/kurtosis modest")
    return {"n": n, "verdict": verdict, "reasons": reasons,
            "anderson_darling": ad, "jarque_bera": jb,
            "skewness_adj": sk, "kurtosis_excess_adj": ku}


def levene(groups, center="median"):
    """Levene / Brown-Forsythe test for equal variances across >=2 groups."""
    k = len(groups)
    zs = []
    for g in groups:
        c = median(g) if center == "median" else mean(g)
        zs.append([abs(x - c) for x in g])
    return _anova_core(zs, test_name=f"levene_{center}")


def _anova_core(groups, test_name="one_way_anova"):
    k = len(groups)
    ns = [len(g) for g in groups]
    N = sum(ns)
    means = [mean(g) for g in groups]
    grand = sum(n * m for n, m in zip(ns, means)) / N
    ss_between = sum(n * (m - grand) ** 2 for n, m in zip(ns, means))
    ss_within = sum(sum((x - m) ** 2 for x in g) for g, m in zip(groups, means))
    ss_total = ss_between + ss_within
    df1, df2 = k - 1, N - k
    if df1 <= 0 or df2 <= 0:
        return {"test": test_name, "statistic": None, "p_value": None,
                "note": "insufficient degrees of freedom"}
    ms_b, ms_w = ss_between / df1, ss_within / df2 if ss_within > 0 else float("inf")
    F = ms_b / ms_w if ms_w > 0 else float("inf")
    eta2 = ss_between / ss_total if ss_total > 0 else 0.0
    omega2 = (ss_between - df1 * ms_w) / (ss_total + ms_w) if ss_total + ms_w > 0 else 0.0
    return {"test": test_name, "statistic_F": F, "df": [df1, df2],
            "p_value": f_sf(F, df1, df2) if F == F and F != float("inf") else 0.0,
            "ss_between": ss_between, "ss_within": ss_within, "ss_total": ss_total,
            "ms_between": ms_b, "ms_within": ms_w,
            "eta_squared": eta2, "omega_squared": max(omega2, 0.0),
            "group_means": means, "group_ns": ns, "grand_mean": grand}


# --------------------------------------------------------------------------
# Effect sizes
# --------------------------------------------------------------------------

def cohens_d(a, b):
    """Cohen d (pooled SD), Hedges g (small-sample corrected), each with an
    approximate CI (Hedges-Olkin normal approximation on d)."""
    na, nb = len(a), len(b)
    ma, mb = mean(a), mean(b)
    va, vb = variance(a), variance(b)
    sp2 = ((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)
    sp = math.sqrt(sp2)
    if sp == 0:
        return {"cohens_d": None, "hedges_g": None, "note": "pooled SD = 0"}
    d = (ma - mb) / sp
    df = na + nb - 2
    J = 1 - 3 / (4 * df - 1)  # Hedges correction factor
    g = J * d
    se_d = math.sqrt((na + nb) / (na * nb) + d * d / (2 * df))
    z = norm_ppf(0.975)
    return {"cohens_d": d, "hedges_g": g, "hedges_J": J, "pooled_sd": sp,
            "d_se_approx": se_d, "d_ci95_approx": [d - z * se_d, d + z * se_d],
            "g_ci95_approx": [g - z * se_d * J, g + z * se_d * J],
            "direction": "group_a minus group_b",
            "magnitude_label": ("negligible" if abs(d) < 0.2 else "small" if abs(d) < 0.5
                                else "medium" if abs(d) < 0.8 else "large")
            + " (Cohen conventions 0.2/0.5/0.8; judge against domain, not the label)"}


def rank_biserial_from_U(U, na, nb):
    """Rank-biserial correlation from Mann-Whitney U of group a: r = 2U/(na*nb)-1.
    +1 means every a exceeds every b."""
    return 2 * U / (na * nb) - 1


# --------------------------------------------------------------------------
# Two-sample / paired / one-sample tests
# --------------------------------------------------------------------------

def t_test_ind(a, b, equal_var=False, alpha=0.05):
    """Independent two-sample t. Default Welch (does not assume equal variances)."""
    na, nb = len(a), len(b)
    ma, mb = mean(a), mean(b)
    va, vb = variance(a), variance(b)
    diff = ma - mb
    if equal_var:
        sp2 = ((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)
        se = math.sqrt(sp2 * (1 / na + 1 / nb))
        df = na + nb - 2
        method = "student_t_equal_variance"
    else:
        se = math.sqrt(va / na + vb / nb)
        num = (va / na + vb / nb) ** 2
        den = (va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1)
        df = num / den if den > 0 else na + nb - 2
        method = "welch_t_unequal_variance"
    if se == 0:
        return {"test": method, "statistic_t": None, "df": df, "p_value": None,
                "mean_diff_a_minus_b": diff, "note": "standard error = 0 (no within-group variation)"}
    t = diff / se
    p = 2 * t_sf(abs(t), df)
    tcrit = t_ppf(1 - alpha / 2, df)
    return {"test": method, "statistic_t": t, "df": df, "p_value": p,
            "mean_a": ma, "mean_b": mb, "mean_diff_a_minus_b": diff,
            "se_diff": se, "diff_ci": [diff - tcrit * se, diff + tcrit * se],
            "ci_level": 1 - alpha, "n_a": na, "n_b": nb,
            "effect_size": cohens_d(a, b)}


def t_test_paired(a, b, alpha=0.05):
    """Paired t on differences a-b. Caller must guarantee alignment by id."""
    diffs = [x - y for x, y in zip(a, b)]
    n = len(diffs)
    md, sdd = mean(diffs), sd(diffs) if n > 1 else 0.0
    if n < 2 or sdd == 0:
        return {"test": "paired_t", "statistic_t": None, "p_value": None, "n_pairs": n,
                "mean_diff": md, "note": "fewer than 2 pairs or zero SD of differences"}
    se = sdd / math.sqrt(n)
    t = md / se
    p = 2 * t_sf(abs(t), n - 1)
    tcrit = t_ppf(1 - alpha / 2, n - 1)
    dz = md / sdd
    return {"test": "paired_t", "statistic_t": t, "df": n - 1, "p_value": p,
            "n_pairs": n, "mean_diff_a_minus_b": md, "sd_diff": sdd, "se_diff": se,
            "diff_ci": [md - tcrit * se, md + tcrit * se], "ci_level": 1 - alpha,
            "effect_size": {"cohens_dz": dz,
                            "note": "dz = mean(diff)/SD(diff); not comparable to between-group d"}}


def t_test_1samp(a, mu0=0.0, alpha=0.05):
    n = len(a)
    m, s = mean(a), sd(a) if n > 1 else 0.0
    if n < 2 or s == 0:
        return {"test": "one_sample_t", "statistic_t": None, "p_value": None, "n": n,
                "mean": m, "note": "n<2 or zero SD"}
    se = s / math.sqrt(n)
    t = (m - mu0) / se
    tcrit = t_ppf(1 - alpha / 2, n - 1)
    return {"test": "one_sample_t", "statistic_t": t, "df": n - 1,
            "p_value": 2 * t_sf(abs(t), n - 1), "n": n, "mean": m, "mu0": mu0,
            "mean_ci": [m - tcrit * se, m + tcrit * se], "ci_level": 1 - alpha,
            "effect_size": {"cohens_d_vs_mu0": (m - mu0) / s}}


def _ranks(values):
    """Average ranks (1-based) with tie handling; returns (ranks, tie_group_sizes)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    ties = []
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        if j > i:
            ties.append(j - i + 1)
        i = j + 1
    return ranks, ties


def mann_whitney(a, b, alpha=0.05):
    """Mann-Whitney U (two-sided). Exact p by DP over rank-sum distribution when
    there are no ties and na*nb <= 400; otherwise normal approximation with tie
    and continuity correction. Effect: rank-biserial r and P(a>b) (CLES)."""
    na, nb = len(a), len(b)
    combined = list(a) + list(b)
    ranks, ties = _ranks(combined)
    R_a = sum(ranks[:na])
    U_a = R_a - na * (na + 1) / 2
    U_b = na * nb - U_a
    result = {"test": "mann_whitney_u", "U_a": U_a, "U_b": U_b, "n_a": na, "n_b": nb,
              "median_a": median(a), "median_b": median(b),
              "median_diff_a_minus_b": median(a) - median(b),
              "effect_size": {"rank_biserial_r": rank_biserial_from_U(U_a, na, nb),
                              "prob_a_greater_than_b_CLES": U_a / (na * nb),
                              "note": "CLES includes 0.5 credit for ties via average ranks"}}
    if not ties and na * nb <= 400:
        # Exact distribution of U via DP: f[i][j][u]
        max_u = na * nb
        dp = [[0.0] * (max_u + 1) for _ in range(nb + 1)]
        # iterate adding a-elements: standard recurrence on counts
        # dp[j][u] after processing i a's; use full 2D over (i,j) storing polys
        polys = {(0, 0): [1.0]}
        for i in range(na + 1):
            for j in range(nb + 1):
                if (i, j) not in polys:
                    continue
                poly = polys[(i, j)]
                if i < na:  # next element is from a: it exceeds j b's
                    tgt = polys.setdefault((i + 1, j), [0.0] * (max_u + 1))
                    for u, c in enumerate(poly):
                        if c:
                            tgt[u + j] += c
                if j < nb:  # next element from b: adds 0
                    tgt = polys.setdefault((i, j + 1), [0.0] * (max_u + 1))
                    for u, c in enumerate(poly):
                        if c:
                            tgt[u] += c
        dist = polys[(na, nb)]
        total = sum(dist)
        u_obs = int(round(U_a))
        p_le = sum(dist[:u_obs + 1]) / total
        p_ge = sum(dist[u_obs:]) / total
        result["p_value"] = min(1.0, 2 * min(p_le, p_ge))
        result["p_method"] = "exact (no ties, DP over U distribution)"
    else:
        N = na + nb
        mu_u = na * nb / 2
        tie_term = sum(t ** 3 - t for t in ties)
        var_u = na * nb / 12 * ((N + 1) - tie_term / (N * (N - 1)))
        sigma = math.sqrt(var_u)
        if sigma == 0:
            result["p_value"] = None
            result["note"] = "all values tied; U undefined"
            return result
        z = (abs(U_a - mu_u) - 0.5) / sigma
        z = max(z, 0.0)
        if U_a < mu_u:
            z = -z
        result["statistic_z"] = z
        result["p_value"] = 2 * norm_cdf(-abs(z))
        result["p_method"] = "normal approximation, tie + continuity correction"
    return result


def wilcoxon_signed_rank(a, b):
    """Wilcoxon signed-rank on paired differences a-b (zero differences dropped,
    count reported). Exact p for n<=25 without ties via subset-sum DP."""
    diffs = [x - y for x, y in zip(a, b)]
    nonzero = [d for d in diffs if d != 0]
    n_zero = len(diffs) - len(nonzero)
    n = len(nonzero)
    if n == 0:
        return {"test": "wilcoxon_signed_rank", "p_value": None, "n_pairs": len(diffs),
                "n_zero_differences_dropped": n_zero, "note": "all differences zero"}
    ranks, ties = _ranks([abs(d) for d in nonzero])
    W_plus = sum(r for r, d in zip(ranks, nonzero) if d > 0)
    W_minus = sum(r for r, d in zip(ranks, nonzero) if d < 0)
    W = min(W_plus, W_minus)
    result = {"test": "wilcoxon_signed_rank", "W_plus": W_plus, "W_minus": W_minus,
              "W": W, "n_pairs": len(diffs), "n_nonzero": n,
              "n_zero_differences_dropped": n_zero,
              "median_diff": median(diffs),
              "effect_size": {"matched_rank_biserial_r":
                              (W_plus - W_minus) / (W_plus + W_minus)
                              if (W_plus + W_minus) > 0 else None}}
    if not ties and n <= 25:
        total_rank = n * (n + 1) // 2
        counts = [0.0] * (total_rank + 1)
        counts[0] = 1.0
        for r in range(1, n + 1):
            for s in range(total_rank - r, -1, -1):
                counts[s + r] += counts[s]
        total = 2.0 ** n
        w = int(round(W))
        p = 2 * sum(counts[:w + 1]) / total
        result["p_value"] = min(1.0, p)
        result["p_method"] = "exact (subset-sum DP)"
    else:
        mu = n * (n + 1) / 4
        tie_term = sum(t ** 3 - t for t in ties)
        var = n * (n + 1) * (2 * n + 1) / 24 - tie_term / 48
        sigma = math.sqrt(var)
        z = (abs(W_plus - mu) - 0.5) / sigma if sigma > 0 else 0.0
        result["statistic_z"] = z if W_plus >= mu else -z
        result["p_value"] = 2 * norm_cdf(-abs(z))
        result["p_method"] = "normal approximation, tie + continuity correction"
    return result


# --------------------------------------------------------------------------
# Multi-group
# --------------------------------------------------------------------------

def one_way_anova(groups, alpha=0.05):
    res = _anova_core(groups, "one_way_anova")
    res["effect_size"] = {"eta_squared": res.get("eta_squared"),
                          "omega_squared": res.get("omega_squared"),
                          "note": "eta2 = SS_between/SS_total (descriptive, biased up); "
                                  "omega2 is the less-biased population estimate"}
    return res


def kruskal_wallis(groups):
    k = len(groups)
    ns = [len(g) for g in groups]
    N = sum(ns)
    combined = [x for g in groups for x in g]
    ranks, ties = _ranks(combined)
    pos = 0
    rank_sums = []
    for n in ns:
        rank_sums.append(sum(ranks[pos:pos + n]))
        pos += n
    H = 12 / (N * (N + 1)) * sum(rs ** 2 / n for rs, n in zip(rank_sums, ns)) - 3 * (N + 1)
    tie_term = sum(t ** 3 - t for t in ties)
    correction = 1 - tie_term / (N ** 3 - N) if N > 1 else 1
    H_adj = H / correction if correction > 0 else H
    df = k - 1
    eps2 = (H_adj - k + 1) / (N - k) if N > k else None  # epsilon-squared
    return {"test": "kruskal_wallis", "statistic_H": H_adj, "H_uncorrected": H,
            "tie_correction": correction, "df": df, "p_value": chi2_sf(H_adj, df),
            "group_ns": ns, "group_rank_sums": rank_sums,
            "group_medians": [median(g) for g in groups],
            "effect_size": {"epsilon_squared": eps2,
                            "note": "epsilon2 = (H-k+1)/(N-k), proportion-of-variance analogue"}}


# --------------------------------------------------------------------------
# Categorical
# --------------------------------------------------------------------------

def chi_square_independence(table, alpha=0.05):
    """table: list of rows of counts. Returns chi2, df, p, expected counts,
    Cramer's V, standardized residuals, small-expected warnings. Yates
    correction reported additionally for 2x2 (not used as headline)."""
    r, c = len(table), len(table[0])
    row_tot = [sum(row) for row in table]
    col_tot = [sum(table[i][j] for i in range(r)) for j in range(c)]
    N = sum(row_tot)
    expected = [[row_tot[i] * col_tot[j] / N for j in range(c)] for i in range(r)]
    chi2 = sum((table[i][j] - expected[i][j]) ** 2 / expected[i][j]
               for i in range(r) for j in range(c) if expected[i][j] > 0)
    df = (r - 1) * (c - 1)
    min_exp = min(min(row) for row in expected)
    n_small = sum(1 for i in range(r) for j in range(c) if expected[i][j] < 5)
    residuals = [[(table[i][j] - expected[i][j]) / math.sqrt(expected[i][j])
                  if expected[i][j] > 0 else None for j in range(c)] for i in range(r)]
    out = {"test": "chi_square_independence", "statistic_chi2": chi2, "df": df,
           "p_value": chi2_sf(chi2, df), "n": N, "table": table, "expected": expected,
           "min_expected": min_exp, "cells_expected_below_5": n_small,
           "standardized_residuals": residuals,
           "effect_size": {"cramers_v": math.sqrt(chi2 / (N * (min(r, c) - 1)))
                           if min(r, c) > 1 else None,
                           "note": "V in [0,1]; 0.1/0.3/0.5 small/medium/large for df*=1"}}
    if min_exp < 5:
        out["warning"] = (f"{n_small} cell(s) with expected count <5 (min {min_exp:.2f}): "
                          "chi-square approximation unreliable"
                          + ("; use Fisher exact (2x2)" if r == 2 and c == 2
                             else "; consider collapsing categories or exact/Monte-Carlo test"))
    if r == 2 and c == 2:
        chi2_y = sum((abs(table[i][j] - expected[i][j]) - 0.5) ** 2 / expected[i][j]
                     for i in range(2) for j in range(2))
        out["chi2_yates_corrected"] = chi2_y
        out["p_yates"] = chi2_sf(chi2_y, 1)
        out["fisher_exact"] = fisher_exact_2x2(table)
        out["effect_size"].update(odds_ratio_2x2(table))
    return out


def fisher_exact_2x2(table):
    (a, b), (c, d) = table
    n = a + b + c + d
    r1, c1 = a + b, a + c

    def hyper(x):
        return (math.comb(c1, x) * math.comb(n - c1, r1 - x)) / math.comb(n, r1)

    lo = max(0, r1 - (n - c1))
    hi = min(r1, c1)
    p_obs = hyper(a)
    p_two = sum(hyper(x) for x in range(lo, hi + 1) if hyper(x) <= p_obs * (1 + 1e-9))
    return {"test": "fisher_exact_2x2", "p_value_two_sided": min(p_two, 1.0),
            "note": "two-sided: sum of table probabilities <= observed, margins fixed"}


def odds_ratio_2x2(table, alpha=0.05):
    (a, b), (c, d) = table
    corrected = 0 in (a, b, c, d)
    aa, bb, cc, dd = (a + 0.5, b + 0.5, c + 0.5, d + 0.5) if corrected else (a, b, c, d)
    OR = (aa * dd) / (bb * cc)
    se = math.sqrt(1 / aa + 1 / bb + 1 / cc + 1 / dd)
    z = norm_ppf(1 - alpha / 2)
    log_or = math.log(OR)
    return {"odds_ratio": OR, "or_ci": [math.exp(log_or - z * se), math.exp(log_or + z * se)],
            "ci_level": 1 - alpha,
            "haldane_anscombe_correction_applied": corrected,
            "note": "OR = (a*d)/(b*c) for table [[a,b],[c,d]]; Woolf logit CI"}


def proportion_ci(k, n, alpha=0.05):
    """Wilson score interval for a binomial proportion (preferred to Wald)."""
    if n == 0:
        return {"k": k, "n": n, "proportion": None, "wilson_ci": None}
    p = k / n
    z = norm_ppf(1 - alpha / 2)
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return {"k": k, "n": n, "proportion": p,
            "wilson_ci": [max(0.0, centre - half), min(1.0, centre + half)],
            "ci_level": 1 - alpha, "method": "Wilson score interval"}


# --------------------------------------------------------------------------
# Correlation & regression
# --------------------------------------------------------------------------

def pearson(x, y, alpha=0.05):
    n = len(x)
    mx, my = mean(x), mean(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0 or n < 3:
        return {"test": "pearson_r", "r": None, "n": n, "note": "zero variance or n<3"}
    r = sxy / math.sqrt(sxx * syy)
    r = max(min(r, 0.999999999), -0.999999999)
    t = r * math.sqrt((n - 2) / (1 - r * r))
    p = 2 * t_sf(abs(t), n - 2)
    zr = math.atanh(r)
    se = 1 / math.sqrt(n - 3) if n > 3 else None
    ci = None
    if se:
        zc = norm_ppf(1 - alpha / 2)
        ci = [math.tanh(zr - zc * se), math.tanh(zr + zc * se)]
    return {"test": "pearson_r", "r": r, "r_squared": r * r, "n": n,
            "statistic_t": t, "df": n - 2, "p_value": p,
            "r_ci_fisher_z": ci, "ci_level": 1 - alpha,
            "note": "r measures linear association only; check scatter for curvature/outliers"}


def spearman(x, y, alpha=0.05):
    rx, _ = _ranks(list(x))
    ry, _ = _ranks(list(y))
    res = pearson(rx, ry, alpha)
    res["test"] = "spearman_rho"
    res["rho"] = res.pop("r", None)
    res["note"] = ("rho = Pearson r on average ranks (tie-corrected); "
                   "p via t approximation, adequate for n>=10")
    return res


def _solve_linear(A, b):
    """Gaussian elimination with partial pivoting. Returns x or None if singular."""
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        for r in range(col + 1, n):
            factor = M[r][col] / M[col][col]
            for c in range(col, n + 1):
                M[r][c] -= factor * M[col][c]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (M[i][n] - sum(M[i][j] * x[j] for j in range(i + 1, n))) / M[i][i]
    return x


def _invert(A):
    n = len(A)
    cols = []
    for j in range(n):
        e = [1.0 if i == j else 0.0 for i in range(n)]
        col = _solve_linear([row[:] for row in A], e)
        if col is None:
            return None
        cols.append(col)
    return [[cols[j][i] for j in range(n)] for i in range(n)]


def ols_regression(y, X, x_names, alpha=0.05):
    """Ordinary least squares with intercept. X: list of predictor columns.
    Returns coefficients with SE/t/p/CI, R2, adjusted R2, residual SD,
    overall F, VIF per predictor, residual normality + Breusch-Pagan-style
    heteroscedasticity check (correlation of |residuals| with fitted)."""
    n = len(y)
    p = len(X) + 1  # incl intercept
    if n <= p:
        return {"test": "ols_regression", "note": f"n={n} <= parameters={p}; cannot fit",
                "coefficients": None}
    # design matrix rows
    rows = [[1.0] + [X[j][i] for j in range(len(X))] for i in range(n)]
    XtX = [[sum(rows[i][a] * rows[i][b] for i in range(n)) for b in range(p)]
           for a in range(p)]
    Xty = [sum(rows[i][a] * y[i] for i in range(n)) for a in range(p)]
    beta = _solve_linear([r[:] for r in XtX], Xty[:])
    if beta is None:
        return {"test": "ols_regression", "coefficients": None,
                "note": "design matrix singular (perfect collinearity); drop a predictor"}
    fitted = [sum(rows[i][j] * beta[j] for j in range(p)) for i in range(n)]
    resid = [y[i] - fitted[i] for i in range(n)]
    ss_res = sum(r * r for r in resid)
    ybar = mean(y)
    ss_tot = sum((v - ybar) ** 2 for v in y)
    df_res = n - p
    mse = ss_res / df_res
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    adj_r2 = 1 - (1 - r2) * (n - 1) / df_res
    XtX_inv = _invert(XtX)
    names = ["(intercept)"] + list(x_names)
    tcrit = t_ppf(1 - alpha / 2, df_res)
    coefs = []
    for j in range(p):
        se = math.sqrt(mse * XtX_inv[j][j]) if XtX_inv else None
        t = beta[j] / se if se else None
        coefs.append({"term": names[j], "estimate": beta[j], "se": se,
                      "statistic_t": t,
                      "p_value": 2 * t_sf(abs(t), df_res) if t is not None else None,
                      "ci": [beta[j] - tcrit * se, beta[j] + tcrit * se] if se else None})
    if p > 1 and ss_res > 0:
        F = ((ss_tot - ss_res) / (p - 1)) / mse
        f_p = f_sf(F, p - 1, df_res)
    else:
        F, f_p = None, None
    # VIF
    vifs = {}
    for j in range(len(X)):
        others = [X[k] for k in range(len(X)) if k != j]
        if not others:
            vifs[x_names[j]] = 1.0
            continue
        sub = ols_regression(X[j], others, [x_names[k] for k in range(len(X)) if k != j])
        r2j = sub.get("r_squared") if isinstance(sub, dict) else None
        vifs[x_names[j]] = (1 / (1 - r2j)) if r2j is not None and r2j < 1 else float("inf")
    abs_resid = [abs(r) for r in resid]
    het = pearson(fitted, abs_resid) if sd(abs_resid) > 0 and sd(fitted) > 0 else {}
    return {"test": "ols_regression", "n": n, "n_parameters": p, "df_residual": df_res,
            "coefficients": coefs, "r_squared": r2, "adjusted_r_squared": adj_r2,
            "residual_sd": math.sqrt(mse), "overall_F": F, "overall_F_df": [p - 1, df_res],
            "overall_F_p": f_p, "vif": vifs,
            "residual_normality": normality_assessment(resid, alpha),
            "heteroscedasticity_screen": {
                "corr_abs_resid_vs_fitted_r": het.get("r"),
                "p_value": het.get("p_value"),
                "note": "screen only: |r| large with small p suggests non-constant variance; "
                        "consider log transform or robust SE (not implemented here)"},
            "fitted": fitted, "residuals": resid,
            "note": "OLS assumes linearity, independent errors, constant variance, "
                    "approximately normal residuals; coefficients are associations, "
                    "not causal effects without a design that supports causality"}


# --------------------------------------------------------------------------
# Multiple-comparison correction & power
# --------------------------------------------------------------------------

def adjust_pvalues(pvals, method="holm"):
    """Bonferroni / Holm (FWER) / Benjamini-Hochberg (FDR) adjusted p-values,
    returned in the original order. None entries pass through as None."""
    idx = [i for i, p in enumerate(pvals) if p is not None]
    m = len(idx)
    out = [None] * len(pvals)
    if m == 0:
        return out
    if method == "bonferroni":
        for i in idx:
            out[i] = min(1.0, pvals[i] * m)
    elif method == "holm":
        order = sorted(idx, key=lambda i: pvals[i])
        running = 0.0
        for rank, i in enumerate(order):
            running = max(running, (m - rank) * pvals[i])
            out[i] = min(1.0, running)
    elif method == "bh":
        order = sorted(idx, key=lambda i: pvals[i], reverse=True)
        running = 1.0
        for rank_from_end, i in enumerate(order):
            rank = m - rank_from_end
            running = min(running, pvals[i] * m / rank)
            out[i] = min(1.0, running)
    else:
        raise ValueError(f"unknown method {method}")
    return out


def power_two_sample_t(d, na, nb, alpha=0.05):
    """Approximate power (normal approximation to the noncentral t) for a
    two-sided two-sample t test at standardized effect d. Also returns the
    minimum detectable d at 80% power for the given n."""
    if na < 2 or nb < 2:
        return {"power_approx": None, "note": "n<2 per group"}
    ncp = abs(d) / math.sqrt(1 / na + 1 / nb)
    zcrit = norm_ppf(1 - alpha / 2)
    power = norm_cdf(ncp - zcrit) + norm_cdf(-ncp - zcrit)
    z80 = norm_ppf(0.80)
    mde = (zcrit + z80) * math.sqrt(1 / na + 1 / nb)
    return {"power_approx": power, "alpha": alpha, "effect_d": d, "n_a": na, "n_b": nb,
            "min_detectable_d_at_80pct_power": mde,
            "note": "normal approximation; post-hoc power at the observed effect is "
                    "reported only to contextualize precision — prefer the CI and MDE"}


def bootstrap_ci(xs, stat_fn, n_boot=2000, alpha=0.05, seed=20261211):
    """Percentile bootstrap CI with a recorded seed (reproducible)."""
    rng = random.Random(seed)
    n = len(xs)
    stats = []
    for _ in range(n_boot):
        sample = [xs[rng.randrange(n)] for _ in range(n)]
        stats.append(stat_fn(sample))
    stats.sort()
    return {"estimate": stat_fn(xs),
            "ci": [quantile(stats, alpha / 2), quantile(stats, 1 - alpha / 2)],
            "ci_level": 1 - alpha, "n_boot": n_boot, "seed": seed,
            "method": "percentile bootstrap"}


def bootstrap_diff_ci(a, b, stat_fn=None, n_boot=2000, alpha=0.05, seed=20261211):
    """Two-sample percentile bootstrap CI for stat(a)-stat(b), seeded."""
    if stat_fn is None:
        stat_fn = median
    rng = random.Random(seed)
    na, nb = len(a), len(b)
    diffs = []
    for _ in range(n_boot):
        sa = [a[rng.randrange(na)] for _ in range(na)]
        sb = [b[rng.randrange(nb)] for _ in range(nb)]
        diffs.append(stat_fn(sa) - stat_fn(sb))
    diffs.sort()
    return {"estimate_diff": stat_fn(a) - stat_fn(b),
            "ci": [quantile(diffs, alpha / 2), quantile(diffs, 1 - alpha / 2)],
            "ci_level": 1 - alpha, "n_boot": n_boot, "seed": seed,
            "method": "two-sample percentile bootstrap"}
