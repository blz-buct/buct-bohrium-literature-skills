# measured facts — nothing here is an estimate

Every number on this page was produced by `python src/reproduce.py` on this
bundle's own fixtures. The raw artifacts are `results/run_summary.json`,
`results/robustness.json`, `results/schema_check.json`, `results/selftest.txt`
and `results/unittest.txt`; `results/answer.md` quotes the same rows.

## What the skill does

- Locks a **confirmed** glossary (`status=confirmed`, `required=true`) into a
  draft translation per occurrence, and reports `terms.consistency_rate =
  satisfied / required` plus forbidden-variant hits.
- Aligns draft segment ids against the source (`missing / duplicated / extra /
  out_of_order` below the pinned word "alignment") and diffs four marker families:
  numbers+units, `[n]` citations, `Eq. (n)` / `式 n` formula numbers, relation cues.
- Renders an optional bilingual markdown (`--md`) where every row carries the
  segment id and page, and never guesses: anything undecidable goes to
  `uncertainty.manual_confirm`.

## Measured on the shipped fixtures

| measure | a (clean) | b (defective) | c (passthrough) |
|---|---|---|---|
| `status` | `pass` | `fail` | `partial` |
| `coverage_rate` | 1.00 | 0.875 | 1.00 |
| `terms.consistency_rate` | 1.000 | 0.889 | 1.000 |
| `numbers.preservation_rate` | 1.000 | 0.909 | 1.000 |
| missing / duplicated segments | 0 / 0 | 1 (`S4`) / 1 (`S3`) | 0 / 0 |
| term violations / forbidden hits | 0 / 0 | 2 / 3 | 0 / 0 |
| lost citation markers | 0 | 3 | 0 |
| `manual_confirm` items | 0 | 0 | 1 |
| `terms` checks passed / required | 20 / 20 | 16 / 18 | 20 / 20 |

`build-glossary` on fixture a: 9 candidates, 7 confirmed with a target, 2
extraction-only (`required=false`), 0 required-but-missing. Fixtures: 9 source
segments each, 8 translated in a (`S8` is an intentional passthrough).

## Robustness (real runs, not estimates)

| probe | measured |
|---|---|
| self-test | `SELF-TEST OK 39/39` |
| unit tests | `Ran 19 tests`, 0 failures |
| `--timeout 0.001` | exit 2, `E_TIMEOUT: exceeded 0.001s` |
| two concurrent writers | both exit 0, output bytes identical, no leftover `*.tmp` |
| `--validate` on a real report | exit 0 |
| `--validate` on a report with `status` removed | exit 2, `E_SCHEMA` |
| `--json` vs `--out` | byte-identical files |
| `--brief` | exactly one extra line, parseable JSON with `case_id/status/counts/missing/elapsed_ms` |

## Exit codes

`0` pass or partial · `1` fail (`--allow-fail` turns it into 0) · `2` input or
usage error, stderr `error: <code>: <message>` (`empty_input`, `missing_input`,
`path_is_dir`, `input_too_large`, `strict`, `bad_glossary`) · `3` internal
exception (defensive branch).

## Known limits

- **No semantic judgement.** A draft can score 1.00/1.00/1.00 and still be
  mistranslated; this tool only proves that terms, segments and markers survived.
- **Relation cues are hints.** `CUE_GROUPS` covers a finite list of
  because/therefore/whereas/only/not cues; a miss goes to `manual_confirm`, not
  to `fail`.
- **Number normalisation is bounded.** 万/亿/thousand/million/billion fold to one
  numeric value and only units on the built-in table are compared; anything else
  is compared as if unit-less.
- **Glossary extraction is heuristic** (n-gram + abbreviation mining). Candidates
  stay `required=false` until a human confirms them.
- **Synthetic fixtures.** The bundle ships no real paper, so these numbers are
  regression evidence, not an accuracy estimate for real literature.
- **Offline.** No network access: DOI existence, reference accuracy and whether a
  claim is supported are never verified.
