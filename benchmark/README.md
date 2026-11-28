# paper-parse regression set

Four synthetic fixtures plus a defect injector. Nothing here is a third-party
article: the fixtures are drawn by code in this repository, and the injector
builds damaged variants from a PDF you already own.

## Run it

```bash
python3 08-pdf-document-parsing/data/extract.py --pdf benchmark/case01.pdf --out /tmp/c1.json
python3 -c "import json;d=json.load(open('/tmp/c1.json'));print(len(d['result']['sections']),len(d['result']['tables']))"
```

`manifest.json` lists the expected numbers per fixture; the harness in
`08-pdf-document-parsing` asserts a superset of them on every build, so a
regression shows up as a failed check rather than as a slowly drifting table.

## Injected defects

```bash
python3 benchmark/inject_defects.py path/to/your-paper.pdf /tmp/variants
```

| Variant | What it adds | Correct behaviour |
|---|---|---|
| D1 | running head, footer, received-date line on every page | body structure unchanged; reference count may drop slightly |
| D2 | three grey watermark lines per page + one opaque box on page 2 | layout furniture filtered at span level, covered region reported |
| D3 | rasterise at 150 dpi, remove the text layer | 0 sections + honest `missing` records (or OCR text with `source: "ocr"`) |
