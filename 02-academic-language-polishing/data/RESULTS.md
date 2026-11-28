# measured facts — nothing here is an estimate

Every number on this page was produced by this bundle's own harness on the shipped
fixtures (`data/fixture/manuscript.md`, `data/fixture/clean_reference.md`,
`data/fixture/gold.json`, `data/rules.json`, `data/glossary.json`); the raw evidence
is in `results/lint_report.json`, `results/evaluation.json`, `results/summary.json`,
`results/robustness.json`, `results/selftest.txt`, `results/unittest.txt`.

## What the skill does

- Lints an academic English draft against 18 shipped rules and emits one located
  finding per violation: paragraph / sentence / line / column / rule id / evidence /
  repair hint, plus a Markdown table for humans and a sorted JSON file for machines.
- Rewrites **only** the rules marked `auto: true`, then re-lints the fixed text and
  reports what is left, so "the mechanical repairs removed exactly those findings"
  is checkable instead of asserted (`autofix.applied` / `remaining` / `remaining_auto`).
- Ships an answer key (`gold.json`) and `evaluate.py`, so recall, precision, rule
  coverage and the clean-control false-positive count are recomputed, not claimed.

## Measured on the shipped fixtures

| quantity | value |
|---|---|
| findings on `manuscript.md` | **18** |
| by severity | high 7 / medium 6 / low 5 |
| distinct rules hit | 18 of 18 (every rule exactly once) |
| paragraphs / sentences scanned | 5 / 24 |
| recall vs `gold.json` | 18/18 |
| precision | 18/18 (no finding outside the key) |
| rule coverage | 18/18 |
| clean control (`clean_reference.md`) findings | 0 |
| autofix applied | 8 edits across 8 lines, 8 rules (`PUN-01/02/03`, `RED-01..04`, `REG-01`) |
| remaining after autofix | 10 findings, of which still auto-fixable 0 |
| protected tokens | 9, preserved across the autofix (`protected_preserved: true`) |
| `evaluate.py` checks passed | 11/11, verdict `PASS` |

## Robustness (all measured in the same build)

| probe | result |
|---|---|
| `--self-test` | `SELF-TEST OK 32/32` |
| `python -m unittest discover -s tests -q` | `Ran 19 tests`, `OK` |
| `--timeout 0.001` | exit 2, `error: E_TIMEOUT: exceeded 0.001s` |
| `--timeout 0` | guard disabled, normal run |
| `--validate` on a real payload | exit 0, file written |
| `--validate` on a payload with `status` removed | exit 2, `error: E_SCHEMA: $: missing required key 'status'` |
| `--json` and `--out` on the same path | written once, byte-identical payload |
| two processes writing different paths | both exit 0, the two reports are byte-identical |
| empty input / missing path / directory / >5 MB / GBK bytes | exit 2 with `error: <code>: <message>` |
| `--brief` | exactly one extra line, `json.dumps(..., sort_keys=True)`, parseable |

## Exit codes

| code | meaning |
|---|---|
| 0 | ran to completion (`status` is `clean` or `findings`) |
| 1 | a finding at or above `--fail-on` |
| 2 | bad input / usage (`empty_input`, `missing_input`, `path_is_dir`, `input_too_large`, `bad_rules`, `strict`) |
| 3 | internal error (never a traceback) |

## Known limits

- It is a **rule linter, not a rewriter**: the 10 non-`auto` findings (Chinese-style
  phrasing, absolute claims, tense drift, articles, agreement, term variants) need a
  human or a model that reads context; the tool refuses to guess.
- Recall is measured against `gold.json` on **synthetic** fixtures; a real manuscript
  will contain constructions the 18 rules do not cover, so recall there is unknown.
- Rules are English-only; the input format (one sentence per line, `[[Pn]]` markers)
  is a convention, not a parser for arbitrary PDF/Word documents.
- `--min-severity` / `--fail-on` filter the report; they do not make the linter more
  precise, they only hide findings below the floor.
- The `protected_token_count` guard only covers tokens seen in the source text; it
  cannot protect a number the autofix never had to look at.
- Offline by construction: no DOI/term database is consulted, so `TERM-01` only knows
  the variants listed in `glossary.json`.
