#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single source of truth for the intro-ledger fixtures (3 cases + answer key).

The literature entries are explicitly marked FIXTURE-* : they are not real
papers, and the cases are not real submission drafts. Everything here is
hand-written for this package, so nothing in the bundle can be mistaken for a
platform-provided case.

    python3 make_fixture.py           # (re)write data/fixture/*
    python3 make_fixture.py --check   # compare with what is on disk; exit 1 on drift
"""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixture"

CASES = [
    {
        "case_id": "case_a",
        "topic": "efficient long-document question answering with sparse retrieval",
        "venue": "FIXTURE-VENUE-A",
        "language": "en",
        "fixture_note": "Hand-written fixture for intro-ledger; not a real submission and the literature entries are fictional.",
        "literature": [
            {"id": "L1", "title": "FIXTURE-L1: sparse retrieval for long documents",
             "authors": "Fixture Author A", "year": 2021, "venue": "FIXTURE-VENUE-A", "kind": "method"},
            {"id": "L2", "title": "FIXTURE-L2: dual encoders for passage search",
             "authors": "Fixture Author B", "year": 2022, "venue": "FIXTURE-VENUE-B", "kind": "baseline"},
            {"id": "L3", "title": "FIXTURE-L3: cross-encoder reranking at scale",
             "authors": "Fixture Author C", "year": 2023, "venue": "FIXTURE-VENUE-C", "kind": "method"},
            {"id": "L4", "title": "FIXTURE-L4: long-document QA benchmark",
             "authors": "Fixture Author D", "year": 2020, "venue": "FIXTURE-VENUE-D", "kind": "dataset"},
        ],
        "claims": [
            {"id": "B1", "role": "background",
             "text": "Sparse retrieval keeps inference cost linear in the number of indexed passages, which matters when a single query has to cover a long input.",
             "supports": ["L1", "L2"]},
            {"id": "R1", "role": "related",
             "text": "Dual encoders dominate short-passage benchmarks, while cross-encoder reranking recovers accuracy on long passages at a much higher cost per query.",
             "supports": ["L3", "L4"]},
            {"id": "G1", "role": "gap",
             "text": "No prior fixture work reports latency and answer quality on the same long-document split: existing systems either re-rank with a full cross encoder, which is quadratic in passages, or drop passages, which loses recall, so the two costs are never compared under one budget.",
             "supports": ["L1", "L3"]},
            {"id": "D1", "role": "contribution",
             "text": "We report latency and answer quality for both families under one token budget on the fixture split.",
             "evidence": "Table 2 (fixture): sparse 0.71 EM at 38 ms/query, dense+rerank 0.74 EM at 210 ms/query.",
             "supports": []},
        ],
    },
    {
        "case_id": "case_b",
        "topic": "domain adaptation of retrieval models for enterprise search",
        "venue": None,
        "language": "en",
        "fixture_note": "Hand-written fixture; deliberately incomplete (unsupported claim, vague gap, orphan entry, missing metadata).",
        "literature": [
            {"id": "L1", "title": "FIXTURE-L1: domain-adaptive retrieval",
             "authors": "Fixture Author E", "year": 2022, "venue": "FIXTURE-VENUE-E", "kind": "method"},
            {"id": "L2", "title": "FIXTURE-L2: enterprise search test collection",
             "authors": None, "year": None, "venue": None, "kind": "dataset"},
            {"id": "L3", "title": "FIXTURE-L3: query reformulation for intranets",
             "authors": "Fixture Author F", "year": 2019, "venue": "FIXTURE-VENUE-F", "kind": "method"},
        ],
        "claims": [
            {"id": "B1", "role": "background",
             "text": "Retrieval models trained on open web collections lose accuracy when they are moved to enterprise intranets.",
             "supports": ["L1", "L2"]},
            {"id": "B2", "role": "background",
             "text": "Long-document question answering is important for enterprise search.",
             "supports": []},
            {"id": "G1", "role": "gap",
             "text": "Many studies have explored this topic, but there is still a gap.",
             "supports": ["L1"]},
            {"id": "D1", "role": "contribution",
             "text": "We adapt a sparse retriever to an enterprise collection with a two-stage fine-tuning schedule.",
             "evidence": "Table 3 (fixture): +4.2 nDCG over the web-trained baseline.",
             "supports": []},
        ],
    },
    {
        "case_id": "case_c",
        "topic": "cost-aware comparison of sparse and dense retrieval",
        "venue": "FIXTURE-VENUE-C",
        "language": "en",
        "fixture_note": "Hand-written fixture; deliberately contains one unregistered citation label and one contribution without evidence.",
        "literature": [
            {"id": "L1", "title": "FIXTURE-L1: sparse retrieval under a token budget",
             "authors": "Fixture Author G", "year": 2021, "venue": "FIXTURE-VENUE-A", "kind": "method"},
            {"id": "L2", "title": "FIXTURE-L2: dense passage retrieval",
             "authors": "Fixture Author H", "year": 2020, "venue": "FIXTURE-VENUE-B", "kind": "baseline"},
            {"id": "L3", "title": "FIXTURE-L3: reranking with cross encoders",
             "authors": "Fixture Author I", "year": 2022, "venue": "FIXTURE-VENUE-C", "kind": "method"},
            {"id": "L4", "title": "FIXTURE-L4: nested-question benchmark",
             "authors": "Fixture Author J", "year": 2023, "venue": "FIXTURE-VENUE-D", "kind": "dataset"},
        ],
        "claims": [
            {"id": "B1", "role": "background",
             "text": "Sparse and dense retrievers trade accuracy for cost, and the trade-off is usually reported on short passages only.",
             "supports": ["L1", "C9"]},
            {"id": "R1", "role": "related",
             "text": "Dense passage retrieval improves recall on paraphrased queries, while cross-encoder reranking improves precision at the top of the ranking.",
             "supports": ["L2", "L3"]},
            {"id": "G1", "role": "gap",
             "text": "Existing fixture pipelines report either latency or answer quality: the sparse family is fast but loses recall on nested questions, while the dense family is accurate but quadratic, and no fixture study reports both under one budget.",
             "supports": ["L1", "L4"]},
            {"id": "D1", "role": "contribution",
             "text": "We put both families under the same token budget and report latency next to answer quality.",
             "evidence": "",
             "supports": []},
        ],
    },
]

GOLD = {
    "fixture_version": "1.0.0",
    "schema": "intro-ledger case v1",
    "note": "Expectations are hand-written from the fixture design, not copied from a run.",
    "expectations": {
        "case_a": {
            "codes": [],
            "counts": {"literature": 4, "claims": 4, "claims_needing_support": 3,
                       "claims_supported": 3, "errors": 0, "warnings": 0, "todos": 0},
            "citation_coverage": 1.0,
            "support_coverage": 1.0,
            "labels": ["C1", "C2", "C3", "C4"],
            "gap_specific": True,
        },
        "case_b": {
            "codes": ["MISSING_METADATA", "ORPHAN_LITERATURE", "UNSUPPORTED_CLAIM", "VAGUE_GAP"],
            "counts": {"literature": 3, "claims": 4, "claims_needing_support": 3,
                       "claims_supported": 2, "errors": 2, "warnings": 1, "todos": 3},
            "citation_coverage": 0.6667,
            "support_coverage": 0.6667,
            "labels": ["C1", "C2", "C3"],
            "gap_specific": False,
        },
        "case_c": {
            "codes": ["CONTRIBUTION_WITHOUT_EVIDENCE", "UNREGISTERED_CITATION"],
            "counts": {"literature": 4, "claims": 4, "claims_needing_support": 3,
                       "claims_supported": 3, "errors": 2, "warnings": 0, "todos": 0},
            "citation_coverage": 1.0,
            "support_coverage": 1.0,
            "labels": ["C1", "C2", "C3", "C4"],
            "gap_specific": True,
        },
    },
}


def artifacts():
    out = {}
    for case in CASES:
        out["fixture/%s.json" % case["case_id"]] = json.dumps(case, ensure_ascii=False, indent=2) + "\n"
    out["fixture/gold.json"] = json.dumps(GOLD, ensure_ascii=False, indent=2) + "\n"
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write or verify the intro-ledger fixtures.")
    ap.add_argument("--out-dir", default=str(FIXTURES))
    ap.add_argument("--check", action="store_true", help="verify the files on disk instead of writing them")
    args = ap.parse_args(argv)
    target = Path(args.out_dir)

    files = artifacts()
    if args.check:
        bad = 0
        for rel, text in files.items():
            p = target / Path(rel).name if target.name == "fixture" else target / rel
            if not p.exists():
                print("MISMATCH: missing %s" % p)
                bad += 1
            elif p.read_text(encoding="utf-8") != text:
                print("MISMATCH: %s differs from make_fixture.py" % p)
                bad += 1
        if bad:
            print("%d fixture file(s) drifted; run make_fixture.py to regenerate" % bad)
            return 1
        print("fixtures match make_fixture.py (%d files)" % len(files))
        return 0

    target.mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        p = target / Path(rel).name if target.name == "fixture" else target / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    print("wrote %d files under %s" % (len(files), target))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
