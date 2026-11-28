# measured facts — nothing here is an estimate

Every number below was produced by the harness on the build machine and is copied from
`results/` of the built bundle (`kg_summary.json`, `robustness.json`, `contract.json`,
`scaffold.json`, `selftest.txt`, `unittest.txt`). Nothing here is a projection.

## What it does

- Extracts a literature knowledge graph from paragraph-indexed JSON: entities, alias
  normalisation, relations inside a fixed vocabulary, evidence spans per edge.
- Validates the graph mechanically: duplicate paragraphs/triples, conflicting values,
  dangling entities, out-of-vocabulary relations, empty text — errors and warnings separated.
- Exports `graph.json`, `graph.graphml`, `graph.cypher`, and an optional deterministic
  `--json` envelope with `stats`/`counts`/`issues`/`coverage`.
- Emits a `--scaffold` skeleton of the real envelope (every key, empty value, relation
  whitelist pre-filled, `_todo` per field) so an evaluation agent starts from the contract.

## Measured on the fixtures

| What | Measured |
|---|---|
| normal corpus (2 papers) | **8 nodes, 10 edges**, raw 12, duplicates 2, conflicts 2, dangling 1, coverage 12/14 |
| duplicate paragraph id | exit 1 (error), raw 14, duplicates 4 |
| empty paragraph text | exit 1 (error), 7 nodes / 8 edges, coverage 10/12 |
| strict mode with warnings present | exit 2 (`strict-fail`) |
| 2.0 MiB synthetic corpus | 13,083 paragraphs → 783 ms (budget 5,000 ms), exit 0 |
| determinism | `--json` envelope 2,420 B, two runs byte-identical, status `ok` |
| contract | `case-01`, 4/4 fields mapped (`status` `stats` `counts` `coverage`), missing 0 |

## Robustness probes

| Probe | Measured |
|---|---|
| self-test | `SELF-TEST OK 31/31` |
| unittest | `Ran 25 tests` / `OK` |
| `--timeout 0.05` on 574,944 B input | exit 2, stderr `error: E_TIMEOUT: exceeded 0.05s` |
| `--validate` real envelope | exit 0, `SCHEMA OK` |
| `--validate` doctored envelope (no `issues`) | exit 2, `error: E_SCHEMA:` |
| `--json` two runs, byte-identical | yes — 2,420 B |
| two concurrent processes, different paths | identical outputs, 0 leftover temp files |
| `--brief` | exactly one extra JSON line, parseable, human line kept |
| `--scaffold --out draft.json` | exit 0, exactly one line `scaffold: draft.json (fields=32 todo=30)`, 3,786 B |
| `--scaffold` twice, same argv | byte-identical (same 3,786 B, `_todo` order fixed) |
| `--scaffold --out draft.json --case case.json` (4 asked fields) | 4,410 B, `scaffold: … (fields=32 todo=34)`, `_case.output_contract_fields` echoes `["status","stats","counts","coverage"]`, `policy.relations` equals the whitelist |
| `--scaffold` without `--out` | exit 2, `error: E_USAGE: --scaffold 需要显式 --out <draft.json>` |
| `--json draft.json --validate` on the bare skeleton | exit 2, `E_SCHEMA` names `_todo`/`_graph` as extra keys and empty `status`/`policy.*` |

## Exit codes

| Code | Meaning (`status`) |
|---|---|
| 0 | no error (`ok`) |
| 1 | errors present (`findings`), graph still written |
| 2 | `--strict` with warnings (`strict-fail`), usage/input error (`E_USAGE` `E_EMPTY` `E_MISSING` `E_PATH_TYPE` `E_TOO_LARGE` `E_DECODE` `E_JSON`), `E_SCHEMA`, or `E_TIMEOUT` |
| 3 | `E_INTERNAL` (one stderr line, never a traceback) |

## Known limits (honest)

1. Entity/relation extraction is rule + alias-table based over already-segmented paragraphs;
   it does not read PDFs, run OCR, or call a model.
2. Relations are limited to the bundled vocabulary; an out-of-vocabulary relation is reported
   as a warning and dropped from the graph, not invented as a new type.
3. Alias coverage is only as good as `aliases.json`; unseen surface forms stay separate nodes
   (reported as `dangling_entities`), which the tool never merges by guesswork.
4. Conflicts are detected by same (head, relation) with different tails; two genuinely
   different values in the source are kept as a conflict for a human, not auto-resolved.
5. GraphML/Cypher exports are syntax-checked as text; they are not opened in Neo4j/Gephi.
6. No network access: the corpus and alias table must be supplied locally.
