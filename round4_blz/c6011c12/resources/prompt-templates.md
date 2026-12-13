# Prompt templates for figure-series unification

Copy a block, fill the `{{...}}` slots, and keep the STYLE BLOCK verbatim.
These prompts are for reasoning about SVGs and for a visual review pass; they
never authorise changing scientific content.

## 1. Discover and lock the reference style

```text
You are given a reference figure at {{reference_path}} and a task brief.
Describe only its visual system, not its science:

1. canvas: width, height, viewBox, margins;
2. background and every data/UI colour (hex, approximate role);
3. font family, title/label/tick sizes in px, weights;
4. stroke widths for axes, outlines and connectors;
5. panel-label style and position;
6. repeating icons or marks and their size.

Return a single JSON object using resources/style-spec-template.json as the
schema. If a value is not visible, write null and add a note; never invent a
tier that the reference does not support.
```

## 2. Draw or redraw a figure with the locked style

```text
Create an editable SVG for {{figure_id}} on a {{canvas}} canvas.
The scientific content is fixed: reproduce every number, label, node,
connection and orientation from the source below. Do not add, remove or
reorder data. You may change only colour, font family, font size, stroke
width, panel-label letter and margins.

{{BEGIN STYLE BLOCK}}
{{style_block}}
{{END STYLE BLOCK}}

Required objects/assets: {{asset_list}}
Output: one self-contained SVG, text as real <text> elements, no embedded
raster image, no <foreignObject>, no external font or network reference.
```

## 3. Mechanical fidelity check

```text
Compare source SVG A and output SVG B. Ignore only these presentation
attributes: fill, stroke, stop-color, flood-color, lighting-color, color,
font-family, font-size, font-weight, stroke-width, opacity and the contents of
<style>. Report any difference in: element tags and order, path `d`, geometry
attributes, text content, node/edge counts, or canvas size.

Return PASS or a table of (element index, attribute, A value, B value).
```

## 4. Visual review pass

```text
Look at the rendered series as a reader would. Score each item 0-2 and give
one concrete fix for every score below 2:

- palette is consistent and colour-blind safe;
- one font family, clear size hierarchy, no text collision or clipping;
- equal panel sizes, aligned axes, consistent tick density;
- connectors and icons share one weight and arrowhead style;
- all scientific labels and values are legible and unchanged;
- the series reads as one system, not as separate figures.

Do not propose changes to data, wording, node count or topology.
```

## 5. Honest limitation report

```text
List what this delivery could not do, with the reason and the evidence:
missing renderer, raster-only input, unavailable font, asset not found,
ambiguous brief, or a check that could not be run. Do not describe an
unrun check as passed and do not present a renamed file as a new format.
```
