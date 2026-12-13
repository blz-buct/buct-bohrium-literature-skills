#!/usr/bin/env python3
"""Generate the SAMPLE inconsistent figure series used in examples/.

Three hand-built SVGs about one (fictional, illustrative) photocatalytic
CO2-reduction study, deliberately drawn in three different styles --
different typefaces, palettes, stroke widths and panel-label conventions
-- but sharing the same designated objects (sun, catalyst particle, CO2
molecule, marked with data-asset attributes). Running inventory ->
apply_style -> check_consistency on them demonstrates the full pipeline
and its before/after verdicts. All data values are invented for the
sample and labelled as such; never present them as measurements.

Usage: python3 scripts/make_sample_series.py --out examples/input
Stdlib only, deterministic.
"""
import argparse
import json
import os
import sys

FIG1 = """<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480" viewBox="0 0 640 480">
<rect x="0" y="0" width="640" height="480" fill="#ffffff"/>
<text class="panel-label" x="18" y="34" font-family="Times New Roman" font-size="20" font-weight="bold" fill="#000000">A</text>
<text x="320" y="40" font-family="Times New Roman" font-size="19" text-anchor="middle" fill="#8b0000">Photocatalytic CO2 reduction workflow</text>
<g data-asset="sun">
<circle cx="90" cy="110" r="26" fill="#ffd700" stroke="#ff8c00" stroke-width="3"/>
<line x1="90" y1="66" x2="90" y2="78" stroke="#ff8c00" stroke-width="3"/>
<line x1="90" y1="142" x2="90" y2="154" stroke="#ff8c00" stroke-width="3"/>
<line x1="46" y1="110" x2="58" y2="110" stroke="#ff8c00" stroke-width="3"/>
<line x1="122" y1="110" x2="134" y2="110" stroke="#ff8c00" stroke-width="3"/>
</g>
<text x="90" y="178" font-family="Times New Roman" font-size="13" text-anchor="middle" fill="#333333">sunlight</text>
<line x1="150" y1="110" x2="215" y2="110" stroke="#0000ff" stroke-width="3"/>
<polygon points="215,102 232,110 215,118" fill="#0000ff"/>
<g data-asset="catalyst-particle">
<circle cx="300" cy="110" r="34" fill="#9370db" stroke="#4b0082" stroke-width="3"/>
<circle cx="286" cy="98" r="7" fill="#ffffff"/>
<circle cx="312" cy="118" r="5" fill="#ffffff"/>
<circle cx="300" cy="126" r="4" fill="#ffffff"/>
</g>
<text x="300" y="178" font-family="Times New Roman" font-size="13" text-anchor="middle" fill="#333333">catalyst</text>
<line x1="352" y1="110" x2="417" y2="110" stroke="#0000ff" stroke-width="3"/>
<polygon points="417,102 434,110 417,118" fill="#0000ff"/>
<g data-asset="co2-molecule">
<circle cx="470" cy="110" r="13" fill="#ff0000" stroke="#8b0000" stroke-width="2.5"/>
<circle cx="508" cy="110" r="17" fill="#404040" stroke="#000000" stroke-width="2.5"/>
<circle cx="546" cy="110" r="13" fill="#ff0000" stroke="#8b0000" stroke-width="2.5"/>
</g>
<text x="508" y="152" font-family="Times New Roman" font-size="13" text-anchor="middle" fill="#333333">CO2 feed</text>
<rect x="70" y="230" width="150" height="64" fill="#add8e6" stroke="#0000ff" stroke-width="3"/>
<text x="145" y="258" font-family="Times New Roman" font-size="14" text-anchor="middle" fill="#000080">1. absorption</text>
<text x="145" y="280" font-family="Times New Roman" font-size="11" text-anchor="middle" fill="#000080">light harvesting</text>
<line x1="220" y1="262" x2="252" y2="262" stroke="#0000ff" stroke-width="3"/>
<polygon points="252,254 269,262 252,270" fill="#0000ff"/>
<rect x="270" y="230" width="150" height="64" fill="#f0e68c" stroke="#b8860b" stroke-width="3"/>
<text x="345" y="258" font-family="Times New Roman" font-size="14" text-anchor="middle" fill="#8b4513">2. charge separation</text>
<text x="345" y="280" font-family="Times New Roman" font-size="11" text-anchor="middle" fill="#8b4513">e- / h+ pairs</text>
<line x1="420" y1="262" x2="452" y2="262" stroke="#0000ff" stroke-width="3"/>
<polygon points="452,254 469,262 452,270" fill="#0000ff"/>
<rect x="470" y="230" width="130" height="64" fill="#90ee90" stroke="#228b22" stroke-width="3"/>
<text x="535" y="258" font-family="Times New Roman" font-size="14" text-anchor="middle" fill="#006400">3. reaction</text>
<text x="535" y="280" font-family="Times New Roman" font-size="11" text-anchor="middle" fill="#006400">CO + O2</text>
<text x="320" y="350" font-family="Times New Roman" font-size="12" text-anchor="middle" fill="#555555">Sample figure (invented values) - three stages, left to right</text>
</svg>
"""

