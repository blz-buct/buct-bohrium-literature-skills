# result.json

Written by `finalize` (and by every `make`), always, even when the run fails. Fields come from the runtime `output_contract` in `/input/case.json`
(list of names, or an object with `fields`/`required`/`properties`); without one the seven fields below are written. `case_id` is always present.

| field | content |
|-|-|
| `case_id` | from case.json |
| `status` | `success` / `partial` / `failed` / `cannot_determine` (see SKILL.md) |
| `editable_source` | path, format, sha256, slide count, template, path of plan.json |
| `export_artifact` | pdf path, preview png dir, pages, renderer version, fonts requested / rendered, `rendered` flag |
| `content_map` | per slide: role, title, evidence `anchor (p.N)`, figure/table, source line; full map in `slide_evidence_map.json` / `.md` |
| `compliance_checks` | list of `{check, status: pass \| fail \| unverified \| substituted, detail}` |
| `exceptions` | everything that is not clean: remaining plan errors/warnings, render issues, fallbacks, template notes, auto-drafted slides, `!derived` values, input notes, parser warnings |
| other contract names | mapped by meaning (exceptions / evidence / render / checks / editable...); otherwise `null` and listed in `_meta.unfilled_fields` |
| `_meta` | tool name, source pdf + sha256, change-log path, evidence-map path, unfilled fields, time |

The evidence map reads back the delivered PPTX and matches titles, bullets, media and complete speaker notes to the plan. Missing content is recorded on the slide's `issues` list. The compact result lists the sources for verified content. Finalization checks the saved PPTX and PDF fingerprints before advertising the exported PDF and PNGs. After an edit to the PPTX, run `render` and `finalize` again.

For typed contracts, PPTX, PDF and evidence-map fields can specify a path string. Preview fields can specify an array of PNG paths. Unknown required fields remain `null`, appear in `_meta.unfilled_fields` and keep the result at `partial`.
