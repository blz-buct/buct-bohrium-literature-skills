#!/usr/bin/env python3
"""Predeclared, auditable statistical analysis for CSV, TSV and read-only SQLite.

The spec fixes methods before looking at p-values. Missing/non-numeric values are
excluded per analysis and counted; rows are never silently imputed or deduplicated.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, platform, re, shutil, sqlite3, sys, traceback
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
import numpy as np
import pandas as pd
import scipy
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SCHEMA = "stat-analysis-spec/1.0"

class SpecError(ValueError):
    pass

def dump_json(path, value):
    Path(path).write_text(json.dumps(clean(value), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")

def clean(x):
    if isinstance(x, dict): return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [clean(v) for v in x]
    if isinstance(x, np.ndarray): return clean(x.tolist())
    if isinstance(x, (np.integer,)): return int(x)
    if isinstance(x, (np.floating, float)):
        return float(x) if math.isfinite(float(x)) else None
    if isinstance(x, (np.bool_,)): return bool(x)
    if pd.isna(x) if not isinstance(x, (str, bytes)) else False: return None
    return x

def sha_file(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def sha_json(x): return hashlib.sha256(json.dumps(clean(x), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
def num(x): return None if x is None or not np.isfinite(x) else float(x)
def fmt(x): return "NA" if x is None or not np.isfinite(x) else f"{float(x):.6g}"

def load_spec(path):
    s = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if s.get("schema_version") != SCHEMA: raise SpecError(f"schema_version must be {SCHEMA}")
    if not str(s.get("sample_design", "")).strip(): raise SpecError("sample_design is required")
    if not isinstance(s.get("variables"), list) or not s["variables"]: raise SpecError("variables must be a non-empty list")
    names = []
    for v in s["variables"]:
        if not v.get("field") or v.get("type") not in {"numeric", "categorical"}: raise SpecError("each variable needs field and numeric/categorical type")
        if v["field"] in names: raise SpecError("duplicate variable declaration: " + v["field"])
        names.append(v["field"])
        if v["type"] == "numeric" and "unit" not in v: raise SpecError("numeric variable requires an explicit unit (use 'unknown' only with a limitation): " + v["field"])
    if not isinstance(s.get("analyses"), list): raise SpecError("analyses must be a list")
    a = float(s.get("alpha", 0.05))
    if not 0 < a < 1: raise SpecError("alpha must be in (0,1)")
    if s.get("duplicate_policy", "keep") not in {"keep", "exclude_exact_rows"}: raise SpecError("duplicate_policy must be keep or exclude_exact_rows")
    if s.get("multiple_comparison") not in {"none","holm"}: raise SpecError("multiple_comparison must be explicitly none or holm")
    ids=[]
    for item in s["analyses"]:
        if not isinstance(item,dict) or not item.get("method"): raise SpecError("each analysis requires a method")
        ident=item.get("id",item["method"])
        if ident in ids: raise SpecError("analysis ids defaulting to method must be unique: "+ident)
        ids.append(ident)
    figure_ids=[]
    for item in s.get("figures",[]):
        ident=item.get("id",f"figure_{len(figure_ids)+1}")
        if not re.match(r"^[A-Za-z0-9_-]+$",ident): raise SpecError("figure id must contain only letters, digits, underscore and hyphen")
        if ident in figure_ids: raise SpecError("duplicate figure id: "+ident)
        figure_ids.append(ident)
    return s

SQL_FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|vacuum|reindex|analyze|begin|commit|rollback|savepoint|release|truncate)\b", re.I)
PRAGMA_SAFE = re.compile(r"^PRAGMA\s+(?:main\s*\.\s*)?(table_info|table_xinfo|index_list|index_info|foreign_key_list|database_list|table_list)\s*(?:\([^;]+\))?\s*;?\s*$", re.I | re.S)
def validate_query(q):
    q = q.strip()
    if not q: raise SpecError("empty SQL query")
    # SQL comments are rejected: this makes token validation transparent.
    if "--" in q or "/*" in q or "*/" in q: raise SpecError("SQL comments are not accepted")
    if ";" in q[:-1] or q.count(";") > 1: raise SpecError("only one SQL statement is allowed")
    if SQL_FORBIDDEN.search(q): raise SpecError("read-only SQL: write/transaction statements are forbidden")
    if q.upper().startswith("PRAGMA"):
        if not PRAGMA_SAFE.match(q) or "=" in q: raise SpecError("only schema-inspection PRAGMA queries are allowed")
    elif not re.match(r"^SELECT\b", q, re.I): raise SpecError("only SELECT or schema-inspection PRAGMA is allowed")
    return q

def read_source(path, spec):
    p = Path(path).resolve()
    if not p.is_file(): raise SpecError("input file not found: " + str(p))
    ext = p.suffix.lower(); query = None
    if ext == ".csv": df = pd.read_csv(p)
    elif ext in {".tsv", ".tab"}: df = pd.read_csv(p, sep="\t")
    elif ext in {".sqlite", ".sqlite3", ".db"}:
        query = validate_query(spec.get("query", ""))
        uri = "file:" + quote(str(p).replace("\\", "/"), safe="/:") + "?mode=ro"
        try:
            con = sqlite3.connect(uri, uri=True)
            con.execute("PRAGMA query_only=ON")
            def authorizer(action, arg1, arg2, db, trigger):
                allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_PRAGMA}
                return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY
            con.set_authorizer(authorizer)
            df = pd.read_sql_query(query, con)
            con.close()
        except Exception as e:
            raise SpecError("read-only SQLite query failed: " + str(e)) from e
    else: raise SpecError("input must be CSV, TSV, .sqlite, .sqlite3 or .db")
    if df.shape[1] == 0: raise SpecError("input has no columns")
    declared = {v["field"] for v in spec["variables"]}
    missing = sorted(declared - set(df.columns))
    if missing: raise SpecError("declared fields absent from input/query: " + ", ".join(missing))
    return df, p, query

def variable(spec, field):
    for v in spec["variables"]:
        if v["field"] == field: return v
    raise SpecError("field is not declared in variables: " + str(field))

def unit(spec, field): return variable(spec, field).get("unit", "category")

def numeric(series):
    converted = pd.to_numeric(series, errors="coerce")
    return converted, int((series.notna() & converted.isna()).sum())

def exclusions(n_input, n_used, invalid=0, nonfinite=0, missing_group=0, duplicate_excluded=0, other=0):
    return {"input_rows": int(n_input), "analysis_rows": int(n_used), "missing_or_invalid_excluded": int(n_input-n_used-invalid-nonfinite-missing_group-duplicate_excluded-other), "nonnumeric_excluded": int(invalid), "nonfinite_excluded": int(nonfinite), "missing_group_excluded": int(missing_group), "exact_duplicate_rows_excluded": int(duplicate_excluded), "other_excluded": int(other), "rule": "complete cases for this analysis only; no zero imputation; exact duplicates " + ("excluded globally by explicit policy" if duplicate_excluded else "retained")}

def base(a, spec, method, design):
    return {"id": a.get("id", method), "method": method, "design": design, "alpha": float(spec.get("alpha", .05)), "status": "passed", "limitations": []}

def fail_soft(r, message):
    r["status"] = "partial"; r["p"] = None; r["limitations"].append(message)
    r["conclusion"] = "No valid inferential p-value is reported: " + message
    return r

def normal_test(x):
    x = np.asarray(x, float)
    if len(x) and np.all(x==x[0]): return {"status":"not_applicable","reason":"Shapiro-Wilk undefined for constant values","n":len(x)}
    if len(x) < 3: return {"status": "not_applicable", "reason": "Shapiro-Wilk requires n>=3", "n": len(x)}
    if len(x) > 5000: return {"status": "not_run", "reason": "Shapiro-Wilk restricted to n<=5000; inspect plots", "n": len(x)}
    z = stats.shapiro(x)
    return {"status": "run", "n": len(x), "statistic": num(z.statistic), "p": num(z.pvalue), "caution": "A normality test neither proves normality nor automatically selects another method."}

def levene_test(groups):
    if any(len(g) < 2 for g in groups): return {"status": "not_applicable", "reason": "Levene requires n>=2 in every group"}
    if all(np.var(g,ddof=1)==0 for g in groups): return {"status": "not_applicable", "reason": "all groups have zero variance; Levene statistic is undefined"}
    with np.errstate(divide="ignore",invalid="ignore"): z = stats.levene(*groups, center="median")
    if not np.isfinite(z.statistic) or not np.isfinite(z.pvalue): return {"status":"not_applicable","center":"median","reason":"Levene returned a non-finite statistic for the observed degenerate deviations"}
    return {"status": "run", "center": "median", "statistic": num(z.statistic), "p": num(z.pvalue), "caution": "Diagnostics inform interpretation; the predeclared method is not switched based on p."}

def hedges_g(x, y, alpha=.05):
    nx, ny = len(x), len(y); df = nx + ny - 2
    if df <= 1: return None, None
    sp = math.sqrt(((nx-1)*np.var(x, ddof=1)+(ny-1)*np.var(y, ddof=1))/df)
    if sp == 0: return None, None
    d = (np.mean(x)-np.mean(y))/sp
    J = 1-3/(4*df-1)
    g = J*d
    se = math.sqrt((nx+ny)/(nx*ny) + g*g/(2*df))
    crit=stats.norm.ppf(1-alpha/2)
    return num(g), [num(g-crit*se), num(g+crit*se)]

def independent(a, spec, df):
    method = a["method"]
    if method not in {"welch_t", "student_t", "mann_whitney"}: raise SpecError("unknown independent method")
    field, group = a.get("value"), a.get("group")
    variable(spec, field); variable(spec, group)
    work, invalid = numeric(df[field]); work = pd.DataFrame({"x": work, "g": df[group]})
    nonfinite = int(np.isinf(work.x.to_numpy(dtype=float, na_value=np.nan)).sum()); work = work.replace([np.inf,-np.inf], np.nan).dropna()
    levels = a.get("group_order") or sorted(work.g.unique().tolist(), key=str)
    if len(levels) != 2 or set(work.g.unique()) - set(levels): raise SpecError(f"{method} requires exactly two observed/declared groups; use ANOVA/Kruskal for three groups")
    x, y = [work.loc[work.g == g, "x"].to_numpy(float) for g in levels]
    r = base(a, spec, method, "two_independent_groups"); r.update({"value_field":field,"group_field":group,"unit":unit(spec,field),"group_order":[str(g) for g in levels],"n_groups":[len(x),len(y)],"exclusions":exclusions(len(df),len(work),invalid,nonfinite)})
    r["group_summaries"] = [{"level":str(g),"valid_n":len(v),"mean":num(np.mean(v)) if len(v) else None,"sd":num(np.std(v,ddof=1)) if len(v)>=2 else None,"unit":unit(spec,field)} for g,v in zip(levels,[x,y])]
    r["estimate_name"] = "mean_difference" if method != "mann_whitney" else "rank_biserial_correlation"
    r["effect_direction"] = f"positive means {levels[0]} > {levels[1]}"
    r["diagnostics"] = {"normality_by_group": {str(g): normal_test(z) for g,z in zip(levels,[x,y])}, "variance_homogeneity": levene_test([x,y])}
    r["effect_ci"] = None
    if min(len(x),len(y)) < (2 if method != "mann_whitney" else 1): return fail_soft(r,"insufficient non-missing observations in a group")
    r["estimate"] = num(np.mean(x)-np.mean(y)); r["statistic_name"] = "t" if method != "mann_whitney" else "Mann-Whitney U (first group)"
    if method in {"welch_t", "student_t"}:
        if np.var(x,ddof=1) == 0 or np.var(y,ddof=1) == 0:
            r["effect_size"], r["effect_name"] = hedges_g(x,y,r["alpha"])[0], "Hedges_g_pooled_SD"
            return fail_soft(r,"zero within-group variance makes the requested t statistic/CI non-finite; no p-value is fabricated")
        if method == "welch_t":
            vx,vy=np.var(x,ddof=1),np.var(y,ddof=1); se=math.sqrt(vx/len(x)+vy/len(y)); r["df"]=num(se**4/((vx/len(x))**2/(len(x)-1)+(vy/len(y))**2/(len(y)-1)))
        else:
            r["df"]=len(x)+len(y)-2; sp2=((len(x)-1)*np.var(x,ddof=1)+(len(y)-1)*np.var(y,ddof=1))/r["df"]; se=math.sqrt(sp2*(1/len(x)+1/len(y)))
        r["statistic"]=r["estimate"]/se; r["p"]=num(2*stats.t.sf(abs(r["statistic"]),r["df"])); crit=stats.t.ppf(1-r["alpha"]/2,r["df"]); r["ci"]=[num(r["estimate"]-crit*se),num(r["estimate"]+crit*se)]
        r["effect_size"],r["effect_ci"]=hedges_g(x,y,r["alpha"]); r["effect_name"]="Hedges_g_pooled_SD"
    else:
        z=stats.mannwhitneyu(x,y,alternative="two-sided",method="auto"); r["statistic"]=num(z.statistic); r["p"]=num(z.pvalue); r["df"]=None
        r["estimate"]=num(2*z.statistic/(len(x)*len(y))-1); r["ci"]=None; r["effect_size"]=r["estimate"]; r["effect_name"]="rank_biserial_correlation"
        r["limitations"].append("Mann-Whitney tests stochastic ordering/distributions, not automatically a median difference; no distribution-free effect CI is claimed.")
    r["effect_definition"] = "first minus second mean divided by pooled sample SD, small-sample corrected; effect CI is a normal approximation" if method != "mann_whitney" else "2*U_first/(n_first*n_second)-1"
    if method != "mann_whitney": r["effect_ci_method"] = "normal approximation using the Hedges-g sampling-variance approximation"
    return conclude(r,spec)

def paired_data(a,spec,df):
    if a.get("wide_fields"):
        fields=a["wide_fields"]
        if not isinstance(fields,list) or len(fields)!=2 or fields[0]==fields[1]: raise SpecError("wide_fields must contain two distinct before/after fields")
        f1,f2=fields
        variable(spec,f1); variable(spec,f2); x1,i1=numeric(df[f1]); x2,i2=numeric(df[f2]); invalid=int(((df[f1].notna()&x1.isna())|(df[f2].notna()&x2.isna())).sum()); nonfinite=int((np.isinf(x1)|np.isinf(x2)).sum()); z=pd.DataFrame({"a":x1,"b":x2}).replace([np.inf,-np.inf],np.nan).dropna(); levels=a.get("condition_order") or fields
        return z.a.to_numpy()-z.b.to_numpy(), levels, invalid, unit(spec,f1), nonfinite, len(z)
    field,condition,pair=a.get("value"),a.get("condition"),a.get("pair_id")
    variable(spec,field); variable(spec,condition); variable(spec,pair)
    x,invalid=numeric(df[field]); nonfinite=int(np.isinf(x).sum()); z=pd.DataFrame({"x":x,"condition":df[condition],"pair":df[pair]}).replace([np.inf,-np.inf],np.nan).dropna()
    levels=a.get("condition_order") or sorted(z.condition.unique().tolist(),key=str)
    if len(levels)!=2 or set(z.condition.unique())-set(levels): raise SpecError("paired analysis requires exactly two conditions")
    if z.duplicated(["pair","condition"]).any(): raise SpecError("duplicate pair_id/condition measurements are ambiguous; aggregate only with a predeclared rule")
    wide=z.pivot(index="pair",columns="condition",values="x").dropna(subset=levels)
    return wide[levels[0]].to_numpy(float)-wide[levels[1]].to_numpy(float),levels,invalid,unit(spec,field),nonfinite,len(wide)*2

def paired(a,spec,df):
    method=a["method"]
    if method not in {"paired_t","wilcoxon"}: raise SpecError("unknown paired method")
    d,levels,invalid,u,nonfinite,n_used=paired_data(a,spec,df); n=len(d)
    r=base(a,spec,method,"paired"); r.update({"condition_order":[str(x) for x in levels],"n_pairs":n,"unit":u,"exclusions":exclusions(len(df),n_used,invalid,nonfinite),"estimate_name":"mean_paired_difference" if method=="paired_t" else "median_paired_difference","effect_direction":f"positive means {levels[0]} - {levels[1]} > 0","diagnostics":{"paired_difference_normality":normal_test(d)},"effect_ci":None})
    if n < (2 if method=="paired_t" else 1): return fail_soft(r,"insufficient complete pairs")
    r["estimate"]=num(np.mean(d) if method=="paired_t" else np.median(d))
    if method=="paired_t":
        sd=np.std(d,ddof=1)
        if sd==0:
            r["effect_size"]=None; r["effect_name"]="Cohen_dz"
            return fail_soft(r,"zero variance of paired differences")
        se=sd/math.sqrt(n); r["df"]=n-1; r["statistic_name"]="t"; r["statistic"]=num(np.mean(d)/se); r["p"]=num(2*stats.t.sf(abs(r["statistic"]),r["df"])); crit=stats.t.ppf(1-r["alpha"]/2,r["df"]); r["ci"]=[num(r["estimate"]-crit*se),num(r["estimate"]+crit*se)]; r["effect_size"]=num(np.mean(d)/sd); r["effect_name"]="Cohen_dz"; r["effect_definition"]="mean paired difference / sample SD of paired differences"
    else:
        nonzero=d[d!=0]
        if len(nonzero)==0: return fail_soft(r,"all paired differences are zero")
        z=stats.wilcoxon(d,alternative="two-sided",zero_method="wilcox",method="auto"); r["statistic_name"]="Wilcoxon signed-rank W+"; r["statistic"]=num(z.statistic); r["p"]=num(z.pvalue); r["df"]=None; r["ci"]=None
        ranks=stats.rankdata(abs(nonzero)); wp=ranks[nonzero>0].sum(); wm=ranks[nonzero<0].sum(); r["effect_size"]=num((wp-wm)/(wp+wm)); r["effect_name"]="matched_rank_biserial"; r["effect_definition"]="(sum positive ranks - sum negative ranks) / all nonzero ranks"; r["limitations"].append("Wilcoxon assumes symmetric differences for a location interpretation; zeros discarded only by the declared Wilcoxon rule; no effect CI claimed.")
    return conclude(r,spec)

def holm(pvalues,family_size=None):
    p=np.asarray(pvalues,float); m=len(p); total=m if family_size is None else int(family_size)
    if total<m: raise ValueError("Holm family_size cannot be smaller than valid p-value count")
    order=np.argsort(p); adj=np.empty(m); running=0
    for rank,idx in enumerate(order):
        running=max(running,(total-rank)*p[idx]); adj[idx]=min(1,running)
    return adj

def group_values(a,spec,df,min_groups=3):
    field,g=a["value"],a["group"]; variable(spec,field); variable(spec,g); x,invalid=numeric(df[field]); nonfinite=int(np.isinf(x).sum()); z=pd.DataFrame({"x":x,"g":df[g]}).replace([np.inf,-np.inf],np.nan).dropna(); levels=a.get("group_order") or sorted(z.g.unique().tolist(),key=str)
    if len(levels)<min_groups or set(z.g.unique())-set(levels): raise SpecError(f"{a['method']} requires at least {min_groups} fully declared observed groups")
    return z,levels,invalid,nonfinite,field,g

def posthoc_rows(test_id,levels,z,kind,alpha):
    rows=[]
    for i in range(len(levels)):
        for j in range(i+1,len(levels)):
            a,b=levels[i],levels[j]; x=z.loc[z.g==a,"x"].to_numpy(float); y=z.loc[z.g==b,"x"].to_numpy(float)
            row={"test_id":test_id,"comparison":f"{a} vs {b}","level_1":str(a),"level_2":str(b),"n1":len(x),"n2":len(y),"direction":f"{a} - {b}"}
            if min(len(x),len(y))<2:
                row.update({"method":kind,"p_raw":None,"p_holm":None,"status":"partial","reason":"insufficient group n"}); rows.append(row); continue
            if kind=="student_t":
                nx,ny=len(x),len(y); dfree=nx+ny-2; sp2=((nx-1)*np.var(x,ddof=1)+(ny-1)*np.var(y,ddof=1))/dfree; est=np.mean(x)-np.mean(y)
                if sp2==0:
                    row.update({"method":kind,"estimate":num(est),"p_raw":None,"p_holm":None,"status":"partial","reason":"zero pooled variance; no post-hoc p-value is fabricated"}); rows.append(row); continue
                t=stats.ttest_ind(x,y,equal_var=True); se=math.sqrt(sp2*(1/nx+1/ny)); crit=stats.t.ppf(1-alpha/2,dfree); effect,_=hedges_g(x,y,alpha)
                row.update({"method":kind,"estimate":num(est),"ci_lower":num(est-crit*se),"ci_upper":num(est+crit*se),"statistic":num(t.statistic),"df":dfree,"p_raw":num(t.pvalue),"effect_size":effect,"effect_name":"Hedges_g_pooled_SD"})
            else:
                t=stats.mannwhitneyu(x,y,alternative="two-sided",method="auto"); effect=2*t.statistic/(len(x)*len(y))-1; row.update({"method":kind,"estimate":num(effect),"ci_lower":None,"ci_upper":None,"statistic":num(t.statistic),"df":None,"p_raw":num(t.pvalue),"effect_size":num(effect),"effect_name":"rank_biserial_correlation"})
            row["status"]="passed"; rows.append(row)
    valid=[i for i,row in enumerate(rows) if row.get("p_raw") is not None and np.isfinite(row["p_raw"])]
    if valid:
        adjusted=holm([rows[i]["p_raw"] for i in valid],family_size=len(rows))
        for i,p in zip(valid,adjusted): rows[i]["p_holm"]=num(p); rows[i]["significant_holm"]=bool(p<alpha)
    for row in rows: row["holm_family_size"]=len(rows); row["adjustment_scope"]="all pairwise comparisons within this omnibus-test family"
    return rows

def multigroup(a,spec,df):
    method=a["method"]
    z,levels,invalid,nonfinite,field,g=group_values(a,spec,df); groups=[z.loc[z.g==v,"x"].to_numpy(float) for v in levels]; N=sum(map(len,groups)); k=len(groups)
    r=base(a,spec,method,"one_way_independent_multigroup"); r.update({"value_field":field,"group_field":g,"unit":unit(spec,field),"group_order":[str(x) for x in levels],"n_groups":[len(x) for x in groups],"exclusions":exclusions(len(df),N,invalid,nonfinite),"diagnostics":{"normality_by_group":{str(v):normal_test(x) for v,x in zip(levels,groups)},"variance_homogeneity":levene_test(groups)},"ci":None,"effect_ci":None})
    r["group_summaries"]=[{"level":str(v),"valid_n":len(x),"mean":num(np.mean(x)) if len(x) else None,"sd":num(np.std(x,ddof=1)) if len(x)>=2 else None,"unit":unit(spec,field)} for v,x in zip(levels,groups)]
    if method=="anova":
        if min(map(len,groups))<2: return fail_soft(r,"ANOVA requires at least two observations per group")
        if all(np.var(x,ddof=1)==0 for x in groups): return fail_soft(r,"all within-group variances are zero")
        q=stats.f_oneway(*groups); overall=np.mean(z.x); ssb=sum(len(x)*(np.mean(x)-overall)**2 for x in groups); sst=((z.x-overall)**2).sum()
        r.update({"estimate_name":"between_group_sum_of_squares","estimate":num(ssb),"statistic_name":"F","statistic":num(q.statistic),"df":[k-1,N-k],"p":num(q.pvalue),"effect_size":num(ssb/sst) if sst>0 else None,"effect_name":"eta_squared","effect_definition":"SS_between / SS_total; proportion in this sample, not causal explained variance"})
    elif method=="kruskal":
        if min(map(len,groups))<1 or len(np.unique(z.x))<2: return fail_soft(r,"Kruskal-Wallis needs observations per group and variation overall")
        q=stats.kruskal(*groups); r.update({"estimate_name":"Kruskal_Wallis_H","estimate":num(q.statistic),"statistic_name":"H","statistic":num(q.statistic),"df":k-1,"p":num(q.pvalue),"effect_size":num((q.statistic-k+1)/(N-k)) if N>k else None,"effect_name":"epsilon_squared","effect_definition":"(H-k+1)/(N-k); may be negative; no truncation"})
    else: raise SpecError("multigroup method must be anova or kruskal")
    r["posthoc_method"]="pairwise Student t with Holm" if method=="anova" else "pairwise Mann-Whitney with Holm"
    return conclude(r,spec)

def categorical(a,spec,df):
    method=a["method"]; row,col=a["row"],a["column"]; variable(spec,row); variable(spec,col); z=df[[row,col]].dropna(); table=pd.crosstab(z[row],z[col])
    if table.shape[0]<2 or table.shape[1]<2: raise SpecError("categorical test requires at least a 2x2 observed table")
    r=base(a,spec,method,"independent_categorical_counts"); r.update({"row_field":row,"column_field":col,"n":int(table.to_numpy().sum()),"row_order":[str(x) for x in table.index],"column_order":[str(x) for x in table.columns],"table":table.to_numpy(int).tolist(),"exclusions":exclusions(len(df),len(z)),"estimate_name":"odds_ratio" if method=="fisher" else "contingency_table","effect_direction":"odds ratio >1 means column 2 vs 1 odds higher in row 1 than row 2" if method=="fisher" else "Cramer V is nonnegative and has no direction; interpret the contingency table and row/column order"})
    chi=stats.chi2_contingency(table.to_numpy(),correction=False); expected=chi.expected_freq; k=min(table.shape[0]-1,table.shape[1]-1); v=math.sqrt(chi.statistic/(table.to_numpy().sum()*k))
    r.update({"effect_size":num(v),"effect_name":"Cramers_V","effect_definition":"sqrt(chi-square/(n*min(rows-1,columns-1))) without bias correction","effect_ci":None,"diagnostics":{"expected_counts":expected.tolist(),"minimum_expected":num(expected.min()),"cells_expected_below_5":int((expected<5).sum()),"chi_square_approximation_adequate":bool(expected.min()>=1 and (expected>=5).mean()>=.8)}})
    if not r["diagnostics"]["chi_square_approximation_adequate"]: r["limitations"].append("Expected-cell criteria suggest the chi-square asymptotic approximation may be unreliable; this is not silently replaced with another test.")
    if method=="chi_square":
        r.update({"statistic_name":"Pearson_chi_square_without_continuity_correction","statistic":num(chi.statistic),"df":int(chi.dof),"p":num(chi.pvalue),"estimate":table.to_numpy(int).tolist(),"ci":None})
    elif method=="fisher":
        if table.shape!=(2,2): raise SpecError("Fisher exact is implemented only for 2x2; predeclare chi_square for larger tables")
        odds,p=stats.fisher_exact(table.to_numpy()); aa,bb,cc,dd=table.to_numpy().ravel(); se=math.sqrt(sum(1/x for x in [aa,bb,cc,dd])) if min(aa,bb,cc,dd)>0 else None
        r.update({"statistic_name":"sample_odds_ratio","statistic":num(odds),"df":None,"p":num(p),"estimate":num(odds),"ci":[num(math.exp(math.log(odds)-stats.norm.ppf(1-r["alpha"]/2)*se)),num(math.exp(math.log(odds)+stats.norm.ppf(1-r["alpha"]/2)*se))] if se and odds>0 and np.isfinite(odds) else None,"limitations":["Fisher p is exact conditional on margins; OR CI is Woolf large-sample and is not an exact interval."]})
    else: raise SpecError("categorical method must be chi_square or fisher")
    return conclude(r,spec)

def correlation(a,spec,df):
    method=a["method"]; f1,f2=a["x"],a["y"]; variable(spec,f1); variable(spec,f2); x,i1=numeric(df[f1]); y,i2=numeric(df[f2]); invalid=int(((df[f1].notna()&x.isna())|(df[f2].notna()&y.isna())).sum()); nonfinite=int((np.isinf(x)|np.isinf(y)).sum()); z=pd.DataFrame({"x":x,"y":y}).replace([np.inf,-np.inf],np.nan).dropna(); xx=z.x.to_numpy(float); yy=z.y.to_numpy(float); n=len(z)
    r=base(a,spec,method,"paired_observations_correlation"); r.update({"x_field":f1,"y_field":f2,"x_unit":unit(spec,f1),"y_unit":unit(spec,f2),"n":n,"exclusions":exclusions(len(df),n,invalid,nonfinite),"df":n-2,"estimate_name":method+"_correlation","effect_direction":"sign gives linear direction; no causality" if method=="pearson" else "sign gives monotonic rank-association direction; no causality","effect_name":method+"_r" if method=="pearson" else "Spearman_rho"})
    if n<3: return fail_soft(r,"correlation requires at least three complete pairs")
    if np.std(xx)==0 or np.std(yy)==0: return fail_soft(r,"zero variance in a correlation variable")
    q=stats.pearsonr(xx,yy) if method=="pearson" else stats.spearmanr(xx,yy); value=num(q.statistic); r.update({"estimate":value,"effect_size":value,"statistic_name":"t_approximation" if method=="pearson" else "auxiliary_t_approximation_for_rho","statistic":num(value*math.sqrt((n-2)/(1-value*value))) if abs(value)<1 else None,"p":num(q.pvalue)})
    if n>=4 and abs(value)<1:
        zz=np.arctanh(value); se=1/math.sqrt(n-3); crit=stats.norm.ppf(1-r["alpha"]/2); r["ci"]=[num(np.tanh(zz-crit*se)),num(np.tanh(zz+crit*se))]; r["effect_ci"]=r["ci"]
    else: r["ci"]=None; r["effect_ci"]=None; r["limitations"].append("Fisher-z CI unavailable at a boundary or with n<4.")
    r["effect_definition"]="Pearson product-moment r; Fisher-z CI" if method=="pearson" else "Spearman rank rho; reported CI is Fisher-z large-sample approximation"
    r["p_value_method"]="scipy.stats.pearsonr two-sided" if method=="pearson" else "scipy.stats.spearmanr two-sided asymptotic; auxiliary reported t does not redefine SciPy tie handling"
    r["limitations"].append("Pearson summarizes linear association; Spearman summarizes monotonic ranked association. Inspect scatterplot and influential points.")
    return conclude(r,spec)

def ols(a,spec,df):
    f1,f2=a["x"],a["y"]; variable(spec,f1); variable(spec,f2); x,i1=numeric(df[f1]); y,i2=numeric(df[f2]); invalid=int(((df[f1].notna()&x.isna())|(df[f2].notna()&y.isna())).sum()); nonfinite=int((np.isinf(x)|np.isinf(y)).sum()); z=pd.DataFrame({"x":x,"y":y}).replace([np.inf,-np.inf],np.nan).dropna(); xx=z.x.to_numpy(float); yy=z.y.to_numpy(float); n=len(z)
    r=base(a,spec,"ols_simple","simple_unpenalized_OLS"); r.update({"x_field":f1,"y_field":f2,"x_unit":unit(spec,f1),"y_unit":unit(spec,f2),"n":n,"exclusions":exclusions(len(df),n,invalid,nonfinite),"df":n-2,"estimate_name":"OLS_slope","effect_name":"slope_per_x_unit","effect_direction":f"change in {f2} ({unit(spec,f2)}) per one-unit increase in {f1} ({unit(spec,f1)})"})
    if n<3: return fail_soft(r,"simple OLS requires n>=3")
    if np.std(xx)==0: return fail_soft(r,"OLS slope undefined for zero-variance x")
    q=stats.linregress(xx,yy); r.update({"estimate":num(q.slope),"effect_size":num(q.slope),"statistic_name":"t_for_slope","statistic":num(q.slope/q.stderr) if q.stderr>0 else None,"p":num(q.pvalue),"ci":[num(q.slope-stats.t.ppf(1-r["alpha"]/2,n-2)*q.stderr),num(q.slope+stats.t.ppf(1-r["alpha"]/2,n-2)*q.stderr)],"effect_ci":None,"r_squared":num(q.rvalue**2),"intercept":num(q.intercept),"effect_definition":"unadjusted linear slope; R² is in-sample fit, not causality or out-of-sample prediction"})
    fitted=q.intercept+q.slope*xx; r["diagnostics"]={"residual_normality":normal_test(yy-fitted),"residual_mean":num(np.mean(yy-fitted)),"caution":"Residual plot, linearity, homoscedasticity and influential observations require inspection."}
    return conclude(r,spec)

def conclude(r,spec):
    if r.get("status")=="partial": return r
    p=r.get("p"); threshold=spec.get("practical_thresholds",{}).get(r["id"])
    sig=p is not None and p<r["alpha"]
    r["statistical_conclusion"]=("Evidence against the null at the predeclared alpha; this is not proof of truth or causation." if sig else "No statistically significant result at the predeclared alpha; absence of evidence is not evidence of exact equivalence.")
    if threshold is None: r["practical_conclusion"]="Practical importance was not prespecified as a numeric threshold; effect magnitude, CI, units and domain context must be judged separately."
    else:
        ci=r.get("ci"); t=float(threshold); r["practical_threshold_absolute_estimate"]=t
        r["practical_conclusion"]=("Entire CI exceeds the absolute practical threshold." if ci and min(abs(ci[0]),abs(ci[1]))>t and ci[0]*ci[1]>0 else "The estimate/CI does not establish that the absolute effect exceeds the prespecified practical threshold.")
    return r

DESCRIPTIVE_ROWS=[]
def descriptives(spec,df):
    rows=[]
    fields=spec.get("descriptives") or [v["field"] for v in spec["variables"] if v["type"]=="numeric"]
    for field in fields:
        v=variable(spec,field)
        if v["type"]!="numeric": continue
        x,invalid=numeric(df[field]); nonfinite=int(np.isinf(x.to_numpy(dtype=float,na_value=np.nan)).sum()); valid=x.replace([np.inf,-np.inf],np.nan).dropna().to_numpy(float); n=len(valid); missing=int(df[field].isna().sum()); mean=np.mean(valid) if n else None; sd=np.std(valid,ddof=1) if n>=2 else None; ci=[None,None]
        if n>=2 and sd is not None and np.isfinite(sd):
            se=sd/math.sqrt(n); crit=stats.t.ppf(1-float(spec.get("alpha",.05))/2,n-1); ci=[num(mean-crit*se),num(mean+crit*se)]
        q1,med,q3=np.percentile(valid,[25,50,75]) if n else (None,None,None); lo=q1-1.5*(q3-q1) if n else None; hi=q3+1.5*(q3-q1) if n else None
        rows.append({"field":field,"unit":v["unit"],"valid_n":n,"missing_n":missing,"nonnumeric_n":invalid,"nonfinite_n":nonfinite,"mean":num(mean),"sd":num(sd),"median":num(med),"q1":num(q1),"q3":num(q3),"iqr":num(q3-q1) if n else None,"mean_ci_lower":ci[0],"mean_ci_upper":ci[1],"ci_method":"two-sided Student t CI for mean; 1-alpha confidence","min":num(np.min(valid)) if n else None,"max":num(np.max(valid)) if n else None,"iqr_outlier_low_fence":num(lo),"iqr_outlier_high_fence":num(hi),"iqr_outlier_n":int(((valid<lo)|(valid>hi)).sum()) if n else 0,"outlier_policy":"flag only; not excluded automatically"})
    return rows

FIG_DATA={}
def figures(spec,df,out):
    records=[]
    for i,f in enumerate(spec.get("figures",[])):
        typ=f.get("type"); fid=f.get("id",f"figure_{i+1}"); fig,ax=plt.subplots(figsize=(7,4.6)); data={}
        if typ=="boxplot":
            field,g=f["field"],f["group"]; variable(spec,field); variable(spec,g); x,_=numeric(df[field]); z=pd.DataFrame({"x":x,"g":df[g]}).replace([np.inf,-np.inf],np.nan).dropna(); levels=f.get("group_order") or sorted(z.g.unique().tolist(),key=str); vals=[z.loc[z.g==v,"x"].to_numpy(float) for v in levels]; ax.boxplot(vals); ax.set_xticks(range(1,len(levels)+1)); ax.set_xticklabels([str(v) for v in levels]); ax.set_ylabel(field+" ("+unit(spec,field)+")"); data={"groups":[str(v) for v in levels],"values":[v.tolist() for v in vals]}
        elif typ=="histogram":
            field=f["field"],; field=field[0]; variable(spec,field); x,_=numeric(df[field]); vals=x.replace([np.inf,-np.inf],np.nan).dropna().to_numpy(float); bins=int(f.get("bins",10)); counts,edges=np.histogram(vals,bins=bins); ax.hist(vals,bins=bins); ax.set_xlabel(field+" ("+unit(spec,field)+")"); ax.set_ylabel("Count"); data={"field":field,"values":vals.tolist(),"histogram_counts":counts.tolist(),"histogram_edges":edges.tolist()}
        elif typ=="scatter":
            fx,fy=f["x"],f["y"]; variable(spec,fx); variable(spec,fy); x,_=numeric(df[fx]); y,_=numeric(df[fy]); z=pd.DataFrame({"x":x,"y":y}).replace([np.inf,-np.inf],np.nan).dropna(); ax.scatter(z.x,z.y,s=22,alpha=.75); ax.set_xlabel(fx+" ("+unit(spec,fx)+")"); ax.set_ylabel(fy+" ("+unit(spec,fy)+")"); data={"x_field":fx,"y_field":fy,"x":z.x.tolist(),"y":z.y.tolist()}
        else: plt.close(fig); raise SpecError("figure type must be boxplot, histogram or scatter")
        ax.set_title(f.get("title",fid)); fig.tight_layout(); data.update({"id":fid,"type":typ,"source":"analysis rows after explicit global duplicate policy; per-figure missing/nonfinite complete-case exclusion"}); dh=sha_json(data)
        path=out/(fid+".svg"); fig.savefig(path,format="svg",metadata={"Date":None,"Description":'<analysis-data hash="'+dh+'">'+json.dumps(clean(data),ensure_ascii=False,separators=(",",":"))+"</analysis-data>"}); plt.close(fig)
        records.append({"id":fid,"path":path.name,"type":typ,"data_sha256":dh,"data":data})
    return records

def markdown(spec,quality,desc,tests,figs,posthoc):
    lines=["# Statistical analysis report","","**Example/runtime status:** results below are computed from the input identified in run.json, not a prepared answer.","","## Design and data provenance","",f"- Sample design: {spec['sample_design']}",f"- Rows supplied to analysis after global duplicate policy: {quality['rows_analyzed']} (input {quality['rows_input']}).",f"- Exact duplicate rows: {quality['duplicate_rows_involved']} involved / {quality['extra_duplicate_rows']} beyond first; policy `{quality['duplicate_policy']}`; excluded {quality['duplicate_rows_excluded']}.","- Missing values are not converted to zero. Exclusions are complete-case per analysis. IQR outliers are flagged, not removed.","- Methods, alpha, comparisons and plots were fixed in analysis_spec.json; diagnostics never trigger a lower-p method switch.","","## Descriptive statistics","","CI is for the mean, not an individual-value range. SD uses n-1; IQR uses linear quantile interpolation.","","|Field|Unit|Valid n|Missing n|Mean|SD|Median|IQR|Mean 95%/declared CI|IQR outliers|","|---|---|---:|---:|---:|---:|---:|---:|---|---:|"]
    for d in desc: lines.append(f"|{d['field']}|{d['unit']}|{d['valid_n']}|{d['missing_n']}|{fmt(d['mean'])}|{fmt(d['sd'])}|{fmt(d['median'])}|{fmt(d['iqr'])}|[{fmt(d['mean_ci_lower'])}, {fmt(d['mean_ci_upper'])}]|{d['iqr_outlier_n']}|")
    lines += ["","## Inferential results","", "All intervals are two-sided at 1-alpha. Direction is first level minus second unless explicitly stated. Statistical significance does not establish practical importance, causality, transportability, or proof of a hypothesis."]
    for r in tests:
        lines += ["",f"### {r['id']}: {r['method']}","",f"- Status: **{r['status']}**; n: {r.get('n',r.get('n_pairs',r.get('n_groups','see exclusions')))}; exclusions: `{json.dumps(r.get('exclusions',{}),ensure_ascii=False)}`.",f"- Estimate ({r.get('estimate_name','estimate')}): `{fmt(r.get('estimate') if not isinstance(r.get('estimate'),list) else None)}`; CI: `{r.get('ci')}`.",f"- {r.get('statistic_name','statistic')}: `{fmt(r.get('statistic'))}`; df: `{r.get('df')}`; p: `{fmt(r.get('p'))}`; alpha: `{r['alpha']}`.",f"- Effect: {r.get('effect_name')} = `{fmt(r.get('effect_size'))}`; effect CI: `{r.get('effect_ci')}`.",f"- Definition/direction: {r.get('effect_definition','see method')}; {r.get('effect_direction','see group order')}.",f"- Interpretation: {r.get('conclusion',r.get('statistical_conclusion','No inferential conclusion.'))}",f"- Practical interpretation: {r.get('practical_conclusion','Not assessed because the inferential result is partial.')}"]
        if r.get("group_summaries"):
            lines.append("- Group summaries: "+"; ".join(f"{g['level']}: n={g['valid_n']}, mean={fmt(g['mean'])}, SD={fmt(g['sd'])} {g['unit']}" for g in r["group_summaries"])+".")
        if r["method"] in {"chi_square","fisher"}: lines.append(f"- Contingency table (rows {r['row_order']}, columns {r['column_order']}): `{r['table']}`.")
        family=[p for p in posthoc if p["test_id"]==r["id"]]
        if family:
            lines += ["",f"Post-hoc pairwise results within this omnibus family (n={family[0].get('holm_family_size')}); Holm-adjusted p controls this family:","","|Comparison|Estimate|CI|Raw p|Holm p|Effect|Status|","|---|---|---|---:|---:|---|---|"]
            for p in family: lines.append(f"|{p['comparison']}|{fmt(p.get('estimate'))}|[{fmt(p.get('ci_lower'))}, {fmt(p.get('ci_upper'))}]|{fmt(p.get('p_raw'))}|{fmt(p.get('p_holm'))}|{p.get('effect_name')}: {fmt(p.get('effect_size'))}|{p.get('status')}|")
        for lim in r.get("limitations",[]): lines.append("- Limitation: "+lim)
    lines += ["","## Assumptions and constraints","","See assumptions.json for Shapiro-Wilk, Levene, expected-cell counts and residual diagnostics. A non-significant diagnostic does not prove an assumption. Parametric conclusions remain conditional on design, independence, measurement validity and model fit. Mann-Whitney/Kruskal do not automatically compare medians; Fisher's exact OR CI is approximate.","","## Figures","","SVG figures plot only the recorded per-figure analysis values and embed their canonical data/hash for independent verification."]
    for f in figs: lines.append(f"- {f['path']}: {f['type']}; data SHA-256 `{f['data_sha256']}`.")
    lines += ["","## Reproduction and verification","","Run reproduce.py, then independently verify key values and SVG data with resources/verify_analysis.py. run.json records package versions, seed, source/query/spec hashes and exclusions. No benchmark score is claimed."]
    return "\n".join(lines)+"\n"

def write_failure(out,message,status="failed"):
    out.mkdir(parents=True,exist_ok=True); dump_json(out/"result.json",{"status":status,"pipeline_status":message,"uncertainty":[message],"artifacts":[]}); dump_json(out/"run.json",{"status":status,"error":message,"timestamp_utc":datetime.now(timezone.utc).isoformat()})

def run(data_path,spec_path,out):
    out.mkdir(parents=True,exist_ok=True); spec=load_spec(spec_path); raw,source,query=read_source(data_path,spec); n_input=len(raw)
    dup_involved=int(raw.duplicated(keep=False).sum()); extra=int(raw.duplicated().sum()); policy=spec.get("duplicate_policy","keep"); dup_excluded=extra if policy=="exclude_exact_rows" else 0; df=raw.drop_duplicates().copy() if dup_excluded else raw.copy(); unknown=[v["field"] for v in spec["variables"] if v["type"]=="numeric" and str(v["unit"]).lower() in {"unknown","?",""}]
    raw.to_csv(out/"raw_snapshot.csv",index=False); shutil.copyfile(spec_path,out/"analysis_spec.json")
    desc=descriptives(spec,df); pd.DataFrame(desc).to_csv(out/"descriptives.csv",index=False)
    tests=[]; all_post=[]
    for a in spec["analyses"]:
        if not a.get("method"): raise SpecError("analysis method is required")
        m=a["method"]
        if m in {"welch_t","student_t","mann_whitney"}: r=independent(a,spec,df)
        elif m in {"paired_t","wilcoxon"}: r=paired(a,spec,df)
        elif m in {"anova","kruskal"}:
            r=multigroup(a,spec,df)
            if spec["multiple_comparison"]=="holm":
                z_post,native_levels,_,_,_,_=group_values(a,spec,df); all_post.extend(posthoc_rows(r["id"],native_levels,z_post,"student_t" if m=="anova" else "mann_whitney",r["alpha"]))
            else: r["posthoc_method"]="none by predeclared specification"; r["limitations"].append("No pairwise post-hoc tests were requested; the omnibus result does not identify pair differences.")
        elif m in {"chi_square","fisher"}: r=categorical(a,spec,df)
        elif m in {"pearson","spearman"}: r=correlation(a,spec,df)
        elif m=="ols_simple": r=ols(a,spec,df)
        else: raise SpecError("unsupported analysis method: "+str(m))
        if policy=="exclude_exact_rows":
            ex=r["exclusions"]; ex["input_rows"]=n_input; ex["exact_duplicate_rows_excluded"]=dup_excluded
            ex["missing_or_invalid_excluded"]=n_input-ex["analysis_rows"]-ex["nonnumeric_excluded"]-ex["nonfinite_excluded"]-ex["missing_group_excluded"]-ex["other_excluded"]-dup_excluded
        tests.append(r)
    post_cols=["test_id","comparison","level_1","level_2","method","n1","n2","estimate","ci_lower","ci_upper","statistic","df","p_raw","p_holm","significant_holm","effect_size","effect_name","direction","status","reason","holm_family_size","adjustment_scope"]
    if all_post: pd.DataFrame(all_post).reindex(columns=post_cols).to_csv(out/"posthoc.csv",index=False)
    figs=figures(spec,df,out); quality={"rows_input":n_input,"rows_analyzed":len(df),"duplicate_policy":policy,"duplicate_rows_involved":dup_involved,"extra_duplicate_rows":extra,"duplicate_rows_excluded":dup_excluded,"outlier_policy":"IQR flags in descriptives; no automatic removal","unknown_unit_fields":unknown,"all_missing_numeric_fields":[d["field"] for d in desc if d["valid_n"]==0]}
    assumptions={"alpha":float(spec.get("alpha",.05)),"multiple_comparison":spec.get("multiple_comparison","holm" if all_post else "none"),"selection_rule":"methods fixed before execution; diagnostic p-values never choose a replacement method","tests":{r["id"]:r.get("diagnostics",{}) for r in tests},"quality":quality}
    dump_json(out/"assumptions.json",assumptions)
    overall="partial" if unknown or any(d["valid_n"]==0 for d in desc) or any(r["status"]!="passed" for r in tests) else "passed"
    payload={"schema_version":"stat-analysis-results/1.0","title":spec.get("title","Statistical analysis"),"status":overall,"quality":quality,"descriptives":desc,"tests":tests,"posthoc":all_post,"figures":figs,"spec_sha256":sha_file(spec_path)}
    dump_json(out/"analysis-results.json",payload)
    report=markdown(spec,quality,desc,tests,figs,all_post); (out/"analysis-results.md").write_text(report,encoding="utf-8")
    runinfo={"status":overall,"timestamp_utc":datetime.now(timezone.utc).isoformat(),"seed":int(spec.get("seed",0)),"seed_used":"recorded for reproducibility; no randomized method is used","source":{"path":str(source),"bytes":source.stat().st_size,"sha256":sha_file(source),"query":query,"query_sha256":hashlib.sha256(query.encode()).hexdigest() if query else None},"raw_snapshot":{"path":"raw_snapshot.csv","sha256":sha_file(out/"raw_snapshot.csv"),"rows":n_input},"spec_sha256":sha_file(spec_path),"environment":{"python":sys.version,"platform":platform.platform(),"numpy":np.__version__,"pandas":pd.__version__,"scipy":scipy.__version__,"matplotlib":matplotlib.__version__},"quality":quality,"analysis_exclusions":{r["id"]:r.get("exclusions") for r in tests},"report_sha256":sha_file(out/"analysis-results.md")}
    dump_json(out/"run.json",runinfo)
    repro=REPRODUCE.replace("__SOURCE__",json.dumps(str(source))).replace("__SPEC_HASH__",json.dumps(runinfo["spec_sha256"]))
    (out/"reproduce.py").write_text(repro,encoding="utf-8")
    dump_json(out/"result.json",{"case_id":spec.get("case_id"),"status":overall,"pipeline_status":"statistical analysis computed; dynamic official fields are finalized by harbor_case.py","summary":{"tests":len(tests),"figures":len(figs),"rows_input":n_input,"rows_analyzed":len(df)},"report_path":"analysis-results.md","analysis_results_path":"analysis-results.json","descriptives_path":"descriptives.csv","posthoc_path":"posthoc.csv" if all_post else None,"assumptions_path":"assumptions.json","reproduce_path":"reproduce.py","uncertainty":(["Unknown units: "+", ".join(unknown)] if unknown else [])+(["No valid observations for: "+", ".join(quality["all_missing_numeric_fields"])] if quality["all_missing_numeric_fields"] else [])+(["Exact duplicate rows were retained; confirm that they represent independent observations before interpreting df and uncertainty."] if extra and policy=="keep" else []),"sources":[{"path":str(source),"sha256":runinfo["source"]["sha256"],"query":query}]})
    return payload

REPRODUCE='''#!/usr/bin/env python3
"""Re-run the recorded analysis and independently verify values and SVG data."""
import argparse, hashlib, os, subprocess, sys
from pathlib import Path
SOURCE = __SOURCE__
SPEC_SHA256 = __SPEC_HASH__
def main():
    p=argparse.ArgumentParser(); p.add_argument("--data",default=SOURCE); p.add_argument("--analyzer"); p.add_argument("--verifier"); p.add_argument("--output-dir",default="reproduction"); a=p.parse_args()
    here=Path(__file__).resolve().parent
    def locate(given,name):
        candidates=[given,os.environ.get("STAT_"+name.upper()),"/skills/weekly-skill/resources/"+name,here.parent/"resources"/name,Path.cwd()/"resources"/name]
        for c in candidates:
            if c and Path(c).is_file(): return str(Path(c).resolve())
        raise SystemExit("Provide --"+name.replace(".py","").replace("_","-")+" or STAT_"+name.upper())
    analyzer=locate(a.analyzer,"analyze.py"); verifier=locate(a.verifier,"verify_analysis.py")
    if hashlib.sha256((here/"analysis_spec.json").read_bytes()).hexdigest()!=SPEC_SHA256: raise SystemExit("analysis_spec.json hash mismatch")
    out=Path(a.output_dir).resolve(); cmd=[sys.executable,analyzer,"--data",a.data,"--spec",str(here/"analysis_spec.json"),"--output-dir",str(out)]
    subprocess.run(cmd,check=True); subprocess.run([sys.executable,verifier,"--output-dir",str(out)],check=True)
    print("Reproduction and independent verification passed:",out)
if __name__=="__main__": main()
'''

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--data",required=True); p.add_argument("--spec",required=True); p.add_argument("--output-dir",required=True); a=p.parse_args()
    try:
        payload=run(a.data,a.spec,Path(a.output_dir)); print(json.dumps({"status":payload["status"],"tests":len(payload["tests"]),"figures":len(payload["figures"]),"output_dir":a.output_dir},ensure_ascii=False)); return 0 if payload["status"]!="failed" else 1
    except Exception as e:
        write_failure(Path(a.output_dir),str(e)); print("ANALYSIS REJECTED: "+str(e),file=sys.stderr); return 2
if __name__=="__main__": raise SystemExit(main())
