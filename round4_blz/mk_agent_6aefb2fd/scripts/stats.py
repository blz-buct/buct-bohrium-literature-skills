#!/usr/bin/env python3
"""Dependency-free statistics for the multistep analysis skill.

Standard library only, so the skill runs in any Python >= 3.8 environment
without installation. Every function is deterministic and returns plain
JSON-serialisable numbers (or None when a quantity is undefined, never NaN).
"""
import math

# --------------------------------------------------------------------------
# Special functions (regularised incomplete beta / gamma) for p-values.
# Continued-fraction / series expansions, written from the standard
# Numerical Recipes formulations.
# --------------------------------------------------------------------------

def _betacf(a, b, x):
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


def betainc(a, b, x):
    """Regularised incomplete beta I_x(a, b)."""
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
    """Regularised lower incomplete gamma P(a, x)."""
    if x <= 0.0:
        return 0.0
    if x < a + 1.0:  # series
        ap, total, delta = a, 1.0 / a, 1.0 / a
        for _ in range(500):
            ap += 1.0
            delta *= x / ap
            total += delta
            if abs(delta) < abs(total) * 1e-14:
                break
        return total * math.exp(-x + a * math.log(x) - math.lgamma(a))
    # continued fraction for Q(a, x), then complement
    FPMIN = 1e-300
    b, c, d = x + 1.0 - a, 1.0 / FPMIN, 1.0 / (x + 1.0 - a)
    h = d
    for i in range(1, 500):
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
        if abs(delta - 1.0) < 1e-14:
            break
    q = math.exp(-x + a * math.log(x) - math.lgamma(a)) * h
    return 1.0 - q


def t_pvalue_two_sided(t, df):
    if df <= 0 or t is None or math.isinf(t):
        return None
    x = df / (df + t * t)
    return betainc(df / 2.0, 0.5, x)


def f_pvalue(f, d1, d2):
    if f is None or d1 <= 0 or d2 <= 0:
        return None
    x = (d1 * f) / (d1 * f + d2)
    return 1.0 - betainc(d1 / 2.0, d2 / 2.0, x)


def chi2_pvalue(chi2, df):
    if chi2 is None or df <= 0:
        return None
    return 1.0 - gammainc_lower(df / 2.0, chi2 / 2.0)


def norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


# --------------------------------------------------------------------------
# Descriptive statistics
# --------------------------------------------------------------------------

def clean_nums(values):
    return [float(v) for v in values
            if v is not None and not (isinstance(v, float) and math.isnan(v))]


def quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def describe(values):
    """Full descriptive summary; undefined quantities are None."""
    vals = clean_nums(values)
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "median": None,
                "min": None, "max": None, "q1": None, "q3": None,
                "iqr": None, "skewness": None, "kurtosis_excess": None,
                "se": None, "ci95_mean": [None, None]}
    s = sorted(vals)
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / (n - 1) if n > 1 else None
    sd = math.sqrt(var) if var is not None else None
    q1, med, q3 = quantile(s, 0.25), quantile(s, 0.5), quantile(s, 0.75)
    skew = kurt = None
    if sd and sd > 0 and n > 2:
        m3 = sum((v - mean) ** 3 for v in vals) / n
        m4 = sum((v - mean) ** 4 for v in vals) / n
        pop_sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / n)
        skew = m3 / pop_sd ** 3
        kurt = m4 / pop_sd ** 4 - 3.0
    se = sd / math.sqrt(n) if sd is not None else None
    ci = [mean - 1.96 * se, mean + 1.96 * se] if se is not None else [None, None]
    return {"n": n, "mean": mean, "sd": sd, "median": med, "min": s[0],
            "max": s[-1], "q1": q1, "q3": q3, "iqr": q3 - q1,
            "skewness": skew, "kurtosis_excess": kurt, "se": se,
            "ci95_mean": ci}