FIG2 = """<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480" viewBox="0 0 640 480">
<rect x="0" y="0" width="640" height="480" fill="#ffffff"/>
<text class="panel-label" x="16" y="32" font-family="Comic Sans MS" font-size="22" fill="#006400">2</text>
<text x="320" y="42" font-family="Comic Sans MS" font-size="17" text-anchor="middle" fill="#006400">CO production rate by catalyst</text>
<line x1="90" y1="400" x2="580" y2="400" stroke="#000000" stroke-width="0.6"/>
<line x1="90" y1="400" x2="90" y2="80" stroke="#000000" stroke-width="0.6"/>
<rect x="130" y="280" width="70" height="120" fill="#32cd32" stroke="#006400" stroke-width="0.6"/>
<rect x="240" y="220" width="70" height="180" fill="#ff8c00" stroke="#8b4513" stroke-width="0.6"/>
<rect x="350" y="160" width="70" height="240" fill="#ff1493" stroke="#8b008b" stroke-width="0.6"/>
<rect x="460" y="115" width="70" height="285" fill="#00bfff" stroke="#00008b" stroke-width="0.6"/>
<text x="165" y="268" font-family="Comic Sans MS" font-size="13" text-anchor="middle" fill="#000000">12</text>
<text x="275" y="208" font-family="Comic Sans MS" font-size="13" text-anchor="middle" fill="#000000">18</text>
<text x="385" y="148" font-family="Comic Sans MS" font-size="13" text-anchor="middle" fill="#000000">24</text>
<text x="495" y="103" font-family="Comic Sans MS" font-size="13" text-anchor="middle" fill="#000000">28.5</text>
<text x="165" y="424" font-family="Comic Sans MS" font-size="12" text-anchor="middle" fill="#000000">bare</text>
<text x="275" y="424" font-family="Comic Sans MS" font-size="12" text-anchor="middle" fill="#000000">doped</text>
<text x="385" y="424" font-family="Comic Sans MS" font-size="12" text-anchor="middle" fill="#000000">core-shell</text>
<text x="495" y="424" font-family="Comic Sans MS" font-size="12" text-anchor="middle" fill="#000000">core-shell + Au</text>
<text x="335" y="456" font-family="Comic Sans MS" font-size="13" text-anchor="middle" fill="#000000">catalyst variant</text>
<text x="34" y="240" font-family="Comic Sans MS" font-size="13" text-anchor="middle" fill="#000000" transform="rotate(-90 34 240)">rate (umol g-1 h-1)</text>
<g data-asset="catalyst-particle">
<circle cx="548" cy="76" r="14" fill="#9370db" stroke="#4b0082" stroke-width="0.6"/>
<circle cx="542" cy="71" r="3" fill="#ffffff"/>
<circle cx="553" cy="80" r="2.2" fill="#ffffff"/>
</g>
<text x="548" y="106" font-family="Comic Sans MS" font-size="10" text-anchor="middle" fill="#555555">catalyst</text>
</svg>
"""

FIG3 = """<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480" viewBox="0 0 640 480">
<rect x="0" y="0" width="640" height="480" fill="#ffffff"/>
<text class="panel-label" x="14" y="30" font-family="Verdana" font-size="15" fill="#008080">(C)</text>
<text x="320" y="38" font-family="Verdana" font-size="15" text-anchor="middle" fill="#008080">Charge-transfer mechanism</text>
<g data-asset="sun">
<circle cx="100" cy="96" r="20" fill="#ffe4b5" stroke="#daa520" stroke-width="2.2"/>
</g>
<text x="100" y="134" font-family="Verdana" font-size="10.5" text-anchor="middle" fill="#2f4f4f">hv</text>
<line x1="128" y1="110" x2="196" y2="150" stroke="#daa520" stroke-width="2.2"/>
<polygon points="196,142 210,154 192,160" fill="#daa520"/>
<g data-asset="catalyst-particle">
<circle cx="270" cy="190" r="52" fill="#40e0d0" stroke="#008080" stroke-width="2.2"/>
<circle cx="248" cy="172" r="9" fill="#ffffff"/>
<circle cx="292" cy="204" r="7" fill="#ffffff"/>
</g>
<text x="270" y="266" font-family="Verdana" font-size="11" text-anchor="middle" fill="#2f4f4f">semiconductor core</text>
<g data-asset="catalyst-particle">
<circle cx="430" cy="190" r="52" fill="#ffb6c1" stroke="#db7093" stroke-width="2.2"/>
<circle cx="410" cy="170" r="9" fill="#ffffff"/>
<circle cx="450" cy="206" r="7" fill="#ffffff"/>
</g>
<text x="430" y="266" font-family="Verdana" font-size="11" text-anchor="middle" fill="#2f4f4f">co-catalyst shell</text>
<line x1="326" y1="176" x2="372" y2="176" stroke="#c71585" stroke-width="2.2"/>
<polygon points="372,168 389,176 372,184" fill="#c71585"/>
<text x="350" y="162" font-family="Verdana" font-size="11" text-anchor="middle" fill="#c71585">e-</text>
<line x1="374" y1="214" x2="328" y2="214" stroke="#008b8b" stroke-width="2.2"/>
<polygon points="328,206 311,214 328,222" fill="#008b8b"/>
<text x="350" y="234" font-family="Verdana" font-size="11" text-anchor="middle" fill="#008b8b">h+</text>
<g data-asset="co2-molecule">
<circle cx="220" cy="340" r="11" fill="#ff6347" stroke="#b22222" stroke-width="2.2"/>
<circle cx="252" cy="340" r="14" fill="#696969" stroke="#2f4f4f" stroke-width="2.2"/>
<circle cx="284" cy="340" r="11" fill="#ff6347" stroke="#b22222" stroke-width="2.2"/>
</g>
<text x="252" y="376" font-family="Verdana" font-size="11" text-anchor="middle" fill="#2f4f4f">CO2 in</text>
<line x1="312" y1="340" x2="372" y2="340" stroke="#2f4f4f" stroke-width="2.2"/>
<polygon points="372,332 389,340 372,348" fill="#2f4f4f"/>
<g data-asset="co2-molecule">
<circle cx="440" cy="340" r="14" fill="#696969" stroke="#2f4f4f" stroke-width="2.2"/>
<circle cx="472" cy="340" r="11" fill="#ff6347" stroke="#b22222" stroke-width="2.2"/>
</g>
<text x="456" y="376" font-family="Verdana" font-size="11" text-anchor="middle" fill="#2f4f4f">CO out</text>
<text x="320" y="430" font-family="Verdana" font-size="10.5" text-anchor="middle" fill="#708090">Sample figure (invented) - electron and hole paths</text>
</svg>
"""

