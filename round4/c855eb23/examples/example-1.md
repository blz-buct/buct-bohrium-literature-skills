# 自测样例

`tests/gen_cases.py` 生成三组：

1. `mAh_mass/`：容量单位 mAh、活性物质量 2 mg → 比容量 = mAh/0.002 g；charge/discharge 工步列；目标 5、基准 1、SD 口径无关（S02 无误差线）。
2. `mah_g/`：charge_capacity/discharge_capacity 双列、单位 mAh/g，不换算。
3. `missing/`：第 3 循环缺放电容量 → 保持率用最近可用循环，result.json 记 uncertainties。

运行：

```
python scripts/plot_cycles.py tests/<case>/data.csv tests/<case>/config.json tests/<case>/out
```
