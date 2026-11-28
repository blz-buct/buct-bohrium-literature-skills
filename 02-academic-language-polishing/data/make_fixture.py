#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_fixture — the single source of truth for the bundled fixtures.

Running it writes, next to this file:

    fixture/manuscript.md       the draft used as input (18 injected defects,
                                exactly one per rule in rules.json)
    fixture/clean_reference.md  a rewritten version of the same content; the
                                linter is expected to report nothing on it
    fixture/gold.json           machine-readable answer key: which paragraph /
                                sentence / rule the injections sit on, plus the
                                counts the evaluation is allowed to expect

``--check`` re-renders everything in memory and compares it byte for byte with
the files on disk, so a drifting fixture fails loudly instead of silently
invalidating the numbers quoted in results/answer.md.

Nothing here depends on the linter: the fixture is authored text, and the
answer key is authored alongside it.  The linter is graded against the key.

Usage:
    python make_fixture.py            # (re)write fixture/
    python make_fixture.py --check    # verify fixture/ matches this script
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixture"

TITLE = "# Compressed encoders for domain text --- fixture draft"

#: (paragraph, [(rule_id or "", sentence)]) --- one sentence per line.
#: Every rule id of rules.json appears exactly once, so the answer key has a
#: one-to-one correspondence between rules and injected defects.
BAD_PARAS = [
    (1, [
        ("CHI-01", "As is well known, pretrained encoders have become the default backbone for text classification."),
        ("", "Most systems pair a transformer encoder with a task-specific head and fine-tune the whole stack."),
        ("CHI-02", "Compression therefore plays a critical role in deployment, where memory rather than latency is the binding constraint."),
        ("", "A convolutional neural network (CNN) trained on domain text already captures most of the lexical regularities we need."),
        ("RED-03", "A large number of systems rely on pretrained embeddings, and the baseline in this paper is one of them."),
    ]),
    (2, [
        ("", "We study whether a small encoder can match a larger one once both are compressed to the same budget."),
        ("ABBR-01", "A recent LLM benchmark reports comparable accuracy at a fraction of the quadratic cost."),
        ("RED-04", "It is worth noting that block-sparse and low-rank approximations differ mainly in which tokens they keep exact."),
        ("TERM-01", "Earlier ConvNet encoders were replaced once attention removed the recurrence bottleneck."),
        ("", "Large language model (LLM) benchmarks also rely on these encoders as frozen feature extractors."),
    ]),
    (3, [
        ("RED-02", "We collected 480 labeled abstracts from three public corpora between 2019 and 2023 in order to build a balanced evaluation set."),
        ("LEN-01", "We truncated every document to 4,096 tokens with a byte-pair tokenizer trained on the same corpus, dropped abstracts whose reference lists were incomplete, and kept the original train, development, and test splits so that the evaluation remains comparable with earlier work on this benchmark."),
        ("", "We fine-tuned a 6-layer encoder with a hidden size of 768 for 12 epochs."),
        ("PAS-01", "All runs were executed on a single GPU and were repeated three times with different seeds."),
        ("", "We observed a consistent gain of 2.1 accuracy points over the recurrent baseline."),
    ]),
    (4, [
        ("REG-01", "A lot of prior systems require a separate reranker, whereas our encoder scores passages directly."),
        ("RED-01", "The out-of-domain drop is small due to the fact that the two corpora share the same annotation guide."),
        ("ABS-01", "The ablation proves that sparsity, rather than depth, drives the gain."),
        ("SVA-01", "The results shows a consistent gain of 2.1 accuracy points over the recurrent baseline."),
        ("ART-01", "We list all hyperparameters in appendix and release the code with the paper."),
    ]),
    (5, [
        ("PUN-03", "We evaluated only English abstracts , so the tokenizer behaviour on morphologically rich languages remains untested."),
        ("TNS-01", "The annotation budget allows two passes over each document, and disagreements were resolved by a third annotator."),
        ("PUN-01", "Because the test set was small\uff0cthe confidence intervals were wide."),
        ("PUN-02", "We therefore  reported the intervals as descriptive rather than inferential."),
    ]),
]

#: A hand-written rewrite of the same content.  No rule of rules.json may fire
#: on it; it is the negative control for false positives.
CLEAN_PARAS = [
    (1, [
        "Compression lets a single encoder serve many deployment targets, yet published comparisons rarely hold the parameter budget fixed.",
        "Most systems pair a transformer encoder with a task-specific head and fine-tune the whole stack.",
        "In our setting memory, not latency, is the binding constraint during inference.",
        "A convolutional neural network (CNN) trained on domain text already captures most of the lexical regularities we need.",
        "Many published pipelines reuse such encoders as frozen feature extractors, and our baseline follows the same recipe.",
    ]),
    (2, [
        "Large language model (LLM) benchmarks report comparable accuracy at a fraction of the quadratic cost.",
        "We ask whether a small encoder matches a larger one once both are compressed to the same budget.",
        "Block-sparse and low-rank approximations differ mainly in which tokens they keep exact.",
        "Earlier convolutional neural network encoders were replaced once attention removed the recurrence bottleneck.",
        "These encoders also serve as frozen feature extractors in most retrieval pipelines we review.",
    ]),
    (3, [
        "We collected 480 labeled abstracts from three public corpora between 2019 and 2023 to build a balanced evaluation set.",
        "We truncated every document to 4,096 tokens with a byte-pair tokenizer trained on the same corpus and dropped abstracts whose reference lists were incomplete.",
        "We fine-tuned a 6-layer encoder with a hidden size of 768 for 12 epochs.",
        "All runs ran on a single GPU and were repeated three times with different seeds.",
        "We observed a consistent gain of 2.1 accuracy points over the recurrent baseline.",
    ]),
    (4, [
        "Many prior systems require a separate reranker, whereas our encoder scores passages directly.",
        "The out-of-domain drop is small because the two corpora share the same annotation guide.",
        "The ablation indicates that sparsity, rather than depth, drives the gain.",
        "The results show a consistent gain of 2.1 accuracy points over the recurrent baseline.",
        "We list all hyperparameters in the appendix and release the code with the paper.",
    ]),
    (5, [
        "We evaluated only English abstracts, so the tokenizer behaviour on morphologically rich languages remains untested.",
        "The annotation budget allowed two passes over each document, and disagreements were resolved by a third annotator.",
        "Because the test set was small, the confidence intervals were wide.",
        "We therefore reported the intervals as descriptive rather than inferential.",
    ]),
]

