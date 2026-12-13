# Research Data Visualization Skill

Turns research data (CSV/TSV/JSON/SQLite) into publication-ready,
machine-verifiable figures: profile -> chart recommendation with reasons ->
plot (Okabe-Ito, defined error bars, units on axes) -> self-contained
caption -> verification of every plotted value against the source.

## Quick start

```bash
python3 scripts/profile_data.py data.csv --out profile.json
python3 scripts/recommend_chart.py --profile profile.json --goal comparison \
    --x species --y "petal_length (cm)" --out recommendation.json
python3 scripts/make_figure.py --spec spec.json --outdir fig1
python3 scripts/check_figure.py --figdir fig1
python3 scripts/assemble_result.py --case-id CASE --outdir out --figdir fig1 --profile profile.json
```

See `SKILL.md` for the full workflow, `examples/minimal-example.md` for a
worked example with real outputs, and `resources/` for the chart-selection
rules, caption template, palette and export specifications.

Dependencies: Python 3.9+ stdlib; matplotlib optional (PNG/PDF export;
without it a stdlib SVG renderer is used).
