# 自测样例

`tests/gen_cases.py` 生成两组 16 位三通道 TIFF（2 样品 × 3 通道）与同名 JSON 元数据：

1. `two_samples/`：pixel_size 0.1 µm/px，通道 DAPI/FITC/TexasRed，figure.json 指定 6 英寸宽。
2. `ome_only/`：元数据写在 TIFF ImageDescription 的 OME-XML 里（无同名 JSON）。

运行：

```
python scripts/make_figure.py tests/<case>/in tests/<case>/out
```

预期：figure.svg 含 `<text>` 标签与 `<image>` 位图；figure_info.json 的 pixel_size_um=0.1；比例尺像素长度 = 比例尺µm / 0.1。