#: One line per injection, used verbatim in the answer key and in answer.md.
NOTES = {
    "CHI-01": "空转铺垫：删除 'As is well known,'，直接给出可核对的事实",
    "CHI-02": "泛化 role 表述：写成具体作用（例如哪一项资源受影响）",
    "RED-01": "五词连接短语等价于 because，机械替换",
    "RED-02": "in order 不承载语义，机械删除",
    "RED-03": "数量短语压缩为 many，机械替换",
    "RED-04": "提示语压缩为句首副词 Notably，机械替换",
    "REG-01": "口语量词改 many，机械替换",
    "ABS-01": "prove 超出观察性实验能支持的强度，弱化并绑定证据位置",
    "PAS-01": "两句被动堆叠，补出施事者或改用 we 作主语",
    "LEN-01": "单句 44 词，按逻辑切成两句（截断规则 / 划分规则）",
    "TNS-01": "段落主体为过去时，该句以现在时开场，统一为过去时",
    "SVA-01": "中心词 results 为复数，谓语应为 show",
    "ART-01": "介词后裸单数名词 appendix，补冠词或改复数",
    "PUN-01": "全角逗号，机械替换为半角逗号加空格",
    "PUN-02": "连续两个空格，机械压缩为一个",
    "PUN-03": "标点前空格，机械删除",
    "TERM-01": "术语变体 ConvNet，统一为 canonical 写法",
    "ABBR-01": "缩写 LLM 先于定义出现，首次出现处补全称",
}


def render(paras, *, clean=False):
    """Render a paragraph list into the .md wire format."""
    out = [TITLE, ""]
    for no, items in paras:
        out.append("[[P%d]]" % no)
        if clean:
            out.extend(items)
        else:
            out.extend(sentence for _rid, sentence in items)
        out.append("")
    return "\n".join(out)


def build_gold():
    injected = []
    for no, items in BAD_PARAS:
        for idx, (rid, sentence) in enumerate(items, 1):
            if not rid:
                continue
            injected.append({
                "para": no,
                "sentence": idx,
                "rule_id": rid,
                "quote": sentence,
                "note": NOTES[rid],
            })
    rules = json.loads((HERE / "rules.json").read_text(encoding="utf-8"))["rules"]
    sev = {r["id"]: r["severity"] for r in rules}
    auto = {r["id"]: bool(r.get("auto")) for r in rules}
    for it in injected:
        it["severity"] = sev[it["rule_id"]]
        it["auto"] = auto[it["rule_id"]]
    auto_n = sum(1 for it in injected if it["auto"])
    return {
        "fixture": "fixture/manuscript.md",
        "clean_control": "fixture/clean_reference.md",
        "ruleset_version": json.loads(
            (HERE / "rules.json").read_text(encoding="utf-8"))["version"],
        "rule_count": len(rules),
        "expected": {
            "findings": len(injected),
            "rules_hit": len({it["rule_id"] for it in injected}),
            "auto_findings": auto_n,
            "manual_findings": len(injected) - auto_n,
            "clean_control_findings": 0,
            "after_autofix": {
                "findings": len(injected) - auto_n,
                "auto": 0,
                "applied": auto_n,
            },
        },
        "injected": injected,
    }


def artifacts():
    return {
        "fixture/manuscript.md": render(BAD_PARAS),
        "fixture/clean_reference.md": render(CLEAN_PARAS, clean=True),
        "fixture/gold.json": json.dumps(build_gold(), ensure_ascii=False, indent=1) + "\n",
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="render / verify the bundled fixtures")
    ap.add_argument("--check", action="store_true",
                    help="compare rendered output with the files on disk")
    ap.add_argument("--out-dir", default=str(FIXTURES))
    args = ap.parse_args(argv)
    out_dir = Path(args.out_dir)
    problems = []
    for rel, text in sorted(artifacts().items()):
        target = out_dir / Path(rel).name if out_dir.name == "fixture" else out_dir / rel
        if args.check:
            cur = target.read_text(encoding="utf-8") if target.exists() else None
            if cur != text:
                problems.append("%s differs from make_fixture.py" % target)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            print("wrote %s (%d bytes)" % (target, len(text.encode("utf-8"))))
    if args.check:
        if problems:
            for p in problems:
                print("MISMATCH: %s" % p, file=sys.stderr)
            return 1
        print("fixtures match make_fixture.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
