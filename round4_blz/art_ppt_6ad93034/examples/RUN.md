# Running the example

`short-paper.md` is a self-contained fake-but-realistic paper (Chinese, 6 sections,
one table, one figure reference). `case.json` asks for an 8-page group-meeting deck
with evidence mapping. Everything below runs offline and needs no API key.

## Windows (PowerShell)

```powershell
$py = "python"                                   # any Python 3.8+
$pkg = "<path-to>\ppt_6ad93034"

# 1) one-shot pipeline: outline -> plan -> pptx -> preview -> check -> result.json
& $py "$pkg\scripts\build_deck.py" --input "$pkg\examples" --work "$env:TEMP\deck-work" --out "$env:TEMP\deck-out"
# stdout: {"ok": true, "status": "PASS", "slides": 8, "backend": "python-pptx", ...}

# 2) inspect the deck
Start-Process "$env:TEMP\deck-out\deck.pptx"

# 3) re-run the check on its own (exit 0 = pass, 1 = fail)
& $py "$pkg\scripts\check_deck.py" --pptx "$env:TEMP\deck-out\deck.pptx" --plan "$env:TEMP\deck-out\deck_plan.json" --evidence "$env:TEMP\deck-out\evidence_map.json" --result "$env:TEMP\deck-out\result.json" --case "$pkg\examples\case.json" --out "$env:TEMP\deck-out\check_report.json"
```

## Linux / macOS

```bash
python3 scripts/build_deck.py --input examples --work /tmp/deck-work --out /tmp/deck-out
python3 scripts/check_deck.py --pptx /tmp/deck-out/deck.pptx \
  --plan /tmp/deck-out/deck_plan.json --evidence /tmp/deck-out/evidence_map.json \
  --result /tmp/deck-out/result.json --case examples/case.json \
  --out /tmp/deck-out/check_report.json
```

## Zero-dependency path

```bash
python3 scripts/build_deck.py --input examples --work /tmp/w --out /tmp/o --backend ooxml
# or force the fallback even when python-pptx is installed:
PPTX_FORCE_STDLIB=1 python3 scripts/build_deck.py --input examples --work /tmp/w --out /tmp/o
```

Expected: `backend: "ooxml-stdlib"`, 8 slides, `status: "PASS"`, and a `limitations`
entry explaining that the stdlib writer produces text-first slides without native
charts/SmartArt.

## Expected output tree

```
deck-out/
  deck.pptx            55 KB (python-pptx) / 32 KB (stdlib)
  deck_plan.json       the plan the renderer consumed
  evidence_map.json    22 quotes across 8 slides
  outline.json         extracted headings / bullets / figures / numbers
  check_report.json    20 checks, all pass
  result.json          contract-conformant result (custom fields echoed)
  summary.md           human-readable report
  change_log.json      backend, materials, edit log
  usage.json           1 request, wall time
  preview/             manifest.json + 8 PNGs (schematic, not a PowerPoint render)
```

## Negative tests (must fail)

```bash
python scripts/make_negatives.py /tmp/deck-out/deck.pptx /tmp/neg   # helper, stdlib only
python scripts/check_deck.py --pptx /tmp/neg/empty_text.pptx --out /tmp/neg/c1.json   # exit 1
python scripts/check_deck.py --pptx /tmp/neg/bad_xml.pptx    --out /tmp/neg/c2.json   # exit 1
python scripts/check_deck.py --pptx /tmp/neg/missing_slide.pptx --out /tmp/neg/c3.json # exit 1
```

## Edit an existing deck

```json
{
  "case_id": "edit-demo",
  "starting_deck": "starting.pptx",
  "edits": [
    {"slide": 3, "find": "听众无法复核", "replace": "读者无法复核（已修订）"},
    {"slide": 5, "find": "92%", "replace": "94%"}
  ]
}
```

```bash
python scripts/build_deck.py --input in --case in/case_edit.json --work /tmp/w --out /tmp/o --mode edit
```

The run rewrites only matching runs, records every instruction in `change_log.json`
(`applied: true/false`), and never regenerates the deck from scratch.
