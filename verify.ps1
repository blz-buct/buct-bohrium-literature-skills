# Verify every Skill in one shot (Windows PowerShell). Stdlib only, no network.
$rc = 0
$skills = @(
  @('01-literature-translation', 'data/xlate.py'),
  @('02-academic-language-polishing', 'data/lint.py'),
  @('03-reference-and-citation', 'data/refs.py'),
  @('04-introduction-and-related-work', 'data/ledger.py'),
  @('05-methods-and-experiments', 'data/repro.py'),
  @('06-structured-notes', 'data/notes.py'),
  @('07-latex-writing-and-build', 'data/latex_lint.py'),
  @('08-pdf-document-parsing', 'data/extract.py'),
  @('09-nanopublication', 'data/nanopub.py'),
  @('10-knowledge-graph', 'data/kg.py')
  )
foreach ($s in $skills) {
  $dir = $s[0]; $entry = $s[1]
  Write-Host -NoNewline ($dir.PadRight(46))
  $out = & python "$dir/$entry" --self-test 2>&1
  if ($LASTEXITCODE -eq 0) {
    Write-Host (' ' + ($out | Select-Object -Last 1))
  } else {
    Write-Host ' SELF-TEST FAILED'; $out | Select-Object -Last 5 | ForEach-Object { Write-Host $_ }; $rc = 1
  }
  if (Test-Path "$dir/tests") {
    Write-Host -NoNewline ($dir + ' (unittest)').PadRight(46)
    Push-Location $dir
    $t = & python -m unittest discover -s tests -q 2>&1
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -eq 0) { Write-Host (' ' + (($t | Where-Object { $_ -match '^Ran ' }) | Select-Object -Last 1)) }
    else { Write-Host ' UNITTEST FAILED'; $t | Select-Object -Last 5 | ForEach-Object { Write-Host $_ }; $rc = 1 }
  }
}
exit $rc
