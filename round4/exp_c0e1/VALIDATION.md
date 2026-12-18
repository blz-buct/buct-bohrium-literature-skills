# Local validation record

All evidence is synthetic-only. No official dataset, whiteboard, prepared formal answer, external download, repository or upload was used. No official score is claimed.

## Executed checks

From the working-copy root:

1. `python -m unittest discover -s tests -v`
   - **20/20 unittest methods passed** on the final run (`Ran 20 tests ... OK`).
   - Coverage: Welch known value and manual df/CI; Student t; paired wide and long formats; Wilcoxon; rejection of three-group t; ANOVA/Kruskal; known Holm values and full-family correction; chi-square/Fisher; Cramer V; Pearson/Spearman/OLS; missing/non-numeric/nonfinite exclusions; no missing-to-zero conversion; duplicate keep/explicit-drop accounting; zero-variance and insufficient/all-missing partial results; successful read-only SELECT/schema PRAGMA; rejected SQL writes/stacked/CTE queries; numeric group labels; independent numeric/CI/df/p/effect verification; report/JSON/SVG tamper rejection; real histogram/box/scatter SVG; generated-script reproduction; environment/source/exclusion provenance; dynamic output-contract and case-ID binding; custom alpha interval consistency; and explicit no-posthoc policy.
2. `python resources/analyze.py --data examples/synthetic/synthetic.csv --spec examples/synthetic/analysis_spec.json --output-dir synthetic-output` followed by `python resources/verify_analysis.py --output-dir synthetic-output`
   - Analyzer status `passed`: **9 predeclared analyses**, **3 SVGs**.
   - Independent verifier status `passed`: **9 tests recomputed**, **3 figures checked**, **6 post-hoc rows**. The example includes one intentional exact duplicate and missing response values.
   - `reproduce.py` is additionally executed inside `test_13`, and its rerun produces byte-equivalent analysis JSON plus successful independent verification.
3. `python resources/harbor_case.py selftest`
   - Output: `HARBOR CASE SELFTEST PASS: inspect, artifact binding, null/partial, mismatch rejection`.
4. Compile checks for `resources/analyze.py` and `resources/verify_analysis.py` completed without syntax errors. Example JSON and schema files parse as JSON; the example was accepted by `load_spec` and executed end to end.

Generated synthetic output and `__pycache__` were removed after inspection to keep the submission minimal. The deterministic source CSV/spec and tests remain.

## Final resource audit

The cleaned working copy contains **13 UTF-8 text files**, approximately **119 KB total**, maximum individual file **47,445 bytes**, **0 symlinks**, **0 personal-path matches**, **59 SKILL.md lines**, and exactly **4 normal Harbor commands**. Limits are therefore below 50 files, 500 KB/file and 2 MB total. No binary documents, generated SVG outputs or bytecode caches remain in the submission tree; SVGs are generated from actual runtime inputs.

## Interpretation of evidence

These checks establish local executability and numerical agreement for the covered synthetic cases, not scientific validity on arbitrary research data. The independent verifier does not import the analyzer and reconstructs primary values from the original source. It also checks report/spec/source hashes, figure-data bindings and Holm family sizes; it is not a cryptographic defense against an attacker who rewrites every input and implementation file.

## Limitations and unavailable checks

- No official fixed-case execution or baseline-Agent comparison was available, so no official score, relative improvement or dataset-specific conclusion is asserted.
- The optional third-party `jsonschema` package is not installed locally, so a separate Draft 2020-12 validator was not run. The provided schema was structurally parsed and the example passed the analyzer's own semantic checks and all methods end to end; `jsonschema` is not a runtime dependency.
- Not covered: mixed/cluster models, multivariable models, survival/equivalence testing, multiple imputation, exact RxC Fisher, Tukey/Dunn procedures, causal identification, automated outlier/unit repair and rank-effect/Hodges-Lehmann intervals.
- Scientific unit semantics, independence, duplicate legitimacy, residual linearity/homoscedasticity, leverage and practical significance still require source documentation and expert review.
