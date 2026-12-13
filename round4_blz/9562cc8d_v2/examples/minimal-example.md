# Minimal example (synthetic sample data - not a formal case result)

Input: `sample-iris-like.csv` (60 rows, 3 species) and
`sample-concrete-like.csv` (60 rows, 4 missing strengths).

```bash
python3 scripts/profile_data.py examples/sample-iris-like.csv --out profile.json
python3 scripts/recommend_chart.py --profile profile.json --goal comparison \
    --x species --y "petal_length (cm)" --out recommendation.json
cat > spec.json <<'JSON'
{"data":"examples/sample-iris-like.csv","chart":"box","x":"species",
 "y":"petal_length (cm)","title":"Petal length by species","panel":"A","width_mm":89}
JSON
python3 scripts/make_figure.py --spec spec.json --outdir fig1
python3 scripts/check_figure.py --figdir fig1
```

Real outputs of this run are in `sample-outputs/` (profile.json,
recommendation.json, figure.svg, caption.md, plot_data.csv,
figure_spec.json, check_report.json, result.json). PNG/PDF exports are
binary and therefore not stored in this text-only package; make_figure.py
regenerates them (300 dpi PNG + PDF) whenever matplotlib is available.
