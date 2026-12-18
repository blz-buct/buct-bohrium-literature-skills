import json, math, shutil, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import resources.analyze as az
import resources.verify_analysis as vz


def spec_for(variables,analyses,figures=None,**kw):
    s={"schema_version":az.SCHEMA,"title":"synthetic test","sample_design":"synthetic independent observations; tests fixed before execution","alpha":.05,"multiple_comparison":"holm","variables":variables,"analyses":analyses,"figures":figures or [],"seed":123}
    s.update(kw); return s

def numeric(*fields,unit="units"):
    return [{"field":f,"type":"numeric","unit":unit} for f in fields]
def categorical(*fields): return [{"field":f,"type":"categorical"} for f in fields]

class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def run_df(self,df,spec,name="case"):
        data=self.root/(name+".csv"); df.to_csv(data,index=False); sp=self.root/(name+"-spec.json"); sp.write_text(json.dumps(spec),encoding="utf-8"); out=self.root/(name+"-out"); result=az.run(data,sp,out); return out,result

    def test_01_welch_known_value_and_independent_verification(self):
        x=[10.2,11.1,9.8,10.7,12.0]; y=[8.0,7.7,8.8,9.1]; df=pd.DataFrame({"value":x+y,"group":["A"]*5+["B"]*4})
        s=spec_for(numeric("value",unit="mg")+categorical("group"),[{"id":"w","method":"welch_t","value":"value","group":"group","group_order":["A","B"]}]); out,res=self.run_df(df,s)
        r=res["tests"][0]; q=stats.ttest_ind(x,y,equal_var=False); vx=np.var(x,ddof=1); vy=np.var(y,ddof=1); se=math.sqrt(vx/5+vy/4); expected_df=se**4/((vx/5)**2/4+(vy/4)**2/3)
        self.assertAlmostEqual(r["statistic"],q.statistic); self.assertAlmostEqual(r["df"],expected_df); self.assertAlmostEqual(r["p"],q.pvalue); self.assertEqual(r["group_order"],["A","B"])
        crit=stats.t.ppf(.975,expected_df); self.assertAlmostEqual(r["ci"][0],np.mean(x)-np.mean(y)-crit*se); self.assertGreater(r["effect_size"],0)
        self.assertEqual(vz.verify(out)["tests_recomputed"],1)

    def test_02_paired_t_and_wilcoxon(self):
        before=[10,11,9,12,13,10,14]; after=[9,10,9,10,11,8,12]; df=pd.DataFrame({"before":before,"after":after})
        vars=numeric("before","after",unit="mmol/L"); analyses=[{"id":"pt","method":"paired_t","wide_fields":["before","after"]},{"id":"wi","method":"wilcoxon","wide_fields":["before","after"]}]
        out,res=self.run_df(df,spec_for(vars,analyses)); pt,wi=res["tests"]; d=np.array(before)-np.array(after)
        self.assertAlmostEqual(pt["estimate"],d.mean()); self.assertAlmostEqual(pt["effect_size"],d.mean()/d.std(ddof=1)); self.assertAlmostEqual(wi["statistic"],stats.wilcoxon(d).statistic); self.assertEqual(vz.verify(out)["tests_recomputed"],2)

    def test_03_three_groups_rejected_for_t(self):
        df=pd.DataFrame({"value":[1,2,3,4,5,6],"group":["a","b","c","a","b","c"]}); s=spec_for(numeric("value")+categorical("group"),[{"method":"welch_t","value":"value","group":"group"}])
        with self.assertRaisesRegex(az.SpecError,"exactly two"): self.run_df(df,s,"three-t")
        with self.assertRaisesRegex(az.SpecError,"exactly two"): self.run_df(df.assign(group=df.group.replace({"c":"b"})),spec_for(numeric("value")+categorical("group"),[{"method":"welch_t","value":"value","group":"group","group_order":["a","b","c"]}]),"wrong-order")

    def test_04_anova_kruskal_and_holm_posthoc(self):
        rng=np.random.default_rng(5); groups=np.repeat(["a","b","c"],9); values=np.r_[rng.normal(0,1,9),rng.normal(1.3,1,9),rng.normal(3,1,9)]; df=pd.DataFrame({"value":values,"group":groups})
        analyses=[{"id":"aov","method":"anova","value":"value","group":"group"},{"id":"kw","method":"kruskal","value":"value","group":"group"}]; out,res=self.run_df(df,spec_for(numeric("value")+categorical("group"),analyses))
        aov,kw=res["tests"]; gs=[values[groups==g] for g in ["a","b","c"]]; self.assertAlmostEqual(aov["statistic"],stats.f_oneway(*gs).statistic); self.assertAlmostEqual(kw["statistic"],stats.kruskal(*gs).statistic); self.assertEqual(len(res["posthoc"]),6); self.assertTrue((out/"posthoc.csv").is_file()); self.assertEqual(vz.verify(out)["posthoc_rows"],6)

    def test_05_holm_known_values(self):
        np.testing.assert_allclose(az.holm([.01,.02,.03]),[.03,.04,.04]); np.testing.assert_allclose(az.holm([.04,.01,.03]),[.06,.03,.06])

    def test_06_categorical_chi_square_fisher(self):
        rows=[("a","yes")]*12+[("a","no")]*8+[("b","yes")]*5+[("b","no")]*15; df=pd.DataFrame(rows,columns=["arm","outcome"]); analyses=[{"id":"chi","method":"chi_square","row":"arm","column":"outcome"},{"id":"fish","method":"fisher","row":"arm","column":"outcome"}]
        out,res=self.run_df(df,spec_for(categorical("arm","outcome"),analyses)); chi,fish=res["tests"]; table=np.array([[12,8],[5,15]]); q=stats.chi2_contingency(table,correction=False)
        self.assertAlmostEqual(chi["statistic"],q.statistic); self.assertAlmostEqual(chi["effect_size"],math.sqrt(q.statistic/40)); self.assertAlmostEqual(fish["p"],stats.fisher_exact(table).pvalue); self.assertEqual(vz.verify(out)["tests_recomputed"],2)
        large=pd.DataFrame([(str(i%3),str(i%3)) for i in range(18)],columns=["r","c"]); bad=spec_for(categorical("r","c"),[{"method":"fisher","row":"r","column":"c"}])
        with self.assertRaisesRegex(az.SpecError,"only for 2x2"): self.run_df(large,bad,"large-fisher")

    def test_07_correlation_and_ols(self):
        x=np.arange(1.,13.); y=2.2*x+np.array([0,1,-1,.5,-.5,1,-1,0,.2,-.2,.7,-.7]); df=pd.DataFrame({"x":x,"y":y}); analyses=[{"id":"p","method":"pearson","x":"x","y":"y"},{"id":"s","method":"spearman","x":"x","y":"y"},{"id":"ols","method":"ols_simple","x":"x","y":"y"}]
        out,res=self.run_df(df,spec_for(numeric("x","y"),analyses)); p,s,o=res["tests"]; self.assertAlmostEqual(p["estimate"],stats.pearsonr(x,y).statistic); self.assertAlmostEqual(s["estimate"],stats.spearmanr(x,y).statistic); self.assertAlmostEqual(o["estimate"],stats.linregress(x,y).slope); self.assertAlmostEqual(o["r_squared"],stats.linregress(x,y).rvalue**2); self.assertEqual(vz.verify(out)["tests_recomputed"],3)

    def test_08_missing_never_zero_and_invalid_counted(self):
        df=pd.DataFrame({"x":[1,np.nan,3,"bad",np.inf]}); out,res=self.run_df(df,spec_for(numeric("x",unit="mg"),[])); d=res["descriptives"][0]
        self.assertEqual(d["valid_n"],2); self.assertEqual(d["missing_n"],1); self.assertEqual(d["nonnumeric_n"],1); self.assertEqual(d["nonfinite_n"],1); self.assertEqual(d["mean"],2); self.assertNotEqual(d["mean"],1.25)

    def test_09_duplicate_policy_explicit(self):
        df=pd.DataFrame({"x":[1.,2.,100.,100.],"g":["a","a","b","b"]}); s=spec_for(numeric("x")+categorical("g"),[{"method":"welch_t","value":"x","group":"g","group_order":["a","b"]}]); _,keep=self.run_df(df,s,"dup-keep"); _,drop=self.run_df(df,spec_for(numeric("x")+categorical("g"),s["analyses"],duplicate_policy="exclude_exact_rows"),"dup-drop")
        self.assertEqual(keep["quality"]["duplicate_rows_excluded"],0); self.assertEqual(keep["quality"]["extra_duplicate_rows"],1); self.assertEqual(drop["quality"]["duplicate_rows_excluded"],1); self.assertIsNone(drop["tests"][0]["p"]); self.assertEqual(keep["tests"][0]["exclusions"]["analysis_rows"],4)

    def test_10_zero_variance_partial_not_fake_p(self):
        df=pd.DataFrame({"x":[2.,2.,2.,2.],"g":["a","a","b","b"]}); out,res=self.run_df(df,spec_for(numeric("x")+categorical("g"),[{"method":"welch_t","value":"x","group":"g","group_order":["a","b"]}]))
        r=res["tests"][0]; self.assertEqual(res["status"],"partial"); self.assertEqual(r["status"],"partial"); self.assertIsNone(r["p"]); self.assertIn("zero",r["limitations"][0]); self.assertEqual(res["descriptives"][0]["mean_ci_lower"],2); self.assertEqual(vz.verify(out)["status"],"passed")

    def test_11_readonly_sql_success_and_write_rejection(self):
        db=self.root/"synthetic.sqlite"; con=sqlite3.connect(db); con.execute("CREATE TABLE observations(x REAL, g TEXT)"); con.executemany("INSERT INTO observations VALUES (?,?)",[(1,"a"),(2,"a"),(3,"b"),(4,"b")]); con.commit(); con.close()
        s=spec_for(numeric("x")+categorical("g"),[{"method":"mann_whitney","value":"x","group":"g","group_order":["a","b"]}],query="SELECT x,g FROM observations"); sp=self.root/"sql.json"; sp.write_text(json.dumps(s)); out=self.root/"sql-out"; az.run(db,sp,out); self.assertEqual(vz.verify(out)["tests_recomputed"],1)
        for q in ["DELETE FROM observations","UPDATE observations SET x=0","DROP TABLE observations","WITH q AS (SELECT * FROM observations) SELECT * FROM q","PRAGMA journal_mode=WAL","SELECT * FROM observations; SELECT 2"]:
            with self.subTest(q=q), self.assertRaises(az.SpecError): az.validate_query(q)
        self.assertIn("table_info",az.validate_query("PRAGMA table_info(observations)")); bad=sp.read_text(); sp.write_text(bad.replace("SELECT x,g FROM observations","DELETE FROM observations")); self.assertNotEqual(subprocess.run([sys.executable,str(ROOT/"resources/analyze.py"),"--data",str(db),"--spec",str(sp),"--output-dir",str(self.root/"sql-bad")],capture_output=True).returncode,0)

    def test_12_report_result_and_figure_tamper_rejected(self):
        df=pd.DataFrame({"x":[1.,2.,4.,5.,7.],"y":[2.,1.,3.,4.,8.]}); s=spec_for(numeric("x","y"),[{"id":"p","method":"pearson","x":"x","y":"y"}],[{"id":"xy","type":"scatter","x":"x","y":"y"}]); out,res=self.run_df(df,s); self.assertEqual(vz.verify(out)["status"],"passed")
        result_path=out/"analysis-results.json"; original=result_path.read_text(); changed=json.loads(original); changed["tests"][0]["p"]=.99; result_path.write_text(json.dumps(changed));
        with self.assertRaises(vz.VerificationError): vz.verify(out)
        result_path.write_text(original); report=out/"analysis-results.md"; text=report.read_text(); report.write_text(text.replace("Practical importance was not prespecified","falsified practical conclusion"))
        with self.assertRaisesRegex(vz.VerificationError,"report changed"): vz.verify(out)
        report.write_text(text); svg=out/"xy.svg"; graphic=svg.read_text(); svg.write_text(graphic.replace(res["figures"][0]["data_sha256"],"0"*64))
        with self.assertRaisesRegex(vz.VerificationError,"SVG"): vz.verify(out)

    def test_13_real_svg_box_histogram_scatter_and_reproduce(self):
        rng=np.random.default_rng(4); g=np.repeat(["a","b","c"],6); x=rng.normal(size=18); df=pd.DataFrame({"x":x,"y":2*x+1,"g":g}); figs=[{"id":"hist","type":"histogram","field":"x","bins":5},{"id":"box","type":"boxplot","field":"x","group":"g"},{"id":"scatter","type":"scatter","x":"x","y":"y"}]; s=spec_for(numeric("x","y")+categorical("g"),[],figs); out,res=self.run_df(df,s)
        self.assertEqual(len(res["figures"]),3)
        for f in res["figures"]:
            svg=(out/f["path"]).read_text(encoding="utf-8"); self.assertIn("<svg",svg); self.assertIn(f["data_sha256"],svg); self.assertGreater(len(svg),1000)
        self.assertEqual(vz.verify(out)["figures_checked"],3)
        rerun=self.root/"rerun"; subprocess.run([sys.executable,str(out/"reproduce.py"),"--analyzer",str(ROOT/"resources/analyze.py"),"--verifier",str(ROOT/"resources/verify_analysis.py"),"--output-dir",str(rerun)],check=True,capture_output=True); self.assertEqual(json.loads((out/"analysis-results.json").read_text()),json.loads((rerun/"analysis-results.json").read_text())); self.assertEqual((rerun/"verification.json").read_text(),(rerun/"verification.json").read_text())

    def test_14_insufficient_and_spec_boundaries(self):
        df=pd.DataFrame({"x":[1.,np.nan,3.],"y":[2.,3.,np.nan],"g":["a","a","b"]}); out,res=self.run_df(df,spec_for(numeric("x","y")+categorical("g"),[{"method":"paired_t","wide_fields":["x","y"]}]))
        self.assertEqual(res["tests"][0]["status"],"partial"); self.assertIsNone(res["tests"][0]["p"])
        bad=spec_for(numeric("x"),[]); del bad["sample_design"]
        with self.assertRaisesRegex(az.SpecError,"sample_design"): self.run_df(df,bad,"no-design")
        bad2=spec_for([{"field":"x","type":"numeric"}],[])
        with self.assertRaisesRegex(az.SpecError,"unit"): self.run_df(df,bad2,"no-unit")

    def test_15_environment_and_exclusion_provenance(self):
        df=pd.DataFrame({"x":[1.,2.,np.nan,4.],"g":["a","a",None,"b"]}); out,_=self.run_df(df,spec_for(numeric("x")+categorical("g"),[{"id":"mw","method":"mann_whitney","value":"x","group":"g","group_order":["a","b"]}]))
        run=json.loads((out/"run.json").read_text()); ass=json.loads((out/"assumptions.json").read_text()); self.assertIn("scipy",run["environment"]); self.assertEqual(run["seed"],123); self.assertEqual(len(run["source"]["sha256"]),64); self.assertEqual(len(run["raw_snapshot"]["sha256"]),64); self.assertEqual(ass["quality"]["rows_input"],4); self.assertIn("mw",run["analysis_exclusions"])

    def test_16_student_t_and_long_format_pairs(self):
        df=pd.DataFrame({"v":[1.,2.,4.,3.,5.,8.],"g":["a","a","a","b","b","b"]}); out,res=self.run_df(df,spec_for(numeric("v")+categorical("g"),[{"id":"st","method":"student_t","value":"v","group":"g","group_order":["a","b"]}]))
        r=res["tests"][0]; self.assertEqual(r["df"],4); self.assertAlmostEqual(r["p"],stats.ttest_ind([1,2,4],[3,5,8],equal_var=True).pvalue); self.assertEqual(vz.verify(out)["status"],"passed")
        long=pd.DataFrame({"id":[1,1,2,2,3,3,4],"time":["pre","post","pre","post","pre","post","pre"],"value":[4,3,8,6,5,4,9]}); analyses=[{"id":"longpair","method":"paired_t","value":"value","condition":"time","pair_id":"id","condition_order":["pre","post"]}]; out2,res2=self.run_df(long,spec_for(numeric("value")+categorical("id","time"),analyses),"long-pairs"); self.assertEqual(res2["tests"][0]["n_pairs"],3); self.assertAlmostEqual(res2["tests"][0]["estimate"],4/3); self.assertEqual(vz.verify(out2)["status"],"passed")

    def test_17_all_missing_and_overlapping_invalid_exclusions(self):
        df=pd.DataFrame({"x":[np.nan,np.nan],"g":["a","b"]}); out,res=self.run_df(df,spec_for(numeric("x")+categorical("g"),[{"id":"empty","method":"welch_t","value":"x","group":"g","group_order":["a","b"]}]))
        self.assertEqual(res["status"],"partial"); self.assertIsNone(res["tests"][0]["p"]); self.assertEqual(res["quality"]["all_missing_numeric_fields"],["x"]); self.assertEqual(vz.verify(out)["status"],"passed")
        mixed=pd.DataFrame({"x":[1,"bad",np.inf,np.nan],"y":[2,"worse",4,5]}); out2,res2=self.run_df(mixed,spec_for(numeric("x","y"),[{"id":"badcells","method":"pearson","x":"x","y":"y"}]),"overlap-exclusions"); ex=res2["tests"][0]["exclusions"]; self.assertEqual(ex["nonnumeric_excluded"],1); self.assertEqual(ex["nonfinite_excluded"],1); self.assertEqual(ex["missing_or_invalid_excluded"],1); self.assertGreaterEqual(min(v for k,v in ex.items() if isinstance(v,int)),0)

    def test_18_dynamic_output_contract_binding(self):
        import resources.harbor_case as hc
        df=pd.DataFrame({"x":[1.,2.,3.,4.],"y":[2.,4.,5.,8.]}); out,res=self.run_df(df,spec_for(numeric("x","y"),[{"id":"p","method":"pearson","x":"x","y":"y"}],[{"id":"xy","type":"scatter","x":"x","y":"y"}]),"contract"); case=self.root/"case.json"; task=self.root/"task.md"; case.write_text(json.dumps({"case_id":"synthetic-contract","output_contract":["analysis_results_path","unavailable_field"]})); task.write_text("synthetic only")
        result=json.loads((out/"result.json").read_text()); result["case_id"]="synthetic-contract"; (out/"result.json").write_text(json.dumps(result)); self.assertEqual(hc.finalize(case,task,out),1); final=json.loads((out/"result.json").read_text()); self.assertEqual(final["analysis_results_path"],"analysis-results.json"); self.assertIsNone(final["unavailable_field"]); self.assertEqual(final["status"],"partial"); self.assertFalse(final["contract_complete"]); self.assertTrue(any(x["path"]=="xy.svg" for x in final["artifacts"]))

    def test_19_sql_schema_pragma_and_numeric_group_levels(self):
        db=self.root/"schema.sqlite"; con=sqlite3.connect(db); con.execute("CREATE TABLE t(v REAL,g INTEGER)"); con.executemany("INSERT INTO t VALUES (?,?)",[(1,1),(2,1),(3,2),(4,2),(8,3),(9,3)]); con.commit(); con.close()
        s=spec_for([{"field":"name","type":"categorical"},{"field":"type","type":"categorical"}],[],query="PRAGMA table_info(t)"); sp=self.root/"pragma.json"; sp.write_text(json.dumps(s)); out=self.root/"pragma-out"; result=az.run(db,sp,out); self.assertEqual(len(pd.read_csv(out/"raw_snapshot.csv")),2); self.assertEqual(vz.verify(out)["status"],"passed")
        s2=spec_for(numeric("v")+categorical("g"),[{"id":"numeric-groups","method":"anova","value":"v","group":"g"}],query="SELECT v,g FROM t"); sp2=self.root/"numeric-groups.json"; sp2.write_text(json.dumps(s2)); out2=self.root/"numeric-groups-out"; result=az.run(db,sp2,out2); self.assertEqual([r["n1"] for r in result["posthoc"]],[2,2,2]); self.assertEqual(vz.verify(out2)["posthoc_rows"],3)

    def test_20_custom_alpha_and_multiplicity_policy(self):
        df=pd.DataFrame({"v":[1.,2.,4.,3.,5.,8.],"g":["a","a","a","b","b","b"],"arm":["a"]*3+["b"]*3,"outcome":["yes","yes","no","no","no","yes"]}); analyses=[{"id":"w99","method":"welch_t","value":"v","group":"g","group_order":["a","b"]},{"id":"f99","method":"fisher","row":"arm","column":"outcome"}]; out,res=self.run_df(df,spec_for(numeric("v")+categorical("g","arm","outcome"),analyses,alpha=.01),"custom-alpha")
        self.assertEqual(vz.verify(out)["tests_recomputed"],2); self.assertAlmostEqual(az.holm([.01],family_size=3)[0],.03)
        multi=pd.DataFrame({"v":[1,2,3,4,5,6],"g":["a","a","b","b","c","c"]}); out2,res2=self.run_df(multi,spec_for(numeric("v")+categorical("g"),[{"id":"a-none","method":"anova","value":"v","group":"g"}],multiple_comparison="none"),"no-posthoc"); self.assertEqual(res2["posthoc"],[]); self.assertFalse((out2/"posthoc.csv").exists()); self.assertEqual(vz.verify(out2)["posthoc_rows"],0)

if __name__=="__main__": unittest.main(verbosity=2)
