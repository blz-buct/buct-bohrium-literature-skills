# Changelog

## 2026-11-28 — engineering hardening

- All ten Skills share one CLI contract: `--json` (byte-identical machine copy),
  `--strict`, `--self-test`, `--version`, `--help`, exit codes 0/1/2/3, one-line
  `error: <code>: <message>` diagnostics, and byte-deterministic output.
- Each Skill ships `tests/` runnable with `python -m unittest discover -s tests -q`.
- `verify.sh` / `verify.ps1` run every self-test and unit test in one command.
- `paper-parse` (08) gained: RC4-encrypted PDFs, CID/Identity-H pages reported as
  `missing` instead of guessed, span-level running-head/watermark removal,
  cross-page tables folded into one logical table with `cells`, and an OCR hook
  that reports text sizes so scan headings are not invented.
- Added the Chinese-corpus regression table (69 real papers) to the README.

## 2026-11-27 — first release

- Ten Agent-callable Skills submitted to the BUCT Playground station, Period 1.
