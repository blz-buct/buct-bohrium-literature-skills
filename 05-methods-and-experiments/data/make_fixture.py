#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single source of truth for the method-repro fixtures.

Three material bundles (a protocol note, a config file and a run log) are
hand-written here; they are synthetic fixtures, not real experiment records.
Layout: data/materials/<case>/{protocol.md,params.cfg,run.log} + data/gold.json.

    python3 make_fixture.py           # (re)write the material bundles + gold.json
    python3 make_fixture.py --check   # compare with disk; exit 1 on drift
"""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MATERIALS = HERE / "materials"

FILES = {
    "case_full/protocol.md": """# Experiment protocol (fixture)

We evaluate on the FIXTURE-Bench v2 corpus, collected from FIXTURE-Archive under CC-BY-4.0.
Hardware: NVIDIA A100 80GB, single device.
Software: torch 2.1.0, transformers 4.38.2, python 3.11.6.
Statistics: paired bootstrap with 1000 resamples and 95% confidence intervals.
Ethics: data is public and de-identified; availability: all splits released at FIXTURE-URL.
""",
    "case_full/params.cfg": """batch_size=32
learning_rate=3e-5
epochs=12
seed=13
max_length=512
beam=4
""",
    "case_full/run.log": """[run] start
[run] batch_size=32 seed=13 epochs=12
[run] learning_rate=3e-5 max_length=512 beam=4
[run] done
""",
    "case_partial/protocol.md": """# Experiment protocol (fixture)

We evaluate on the FIXTURE-Bench v2 corpus, collected from FIXTURE-Archive under CC-BY-4.0.
Statistics: paired bootstrap with 1000 resamples and 95% confidence intervals.
""",
    "case_partial/params.cfg": """batch_size=16
learning_rate=5e-5
epochs=8
seed=7
""",
    "case_partial/run.log": """[run] start
[run] batch_size=16 seed=7
[run] done
""",
    "case_conflict/protocol.md": """# Experiment protocol (fixture)

We evaluate on the FIXTURE-Bench v2 corpus, collected from FIXTURE-Archive under CC-BY-4.0.
Hardware: NVIDIA A100 80GB, single device.
Software: torch 2.1.0 and python 3.11.6.
Statistics: paired bootstrap with 1000 resamples and 95% confidence intervals.
""",
    "case_conflict/params.cfg": """batch_size=32
learning_rate=3e-5
epochs=12
seed=13
""",
    "case_conflict/run.log": """[run] start
[run] batch_size=64 seed=21
[run] learning_rate=3e-5
[run] done
""",
}

GOLD = {
    "fixture_version": "1.0.0",
    "note": "Hand-written fixture bundles; not real experiment records.",
    "categories": ["materials", "instrument", "software", "statistics", "ethics"],
    "expectations": {
        "case_full": {
            "coverage": 1.0,
            "found": ["materials", "instrument", "software", "statistics", "ethics"],
            "missing": [],
            "todos": 0,
            "conflicts": [],
            "parameters": {"batch_size": "32", "learning_rate": "3e-5", "epochs": "12",
                           "seed": "13", "max_length": "512", "beam": "4"},
            "strict_exit": 0,
        },
        "case_partial": {
            "coverage": 0.4,
            "found": ["materials", "statistics"],
            "missing": ["instrument", "software", "ethics"],
            "todos": 3,
            "conflicts": [],
            "parameters": {"batch_size": "16", "learning_rate": "5e-5", "epochs": "8", "seed": "7"},
            "strict_exit": 2,
        },
        "case_conflict": {
            "coverage": 0.8,
            "found": ["materials", "instrument", "software", "statistics"],
            "missing": ["ethics"],
            "todos": 1,
            "conflicts": [{"key": "batch_size", "values": ["32", "64"]},
                          {"key": "seed", "values": ["13", "21"]}],
            "parameters": {"learning_rate": "3e-5", "epochs": "12"},
            "strict_exit": 2,
        },
    },
}


def gold_text():
    return json.dumps(GOLD, ensure_ascii=False, indent=2) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write or verify the method-repro material bundles.")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    targets = [(MATERIALS / rel, text) for rel, text in FILES.items()]
    targets.append((HERE / "gold.json", gold_text()))

    if args.check:
        bad = 0
        for path, text in targets:
            if not path.exists():
                print("MISMATCH: missing %s" % path)
                bad += 1
            elif path.read_text(encoding="utf-8") != text:
                print("MISMATCH: %s differs from make_fixture.py" % path)
                bad += 1
        if bad:
            print("%d fixture file(s) drifted; run make_fixture.py to regenerate" % bad)
            return 1
        print("fixtures match make_fixture.py (%d files)" % len(targets))
        return 0

    for path, text in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    print("wrote %d files under %s and %s" % (len(targets), MATERIALS, HERE / "gold.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
