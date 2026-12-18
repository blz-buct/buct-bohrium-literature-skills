# Failure modes and what the Skill does

| situation | detection | handling | result `status` |
|-|-|-|-|
| no PDF in `/input` | `prepare` | writes result.json, stops | `cannot_determine` |
| encrypted PDF | parser says password required | do not guess a password; ask the user | `cannot_determine` |
| corrupt / not a PDF | parser error | reported with the parser message | `cannot_determine` |
| scanned PDF (no text layer) | page without text | OCR (rapidocr or tesseract, 150 s budget); lower confidence, listed | `partial` |
| no text even after OCR | 0 evidence units | stop, report | `cannot_determine` |
| several PDFs | `discover` | picks by name/reference/size, says which | unchanged |
| no template in input | `discover` | python-pptx default master widened to 16:9, noted in exceptions | `partial` |
| template is `.potx` | extension | content type rewritten to open it | unchanged |
| template lacks a layout | `template.analyze` | nearest layout used, geometry changes recorded | unchanged + exceptions |
| template unreadable | exception | default master, noted | `partial` |
| figure not extractable | no graphics near its caption | text reference "See Fig. N (p.X)" on the slide | `partial` |
| table too large / too wide | rows/aspect | excerpt of the first 8 rows (native) or a text reference | unchanged + exceptions |
| formula or figure only as an image | cannot be transcribed | cropped as a picture or cited by page; never re-typed | unchanged + exceptions |
| text outgrows its box | build measures, render reads back | size steps down to 60%, then `overflow_risk` + OVERFLOW | `partial` |
| fonts missing at render (CJK) | GLYPH_BLANK | reported; set an `ea` font from the theme/probe list | `partial` |
| slide count differs from workorder | SLIDE_COUNT | reported | `partial` |
| no renderer (`soffice`) | `probe`/`render` | deck built, **no preview is faked** | `partial` |
| python-pptx missing | `probe` tries `pip install`, then fails | no deck; evidence/outline still produced | `failed` |
| ran out of time | elapsed printed by every command | the auto-draft or last `make` is already in `/app/output` | `partial` |
| slides still auto-drafted | `check` | listed ids | `partial` |
Missing material, undeterminable content and run failures are reported separately (`cannot_determine` vs `failed` vs listed exceptions), never merged.

## Bugs that only showed up when the input changed (found in development, fixed; kept as regression cases)
* Figure crop contained the tail of the neighbouring figure's caption and body text -> region is now taken from the real graphics (images + vector paths + labels) clustered upward from the caption.
* Tables vanished from the evidence: their parser block has empty text and was skipped before the table branch.
* Section roles: "Summary of results" was typed as abstract; sub-sections of Results were typed as Methods -> roles inherit from the part of the paper they sit in; "Additional information" after the acknowledgements is back matter.
* A body paragraph starting with a figure label (e.g. Chinese "图2 给出了...") can be mistaken for a caption -> captions are keyed by label and the shorter, caption-like text is not preferred blindly; the sample fixture now avoids it and the case is documented here.
* Hard line wraps split one sentence into two units -> continuation paragraphs are re-joined.
* Setting only `height` on a placeholder that inherits its geometry produces a zero-width box (all body text vanished) -> geometry is always set as four values.
* Footers wrapped to two lines (CJK and long titles) -> one-line fit with a width safety factor.
* Chinese text rendered as blank glyphs when the renderer cannot see system CJK fonts -> detected by comparing the PDF text layer with pixels.
* `title_only` layouts have no placeholder, so a figure was silently skipped -> geometry is taken from the content layout.
* The text-box match for the overflow check stalled on one hyphenated token -> tolerant sequential match, and words beyond the page edge are kept.
