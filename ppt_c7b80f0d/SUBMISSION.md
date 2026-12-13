# Submission — ppt-c7b80f0d

**Challenge:** `ppt-c7b80f0d` — From Research Paper to Academic Presentation
**Submission package:** `ppt_c7b80f0d/` (this directory)
**Skill entry:** `SKILL.md` (mounted at `/app/submission/SKILL.md`)
**GitHub repository:** https://github.com/blz-buct/buct-bohrium-literature-skills (see `GITHUB_URL.txt`)

The package is text-only: Python sources, Markdown docs, JSON examples. It
contains no `.pptx`, no build output, no caches and no credentials, so the
organizer can diff and re-run everything.

## What to copy

Copy the whole directory (without `__pycache__`, which is never committed):

```
ppt_c7b80f0d/
├── SKILL.md              <- submission entry, mount conventions, rules
├── SUBMISSION.md         <- this file
├── GITHUB_URL.txt        <- repo URL + entry file
├── README.md             <- evidence, transcript, limitations
├── docs/                 <- pipeline + schema notes
├── scripts/              <- the four pipeline stages + shared helpers
├── templates/            <- editable 16:9 theme (JSON, not a binary pptx)
└── examples/             <- minimal end-to-end case + negative tests
```

## How the platform runs it

The runner mounts the package at `/skills/ppt-c7b80f0d/`, copies `SKILL.md` to
`/app/submission/SKILL.md`, then for each case:

1. writes the case to `/input/case.json` and the brief to `/input/task.md`;
2. runs the four stages from `SKILL.md` with `/app/work` as the working dir;
3. reads `/app/output/result.json` and the deck named in
   `result.main_result.deck_path`.

Nothing outside `/app/work` and `/app/output` is written. `python-pptx` is used
when importable; otherwise the stdlib OOXML writer produces the `.pptx` and the
substitution is recorded in `result.uncertainty.assumptions`.

## Verify before submitting

```bash
python -m py_compile scripts/*.py
python examples/negative/negative_test.py     # 4 injected faults caught, exit 0
```

Then run the minimal example (see `README.md` for the full transcript):

```bash
work=$(mktemp -d)
cp -r examples/minimal/* "$work"/
python scripts/extract_spec.py --input-dir "$work" --out "$work/spec.json"
python scripts/build_deck.py --spec "$work/spec.json" --out "$work/deck.pptx" \
    --plan-out "$work/deck_plan.json" --work-dir "$work"
python scripts/check_deck.py --deck "$work/deck.pptx" --spec "$work/spec.json" \
    --plan "$work/deck_plan.json" --report "$work/check.json" --expect-slides 6
python scripts/assemble_result.py --spec "$work/spec.json" --plan "$work/deck_plan.json" \
    --deck "$work/deck.pptx" --check "$work/check.json" --out "$work/result.json"
```

Expected: `extract`/`build` print their output paths (exit 0), `check` prints
`PASS ... errors=0 warnings=0` (exit 0), `assemble` prints `status=ok`.

## Repository state

The package was assembled locally and **is not committed to and not pushed to**
the GitHub repository. `GITHUB_URL.txt` names the intended repository and entry
file only. If the repository is unavailable or the push is rejected, the local
package remains the deliverable and this limitation is recorded in
`README.md` under "Known limitations".
