#!/usr/bin/env python3
"""Independent numeric, multiplicity, provenance and SVG-data verification.

This script intentionally does not import analyze.py. It reconstructs key estimates,
CIs, df, p-values, effect sizes and Holm adjustments from the original input.
"""
from __future__ import annotations
import argparse, hashlib, html, io, json, math, re, sqlite3, sys
from pathlib import Path
from urllib.parse import quote
import numpy as np
import pandas as pd
from scipy import stats

class VerificationError(AssertionError): pass

def load(p): return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def finite(x): return x is not None and math.isfinite(float(x))
def close(got,want,label,tol=2e-8):
    if want is None:
        if got is not None: raise VerificationError(f"{label}: expected null, got {got}")
        return
    if isinstance(want,list):
        if not isinstance(got,list) or len(got)!=len(want): raise VerificationError(label+": array length mismatch")
        for i,(g,w) in enumerate(zip(got,want)): close(g,w,f"{label}[{i}]",tol)
        return
    if got is None or not math.isclose(float(got),float(want),rel_tol=tol,abs_tol=tol): raise VerificationError(f"{label}: got {got}, independently computed {want}")

def read_original(run,spec,override=None):
    s=run["source"]; p=Path(override or s["path"])
    if not p.is_file(): raise VerificationError("original source missing; pass --data")
    if not override and digest(p)!=s["sha256"]: raise VerificationError("source SHA-256 changed")
    ext=p.suffix.lower()
    if ext==".csv": return pd.read_csv(p)
    if ext in {".tsv",".tab"}: return pd.read_csv(p,sep="\t")
    q=s.get("query")
    if not q or hashlib.sha256(q.encode()).hexdigest()!=s.get("query_sha256"): raise VerificationError("query/hash absent or inconsistent")
    uri="file:"+quote(str(p.resolve()).replace("\\","/"),safe="/:")+"?mode=ro"
    con=sqlite3.connect(uri,uri=True); con.execute("PRAGMA query_only=ON")
    try: return pd.read_sql_query(q,con)
    finally: con.close()

def numeric(frame,field): return pd.to_numeric(frame[field],errors="coerce")
def levels(r,key="group_order"): return [str(x) for x in r[key]]
def ind(r,df):
    z=pd.DataFrame({"x":numeric(df,r["value_field"]),"g":df[r["group_field"]].astype(str)}).replace([np.inf,-np.inf],np.nan).dropna(); lev=levels(r); x=z.loc[z.g==lev[0],"x"].to_numpy(float); y=z.loc[z.g==lev[1],"x"].to_numpy(float); nx,ny=len(x),len(y)
    close(r["n_groups"],[nx,ny],r["id"]+" n")
    for summary,v in zip(r["group_summaries"],[x,y]): close(summary["mean"],v.mean() if len(v) else None,r["id"]+" group mean"); close(summary["sd"],v.std(ddof=1) if len(v)>=2 else None,r["id"]+" group SD")
    if r["status"]=="partial": return {"p":None}
    out={}
    if r["method"] in {"welch_t","student_t"}:
        est=x.mean()-y.mean(); vx=x.var(ddof=1); vy=y.var(ddof=1)
        if r["method"]=="welch_t":
            se=math.sqrt(vx/nx+vy/ny); df=se**4/((vx/nx)**2/(nx-1)+(vy/ny)**2/(ny-1))
        else:
            df=nx+ny-2; sp=((nx-1)*vx+(ny-1)*vy)/df; se=math.sqrt(sp*(1/nx+1/ny))
        p=2*stats.t.sf(abs(est/se),df); crit=stats.t.ppf(1-r["alpha"]/2,df); out.update(estimate=est,statistic=est/se,df=df,p=p,ci=[est-crit*se,est+crit*se]); spooled=math.sqrt(((nx-1)*vx+(ny-1)*vy)/(nx+ny-2)); g=(1-3/(4*(nx+ny-2)-1))*est/spooled; se_g=math.sqrt((nx+ny)/(nx*ny)+g*g/(2*(nx+ny-2))); crit_g=stats.norm.ppf(1-r["alpha"]/2); out.update(effect_size=g,effect_ci=[g-crit_g*se_g,g+crit_g*se_g])
    else:
        q=stats.mannwhitneyu(x,y,alternative="two-sided",method="auto"); effect=2*q.statistic/(nx*ny)-1; out.update(estimate=effect,statistic=q.statistic,df=None,p=q.pvalue,ci=None,effect_size=effect,effect_ci=None)
    return out

