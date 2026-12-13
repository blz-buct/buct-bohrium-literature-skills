# Chart selection rules (data structure x analytical goal)

| Goal | Data | Recommended | Why | Avoid |
|---|---|---|---|---|
| Distribution | 1 numeric | Histogram | Shape, skew, multimodality | Pie of binned values |
| Distribution | numeric x groups | Box (+ points if n<=30) | Median/IQR robust; points show n | Mean-only bars |
| Comparison | categorical x numeric | Bar (mean + defined error) or box if skewed | Length judgement is accurate | Pie, 3-D bars, truncated baseline |
| Comparison | many categories (>12) | Sorted dot/bar, facet, aggregate | Legibility at column width | Rotated micro-labels in one panel |
| Relationship | 2 numeric | Scatter (+ fit with r, 95% CI) | Form + strength visible | Bar of binned means hiding form |
| Relationship | many numeric | Correlation heatmap, scale [-1,1], annotated | Whole matrix at a glance | Rainbow colormap, uncentred scale |
| Trend | ordered x (time/dose) x numeric | Line + markers | Continuity is real | Line over unordered categories |
| Composition | parts of whole | Sorted bars / stacked bars | Length beats angle | Pie/donut (>4 slices unreadable) |

Encoding priority: position > length > angle/area. Colour is for grouping,
always paired with marker shape / line style (Okabe-Ito palette) so the
figure survives grayscale and colour-vision deficiency. Dual y-axes are
banned: arbitrary scaling invents correlations - use stacked panels.
Error bars must declare SD (spread), SEM, or 95% CI (estimate precision).
