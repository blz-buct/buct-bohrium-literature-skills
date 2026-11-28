# measured facts — nothing here is an estimate

Every number below was produced by the harness on the build machine and is copied from
`results/` of the built bundle (`run_summary.json`, `robustness.json`, `contract.json`,
`scaffold.json`, `selftest.txt`, `unittest.txt`). Nothing here is a projection.

## What it does

- Packs author-supplied claims into a Nanopublication: assertions, evidence spans
  (`char_start`/`char_end`), provenance chain (paper → paragraph → evidence) and pubinfo.
- Validates mechanically: atomicity, confidence range, duplicate ids, evidence existence /
  quote match / sharing, method presence — 8 defect codes on the invalid fixture.
- Writes three serializations: `nanopub.json` (machine), `nanopub.md` (human) and
  `nanopub.trig` (standard TriG, four named graphs), plus an optional `--json` envelope.
- Emits a `--scaffold` skeleton of the real envelope (every key, empty value, `_todo` per
  field) so an evaluation agent can start from the contract instead of guessing key names.

## Measured on the fixtures

| What | Measured |
|---|---|
| valid fixture | assertions 4, evidence 4, errors 0, `valid=True` |
| coverage | 4 paragraphs, 3 with evidence, uncovered `P2` |
| invalid fixture | assertions 5, **12 errors**, 8 codes (`E_NOT_ATOMIC`, `E_CONFIDENCE_RANGE`, `E_DUP_ASSERTION_ID`, `E_EVIDENCE_EMPTY/MISSING/NOT_FOUND/SHARED`, `E_METHOD_MISSING`) |
| TriG output | `nanopub.trig` next to `--out`, **3,847 bytes**, graphs `Head` `assertion` `provenance` `pubinfo`, prefixes `np` `prov` `pav` `rdfs` `xsd` |
| envelope | `status`, `counts` (assertions/evidence/errors/warnings), `validation`, `trig_path`, `inputs` |
| 3.0 MiB synthetic corpus | 926,845 B paper + 2,175,923 B claims → 7,280 assertions in **283-323 ms across two builds** (budget 5,000 ms), exit 0 |

## Robustness probes

| Probe | Measured |
|---|---|
| self-test | `SELF-TEST OK 24/24` |
| unittest | `Ran 24 tests` / `OK` |
| `--timeout 0.05` on 3,134,704 B input | exit 2, stderr `error: E_TIMEOUT: exceeded 0.05s`, 147 ms |
| `--validate` real envelope | exit 0, `SCHEMA OK` |
| `--validate` doctored envelope (no `status`) | exit 2, `error: E_SCHEMA:` |
| `--json` two runs, byte-identical | yes — 6,375 B envelope, exit 1 / `findings` |
| two concurrent processes, same file names in different dirs | identical outputs (incl. `.trig`), 0 leftover temp files |
| `--brief` | exactly one extra JSON line, parseable, human line kept |
| `--scaffold --out draft.json` | exit 0, exactly one line `scaffold: draft.json (fields=24 todo=22)`, 3,161 B |
| `--scaffold` twice, same argv | byte-identical (same 3,161 B, `_todo` order fixed) |
| `--scaffold --out draft.json --case case.json` (2 asked fields) | 3,528 B, `scaffold: … (fields=24 todo=24)`，`_case.output_contract_fields` 回显 `["status","counts"]`，每个匹配字段加一条 `_todo` |
| `--scaffold` without `--out` | exit 2, `error: E_USAGE: --scaffold 需要显式 --out <draft.json>` |
| `--json draft.json --validate` on the bare skeleton | exit 2, `E_SCHEMA` names `_todo`/`_trig` as undeclared keys |

## Exit codes

| Code | Meaning (`status`) |
|---|---|
| 0 | no defect (`ok`) |
| 1 | errors present (`findings`), report still written |
| 2 | `--strict` with defects (`strict-fail`), usage/input error (`E_USAGE` `E_EMPTY` `E_MISSING` `E_DECODE` `E_PAPER_STRUCTURE` `E_CLAIMS_STRUCTURE`), `E_SCHEMA`, or `E_TIMEOUT` |
| 3 | `E_INTERNAL` (one stderr line, never a traceback) |

## Known limits (honest)

1. No real paper or gold nanopublication was provided: fixtures are synthetic, so accuracy of
   the packaging is demonstrated on structure, not on scientific truth.
2. TriG is checked as structured text (named graphs, `np:Assertion`, `pav:confidence`,
   `rdfs:label`); it is not parsed with an RDF library, so a full Turtle/TriG validator is TODO.
3. Atomicity is a rule check (one numeric claim, one subject/predicate, one value), not a
   semantic NLP judgement; a badly worded but single-value sentence still passes.
4. Coverage is paragraph-level only (which paragraph contributed evidence); it says nothing
   about whether every claim in a paragraph was extracted.
5. Confidence is supplied by the author and only range-checked (0–1) — the tool never estimates it.
6. No network access, no OCR, no PDF input: input must already be paragraph-indexed JSON.