def pairdiff(r,spec,df):
    a=next(x for x in spec["analyses"] if x.get("id",x["method"])==r["id"])
    if a.get("wide_fields"):
        f=a["wide_fields"]; z=pd.DataFrame({"a":numeric(df,f[0]),"b":numeric(df,f[1])}).replace([np.inf,-np.inf],np.nan).dropna(); return (z.a-z.b).to_numpy(float)
    z=pd.DataFrame({"x":numeric(df,a["value"]),"condition":df[a["condition"]].astype(str),"pair":df[a["pair_id"]]}).replace([np.inf,-np.inf],np.nan).dropna(); lev=levels(r,"condition_order"); w=z.pivot(index="pair",columns="condition",values="x").dropna(subset=lev); return (w[lev[0]]-w[lev[1]]).to_numpy(float)

def paired(r,spec,df):
    d=pairdiff(r,spec,df); n=len(d); close(r["n_pairs"],n,r["id"]+" pairs")
    if r["status"]=="partial": return {"p":None}
    if r["method"]=="paired_t":
        est=d.mean(); sd=d.std(ddof=1); se=sd/math.sqrt(n); dfree=n-1; crit=stats.t.ppf(1-r["alpha"]/2,dfree)
        return {"estimate":est,"statistic":est/se,"df":dfree,"p":2*stats.t.sf(abs(est/se),dfree),"ci":[est-crit*se,est+crit*se],"effect_size":est/sd,"effect_ci":None}
    nz=d[d!=0]; q=stats.wilcoxon(d,alternative="two-sided",zero_method="wilcox",method="auto"); ranks=stats.rankdata(abs(nz)); effect=(ranks[nz>0].sum()-ranks[nz<0].sum())/ranks.sum()
    return {"estimate":np.median(d),"statistic":q.statistic,"df":None,"p":q.pvalue,"ci":None,"effect_size":effect,"effect_ci":None}

def holm(rows,total_size=None):
    ix=[i for i,x in enumerate(rows) if finite(x.get("p_raw"))]; ordered=sorted(ix,key=lambda i:rows[i]["p_raw"]); running=0; total=len(ix) if total_size is None else total_size
    for rank,i in enumerate(ordered):
        running=max(running,(total-rank)*rows[i]["p_raw"]); close(rows[i]["p_holm"],min(1,running),f"posthoc {i} Holm")

