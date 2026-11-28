# Reviewer checklist (English)

The organiser's handbook (§4.1) lists what a submission must contain. This page
maps each line to a path in this repository, and each row is checkable by
running code — no model, no credentials.

| Handbook requirement | Where it lives | How to verify |
|---|---|---|
| `SKILL.md` with valid `name`/`description` YAML frontmatter | `<skill>/SKILL.md` (root) and `<skill>/data/SKILL.md` (full manual) | `head -3 <skill>/SKILL.md` |
| Real resources: scripts, config, templates or word lists | `<skill>/data/*.py`, `data/*.json`, `data/schema/result.schema.json` | `bash verify.sh` |
| Explicit paths, dependency versions, install steps | `requirements.txt` (`# stdlib only`), `environment/resources.yaml` | `cat <skill>/environment/resources.yaml` |
| Usage: how to call, scope, limits, failure handling | six sections in `SKILL.md` + `REPORT.md` | open `SUMMARY.md` |
| Minimal example with input, call and illustrative output | the "minimal example" section of each `REPORT.md` | `grep -n "example" <skill>/REPORT.md` |
| No pre-made answer for the hidden cases | fixtures are self-made and declared; hidden cases are reported as `missing`, never guessed | `grep -n "synthetic" <skill>/REPORT.md` |
| Keep the real agent session log | `trace/trace.jsonl` inside the submission (7 steps, worker-validated) | see the Attempt ID |
| 50 files / 500 KB each / 2 MB total / no symlinks | largest `data/` is 15 files, 557 KB total, 193 KB max | `du -sh <skill>/data` |

Two machine-checked artefacts per submission: `results/rubric.json` (eight rows,
weights summing to 100) and `results/contract.json` (the `/input/case.json` →
`/app/output/result.json` mapping). Both are asserted at build time, so the
prose cannot drift from the measurement.

```bash
bash verify.sh   # ten self-tests + ten unit-test suites
```
