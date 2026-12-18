# Every check, what it means, how to fix it

Levels: **error** = the slide states something the evidence does not support, or breaks a hard rule (keeps `status` at `partial`); **warn** = quality problem; **info** = FYI.
Plan checks run on `ingest`, `check`, `make`; render checks run on `render`/`make`.

## Plan checks (`plan.py`)
| code | level | meaning | fix |
|-|-|-|-|
| BAD_ROLE | error | role not in the list | use title/problem/method/result/limitation/conclusion/backup/section |
| NO_TITLE | error | slide has no title | add `title:` |
| TOO_MANY_BULLETS | error | more bullets than the limit (5) | one claim per slide: move detail to notes or a backup slide |
| NO_ANCHOR | error | a bullet has no `@anchor` | cite where the statement comes from |
| BAD_ANCHOR | error | anchor id does not exist | take ids from `outline` / `read` |
| QUOTE_NOT_VERBATIM | error | the `\|\|` quote is not word-for-word in its anchors (typography, hyphenation and spacing are normalised) | copy it exactly or drop the quote |
| NUMBER_NOT_IN_EVIDENCE | error | a number in a bullet/title is not in the text cited by that bullet (citation markers, years in citations, "Figure 3" are ignored) | correct the number, cite the right sentence, or add `!derived` |
| UNIT_MISMATCH | error | the evidence has this number with another unit (e.g. 88.9% vs 88.9 ms) | fix the unit |
| BAD_FIGURE | error | `figure:`/`table:` anchor does not exist | check `outline` |
| FIGURE_KIND | error | `figure:` has no kind | add `own`, `schematic` or `prior` |
| PRIOR_AS_OWN | error | caption credits earlier work ("adapted from") but you marked it own/schematic | mark `prior` and do not present it as this paper's result |
| NOT_A_RESULT | error | schematic or prior figure on a `result` slide | pick a data figure or change the role |
| SCHEMATIC_AS_DATA | error | caption looks like a schematic but you marked it own on a result slide | use a data figure, or mark `schematic` and change the role |
| KIND_CHECK | warn | caption suggests a schematic, marked own on a non-result slide | confirm it is data |
| REF_MISSING | error | text/notes mention a figure or table that the paper does not have | fix the number |
| REF_UNANCHORED | warn | slide text mentions Fig. N but does not cite `@fig:N` | cite it |
| NO_NOTES | error | no speaker notes | add `notes:` |
| SHORT_NOTES | warn | fewer than 30 words | say more: what to emphasise, a likely question |
| NOTES_REPEAT_SLIDE | error | notes overlap the slide text too much (token Jaccard > 0.55) | write what the slide does not say |
| LONG_TITLE / LONG_BULLET | warn | over the word limit | shorten |
| PASTED_SENTENCE | warn | a long bullet is almost a sentence of the paper | rewrite as a short statement |
| DERIVED_VALUE | warn | `!derived` used | listed in exceptions, check by hand |
| RESULT_WITHOUT_EVIDENCE | warn | result slide with no figure, table or number | add one |
| SLIDE_COUNT | error | deck length differs from the workorder's count | add/drop slides (backup slides do not count if the rest matches) |
| MISSING_ROLE | error | no problem / method / result / limitation / conclusion slide | add it |
| FIGURE_REUSED / DUPLICATE_TITLE | warn | same figure or title twice | vary or merge |
| NO_TRANSITION | warn | a main slide (not the last) has no `transition:` | add one line |
| COVERAGE | warn | strongest result sentences not used anywhere | read them, use or consciously skip |
| LIMITS_NOT_FROM_PAPER | warn | limitation slide cites none of the paper's own limitation sentences | use `cues --kind limitation` |
| UNUSED_FIGURES | info | result-part figures not on any slide | fine for a short talk |

## Render checks (`render.py`, read back from the real PDF/pixels)
| code | level | meaning |
|-|-|-|
| PAGE_COUNT | error | PDF pages != slides |
| GLYPH_BLANK | error | the PDF text layer has words but no ink at their position (missing font, usually CJK) |
| OVERFLOW | error | rendered words end below their text box (pt given) |
| OVERFLOW_X | warn | text sticks out to the right |
| OFF_PAGE | error | text leaves the page |
| BLANK_SLIDE | error | content present but page blank |
| PICTURE_MISSING | error | pictures in the .pptx but fewer images in the rendered page |
| FONT_SUBSTITUTED | info | a theme font is not among the fonts embedded in the PDF: layout may drift on another machine |
`unverified_boxes` counts text boxes the checker could not match to rendered words (not errors, but unchecked).

## What these checks do NOT prove
They prove traceability and layout, not that the storyline is the best one or that a number is *interpreted* correctly. A number that occurs in the cited sentence
but belongs to another quantity passes; read the cited sentence for the headline numbers. Technical checks do not certify presentation science or quality.