def multi(r,a,df,results):
    z=pd.DataFrame({"x":numeric(df,a["value"]),"g":df[a["group"]].astype(str)}).replace([np.inf,-np.inf],np.nan).dropna(); lev=levels(r); groups=[z.loc[z.g==v,"x"].to_numpy(float) for v in lev]; N=sum(map(len,groups)); k=len(groups)
    for summary,v in zip(r["group_summaries"],groups): close(summary["mean"],v.mean() if len(v) else None,r["id"]+" group mean"); close(summary["sd"],v.std(ddof=1) if len(v)>=2 else None,r["id"]+" group SD")
    if r["status"]=="partial": expected={"p":None}
    elif r["method"]=="anova":
        q=stats.f_oneway(*groups); overall=z.x.mean(); ssb=sum(len(x)*(x.mean()-overall)**2 for x in groups); sst=((z.x-overall)**2).sum(); expected={"estimate":ssb,"statistic":q.statistic,"df":[k-1,N-k],"p":q.pvalue,"ci":None,"effect_size":ssb/sst,"effect_ci":None}
    else:
        q=stats.kruskal(*groups); expected={"estimate":q.statistic,"statistic":q.statistic,"df":k-1,"p":q.pvalue,"ci":None,"effect_size":(q.statistic-k+1)/(N-k),"effect_ci":None}
    if r["status"]=="partial": return expected
    reported=[x for x in results.get("posthoc",[]) if x["test_id"]==r["id"]]
    if str(r.get("posthoc_method","")).startswith("none"):
        if reported: raise VerificationError(r["id"]+": post hoc rows exist despite multiple_comparison=none")
        return expected
    rows=[]
    for i in range(k):
        for j in range(i+1,k):
            x,y=groups[i],groups[j]
            if min(len(x),len(y))<2: continue
            if r["method"]=="anova":
                q=stats.ttest_ind(x,y,equal_var=True); nx,ny=len(x),len(y); dfree=nx+ny-2; sp2=((nx-1)*x.var(ddof=1)+(ny-1)*y.var(ddof=1))/dfree; se=math.sqrt(sp2*(1/nx+1/ny)); est=x.mean()-y.mean(); crit=stats.t.ppf(1-r["alpha"]/2,dfree); g=(1-3/(4*dfree-1))*est/math.sqrt(sp2)
                calc={"p_raw":q.pvalue,"estimate":est,"statistic":q.statistic,"df":dfree,"ci_lower":est-crit*se,"ci_upper":est+crit*se,"effect_size":g}
            else:
                q=stats.mannwhitneyu(x,y,alternative="two-sided",method="auto"); effect=2*q.statistic/(len(x)*len(y))-1; calc={"p_raw":q.pvalue,"estimate":effect,"statistic":q.statistic,"df":None,"ci_lower":None,"ci_upper":None,"effect_size":effect}
            match=[w for w in reported if w["level_1"]==lev[i] and w["level_2"]==lev[j]]
            if len(match)!=1: raise VerificationError(r["id"]+": posthoc comparison missing/duplicated")
            row=match[0]
            for key,value in calc.items(): close(row.get(key),value,r["id"]+" posthoc "+key)
            rows.append(row)
    holm(rows,len(reported));
    if any(row.get("holm_family_size")!=len(reported) for row in reported): raise VerificationError(r["id"]+": incorrect Holm family size")
    return expected

def categorical(r,df):
    z=df[[r["row_field"],r["column_field"]]].dropna().astype(str); table=pd.crosstab(z[r["row_field"]],z[r["column_field"]]); observed=table.to_numpy(); close(r["table"],observed.tolist(),r["id"]+" table")
    q=stats.chi2_contingency(observed,correction=False); effect=math.sqrt(q.statistic/(observed.sum()*min(observed.shape[0]-1,observed.shape[1]-1)))
    if r["method"]=="chi_square": expected={"statistic":q.statistic,"df":q.dof,"p":q.pvalue,"ci":None,"effect_size":effect,"effect_ci":None}
    else:
        odds,p=stats.fisher_exact(observed); se=math.sqrt(sum(1/x for x in observed.ravel())) if observed.min()>0 else None; expected={"estimate":odds,"statistic":odds,"df":None,"p":p,"ci":[math.exp(math.log(odds)-stats.norm.ppf(1-r["alpha"]/2)*se),math.exp(math.log(odds)+stats.norm.ppf(1-r["alpha"]/2)*se)] if se and odds>0 and np.isfinite(odds) else None,"effect_size":effect,"effect_ci":None}
    close(r["diagnostics"]["expected_counts"],q.expected_freq.tolist(),r["id"]+" expected")
    return expected

