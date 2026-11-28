#!/usr/bin/env bash
# Verify every Skill in one shot. Needs only python3 (stdlib, no network).
set -u
rc=0
while IFS='|' read -r dir entry; do
  [ -z "$dir" ] && continue
  printf '%-46s' "$dir"
  if out=$(python3 "$dir/$entry" --self-test 2>&1); then
    printf ' %s\n' "$(printf '%s' "$out" | tail -n 1)"
  else
    printf ' SELF-TEST FAILED\n%s\n' "$out"; rc=1
  fi
  if [ -d "$dir/tests" ]; then
    printf '%-46s' "$dir (unittest)"
    if t=$(cd "$dir" && python3 -m unittest discover -s tests -q 2>&1); then
      printf ' %s\n' "$(printf '%s' "$t" | grep -E '^Ran ' | tail -n 1)"
    else
      printf ' UNITTEST FAILED\n%s\n' "$t"; rc=1
    fi
  fi
done <<'SKILLS'
01-literature-translation|data/xlate.py
02-academic-language-polishing|data/lint.py
03-reference-and-citation|data/refs.py
04-introduction-and-related-work|data/ledger.py
05-methods-and-experiments|data/repro.py
06-structured-notes|data/notes.py
07-latex-writing-and-build|data/latex_lint.py
08-pdf-document-parsing|data/extract.py
09-nanopublication|data/nanopub.py
10-knowledge-graph|data/kg.py
SKILLS
exit $rc