def ranks(values):
    """Average ranks (1-based), ties share the mean rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def pearson(xs, ys):
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys)
             if x is not None and y is not None]
    n = len(pairs)
    if n < 3:
        return {"n": n, "r": None, "p_value": None}
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    syy = sum((p[1] - my) ** 2 for p in pairs)
    if sxx == 0 or syy == 0:
        return {"n": n, "r": None, "p_value": None,
                "note": "zero variance in one variable"}
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    if abs(r) >= 1.0:
        p = 0.0
    else:
        t = r * math.sqrt((n - 2) / (1 - r * r))
        p = t_pvalue_two_sided(t, n - 2)
    return {"n": n, "r": r, "p_value": p}


def spearman(xs, ys):
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys)
             if x is not None and y is not None]
    if len(pairs) < 3:
        return {"n": len(pairs), "rho": None, "p_value": None}
    rx = ranks([p[0] for p in pairs])
    ry = ranks([p[1] for p in pairs])
    res = pearson(rx, ry)
    return {"n": res["n"], "rho": res["r"], "p_value": res["p_value"]}


# --------------------------------------------------------------------------
# Group comparisons (with assumption diagnostics)
# --------------------------------------------------------------------------

def welch_t(a, b):
    a, b = clean_nums(a), clean_nums(b)
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return {"test": "welch_t", "statistic": None, "p_value": None,
                "note": "need >=2 observations per group"}
    da, db = describe(a), describe(b)
    va, vb = da["sd"] ** 2, db["sd"] ** 2
    if va == 0 and vb == 0:
        return {"test": "welch_t", "statistic": None, "p_value": None,
                "note": "both groups have zero variance"}
    se = math.sqrt(va / na + vb / nb)
    t = (da["mean"] - db["mean"]) / se
    df = (va / na + vb / nb) ** 2 / (
        (va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    pooled = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    d = (da["mean"] - db["mean"]) / pooled if pooled > 0 else None
    return {"test": "welch_t", "statistic": t, "df": df,
            "p_value": t_pvalue_two_sided(t, df),
            "mean_difference": da["mean"] - db["mean"],
            "cohens_d": d, "n": [na, nb]}


def mann_whitney(a, b):
    a, b = clean_nums(a), clean_nums(b)
    na, nb = len(a), len(b)
    if na == 0 or nb == 0:
        return {"test": "mann_whitney_u", "statistic": None, "p_value": None}
    r = ranks(a + b)
    ra = sum(r[:na])
    u_a = ra - na * (na + 1) / 2.0
    u = min(u_a, na * nb - u_a)
    mu = na * nb / 2.0
    # tie correction
    vals = sorted(a + b)
    tie_term, i = 0.0, 0
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and vals[j + 1] == vals[i]:
            j += 1
        t = j - i + 1
        if t > 1:
            tie_term += t ** 3 - t
        i = j + 1
    n = na + nb
    var = na * nb / 12.0 * ((n + 1) - tie_term / (n * (n - 1)))
    if var <= 0:
        return {"test": "mann_whitney_u", "statistic": u, "p_value": None,
                "note": "all values tied"}
    z = (u_a - mu) / math.sqrt(var)
    p = 2.0 * (1.0 - norm_cdf(abs(z)))
    return {"test": "mann_whitney_u", "statistic": u, "u_group1": u_a,
            "z": z, "p_value": p, "n": [na, nb],
            "rank_biserial_r": 1.0 - 2.0 * u / (na * nb)}


def anova(groups):
    """One-way ANOVA. groups: dict label -> values."""
    clean = {k: clean_nums(v) for k, v in groups.items() if clean_nums(v)}
    k = len(clean)
    n_total = sum(len(v) for v in clean.values())
    if k < 2 or n_total <= k:
        return {"test": "one_way_anova", "statistic": None, "p_value": None,
                "note": "need >=2 non-empty groups and n > k"}
    grand = sum(sum(v) for v in clean.values()) / n_total
    ssb = sum(len(v) * (sum(v) / len(v) - grand) ** 2 for v in clean.values())
    ssw = sum(sum((x - sum(v) / len(v)) ** 2 for x in v) for v in clean.values())
    dfb, dfw = k - 1, n_total - k
    if ssw == 0:
        return {"test": "one_way_anova", "statistic": None, "p_value": None,
                "note": "zero within-group variance"}
    f = (ssb / dfb) / (ssw / dfw)
    return {"test": "one_way_anova", "statistic": f, "df": [dfb, dfw],
            "p_value": f_pvalue(f, dfb, dfw),
            "eta_squared": ssb / (ssb + ssw) if ssb + ssw > 0 else None,
            "n": n_total, "k": k}


def kruskal_wallis(groups):
    clean = {k: clean_nums(v) for k, v in groups.items() if clean_nums(v)}
    k = len(clean)
    if k < 2:
        return {"test": "kruskal_wallis", "statistic": None, "p_value": None}
    all_vals, labels = [], []
    for lab, vals in clean.items():
        all_vals += vals
        labels += [lab] * len(vals)
    r = ranks(all_vals)
    n = len(all_vals)
    rank_sums = {}
    for lab, rv in zip(labels, r):
        rank_sums[lab] = rank_sums.get(lab, 0.0) + rv
    h = 12.0 / (n * (n + 1)) * sum(
        rank_sums[lab] ** 2 / len(clean[lab]) for lab in clean) - 3 * (n + 1)
    # tie correction
    vals = sorted(all_vals)
    tie_term, i = 0.0, 0
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and vals[j + 1] == vals[i]:
            j += 1
        t = j - i + 1
        if t > 1:
            tie_term += t ** 3 - t
        i = j + 1
    denom = 1.0 - tie_term / (n ** 3 - n) if n > 1 else 1.0
    if denom > 0:
        h = h / denom
    return {"test": "kruskal_wallis", "statistic": h, "df": k - 1,
            "p_value": chi2_pvalue(h, k - 1), "n": n, "k": k}


def chi_square(table):
    """table: list of rows of counts. Returns chi2, df, p, Cramer's V."""
    rows = len(table)
    cols = len(table[0]) if rows else 0
    if rows < 2 or cols < 2:
        return {"test": "chi_square", "statistic": None, "p_value": None}
    row_tot = [sum(r) for r in table]
    col_tot = [sum(table[i][j] for i in range(rows)) for j in range(cols)]
    n = sum(row_tot)
    if n == 0 or 0 in row_tot or 0 in col_tot:
        return {"test": "chi_square", "statistic": None, "p_value": None,
                "note": "empty row/column in contingency table"}
    chi2, min_expected = 0.0, None
    for i in range(rows):
        for j in range(cols):
            e = row_tot[i] * col_tot[j] / n
            min_expected = e if min_expected is None else min(min_expected, e)
            chi2 += (table[i][j] - e) ** 2 / e
    df = (rows - 1) * (cols - 1)
    v = math.sqrt(chi2 / (n * (min(rows, cols) - 1)))
    out = {"test": "chi_square", "statistic": chi2, "df": df,
           "p_value": chi2_pvalue(chi2, df), "cramers_v": v, "n": n,
           "min_expected_count": min_expected}
    if min_expected is not None and min_expected < 5:
        out["warning"] = ("minimum expected count %.2f < 5; chi-square "
                          "approximation may be unreliable" % min_expected)
    return out


