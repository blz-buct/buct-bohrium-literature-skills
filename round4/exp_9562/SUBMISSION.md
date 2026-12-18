# SUBMISSION — 可核验科研图件

## 好任务

科研图常见的严重问题并非“不够漂亮”，而是图的一条误差线、一根柱或一个相关色格无法回到原值：静默去重改变 n，缺失补零改变均值，SD/SEM 混写改变不确定性，类别过多和缺字使正式报告不可读，PNG/SVG 仅有正确扩展名并不代表可投稿。Harbor 固定 Concrete/Iris/Wine/SQLite 案例需要一条同时处理表格、查询、统计、视觉编码、导出和复算的最小工作流。

本作品聚焦“声明式出图 + 独立逐元素核验”。它给出实际图、每图源行和可编辑代码；对不能支持的科学含义选择拒绝或 partial，而不是猜测。正式数据不随作品附带，也不下载，synthetic 示例只证明接口和测试，不冒充固定案例答案。

## 好作品

Agent 入口为 `SKILL.md`，核心为 `resources/visualize.py`、`resources/verify_visualization.py` 和复用的 `resources/harbor_case.py`。使用方法：先 inspect 官方案例和 output_contract；根据真实字典写 `viz_spec.json`；运行绘图器；运行独立核验器；补齐官方全部字段后 finalize。

绘图器支持 scatter、真实日期/序列 line、histogram、box、violin、grouped bar、correlation heatmap，以及 group、facet、面板编号、单位、样本量、显著性和条件式 scale bar。bar 明确 mean/raw 与 none/SD/SEM/双侧95%t CI，支持 Welch t、Mann–Whitney 和 Holm。Okabe-Ito 色板与 marker/线型共同编码。

输入只读；SQLite 同时有只读 URI、query_only 和 authorizer。缺失/重复必须声明，类别过多、非正 log、无物理含义 scale bar、不规范 line、未实现双轴会拒绝。缺字体、中文缺字、小样本、窄面板和文本溢出会警告或 partial。

产物包括真 SVG/PDF、至少300dpi PNG、逐图 CSV、元素级 figure_map、caption、冻结 spec/input、源码、reproduce、run/result。核验器不依赖绘图器结论，直接重读冻结输入，复算数值与实际 SVG 点/线/矩形/误差线/色格，核对样本量、统计口径、图注和 hash，并读取 PDF/PNG 物理属性和嵌字体。篡改图片、map 或图注会失败。

## 好效果

效果证据是可执行测试，不杜撰白板或基准分数。完整 synthetic 套件包含 27 个 unittest 测试（另含 SD/SEM/CI 子测试和多个拒绝子情形），真实渲染各图型并验证失败路径。最终完整运行为 27/27 通过；持久保存的 synthetic 双分面散点供人工查看，原始与 reproduce 重跑的 SVG/PDF/PNG、源 CSV 和 figure_map 均逐字节一致，且独立核验 0 error。

测试覆盖精确散点及 SVG 坐标、折线、直方图 bin、box/violin 系列与 n、三种误差语义、raw 柱、显著性、相关/n/实际 RGB、log（含非正值拒绝）、类别上限、缺失/重复政策、字体/中文、PNG DPI/像素/mm、PDF/SVG 签名与 PDF 字体、SQLite 读/写边界、PNG/map/CSV/caption/vector 篡改、Harbor 官方字段 partial 行为，以及 reproduce 后全部核心产物字节一致。

没有提供基础 Agent 对照或官方成绩，因为本地没有这些结果；因此不声称相对分数增益。已知边界：双轴不在该最小成果实现，显著性仅 grouped bar，相关分组须拆图；hash 链不是可信数字签名；最终投稿仍需按期刊规范目检。公开作品地址见 `GITHUB_URL.txt`。
