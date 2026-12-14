# Figure Series Style Unification Skill — Usage & Method

**Challenge:** Bohrium 北化分站赛， Period 2 — `challenge-c6011c12`
科研绘图·系列图的素材与风格统一 (Scientific Illustration track).

## What this skill does

Guides an AI to make a series of scientific figures visually one family —
same object drawing, icons, palette, typography — without altering the
science, and to deliver the reusable configuration (`style_spec.json` +
`asset_mapping.json`) that lets a later added/replaced figure follow the same
confirmed rules. It targets the four scored dimensions directly:

| Scored dimension | How the skill addresses it |
|---|---|
| 指定对象和素材是否用对 | Input inventory first (`inventory.py`: roles, duplicates, dimensions/DPI); designated objects locked with exact counts + drawing recipes in `asset_mapping.json`; prompts state "exactly N"; verification counts them, mechanically via `data-asset` markers when present (`check_consistency.py --mapping`). |
| 画法、配色、字体统一 | Style locked as machine-readable tokens (`style_spec.json`), extracted from reference figures by `style_tokens.py extract` or transcribed from a brief; every image-model prompt assembled from the same verbatim STYLE BLOCK generated from the spec — never paraphrased per figure; SVG series restyled deterministically by `apply_style.py`; charts plotted with the spec's matplotlib equivalent. |
| 需要保留的内容完整准确 | Per-figure briefs list exact label strings, values, node counts, orientation, connections before generation; `apply_style.py` hard-verifies text/element preservation and fails loudly; visual checklist re-checks every character/value. |
| 图稿和配置符合交付要求 | Deliverables checklist + `assemble_result.py` builds `result.json` from actual artifacts (case_id, output_contract fields, honest status/limitations); consistency report and per-figure change log included. |

Accessibility is built in, not bolted on: colorblind-safe palettes
(`resources/palettes.json`), protanopia/deuteranopia/tritanopia simulation
and grayscale separation screening of the colors actually used, and a
redundant-encoding rule (color is never the only channel).

## Files in this submission

| File | Role |
|---|---|
| `SKILL.md` | The skill itself: trigger conditions, workflow, decision rules, limits. |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 statement for reviewers. |
| `scripts/inventory.py` | Scan case inputs: role guess, format, size, SHA-256 duplicates, SVG/PNG/JPEG/GIF dimensions + PNG DPI, naming-order and resolution warnings. |
| `scripts/style_tokens.py` | `extract` style tokens from reference SVG(s); `validate` a spec (completeness + palette distinctness incl. CVD screening); `prompt` emit the verbatim STYLE BLOCK; `mpl` emit matplotlib rcParams. |
| `scripts/apply_style.py` | Batch-restyle an SVG series to the locked spec (palette/font/size tiers/stroke tiers/panel labels) with per-figure change log and hard text/element preservation verification. |
| `scripts/check_consistency.py` | Audit a series vs spec + mapping: off-palette colors (ΔE), fonts, tiers, panel sequence, canvas, CVD + grayscale screening, asset counts → JSON/Markdown report, PASS/WARN/FAIL. |
| `scripts/assemble_result.py` | Build `result.json` from real artifacts + case `output_contract`; never invents status or counts. |
| `scripts/preflight.py` | Package self-check: frontmatter, text-only types, platform file/size limits, JSON/script validity, no credential-looking strings. |
| `scripts/make_sample_series.py` | Deterministically regenerate the sample input series. |
| `scripts/_common.py` | Shared color science (Lab/ΔE, CVD simulation, grayscale) and SVG helpers. |
| `resources/style-spec-template.json` | Locked-token template (palette/roles, typography, strokes, panel labels, iconography). |
| `resources/asset-mapping-template.json` | Asset-to-figure mapping template with counts and preserve lists. |
| `resources/palettes.json` | Okabe–Ito / Tol colorblind-safe palettes + usage rules. |
| `resources/prompt-templates.md` | Prompt assembly from locked blocks + fixed negative block + regeneration rules. |
| `resources/figure-brief-template.md` | Per-figure brief = prompt content source + verification checklist. |
| `resources/verification-checklist.md` | Visual QA checklist mapped to the four scored dimensions. |
| `examples/` | Complete sample run: 3 clashing-style input figures + case/brief → unified series, before/after consistency reports, change log, mapping, spec, inventory, `result.json`. See `examples/minimal-example.md`. |
| `CHANGELOG.md`, `LICENSE`, `GITHUB_URL.txt` | Version history, MIT license, public repo link. |

All scripts are Python ≥3.8, **standard library only** — nothing to install
in the platform environment.

## How to run it on a case (exact steps)

Work in `/app/work/`, deliver in `/app/output/`; script paths relative to the
skill directory. Full rationale and decision rules are in `SKILL.md`.

```bash
# 0. Discover + inventory
cat /input/case.json; cat task.md
python3 scripts/inventory.py --input <input-dir> \
    --out /app/work/inventory.json --md /app/work/inventory.md
python3 scripts/preflight.py

# 1. Lock style tokens (extract from reference, or transcribe the brief)
python3 scripts/style_tokens.py extract --input <reference.svg> \
    --out /app/work/style_spec.json --name <series>
python3 scripts/style_tokens.py validate --spec /app/work/style_spec.json
python3 scripts/style_tokens.py prompt --spec /app/work/style_spec.json \
    --out /app/work/style-block.txt

# 2. Lock asset mapping + figure briefs (templates in resources/)
# 3. Produce figures: image model with locked prompt blocks, and/or
python3 scripts/apply_style.py --spec /app/work/style_spec.json \
    --input <figs-in> --out /app/output \
    --change-log /app/output/change_log.json

# 4. Verify (mechanical + visual checklist), fix, re-run
python3 scripts/check_consistency.py --spec /app/work/style_spec.json \
    --input /app/output --mapping /app/work/asset_mapping.json \
    --out /app/output/consistency_report.json \
    --md /app/output/consistency_report.md

# 5. Deliver config + result.json
cp /app/work/style_spec.json /app/work/asset_mapping.json /app/output/
python3 scripts/assemble_result.py --out-dir /app/output \
    --case /input/case.json \
    --consistency /app/output/consistency_report.json \
    --change-log /app/output/change_log.json \
    --mapping /app/output/asset_mapping.json \
    --spec /app/output/style_spec.json \
    --inventory /app/work/inventory.json
```

## Validation actually performed

Author-made sample (invented values, labelled SAMPLE): three figures in
clashing styles audited **FAIL** before restyling (7 fails, 10 warnings) and
**0 fails** after (2 accessibility warnings remain and are documented, not
hidden); text/element preservation verified per figure; token extraction on
the unified series recovers the locked palette/font/tiers. A 2026-12-12
pre-submission audit re-ran the full pipeline outside the package
(preflight PASS, 38 files; before FAIL 7/10, after 0 fails/2 warnings,
outputs byte-identical to `examples/output/`) and hardened script-path
resolution under the platform mount, raster-reference transcription, CJK
font stacks, verbatim supplied-asset embedding, PNG-preview rendering, and
`assemble_result.py` handling of variant `output_contract` shapes (tested
against three constructed contract shapes). Details and exact
numbers in `examples/minimal-example.md` and `SUBMISSION.md`. No official
platform case was available locally, so image-model generation itself is
specified and templated but was not exercised end-to-end here.