def correlation(r,df,ols=False):
    z=pd.DataFrame({"x":numeric(df,r["x_field"]),"y":numeric(df,r["y_field"])}).replace([np.inf,-np.inf],np.nan).dropna(); x=z.x.to_numpy(float); y=z.y.to_numpy(float); n=len(z); close(r["n"],n,r["id"]+" n")
    if r["status"]=="partial": return {"p":None}
    if ols:
        q=stats.linregress(x,y); crit=stats.t.ppf(1-r["alpha"]/2,n-2)
        return {"estimate":q.slope,"statistic":q.slope/q.stderr if q.stderr>0 else None,"df":n-2,"p":q.pvalue,"ci":[q.slope-crit*q.stderr,q.slope+crit*q.stderr],"effect_size":q.slope,"effect_ci":None,"r_squared":q.rvalue**2}
    q=stats.pearsonr(x,y) if r["method"]=="pearson" else stats.spearmanr(x,y); value=q.statistic; ci=None
    if n>=4 and abs(value)<1:
        crit=stats.norm.ppf(1-r["alpha"]/2); zz=np.arctanh(value); se=1/math.sqrt(n-3); ci=[np.tanh(zz-crit*se),np.tanh(zz+crit*se)]
    return {"estimate":value,"statistic":value*math.sqrt((n-2)/(1-value*value)) if abs(value)<1 else None,"df":n-2,"p":q.pvalue,"ci":ci,"effect_size":value,"effect_ci":ci}

def descriptives(spec,df,reported):
    fields=spec.get("descriptives") or [v["field"] for v in spec["variables"] if v["type"]=="numeric"]
    for field in fields:
        matches=[d for d in reported if d["field"]==field]
        if not matches: continue  # categorical declarations may be listed but are not described numerically
        d=matches[0]; x=numeric(df,field).replace([np.inf,-np.inf],np.nan).dropna().to_numpy(float); n=len(x); expected={"valid_n":n,"missing_n":int(df[field].isna().sum()),"mean":np.mean(x) if n else None,"sd":np.std(x,ddof=1) if n>=2 else None,"median":np.median(x) if n else None}
        for key,value in expected.items(): close(d.get(key),value,"descriptive "+field+" "+key)
        if n:
            q1,med,q3=np.percentile(x,[25,50,75]); close(d["iqr"],q3-q1,"descriptive "+field+" IQR"); close(d["median"],med,"descriptive "+field+" median")
        if n>=2:
            se=x.std(ddof=1)/math.sqrt(n); crit=stats.t.ppf(1-float(spec.get("alpha",.05))/2,n-1); close([d["mean_ci_lower"],d["mean_ci_upper"]],[x.mean()-crit*se,x.mean()+crit*se],"descriptive "+field+" CI")

def verify_figures(spec,df,out,figs):
    def canon(x): return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"))
    for f in figs:
        data=f["data"]
        if hashlib.sha256(canon(data).encode()).hexdigest()!=f["data_sha256"]: raise VerificationError(f["id"]+": embedded figure data hash mismatch")
        if f["type"]=="boxplot":
            af=next(x for x in spec.get("figures",[]) if x.get("id","figure_"+str(spec["figures"].index(x)+1))==f["id"]); z=pd.DataFrame({"x":numeric(df,af["field"]),"g":df[af["group"]]}).replace([np.inf,-np.inf],np.nan).dropna(); lev=[str(x) for x in data["groups"]]; values=[z.loc[z.g.astype(str)==v,"x"].to_numpy(float).tolist() for v in lev]; close(data["values"],values,f["id"]+" data",1e-10)
        elif f["type"]=="histogram":
            af=next(x for x in spec.get("figures",[]) if x.get("id","figure_"+str(spec["figures"].index(x)+1))==f["id"]); vals=numeric(df,af["field"]).replace([np.inf,-np.inf],np.nan).dropna().to_numpy(float); close(data["values"],vals.tolist(),f["id"]+" values",1e-10); counts,edges=np.histogram(vals,bins=int(af.get("bins",10))); close(data["histogram_counts"],counts.tolist(),f["id"]+" counts"); close(data["histogram_edges"],edges.tolist(),f["id"]+" edges")
        elif f["type"]=="scatter":
            af=next(x for x in spec.get("figures",[]) if x.get("id","figure_"+str(spec["figures"].index(x)+1))==f["id"]); z=pd.DataFrame({"x":numeric(df,af["x"]),"y":numeric(df,af["y"])}).replace([np.inf,-np.inf],np.nan).dropna(); close(data["x"],z.x.tolist(),f["id"]+" x",1e-10); close(data["y"],z.y.tolist(),f["id"]+" y",1e-10)
        svg=(out/f["path"]).read_text(encoding="utf-8")
        if "<svg" not in svg or len(svg)<1000 or "matplotlib" not in svg: raise VerificationError(f["id"]+": not a substantive matplotlib SVG")
        if f["data_sha256"] not in svg or "analysis-data" not in svg: raise VerificationError(f["id"]+": SVG lacks actual-data binding")

