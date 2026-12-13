# Figure brief template — one per figure, filled BEFORE generation

Copy this block per figure into `/app/work/figure-briefs.md`. The brief is
both the source of the prompt's CONTENT/PRESERVE blocks and the checklist
for verifying the generated figure.

```markdown
## fig<NN>-<slug>  (panel <letter>)
- Purpose in the series: <one line>
- Source: <original figure / asset files / data this is drawn from>
- Designated objects (from asset_mapping.json, exact counts):
  - <asset-id> x<count> — <drawing recipe + role color>
- Layout: <orientation, node/stage count, flow direction, grid>
- Exact text labels (character-for-character):
  - "<label 1>"
  - "<label 2>"
- Exact values: <numbers that must appear / bar heights / axis range>
- Connections: <A -> B, B -> C ...>
- Preserve (must not change): <content, wording, counts, orientation>
- Allowed to change: palette, typeface, stroke widths, panel label, margins
- Verification: objects counted [ ] labels checked [ ] values checked [ ]
  style vs siblings [ ] defects: <none / describe + regeneration count>
```
