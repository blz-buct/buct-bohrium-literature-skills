# Synthetic-only minimum example

`Synthetic` values were invented solely to exercise the implementation. This is not UCI Concrete/Iris/Wine, an official case, a reference answer, or a benchmark score. The last two input rows are intentionally identical; one response is missing.

From the skill root, run:

```sh
python resources/analyze.py --data examples/synthetic/synthetic.csv --spec examples/synthetic/analysis_spec.json --output-dir synthetic-output
python resources/verify_analysis.py --output-dir synthetic-output
```

Expected behavior: nine predeclared analyses run, three real SVG files are produced, duplicates remain included, missing response is excluded only where needed, three pairwise Holm-adjusted comparisons are written for each multigroup test, and independent verification reports `verification.status: passed`.

The generated `synthetic-output/reproduce.py` can be rerun with `--analyzer resources/analyze.py --verifier resources/verify_analysis.py --output-dir another-output` while the original CSV remains available.
