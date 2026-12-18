# Layout rules used by `build.py`

* **Layout choice** (from the template, by placeholder structure, not by name): title -> title layout; section -> section header; text only -> title + content;
  figure/table + bullets -> two-content (text left, media right); `layout: title_only` -> title only with the whole content area for the media.
  Missing layouts fall back (title -> content layout; two-content -> content layout resized on the slide, recorded).
* **Inheritance**: titles and bullets go into the layout's own placeholders: theme fonts, colours, bullets, footer and slide-number placeholders are kept
  (footer text = `meta.footer` or the shortened paper title, cut at a word boundary to one line).
* **Fitting**: text is measured with a metric-compatible font (average-width model without PIL), wrap and height computed against the placeholder minus insets.
  Titles may shrink to 60% of the template size (floor 20 pt), body to 60% (floor 14 pt). Auto-fit is switched off so what is measured is what is rendered.
  Still too big -> `overflow_risk` in the build report; the render check then reads the real overflow back.
* **CJK**: the East-Asian font of the theme is applied to Chinese runs; width factor 1.08 em per character; `render` detects blank glyphs.
* **Figures**: cropped from the page from the lowest content above the caption (images + vector paths + their labels), white margins trimmed, 200 dpi, aspect preserved,
  centred in the media area, alt-text = caption. Caption line (<= 2 lines) under it.
* **Tables**: <= 9 rows (header + 8), <= 6 columns, cells <= 38 characters -> native editable table (cell text verbatim); longer -> excerpt (stated on the slide);
  wide or tall tables whose crop would be unreadable -> text reference.
* **Source line**: one line under the content: `Source: Fig. 2, p.2; Sec. 3, p.2`.  **Notes**: talk track + `Transition:` + `If asked:` Q/A with evidence + `Evidence -` locations.
* **Determinism**: fixed core properties and zip timestamps: the same plan gives the same bytes (checked by hashing two builds).
