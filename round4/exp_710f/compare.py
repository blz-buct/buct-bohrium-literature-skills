#!/usr/bin/env python3
"""Compare an unadapted deck and adapted candidate against the same target template."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from lib.caseio import read_json
from lib.comparison import write_comparison


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="Unadapted starting PPTX")
    parser.add_argument("--candidate", required=True, help="Adapted PPTX")
    parser.add_argument("--template", required=True, help="Organizer target PPTX")
    parser.add_argument("--out", required=True, help="comparison.json path")
    parser.add_argument("--pages", help="Optional final pages.json for source-order metrics")
    parser.add_argument("--requested-slide-count", type=int)
    args = parser.parse_args()
    document = read_json(args.pages, {}) if args.pages else {}
    report = write_comparison(args.out, args.baseline, args.candidate, args.template,
                              args.requested_slide_count, document)
    print(json.dumps({"comparison": str(Path(args.out).resolve()),
                      "baseline_target_layouts": report["baseline"]["metrics"]["slides_bound_to_byte_identical_target_layout"],
                      "candidate_target_layouts": report["candidate"]["metrics"]["slides_bound_to_byte_identical_target_layout"],
                      "native_payload_retention": report["source_native_payload_retention"]["ratio"],
                      "scope": report["scope"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
