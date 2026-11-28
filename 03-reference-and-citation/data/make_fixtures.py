#!/usr/bin/env python3
"""Regenerate the synthetic fixtures for cite-loom.

Every entry and every sentence below is written for this Skill. They are not real
publications: do not cite them, and do not read the numbers here as evidence about
any real paper. Run:

    python make_fixtures.py --out fixtures

The checked-in fixtures/ must come out byte-identical (after line-ending
normalisation, because the bundle stores text with the host's line endings).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

NOTE = "示例数据：由 cite-loom 自造用于测试，非真实文献，不可引用。"


def entry(id_, number, fmt, raw):
    return {"id": id_, "number": str(number), "source_format": fmt, "raw": raw}


ENTRIES_A = [
    entry("A1", 1, "bibtex",
          "@article{a1, author={Zhang, San and Li, Si}, title={Ozone pretreatment and sludge "
          "settleability}, journal={Water Research}, year={2021}, volume={195}, pages={116789}, "
          "doi={10.1016/j.watres.2021.116789}}"),
    entry("A2", 2, "ris",
          "TY  - JOUR\nAU  - Marin, Paula\nAU  - Novak, Radek\nTI  - Intermittent aeration control "
          "in membrane bioreactors\nJO  - Journal of Membrane Science\nPY  - 2019\nVL  - 580\n"
          "SP  - 117300\nDO  - 10.1016/j.memsci.2019.117300\nER  - "),
    entry("A3", 3, "apa",
          "Okafor, N., & Jensen, M. (2022). Nutrient removal under low dissolved oxygen. "
          "Bioresource Technology, 345, 126543. https://doi.org/10.1016/j.biortech.2021.126543"),
    entry("A4", 4, "cnki",
          "[4] 陈某, 周某. 污泥龄对除磷效果的影响[J]. 中国给水排水, 2018, 34(9): 55-60. "
          "DOI: 10.19853/j.zgjsps.1000-4602.2018.09.011"),
    entry("A5", 5, "bibtex",
          "@article{a5, author={Ibrahim, Hana}, title={Fouling layer composition in anaerobic "
          "membrane bioreactors}, journal={Water Research}, year={2020}, volume={171}, "
          "pages={115412}, doi={10.1016/j.watres.2019.115412}}"),
    entry("A6", 6, "ris",
          "TY  - JOUR\nAU  - Petrov, Anton\nAU  - Silva, Maria\nAU  - Kaur, Simran\n"
          "AU  - Osei, Kwame\nTI  - Energy footprint of aeration blowers in full-scale plants\n"
          "JO  - Applied Energy\nPY  - 2017\nVL  - 205\nSP  - 1165\nEP  - 1174\n"
          "DO  - 10.1016/j.apenergy.2017.08.107\nER  - "),
    entry("A7", 7, "apa",
          "Haddad, R., & Ferreira, L. (2021). Phosphorus recovery from digested sludge ash. "
          "Resources Conservation and Recycling, 168, 105312. "
          "https://doi.org/10.1016/j.resconrec.2020.105312"),
    entry("A8", 8, "cnki",
          "[8] 刘某, 郑某. 低碳源条件下的反硝化除磷[J]. 环境科学, 2019, 40(3): 1312-1319. "
          "DOI: 10.13227/j.hjkx.2018.09.043"),
]

BODY_A = {"note": NOTE, "blocks": [
    {"id": "1.1", "kind": "body",
     "text": "活性污泥的沉降性能是二沉池设计的关键参数[1]。低剂量臭氧被广泛用于污泥减量[2]。"},
    {"id": "1.2", "kind": "body",
     "text": "间歇曝气可以降低膜污染速率[3]，但在低溶解氧条件下营养物去除仍存在争议[4]。"},
    {"id": "2.1", "kind": "body",
     "text": "中试装置的进水水质按市政污水配置[5]，曝气能耗按风机实测功率折算[6]。"},
    {"id": "2.2", "kind": "body",
     "text": "污泥灰中的磷回收率按酸浸—沉淀流程计算[7]，反硝化除磷的碳源条件参照已有研究[8]。"},
]}

ENTRIES_B = [
    entry("E1", 1, "bibtex",
          "@article{zhang2021svi, author={Zhang, San and Li, Si}, title={Ozone pretreatment and "
          "sludge settleability}, journal={Water Research}, year={2021}, volume={195}, "
          "pages={116789}, doi={10.1016/j.watres.2021.116789}}"),
    entry("E2", 2, "ris",
          "TY  - JOUR\nAU  - Zhang, San\nAU  - Li, Si\nTI  - Ozone pretreatment and sludge "
          "settleability: a long-term study\nJO  - Water Research\nPY  - 2021\nVL  - 195\n"
          "SP  - 116789\nDO  - 10.1016/j.watres.2021.116789\nER  - "),
    entry("E3", 4, "bibtex",
          "@article{chen2020pre, author={Chen, Li and Wang, Wei}, title={Membrane fouling control "
          "by intermittent aeration}, journal={arXiv preprint arXiv:2003.01234}, year={2020}, "
          "doi={10.48550/arXiv.2003.01234}}"),
    entry("E4", 3, "apa",
          "Chen, L., & Wang, W. (2021). Membrane fouling control by intermittent aeration. "
          "Journal of Membrane Science, 620, 118923. "
          "https://doi.org/10.1016/j.memsci.2021.118923"),
    entry("E5", 5, "cnki",
          "[5] 王某, 李某. 臭氧对活性污泥沉降性能的影响[J]. 中国环境科学, 2019, 39(4): 1567-1574."),
    entry("E6", 6, "ris",
          "TY  - BOOK\nAU  - 赵某\nTI  - 污水处理厂运行管理\nPB  - 化学工业出版社\nCY  - 北京\nER  - "),
    entry("E7", 7, "apa",
          "Lee, K., & Park, J. (2019). Membrane fouling in membrane bioreactors: a review. "
          "Water Research, 158, 220-231. https://doi.org/10.1016/j.watres.2019.04.012"),
    entry("E8", 8, "bibtex",
          "@inproceedings{liu2018, author={Liu, Yang and Zhao, Min}, title={Energy optimization of "
          "aeration in full-scale plants}, booktitle={Proceedings of the 12th IWA Conference}, "
          "year={2018}, pages={45-52}, publisher={IWA Publishing}, address={Tokyo}}"),
    entry("E9", 9, "cnki",
          "[9] 王某, 李某, 张某. 臭氧对活性污泥沉降性能的影响研究[J]. 中国环境科学, 2019, 39(4): "
          "1567-1574."),
    entry("E10", 10, "cnki",
          "[10] 生态环境部. 2020年中国生态环境状况公报[EB/OL]. 2021. "
          "https://www.mee.gov.cn/hjzl/sthjzk/zghjzkgb/202105/P020210526.pdf."),
    entry("E11", 11, "ris",
          "TY  - JOUR\nAU  - Lee, K.\nAU  - Park, J.\nTI  - Membrane fouling in MBRs: a critical "
          "review\nJO  - Water Research\nPY  - 2019\nVL  - 158\nSP  - 220\nEP  - 231\n"
          "DO  - 10.1016/j.watres.2019.04.012\nER  - "),
    entry("E12", 12, "bibtex",
          "@article{smith2022, author={Smith, John and Lee, Kate and Wang, Wei and Chen, Li}, "
          "title={Nutrient removal under low dissolved oxygen}, journal={Bioresource Technology}, "
          "year={2022}, volume={345}, pages={126543}, "
          "doi={10.1016/j.biortech.2021.126543}}"),
]

BODY_B = {"note": NOTE, "blocks": [
    {"id": "1.1", "kind": "body",
     "text": "活性污泥的沉降性能是二沉池设计的关键参数[2]。低剂量臭氧被用于污泥减量[1]。"},
    {"id": "1.2", "kind": "body",
     "text": "间歇曝气可以降低膜污染速率[3]，但长周期稳定性仍缺少证据[4]。"},
    {"id": "Fig. 1", "kind": "caption",
     "text": "图 1 臭氧投加量与 SVI 的关系（数据来源[5]）。"},
    {"id": "3.1", "kind": "body",
     "text": "本试验比较了三档臭氧投加量[7]。前期研究也报告了类似的趋势[2]。"},
    {"id": "3.2", "kind": "body",
     "text": "值得注意的是，SVI 的下降并不必然意味着沉降性能的真实改善。[7]"},
    {"id": "4.1", "kind": "body",
     "text": "膜污染是另一个限制因素^{8}。间歇曝气可以减缓污染速率[9]，但能耗上升明显[10]。"},
    {"id": "4.2", "kind": "body",
     "text": "统计公报显示，全国污水处理能力持续增长[11]。能耗数据可参见相关综述[12]。"},
    {"id": "5.1", "kind": "body",
     "text": "关于氮去除，低溶解氧条件下的效果仍有争议[13]。"},
    {"id": "5.2", "kind": "body",
     "text": "最后，本文认为需要更长周期的验证[1]。"},
    {"id": "5.3", "kind": "body",
     "text": "同类结论在两篇综述中重复出现[2][2]，另有一处引自较早的工作[5]。"},
    {"id": "5.4", "kind": "body",
     "text": "上述判断均可回溯到原始试验[9]。"},
    {"id": "5.5", "kind": "body",
     "text": "综合来看，工艺选择仍需按当地水质条件权衡[4]。"},
]}

ENTRIES_C = [
    entry("C1", 1, "bibtex",
          "@article{c1, author={Bakker, Ines and Moreau, Luc}, title={Ultrafiltration "
          "pre-treatment for seawater desalination}, journal={Desalination}, year={2018}, "
          "volume={445}, pages={20-28}, doi={10.1016/j.desal.2018.07.021}}"),
    entry("C2", 2, "ris",
          "TY  - JOUR\nAU  - Rossi, Giulia\nTI  - Chlorine disinfection by-products in "
          "distribution systems\nJO  - Water Research\nPY  - 2019\nVL  - 160\nSP  - 42\nEP  - 55\n"
          "DO  - 10.1016/j.watres.2019.05.031\nER  - "),
    entry("C3", 3, "apa",
          "Nguyen, T., & Osei, K. (2020). Advanced oxidation for micropollutant removal. "
          "Chemical Engineering Journal, 400, 125912. "
          "https://doi.org/10.1016/j.cej.2020.125912"),
    entry("C4", 4, "cnki",
          "[4] 孙某, 吴某. 阳离子聚合物调理污泥的脱水性能[J]. 中国给水排水, 2017, 33(11): 92-97. "
          "DOI: 10.19853/j.zgjsps.1000-4602.2017.11.019"),
    entry("C5", 5, "bibtex",
          "@article{c5, author={Tanaka, Hiro and Sato, Emi}, title={Membrane cleaning strategies: "
          "an overview}, journal={Journal of Water Process Engineering}, year={2021}, volume={41}, "
          "pages={102045}, doi={10.1016/j.jwpe.2021.102045}}"),
    entry("C6", 6, "apa",
          "Andersen, P. (2016). Real-time control of biological nutrient removal. Water Science "
          "and Technology, 74(8), 1890-1899. https://doi.org/10.2166/wst.2016.365"),
]

BODY_C = {"note": NOTE, "blocks": [
    {"id": "1.1", "kind": "body",
     "text": "超滤预处理可以显著降低反渗透膜的污染速率[1]。加氯消毒的副产物在管网中会持续变化[2]。"},
    {"id": "2.1", "kind": "body",
     "text": "高级氧化对微量有机物的去除效率受水质影响较大[3]。污泥调理则主要依赖聚合物投加[4]。"},
]}

FILES = {
    "entries_a.json": {"note": NOTE, "entries": ENTRIES_A},
    "body_a.json": BODY_A,
    "entries_b.json": {"note": NOTE, "entries": ENTRIES_B},
    "body_b.json": BODY_B,
    "entries_c.json": {"note": NOTE, "entries": ENTRIES_C},
    "body_c.json": BODY_C,
}


def main(argv=None):
    ap = argparse.ArgumentParser(description="write the synthetic fixtures")
    ap.add_argument("--out", default="fixtures")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, payload in FILES.items():
        path = out / name
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("wrote %s (%d bytes)" % (name, path.stat().st_size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
