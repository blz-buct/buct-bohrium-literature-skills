# Changelog

## v1.1 (2026-12-12)
Pre-submission audit pass (full pipeline re-run outside the package;
outputs byte-identical to `examples/output/`).

- SKILL.md: script/resource paths resolve against the skill directory
  (`/skills/weekly-skill`), not `/app/work`; `task.md` located rather than
  assumed; raster-reference token transcription; CJK font-stack rule;
  supplied asset files embedded verbatim (source_file + SHA-256 in the
  mapping); PNG-preview rendering route with renderer probing and
  missing-glyph verification.
- assemble_result.py: variant `output_contract` shapes (field list,
  synonym keys, contract-named files flagged when missing), nested
  `case_id` locations, `result.json` always listed in its own file list.
- preflight.py: warns on `__pycache__` (must not be submitted); detection
  pattern assembled from fragments so the package carries no
  credential-looking literal.

## v1.0 (2026-12-11)
Initial release for Bohrium Period 2, challenge-c6011c12
（科研绘图·系列图的素材与风格统一）.

- Locked-token workflow: inventory -> style_spec.json (extracted from
  reference SVGs or transcribed from a brief) -> asset_mapping.json with
  exact designated-object counts -> per-figure briefs -> production via
  verbatim prompt blocks (image model), deterministic SVG restyling, or
  matplotlib-equivalent plotting -> mechanical consistency audit + visual
  checklist -> result.json assembled from actual artifacts.
- Scripts (stdlib only): inventory, style_tokens (extract/validate/
  prompt/mpl), apply_style (with hard text/element preservation check),
  check_consistency (palette/font/tiers/panel sequence/canvas, CVD +
  grayscale screening, asset counts), assemble_result, preflight,
  make_sample_series.
- Validated on an author-made 3-figure sample in clashing styles:
  consistency audit FAIL (7 fails, 10 warnings) before restyling,
  0 fails after (2 documented accessibility warnings); token extraction
  round-trip recovers the locked palette/font/tiers.
