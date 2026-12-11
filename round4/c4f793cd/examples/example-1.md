# 自测样例说明

`tests/` 下的样例用脚本生成：`python tests/gen_cases.py` 会产出三组数据：

1. `linear_sd/`：2 组 × 3 个体 × 2 技术重复，线性口径，SD 误差线。
2. `log_sem/`：2 组 × 3 个体 × 2 技术重复，对数口径（测量值取 10 的幂），SEM 误差线。
3. `paired_drop/`：配对设计，2 条件 × 4 个体，其中 1 个个体缺一个条件 → 应被整体剔除（n=3）。

对每个用例运行：

```
python scripts/make_plot.py tests/<case>/raw.csv tests/<case>/design.json tests/<case>/out
```

预期：n 与 design 一致、配对用例 n=3、对数用例中心值 = 几何均值、caption 含对应统计口径。