def assumption_notes(groups):
    """Plain-language diagnostics that decide parametric vs rank test."""
    notes, recommend_rank = [], False
    for lab, vals in groups.items():
        d = describe(vals)
        if d["n"] < 8:
            notes.append("group %r has n=%d (<8): low power, prefer rank "
                         "test and report effect size" % (lab, d["n"]))
            recommend_rank = True
        if d["skewness"] is not None and abs(d["skewness"]) > 1.0:
            notes.append("group %r skewness=%.2f (|skew|>1): distribution "
                         "clearly non-normal" % (lab, d["skewness"]))
            recommend_rank = True
    sds = [describe(v)["sd"] for v in groups.values()
           if describe(v)["sd"]]
    if len(sds) >= 2 and min(sds) > 0 and max(sds) / min(sds) > 2.0:
        notes.append("largest/smallest group SD ratio = %.2f (>2): variances "
                     "unequal, Welch/ANOVA results need caution"
                     % (max(sds) / min(sds)))
    return {"notes": notes,
            "recommended_family": "rank" if recommend_rank else "parametric"}


# --------------------------------------------------------------------------
# Regression (OLS / ridge via normal equations) and kNN baseline
# --------------------------------------------------------------------------

def _solve(a, b):
    """Gaussian elimination with partial pivoting. Returns None if singular."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col and m[r][col] != 0:
                factor = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= factor * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def ols(X, y, feature_names, ridge=0.0):
    """X: list of feature rows (no intercept column). Returns fit summary."""
    n = len(y)
    p = len(feature_names)
    if n <= p + 1:
        return {"model": "ols", "error": "n=%d too small for %d features"
                % (n, p)}
    # design with intercept
    D = [[1.0] + list(row) for row in X]
    k = p + 1
    xtx = [[sum(D[r][i] * D[r][j] for r in range(n)) for j in range(k)]
           for i in range(k)]
    for i in range(1, k):
        xtx[i][i] += ridge
    xty = [sum(D[r][i] * y[r] for r in range(n)) for i in range(k)]
    beta = _solve(xtx, xty)
    if beta is None:
        return {"model": "ols", "error": "singular design matrix "
                "(collinear features); try ridge>0 or drop a feature"}
    yhat = [sum(D[r][i] * beta[i] for i in range(k)) for r in range(n)]
    resid = [y[r] - yhat[r] for r in range(n)]
    ybar = sum(y) / n
    sst = sum((v - ybar) ** 2 for v in y)
    sse = sum(e * e for e in resid)
    r2 = 1 - sse / sst if sst > 0 else None
    adj = (1 - (1 - r2) * (n - 1) / (n - p - 1)) if r2 is not None else None
    rmse = math.sqrt(sse / n)
    mae = sum(abs(e) for e in resid) / n
    return {"model": "ridge" if ridge else "ols", "ridge_lambda": ridge,
            "n": n, "features": feature_names,
            "intercept": beta[0],
            "coefficients": {feature_names[i]: beta[i + 1]
                             for i in range(p)},
            "r_squared": r2, "adj_r_squared": adj, "rmse": rmse,
            "mae": mae, "residual_sd": describe(resid)["sd"],
            "residual_skewness": describe(resid)["skewness"]}


def _standardise(X):
    if not X:
        return X, [], []
    p = len(X[0])
    means, sds = [], []
    for j in range(p):
        col = [row[j] for row in X]
        d = describe(col)
        means.append(d["mean"] or 0.0)
        sds.append(d["sd"] if d["sd"] else 1.0)
    Z = [[(row[j] - means[j]) / sds[j] for j in range(p)] for row in X]
    return Z, means, sds


def knn_cv(X, y_labels, k=5, folds=5):
    """Deterministic stratified kNN cross-validation (baseline model)."""
    n = len(y_labels)
    if n < folds * 2:
        return {"model": "knn", "error": "n=%d too small for %d-fold CV"
                % (n, folds)}
    Z, _, _ = _standardise(X)
    # stratified round-robin fold assignment in original row order
    counters, fold_of = {}, []
    for lab in y_labels:
        c = counters.get(lab, 0)
        fold_of.append(c % folds)
        counters[lab] = c + 1
    labels = sorted(set(y_labels), key=str)
    confusion = {str(a): {str(b): 0 for b in labels} for a in labels}
    correct = 0
    for f in range(folds):
        train = [i for i in range(n) if fold_of[i] != f]
        test = [i for i in range(n) if fold_of[i] == f]
        for i in test:
            dists = sorted(
                (sum((Z[i][j] - Z[t][j]) ** 2 for j in range(len(Z[i]))),
                 t) for t in train)
            votes = {}
            for _, t in dists[:k]:
                votes[y_labels[t]] = votes.get(y_labels[t], 0) + 1
            pred = max(sorted(votes, key=str), key=lambda lab: votes[lab])
            confusion[str(y_labels[i])][str(pred)] += 1
            if pred == y_labels[i]:
                correct += 1
    per_class = {}
    for lab in labels:
        tp = confusion[str(lab)][str(lab)]
        support = sum(confusion[str(lab)].values())
        predicted = sum(confusion[str(a)][str(lab)] for a in labels)
        per_class[str(lab)] = {
            "support": support,
            "recall": tp / support if support else None,
            "precision": tp / predicted if predicted else None}
    majority = max(counters.values()) / n
    return {"model": "knn", "k": k, "folds": folds, "n": n,
            "cv_accuracy": correct / n,
            "majority_class_baseline": majority,
            "confusion_matrix": confusion, "per_class": per_class,
            "note": "features standardised on the full sample before CV; "
                    "treat as a baseline, not a tuned model"}
