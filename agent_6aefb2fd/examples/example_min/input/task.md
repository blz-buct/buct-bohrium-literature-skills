# Example task: enzyme inhibitor assay

We measured enzymatic activity (U/mL) in assay supernatant for 32 samples, split
into a vehicle control group (`Control`) and a treated group (`Inhibitor`).
Some samples were re-read and appear twice; two activity readings are missing
(`ND` or blank); one reading of 999 U/mL looks like an instrument artefact.

Deliverables, as declared by `case.json`:

1. Test whether mean activity differs between `Control` and `Inhibitor` at
   alpha = 0.05, and report the effect size with a 95% confidence interval for
   the mean difference.
2. Report the cleaning log: how many rows were loaded, how many were exact
   duplicates, how many were excluded for missing values, and how many fell
   outside the field dictionary bounds.
3. Draw the distribution of activity by group.
4. Write `result.json` following the `output_contract` in `case.json`, with the
   calculation basis (steps, parameters, recomputation commands) in `evidence`.
