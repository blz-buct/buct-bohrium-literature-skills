# dev/ - development and test scripts (not part of the Skill's runtime)
They assume the original workspace layout (`contests/cugb-p2/p2-06-paper-to-ppt/...` relative to the workspace root, a Python venv with python-pptx, pymupdf, Pillow and LibreOffice);
change `ROOT`/paths at the top of each script to reuse them. Real test papers are NOT in the repository (open-access, see `fixtures/real/SOURCES.md` for the URLs and licences).
`make_templates.py` builds three self-made template fixtures, `make_zh_paper.py` a fictional Chinese paper, `test_failures.py` the failure-path tests, `baseline.py` + `eval_ours.py` the comparison in `eval/results.md`.
