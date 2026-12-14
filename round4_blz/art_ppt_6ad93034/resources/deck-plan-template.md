# Deck plan template (`deck_plan.json`)

`deck_plan.json` is the **single source of truth** between extraction and rendering:
`extract_outline.py` produces `outline.json`, `plan_deck.py` turns it into the plan,
and both renderers (python-pptx and the stdlib OOXML writer) consume nothing else.
Editing the plan by hand is supported — re-run `build_deck.py --plan` style pipelines
or feed the JSON straight to `ooxml_writer.py`.

## Schema

```json
{
  "schema": "academic-deck.plan/1.0",
  "case_id": "case-001",
  "generated_at": "2026-01-01T00:00:00Z",
  "mode": "generate",
  "language": "zh",
  "title": "面向小样本的学术文献证据抽取：一个可复核的基线",
  "meta": {
    "target_slides": 8,
    "achieved_slides": 8,
    "audience": "课题组研究生与导师",
    "duration_min": 12,
    "template": null,
    "sources": ["short-paper.md"],
    "notes_required": true,
    "bullet_char_limit": 110
  },
  "sections": [
    {"heading": "1 引言", "level": 2, "role": "background", "source": "short-paper.md"},
    {"heading": "3 方法", "level": 2, "role": "method", "source": "short-paper.md"}
  ],
  "slides": [
    {
      "index": 1,
      "role": "title",
      "layout": "title",
      "title": "面向小样本的学术文献证据抽取：一个可复核的基线",
      "subtitle": "课题组研究生与导师 · 12 分钟 · 8 页",
      "bullets": [],
      "takeaway": "",
      "visual": {"kind": "none"},
      "source": "short-paper.md",
      "section": "title",
      "evidence": [],
      "notes": "开场：说明本次汇报回答什么问题。"
    },
    {
      "index": 3,
      "role": "method",
      "layout": "content",
      "title": "3 方法",
      "subtitle": "",
      "bullets": [
        "结构恢复：按 Markdown 标题层级恢复章节，识别摘要、方法、实验、局限、结论等角色；",
        "句子抽取：在每个章节内保留完整句子，过滤过短的过渡句，优先保留带数值的句子；"
      ],
      "takeaway": "整个流程分为三个阶段，如图 1 所示。",
      "visual": {"kind": "none", "caption": "", "exists": false},
      "source": "short-paper.md",
      "section": "3 方法",
      "evidence": ["e03-01", "e03-02", "e03-03"],
      "notes": "讲清三步串行，强调每一步都可独立验证。"
    }
  ],
  "warnings": []
}
```

## Field contract

| Field | Required | Notes |
| --- | --- | --- |
| `schema` | yes | `academic-deck.plan/1.0` |
| `mode` | yes | `generate` / `edit` |
| `language` | yes | `zh` or `en`; drives fonts and labels |
| `title` | yes | deck title, used on cover and in result.json |
| `meta.target_slides` | yes | requested page count; `achieved_slides` may be lower |
| `slides[].index` | yes | 1-based, contiguous |
| `slides[].role` | yes | `title` / `agenda` / `overview` / `background` / `related` / `method` / `results` / `discussion` / `limitation` / `conclusion` / `closing` |
| `slides[].layout` | yes | `title` or `content` |
| `slides[].bullets` | yes | verbatim or minimally clipped source sentences; ≤ `bullet_char_limit` |
| `slides[].takeaway` | no | one-sentence claim, unique per slide (never a copy of a bullet) |
| `slides[].evidence` | yes | ids referencing `evidence_map.json` claims (may be empty on title/agenda) |
| `slides[].visual` | yes | `{"kind": "figure|table|none", "caption", "exists", "path?"}` |
| `slides[].source` | yes | file name the slide was extracted from |
| `slides[].notes` | yes | speaker notes ≥ 12 characters on content slides |
| `warnings` | no | plan-level honesty notes, surfaced in result.json limitations |

## Planning rules the checker relies on

1. **Order** — `title → agenda → overview(optional) → background → related → method →
   results → discussion → limitation → conclusion → closing`.
2. **Density** — 3–5 bullets per content slide, ≤ 2 rendered lines each at the chosen
   font size. `_util.fit_bullets` shrinks the font when the body would overflow.
3. **No repetition** — the takeaway must not repeat any bullet verbatim. If the section
   has only one sentence, use it as the takeaway and leave `bullets` empty.
4. **Numbers stay verbatim** — results bullets keep `92%`, `12 分钟`, `40 篇` exactly;
   never round or rewrite a number.
5. **Evidence ids** — `eNN-XX` where `NN` is the slide index; every claim id appears in
   exactly one slide's `evidence` list.
6. **Honest visuals** — if the source only mentions `图 1` / `表 1` without an embedded
   image, set `"exists": false` and keep the caption; the renderer then shows no picture
   instead of inventing one.

## Trimming to a target length

When `target_slides` is smaller than the number of sections, keep the fixed spine
(title, agenda, conclusion, closing) and drop in this order:
`discussion → related → overview → background`, then merge the two shortest body
sections into one overview slide. Re-index `slides[].index` afterwards; the renderers
trust the order of the array and the checker verifies contiguity.
