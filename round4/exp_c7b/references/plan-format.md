# Block format for `pslide.py ingest`

Text on stdin, any number of blocks, sent in batches of 3-5 slides. A block starts with `=== <kind> [id]`; a bare `===` ends the last block.
Every block is parsed and **verified the moment it arrives**; the reply lists errors/warnings per slide. A slide with errors is still stored (so the deck always builds) but it is
reported in `result.json` -> `exceptions` and keeps `status` at `partial` until fixed. Re-send a slide with the **same id** to replace it.

## `=== meta`
`title:` `subtitle:` (speaker / venue / date line, shown on the title slide) `language:` (en | zh) `footer:` (text for the template's footer placeholder; default = shortened paper title) `audience:` `duration_min:`

## `=== story` (the spine, 5 kinds; `finding:` may repeat)
`problem:` `approach:` `finding:` `limit:` `conclusion:` - each a sentence followed by `@anchors`. Unknown anchors are reported. Missing kinds are listed.

## `=== slide <id>`
| field | meaning |
|-|-|
| `role:` | title, problem, method, result, limitation, conclusion, backup, section (agenda/qa are accepted, no bullets needed) |
| `title:` | the slide's claim: a sentence, <= 20 words (30 for Chinese) |
| `claim:` | optional longer statement; not drawn, kept in plan.json |
| `- bullet @A1 @A2` | 2-4 bullets, <= 26 words each (48 for Chinese). Anchors may be inline. |
| `- bullet @A1 \|\| "verbatim quote"` | optional quote that must occur word-for-word in the anchors |
| `- bullet ... !derived` | the value was computed by you, not quoted: allowed, listed as an exception |
| `figure: fig:3 own` | anchor + kind: `own` (data of this paper), `schematic` (design/pipeline diagram), `prior` (from earlier work) |
| `table: tab:2 [native\|image]` | native = editable table (first 8 rows if longer); image = cropped from the PDF; default auto |
| `layout:` | auto (default) \| content \| two \| title_only \| section \| title. `title_only` gives the figure/table the whole area and drops the bullets |
| `notes:` | speaker notes, 40-90 words, must add something the slide does not say |
| `transition:` | one line leading to the next slide |
| `qa:` | `question ?? answer @anchors` - repeatable; goes to the notes as "If asked" |
| `source:` | extra anchors for the Source line, e.g. `source: @sec:3 @p:7` |
| `order:` | position (numbers, decimals allowed, e.g. 3.5 inserts between 3 and 4); default append |

## `=== drop <id>` / `=== drop auto`
Remove one slide, or every slide still marked auto-drafted. `ingest --drop-auto` does the latter after the batch.

## Anchors
`E012` paragraph, `E012.3` sentence 3, `E012.2-4` sentences 2-4, `fig:3` / `fig:S1` figure caption, `tab:2` table (caption + cells), `p:5` the text of page 5, `sec:3` / `sec:abs` a whole section, `eq:1` formula.
Ids are printed by `outline` and `read`. Chinese papers use the same ids (`图2` -> `fig:2`, `表1` -> `tab:1`).

## Example (English)
```
=== slide s4
role: result
title: The fused model reaches 91.2% accuracy, above both baselines
- Fused model: 91.2% overall accuracy @E005.2 || "The fused model reaches 91.2%"
- Optical-only baseline: 84.7% @E005.2
figure: fig:2 own
notes: Read the bars left to right and stop at the gap between the first two bars: that gap is what slope and rainfall add. Do not oversell the slope-only bar.
transition: Does it also find the landslides?
qa: Is the gap significant? ?? The paper reports no test, so treat it as indicative. @E005.2
===
```
## Example (Chinese)
```
=== slide s3
role: method
title: 光学、坡度和降雨三类特征融合后送入随机森林
- 输入：光学影像、坡度、前 7 天降雨累积量 @E012.2
figure: fig:1 schematic
notes: 指着技术路线图从上到下讲三路输入如何汇合。这是示意图而不是实验结果，所以不要在这一页读任何精度数字。
transition: 接下来看在测试集上的效果。
===
```
