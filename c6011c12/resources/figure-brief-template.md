# Figure / series brief

Fill this before touching a single SVG. Every field is a constraint the
verification step can test.

## Identity

| field | value |
|---|---|
| case / dataset id | `{{case_id}}` |
| series name | `{{series_name}}` |
| figure count | `{{n}}` |
| deliverable formats | SVG (required), PNG only if a renderer exists |
| output directory | `/app/output` |

## Scientific content (frozen)

For every figure list what must survive byte-for-byte in meaning:

- numbers and units: `{{...}}`
- axis labels, tick values, legend text: `{{...}}`
- node/edge counts and topology: `{{...}}`
- order/orientation of panels and arrows: `{{...}}`
- source figure path + sha256: `{{...}}`

Changing any of these is a failure, even if the result "looks better".

## Objects and assets

| object | required? | asset/icon | source | appears in | count |
|---|---|---|---|---|---|
| `{{object}}` | yes/no | `{{asset}}` | `{{path}}` | `{{fig}}` | `{{n}}` |

Mark an asset `MISSING` rather than substituting a look-alike. Mark it
`UNUSED` only with a written reason.

## Locked visual style

- canvas: `{{w}} x {{h}}`, viewBox `{{viewBox}}`
- background: `{{#hex}}`
- palette: `{{name=#hex, ...}}` (role of each colour)
- font: `{{family}}`; CJK fallback `{{fallback}}`
- type tiers (px): `{{...}}`
- stroke tiers (px): `{{...}}`
- panel labels: `{{a/b/c, position}}`
- margins: `{{...}}`
- source of truth: `{{reference SVG | style-brief.json | explicit instruction}}`

## Hard constraints

- [ ] editable SVG, text as `<text>`, vectors only
- [ ] no external references, no embedded raster, no `<foreignObject>`
- [ ] no values, words, nodes or connections changed
- [ ] palette ΔE within `{{tolerance}}`; one font family
- [ ] result.json matches `output_contract`

## Known limitations

State them before delivery: `{{missing renderer | raster input | font absent |
ambiguous asset | ...}}`.