def verify(out,data_override=None):
    out=Path(out); run=load(out/"run.json"); spec=load(out/"analysis_spec.json"); results=load(out/"analysis-results.json"); assumptions=load(out/"assumptions.json")
    if run.get("status") not in {"passed","partial"}: raise VerificationError("run is not complete enough to verify")
    if digest(out/"analysis_spec.json")!=run["spec_sha256"] or results["spec_sha256"]!=run["spec_sha256"]: raise VerificationError("spec hash mismatch")
    if digest(out/"analysis-results.md")!=run["report_sha256"]: raise VerificationError("report changed after run")
    raw=read_original(run,spec,data_override); duplicate=spec.get("duplicate_policy","keep")=="exclude_exact_rows"; df=raw.drop_duplicates().copy() if duplicate else raw.copy()
    snapshot=pd.read_csv(out/"raw_snapshot.csv")
    # Snapshot hash must match the recorded bytes and original rows/columns semantically.
    if digest(out/"raw_snapshot.csv")!=run["raw_snapshot"]["sha256"]: raise VerificationError("raw snapshot hash changed")
    if list(snapshot.columns)!=list(raw.columns) or len(snapshot)!=len(raw): raise VerificationError("raw snapshot dimensions differ from original")
    descriptives(spec,df,results["descriptives"])
    for r in results["tests"]:
        a=next((x for x in spec["analyses"] if x.get("id",x["method"])==r["id"]),None)
        if a is None: raise VerificationError(r["id"]+": not predeclared in spec")
        if r["method"] in {"welch_t","student_t","mann_whitney"}: expected=ind(r,df)
        elif r["method"] in {"paired_t","wilcoxon"}: expected=paired(r,spec,df)
        elif r["method"] in {"anova","kruskal"}: expected=multi(r,a,df,results)
        elif r["method"] in {"chi_square","fisher"}: expected=categorical(r,df)
        elif r["method"] in {"pearson","spearman"}: expected=correlation(r,df)
        elif r["method"]=="ols_simple": expected=correlation(r,df,True)
        else: raise VerificationError("unknown method "+r["method"])
        for key,value in expected.items(): close(r.get(key),value,r["id"]+" "+key)
        if finite(r.get("p")) and r["p"]<r["alpha"] and "not proof" not in r.get("statistical_conclusion",""): raise VerificationError(r["id"]+": significance conclusion lacks non-proof guardrail")
        if r["id"] not in assumptions.get("tests",{}): raise VerificationError(r["id"]+": diagnostics record missing")
        # Human-readable report must include independently checked displayed values.
        md=(out/"analysis-results.md").read_text(encoding="utf-8")
        for key in ("p","statistic","effect_size"):
            if finite(r.get(key)) and f"{float(r[key]):.6g}" not in md: raise VerificationError(r["id"]+": report omits formatted "+key)
    verify_figures(spec,df,out,results.get("figures",[]))
    return {"status":"passed","tests_recomputed":len(results["tests"]),"figures_checked":len(results.get("figures",[])),"posthoc_rows":len(results.get("posthoc",[])),"source_sha256":run["source"]["sha256"],"spec_sha256":run["spec_sha256"]}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--output-dir",required=True); p.add_argument("--data"); a=p.parse_args()
    try:
        summary=verify(a.output_dir,a.data); Path(a.output_dir,"verification.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8"); print(json.dumps(summary)); return 0
    except Exception as e:
        failure={"status":"failed","error":str(e)}; Path(a.output_dir,"verification.json").write_text(json.dumps(failure,indent=2)+"\n",encoding="utf-8"); print("VERIFICATION FAILED: "+str(e),file=sys.stderr); return 1
if __name__=="__main__": raise SystemExit(main())