CASE = {
    "case_id": "SAMPLE-c6011c12-local",
    "note": "Author-made sample case for local validation; not an official "
            "platform case. All values invented.",
    "task": "Unify the style of fig01-fig03.svg to style-brief.json, keep "
            "every designated object (sun, catalyst-particle, "
            "co2-molecule) at its declared count, preserve all text and "
            "data values, deliver unified SVGs + reusable style_spec.json "
            "+ asset_mapping.json + result.json.",
    "output_contract": {
        "required_fields": ["case_id", "status", "outputs",
                            "style_spec", "asset_mapping",
                            "consistency", "limitations"]
    },
}

BRIEF = {
    "spec_version": 1,
    "name": "sample-journal-style",
    "source": {"note": "Target style brief supplied with the sample case "
                       "(stands in for a journal spec / reference figure)."},
    "canvas": {"width_px": 640, "height_px": 480},
    "palette": {
        "categorical": ["#0072b2", "#e69f00", "#009e73", "#d55e00",
                        "#56b4e9", "#cc79a7"],
        "grays": ["#333333", "#777777", "#bbbbbb", "#eeeeee"],
        "background": "#ffffff",
        "text": "#1a1a1a",
        "axis": "#333333",
        "roles": {"primary": "#0072b2", "highlight": "#d55e00",
                  "positive": "#009e73", "secondary": "#56b4e9"},
        "color_map": {"#ff0000": "#d55e00", "#ffd700": "#e69f00",
                      "#0000ff": "#0072b2", "#9370db": "#cc79a7"},
    },
    "typography": {
        "font_family": "Arial",
        "sizes_pt": {"title": 16, "panel_label": 14, "axis_label": 12,
                     "tick": 10, "annotation": 10},
        "size_tiers_pt": [16, 14, 12, 10],
    },
    "strokes": {
        "widths": {"emphasis": 2.0, "line": 1.2, "axis": 0.8},
        "width_tiers": [2.0, 1.2, 0.8],
        "linejoin": "round",
    },
    "panel_labels": {"convention": "lowercase-letter", "position":
                     "top-left inside panel", "weight": "bold"},
    "iconography": {
        "sun": "filled circle with 4 short rays, highlight color",
        "catalyst-particle": "filled circle, 2-3 white pore dots, "
                             "same relative size in every figure",
        "co2-molecule": "three touching circles O-C-O in a row, "
                        "oxygen in highlight color, carbon in dark gray",
    },
    "accessibility": {"colorblind_safe_palette": "Okabe-Ito subset",
                      "redundant_encoding": "direct text labels on every "
                                            "colored element"},
}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    for name, content in (("fig01-workflow.svg", FIG1),
                          ("fig02-rates.svg", FIG2),
                          ("fig03-mechanism.svg", FIG3)):
        with open(os.path.join(args.out, name), "w", encoding="utf-8") as fh:
            fh.write(content)
    with open(os.path.join(args.out, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(CASE, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "style-brief.json"), "w",
              encoding="utf-8") as fh:
        json.dump(BRIEF, fh, ensure_ascii=False, indent=2)
    print("sample series -> %s (3 figures + case.json + style-brief.json)"
          % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
