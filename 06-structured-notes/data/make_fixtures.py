#!/usr/bin/env python3
"""Regenerate the synthetic fixtures for paper-note-anchor.

Every paper below is written for this Skill; none of it is a real publication,
so no result here can be quoted as evidence about a real paper. Run:

    python make_fixtures.py --out fixtures

and the checked-in fixtures/ must come out byte-identical (after line-ending
normalisation, because the bundle stores text with the host's line endings).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

DISCLAIMER = "示例论文，由 paper-note-anchor 自造用于测试，非真实文献，不可引用其数据。"


def paper_a():
    return {
        "paper_id": "demo-ozone-svi",
        "title": "低剂量臭氧预处理对活性污泥沉降性能的影响（示例）",
        "note": DISCLAIMER,
        "sections": [
            {"id": "1", "title": "引言", "paragraphs": [
                {"id": "1.1", "page": 1,
                 "text": "活性污泥的沉降性能直接决定二沉池的固液分离效率。近年来，低剂量臭氧被用于污泥减量，"
                         "但其对沉降性能的影响尚缺乏长周期证据（图 1）。"},
                {"id": "1.2", "page": 1,
                 "text": "本文以 SVI 与小粒径占比双指标评价臭氧预处理的效果，并在连续运行条件下检验其稳定性。"},
            ]},
            {"id": "2", "title": "材料与方法", "paragraphs": [
                {"id": "2.1", "page": 2,
                 "text": "试验采用 A/O 工艺中试装置，有效容积 3.2 m³，进水 COD 为 320±18 mg/L，"
                         "水力停留时间 8.5 h。"},
                {"id": "2.2", "page": 2,
                 "text": "臭氧投加量设为 0、5、10 mg O3/g SS 三档，每档运行 20 d；SVI 按标准方法测定，"
                         "粒径分布用激光粒度仪测定（表 1）。"},
            ]},
            {"id": "3", "title": "结果", "paragraphs": [
                {"id": "3.1", "page": 4,
                 "text": "10 mg O3/g SS 组 SVI 由 142 mL/g 降至 96 mL/g，降幅 32.4%，"
                         "而 5 mg O3/g SS 组仅降 11.3%（图 2）。"},
                {"id": "3.2", "page": 4,
                 "text": "小粒径（<50 µm）占比在 10 mg 组由 18.6% 升至 41.2%，与 SVI 的相关系数为 −0.78。"},
            ]},
            {"id": "4", "title": "讨论", "paragraphs": [
                {"id": "4.1", "page": 5,
                 "text": "SVI 下降主要来自胞外聚合物解体导致的絮体破碎，而非真正的沉降性能改善；"
                         "因此 SVI 单项指标可能高估处理效果。"},
            ]},
            {"id": "5", "title": "局限", "paragraphs": [
                {"id": "5.1", "page": 6,
                 "text": "本试验仅覆盖 60 d、单一水质条件，进水 COD 波动不超过 18 mg/L；"
                         "结论不适用于工业废水或更长时间尺度。"},
                {"id": "5.2", "page": 6,
                 "text": "未测定臭氧对硝化菌活性的影响，因此不能据此评价出水氨氮风险。"},
            ]},
        ],
    }


def paper_c():
    return {
        "paper_id": "demo-mbr-fouling",
        "title": "膜生物反应器跨膜压差上升速率的运行因素分析（示例）",
        "note": DISCLAIMER,
        "sections": [
            {"id": "1", "title": "引言", "paragraphs": [
                {"id": "1.1", "page": 1,
                 "text": "跨膜压差上升速率是膜生物反应器运行成本的主导因素，但不同清洗策略下的对比数据仍然有限。"},
            ]},
            {"id": "2", "title": "方法", "paragraphs": [
                {"id": "2.1", "page": 2,
                 "text": "运行两套中试 MBR，膜面积 12.5 m²，通量维持 18 L/(m²·h)，比较 30 d 与 60 d 清洗周期。"},
                {"id": "2.2", "page": 3,
                 "text": "跨膜压差每 2 h 记录一次，清洗后按恢复通量归一化。"},
            ]},
            {"id": "3", "title": "结果", "paragraphs": [
                {"id": "3.1", "page": 4,
                 "text": "60 d 清洗周期的跨膜压差上升速率为 0.42 kPa/d，30 d 周期为 0.61 kPa/d。"},
            ]},
            {"id": "4", "title": "讨论", "paragraphs": [
                {"id": "4.1", "page": 5,
                 "text": "延长清洗周期降低了化学清洗频次，但上升速率的差异在 95% 置信区间内并不显著，"
                         "因此不能简单归因于清洗周期。"},
            ]},
            {"id": "5", "title": "附录", "paragraphs": [
                {"id": "5.1", "page": 8,
                 "text": "附录给出各阶段膜组件的扫描电镜图像。"},
            ]},
        ],
    }


def notes_a():
    return {
        "paper_id": "demo-ozone-svi",
        "title": "低剂量臭氧预处理对活性污泥沉降性能的影响（示例）",
        "note": DISCLAIMER,
        "blocks": [
            {"key": "question", "title": "研究问题", "from_sections": ["1"], "claims": [
                {"text": "低剂量臭氧对活性污泥沉降性能的影响缺乏长周期证据",
                 "anchors": ["1.1"], "tags": ["rq", "gap"]},
                {"text": "需要同时用 SVI 与小粒径占比评价效果",
                 "anchors": ["1.2"], "tags": ["rq"]},
            ]},
            {"key": "method", "title": "数据与方法", "from_sections": ["2"], "claims": [
                {"text": "A/O 中试装置，有效容积 3.2 m³，进水 COD 320±18 mg/L，HRT 8.5 h",
                 "anchors": ["2.1"], "tags": ["setting"]},
                {"text": "臭氧三档投加 0、5、10 mg O3/g SS，每档运行 20 d",
                 "anchors": ["2.2"], "tags": ["condition"]},
            ]},
            {"key": "results", "title": "主要发现", "from_sections": ["3"], "claims": [
                {"text": "10 mg O3/g SS 组 SVI 由 142 mL/g 降至 96 mL/g，降幅 32.4%",
                 "anchors": ["3.1"], "tags": ["finding"]},
                {"text": "小粒径占比由 18.6% 升至 41.2%，与 SVI 的相关系数为 −0.78",
                 "anchors": ["3.2"], "tags": ["finding", "statistics"]},
                {"text": "图 2 给出三档投加下的 SVI 时程",
                 "anchors": ["3.1"], "tags": ["figure"]},
            ]},
            {"key": "extension", "title": "延伸与待验证", "from_sections": ["4"], "claims": [
                {"text": "下降可能来自 EPS 解体导致的絮体破碎，需用粒径与 EPS 数据复核，不能只凭 SVI 判断改善",
                 "anchors": ["4.1"], "tags": ["mechanism", "next"]},
            ]},
            {"key": "limitations", "title": "局限与前提", "from_sections": ["5"], "claims": [
                {"text": "结论只在 60 d、单一水质、COD 波动不超过 18 mg/L 的条件下成立，不能外推到工业废水",
                 "anchors": ["5.1"], "tags": ["precondition"]},
                {"text": "未测硝化菌活性，不能据此评价出水氨氮风险",
                 "anchors": ["5.2"], "tags": ["precondition", "unmeasured"]},
            ]},
        ],
        "skipped": [],
    }


def notes_b():
    """Same paper, a draft with the failure modes the checker is supposed to catch."""
    return {
        "paper_id": "demo-ozone-svi",
        "title": "低剂量臭氧预处理对活性污泥沉降性能的影响（示例，缺陷草稿）",
        "note": DISCLAIMER,
        "blocks": [
            {"key": "question", "title": "研究问题", "from_sections": ["1"], "claims": [
                {"text": "臭氧对沉降性能的影响缺乏证据", "anchors": [], "tags": ["rq"]},
                {"text": "本文结尾提到的结论在引言中出现", "anchors": ["3.1"], "tags": ["rq"]},
            ]},
            {"key": "results", "title": "主要发现", "from_sections": ["3"], "claims": [
                {"text": "SVI 与小粒径占比的相关系数为 0.93", "anchors": ["3.2"], "tags": ["finding"]},
                {"text": "SVI 与小粒径占比的相关系数为 0.93", "anchors": ["3.2"], "tags": ["finding"]},
                {"text": "图 5 给出各档投加的粒径分布", "anchors": ["3.2"], "tags": ["figure"]},
            ]},
            {"key": "method", "title": "数据与方法", "from_sections": ["2"], "claims": [
                {"text": "三档投加 0、5、10 mg O3/g SS", "anchors": ["9.9"], "tags": ["condition"]},
            ]},
            {"key": "limitations", "title": "局限与前提", "from_sections": ["5"], "claims": []},
        ],
        "skipped": [{"section": "7", "reason": "附录"}],
    }


def notes_c():
    """A draft that is not wrong but not clean either: partial, needs a human."""
    return {
        "paper_id": "demo-mbr-fouling",
        "title": "膜生物反应器跨膜压差上升速率的运行因素分析（示例，待复核草稿）",
        "note": DISCLAIMER,
        "blocks": [
            {"key": "question", "title": "研究问题", "from_sections": ["1"], "claims": [
                {"text": "不同清洗策略下的跨膜压差对比数据有限", "anchors": ["1.1"], "tags": ["rq", "gap"]},
            ]},
            {"key": "method", "title": "数据与方法", "from_sections": ["2"], "claims": [
                {"text": "两套中试 MBR，膜面积 12.5 m²，通量 18 L/(m²·h)",
                 "anchors": ["2.1"], "tags": ["setting"]},
                {"text": "跨膜压差每 2 h 记录一次", "anchors": ["2.2"], "tags": ["condition"]},
            ]},
            {"key": "results", "title": "主要发现", "from_sections": ["3", "4"], "claims": [
                {"text": "60 d 周期上升速率 0.42 kPa/d，30 d 周期 0.61 kPa/d",
                 "anchors": ["3.1"], "tags": ["finding"]},
                {"text": "表 3 汇总了两个周期的化学清洗次数", "anchors": ["3.1"], "tags": ["table"]},
                {"text": "上升速率差异在 95% 置信区间内不显著", "anchors": ["4.1"]},
            ]},
            {"key": "extension", "title": "延伸与待验证", "from_sections": ["4"], "claims": [
                {"text": "清洗周期与上升速率的关系需在更长运行时间内复核", "anchors": ["4.1"], "tags": ["next"]},
            ]},
            {"key": "limitations", "title": "局限与前提", "from_sections": ["4"], "claims": [
                {"text": "差异不显著，因此不能把上升速率简单归因于清洗周期",
                 "anchors": ["4.1"], "tags": ["precondition"]},
            ]},
        ],
        "skipped": [{"section": "5", "reason": ""}],
    }


CASES = {
    "paper_a.json": paper_a,
    "paper_c.json": paper_c,
    "notes_a.json": notes_a,
    "notes_b.json": notes_b,
    "notes_c.json": notes_c,
}


def main(argv=None):
    ap = argparse.ArgumentParser(description="write the synthetic fixtures")
    ap.add_argument("--out", default="fixtures")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in CASES.items():
        path = out / name
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(fn(), fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("wrote %s (%d bytes)" % (name, path.stat().st_size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
