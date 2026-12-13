# Chart selection guide

Choose the chart from the data shape and the claim, never from habit.
Every chart must carry: a title naming the variables, axis labels with
units, the sample size, and a source note. The numbers behind the chart
are exported to `chart_data.csv` so the figure can be audited.

| Data shape / claim | Chart | Why | Avoid |
|---|---|---|---|
| Distribution of one numeric variable | Histogram (sqrt-rule bins) | Shows skew, bimodality, outliers behind mean/median | Pie chart of binned values |
| Numeric outcome across groups | Box plot (Q1–median–Q3, min–max whiskers) | Spread and outliers per group, not just centre | Bar of means alone (hides spread) |
| Group means with uncertainty | Bar + 95% CI error bars, axis from zero | Effect size with precision; zero baseline prevents exaggeration | Truncated axis; error bars without saying SD/SE/CI |
| Relationship of two numeric variables | Scatter + least-squares line, r in title | Shows whether r is driven by a few points or a curve | Line chart connecting unordered points |
| Counts of a categorical variable | Bar of counts/shares with n | Exact composition | 3-D pie; percentages without n |
| Change over time | Line with markers, gaps shown as gaps | Trend and missing periods | Interpolating silently over gaps |

Rules the pipeline enforces automatically:

- Bar axes start at zero (unless means are negative).
- Group charts print per-group n under each label.
- Scatter uses pairwise-complete rows and says so.
- Aggregation level in the chart equals the aggregation in the table;
  both come from the same cleaned rows and the same metric registry.
- If a chart would mislead (e.g. a mean of a heavily skewed variable
  with no spread shown), the box plot and histogram accompany it.
