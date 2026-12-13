# Image-model prompt templates — build every figure prompt from locked blocks

The single biggest cause of an inconsistent series is paraphrasing: if each
figure's prompt describes the style in different words, the model draws a
different style. So every prompt in a series is assembled from the **same
verbatim blocks**, in the same order, with only the per-figure content block
changing. Generate the STYLE BLOCK mechanically from the locked spec:

```bash
python3 scripts/style_tokens.py prompt --spec /app/work/style_spec.json \
    --out /app/work/style-block.txt
```

## Prompt assembly order (identical for every figure)

1. **STYLE BLOCK** — verbatim output of `style_tokens.py prompt`. Never edit
   per figure. If the style must change, change `style_spec.json`, regenerate
   the block, and redo the whole series.
2. **ASSET ANCHOR BLOCK** — one line per designated object in this figure,
   copied from `asset_mapping.json` (`assets.<id>.drawing_recipe` +
   `role_color`), with the exact count: e.g. "Draw the catalyst particle
   exactly 2 times: filled circle in #cc79a7 with 2–3 white pore dots, thin
   dark outline, same size both times." When the case supplies asset image
   files and the model accepts reference images, attach the asset/reference
   image and say "match the attached reference drawing of <object> exactly —
   same shape, same colors, same proportions".
3. **CONTENT BLOCK** — this figure only: objects, layout (orientation, node
   count, left-to-right / top-to-bottom flow), every text label spelled out
   character-for-character in quotes, every number. State counts explicitly
   ("exactly 4 bars", "exactly 3 stages connected by 2 arrows").
4. **PRESERVE BLOCK** — what must not change relative to the original/reference:
   scientific content, values, label wording, node counts, layout orientation,
   which objects connect to which. Copy from the figure brief's `preserve`
   list.
5. **NEGATIVE BLOCK** — the fixed list below, verbatim.

## Fixed negative block

> No extra objects, no extra text, no invented numbers or labels, no
> watermark, no logo, no gradients, no drop shadows, no 3D, no
> photorealism, no decorative background, no additional colors beyond the
> palette above, no second typeface, no italic or handwritten text.

## Per-figure brief (fill one per figure before generating)

Use `resources/figure-brief-template.md`. The brief is written **before**
generation and becomes the checklist for visual verification after: object
counts, exact label strings, values, connections, panel letter. If it is not
in the brief, it does not go in the prompt; if it is in the brief, the
generated figure must show it.

## Regeneration rules

- Verify every generated figure against its brief + STYLE BLOCK
  (`resources/verification-checklist.md`). On any failure, regenerate with a
  **corrected content block only** — never tweak the style wording to fix a
  content error, or the series drifts.
- Max 3 regenerations per figure within budget; after that, deliver the best
  attempt and record the defect honestly in `result.json` limitations.
- A replaced/added figure later in the task reuses the same STYLE BLOCK and
  ASSET ANCHOR BLOCK from the delivered `style_spec.json` /
  `asset_mapping.json` — that is what "可继续复用" means in practice.
- Text rendered by image models is the most common defect (garbled labels).
  Spell labels in quotes, keep them short, and check every character. If the
  case allows, prefer generating the artwork without text and overlaying
  labels as SVG `<text>` afterwards — then fonts/sizes are exact by
  construction and `check_consistency.py` can verify them.
