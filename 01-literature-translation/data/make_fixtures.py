# -*- coding: utf-8 -*-
"""Regenerate the three bundled fixtures for the xlate skill.

The paper excerpt is SYNTHETIC (written for this fixture set, not a real
publication); the draft translations are deliberately imperfect so that every
check has something to report. Run ``python make_fixtures.py`` to rebuild.

    case_a  well-formed draft: term lock, ids, numbers, citations all clean
    case_b  defective draft: missing segment, duplicated segment, term drift,
            dropped number, invented number, dropped citation, dropped "threefold"
    case_c  Chinese-source passthrough + one unconfirmed but required term
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "fixtures"

# --- synthetic source: 8 English segments, IMRaD-like order ------------------
SOURCE = [
    ("S1", "Title and Abstract", 1,
     "Molecular property prediction remains difficult because labelled data stay scarce, "
     "so graph neural network models are usually trained by self-supervised pretraining and "
     "then fine-tuned on a small labelled set. Self-supervised pretraining refers to learning "
     "representations from unlabelled molecular graphs. In this paper we show that a graph neural "
     "network trained this way reaches a mean absolute error of 0.42 on six public benchmarks, "
     "which takes 36 h on a single GPU."),
    ("S2", "Section 2 Methods", 3,
     "We pre-train on 2 million unlabelled molecules with an attention mechanism that attends "
     "only to the k-hop neighbourhood of each node (k = 3). The attention mechanism is trained "
     "with a masked-atom objective, and the learning rate follows a cosine schedule from 1e-4. "
     "Fine-tuning on a public benchmark improves the mean absolute error by 12.5% over the "
     "supervised baseline within 128 epochs."),
    ("S3", "Section 2 Methods", 4,
     "The encoder is a message passing network with residual connections, and its readout "
     "operator is a sum over all node embeddings (Eq. 2). This design keeps the number of "
     "parameters at 3.1 million. Message passing here means the exchange of hidden vectors "
     "along molecular bonds, not the exchange of scalar descriptors."),
    ("S4", "Section 3 Results", 5,
     "We evaluate on four in-house assays with 1,000 labelled compounds each, whereas previous "
     "work reports only on public data [3], [7, 8]. The attention mechanism contributes most of "
     "the gain: removing it raises the mean absolute error to 0.61."),
    ("S5", "Section 3 Results", 6,
     "Self-supervised pretraining therefore helps most when the labelled set is small: with "
     "5-fold cross-validation the gain over the supervised baseline grows to 18%, and we also "
     "report whether the gain survives a change of scaffold split."),
    ("S6", "Section 4 Discussion", 7,
     "A graph neural network of this size is cheap to train but hard to audit, and its "
     "predictions are not certified for clinical use. The open benchmark in Section 3 is "
     "released with this paper; it uses threefold cross-validation on 12 targets, and we do "
     "not claim that the attention mechanism alone explains the gain."),
    ("S7", "Figure 2 caption", 9,
     "Figure 2: The message passing layer updates each node from its 1-hop neighbours, so the "
     "receptive field grows with depth like 0.87 times the diameter; the curve in panel (b) is "
     "not monotone, but the trend is clear [11]."),
    ("S8", "Section 5 Data availability", 11,
     "数据与代码可在论文项目主页获取，访问日期为 2026-11-20。"),
    ("S9", "Section 3 Results", 6,
     "The receptive-field width is estimated with a kernel estimator whose bandwidth follows "
     "Silverman's rule, and this estimate is used only for Figure 2."),
]

GLOSSARY_A = [
    ("graph neural network", "图神经网络", ["图神经网路", "GNN 网络"]),
    ("self-supervised pretraining", "自监督预训练", ["无监督预训练", "自监督训练"]),
    ("molecular property prediction", "分子性质预测", ["分子属性预测", "分子性能预测"]),
    ("mean absolute error", "平均绝对误差", ["平均绝对错误", "MAE 值"]),
    ("message passing", "消息传递", ["信息传递", "消息传导"]),
    ("attention mechanism", "注意力机制", ["关注机制", "注意机制"]),
    ("benchmark", "基准", ["评测集", "标杆数据"]),
]

DRAFT_A = {
    "S1": "分子性质预测仍然困难，因为标注数据始终稀缺，所以图神经网络模型通常先做自监督预训练，"
          "再在小规模标注集上微调。自监督预训练指从无标注分子图中学习表示。本文表明，以这种方式"
          "训练的图神经网络在六个公开基准上达到 0.42 的平均绝对误差，在单块 GPU 上耗时 36 h。",
    "S2": "我们在 200 万个无标注分子上预训练，所用注意力机制只关注每个节点的 k 跳邻域（k = 3）。"
          "该注意力机制以掩码原子目标训练，学习率按 1e-4 的余弦调度变化。在公开基准上微调，"
          "128 个 epoch 内使平均绝对误差相对监督基线改善 12.5%。",
    "S3": "编码器是带残差连接的消息传递网络，其读出算子是对所有节点嵌入求和（式 2）。"
          "该设计把参数量保持在 310 万。此处消息传递指沿分子键交换隐向量，而非交换标量描述符。",
    "S4": "我们在四个内部测定上评估，每个测定含 1,000 个标注化合物，而已有工作只报告公开数据 [3], [7, 8]。"
          "注意力机制贡献了大部分增益：去掉它使平均绝对误差升至 0.61。",
    "S5": "因此，自监督预训练在标注集较小时帮助最大：在 5 折交叉验证下，相对监督基线的增益增至 18%，"
          "我们还报告该增益能否在改变骨架划分后保持。",
    "S6": "这一规模的图神经网络训练成本低，但难以审计，其预测未获临床使用认证。第 3 节的公开基准"
          "随本文发布；它在 12 个目标上采用三重交叉验证，我们并不声称仅靠注意力机制就能解释增益。",
    "S7": "图 2：消息传递层从 1 跳邻居更新每个节点，因此感受野随深度增长为直径的 0.87 倍；"
          "面板 (b) 中的曲线不单调，但趋势清晰 [11]。",
    "S8": None,  # passthrough segment, copied verbatim by the fixture builder
    "S9": "感受野宽度用核密度估计器估计，其带宽遵循 Silverman 规则，该估计仅用于图 2。",
}

DRAFT_B = {
    "S1": "分子性质预测仍然困难，因为标注数据始终稀缺，所以图神经网络模型通常先做自监督预训练，"
          "再在小规模标注集上微调。自监督预训练指从无标注分子图中学习表示。本文表明，以这种方式"
          "训练的图神经网络在六个公开基准上达到 0.42 的平均绝对误差，在单块 GPU 上耗时 36 h。",
    "S2": "我们在 200 万个无标注分子上预训练，所用关注机制只关注每个节点的 k 跳邻域（k = 3）。"
          "该注意力机制以掩码原子目标训练，学习率按 1e-4 的余弦调度变化。在公开基准上微调，"
          "128 个 epoch 内使平均绝对误差相对监督基线改善 12.5%，比基线高出 15%。",
    "S3": "编码器是带残差连接的注意机制，其读出算子是对所有节点嵌入求和（式 2）。"
          "该设计把参数量保持在 310 万。此处消息传递指沿分子键交换隐向量，而非交换标量描述符。",
    "S4": "__DROP__",  # dropped on purpose
    "S5": "因此，自监督训练在标注集较小时帮助最大：在 5 折交叉验证下，相对监督基线的增益增至 18%，"
          "我们还报告该增益能否在改变骨架划分后保持。",
    "S6": "这一规模的图神经网络训练成本低，但难以审计，其预测未获临床使用认证。第 3 节的公开基准"
          "随本文发布；它在 12 个目标上采用交叉验证，我们并不声称仅靠注意力机制就能解释增益。",
    "S7": "图 2：消息传递层从 1 跳邻居更新每个节点，因此感受野随深度增长为直径的 0.87 倍；"
          "面板 (b) 中的曲线不单调，但趋势清晰 [11]。",
    "S8": None,
    "S9": "感受野宽度用核密度估计器估计，其带宽遵循 Silverman 规则，该估计仅用于图 2。",
}

DRAFT_C = dict(DRAFT_A, S9="感受野宽度用 kernel estimator 估计，其带宽遵循 Silverman 规则，"
                           "该估计仅用于图 2。")  # identical translations, different glossary/source mix

GLOSSARY_C = GLOSSARY_A + [("kernel estimator", None, ["核估计"])]


def seg_list(with_target=True, draft=None):
    out = []
    for sid, section, page, text in SOURCE:
        out.append({"id": sid, "section": section, "page": page, "text": text})
    return out


def tgt_list(draft):
    out = []
    src_text = {sid: text for sid, _s, _p, text in SOURCE}
    for sid, _s, _p, _t in SOURCE:
        text = draft.get(sid)
        if text == "__DROP__":
            continue  # explicitly dropped
        if text is None:
            text = src_text[sid]  # passthrough
        out.append({"id": sid, "text": text})
    return out


def glossary(entries):
    out = []
    for s, t, bad in entries:
        out.append({"source": s, "target": t,
                    "status": "confirmed" if t else "todo",
                    "forbidden": bad})
    return out


def case(cid, gloss, draft, note, dup=()):
    tgt = tgt_list(draft)
    for sid in dup:  # repeat a segment to exercise duplicate detection
        for item in list(tgt):
            if item["id"] == sid:
                tgt.insert(tgt.index(item) + 1, dict(item))
                break
    return {
        "case_id": cid,
        "fixture_note": "合成示例：原文与译文均为本 fixture 自造，不对应任何真实论文",
        "direction": "en->zh",
        "source_segments": seg_list(),
        "glossary": gloss,
        "draft_segments": tgt,
        "note": note,
    }


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="regenerate the xlate fixtures")
    ap.add_argument("--out", default=str(HERE / "fixtures"),
                    help="output directory (default: ./fixtures next to this script)")
    args = ap.parse_args(argv)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    cases = {
        "xlate_case_a.json": case(
            "A-normal", glossary(GLOSSARY_A), DRAFT_A,
            "干净草稿：术语全部按表落地，段号一一对应，数字/引用/式号齐全"),
        "xlate_case_b.json": case(
            "B-defective", glossary(GLOSSARY_A), DRAFT_B,
            "有缺陷草稿：漏 S4、重复 S3、术语漂移两处、丢 128、多 15%、丢 [3][7][8]、丢“三”",
            dup=("S3",)),
        "xlate_case_c.json": case(
            "C-passthrough", glossary(GLOSSARY_C), DRAFT_C,
            "中文源段直通 + 一条 required 但未确认的术语（kernel estimator）"),
    }
    for name, data in cases.items():
        with open(out_dir / name, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("wrote", (out_dir / name).name, len(data["source_segments"]), "src /",
              len(data["draft_segments"]), "tgt /", len(data["glossary"]), "glossary")
    return 0


if __name__ == "__main__":
    main()
