# 合成样例（非真实研究）

## 输入（节选）
brief.json：{"subfield":"多孔材料气体吸附","concepts":["孔容","孔径分布","比表面积","吸附等温线","回滞环","BET"]}
sources.json：[{"source_id":"S-001","title":"多孔材料表征综述","year":2021}]
source-cards/S-001.md：「孔容（pore volume）指单位质量多孔材料内部孔隙的总体积……回滞环（hysteresis loop）指吸附-脱附等温线不重合的现象。」

## 合格输出要点
- T-PM-001 孔容 / pore volume，evidence 引 source-card 原句，review_status=verified；
- T-PM-002 吸附等温线 / adsorption isotherm；
- 回滞环仅出现一次且未给定义 → pending：reason「材料仅提及未给出定义，未核验对应」；
- changes.json：若把旧表「孔隙体积」并到「孔容」，记一行 before/after；
- run-log 记录读取文件与写入结果；summary 写「6 概念，5 收录，1 待补证，未联网」。

## 自检
`audit.py /app/output` 应报 0 ERR；若引文与材料不一致，报每条 evidence 的具体差异。
