# 合成样例：单栏 TIFF 300 dpi

requirements.json（示意）:
```json
{"file_name":"fig1.tif","format":"tiff","width_cm":8.3,"height_cm":6.0,"dpi":300,"color_mode":"RGB","compression":"lzw","font":"Arial","transparency":false,"max_bytes":10485760}
```
draw.py（示意）:
```python
import matplotlib.pyplot as plt
def make_figure():
    fig, ax = plt.subplots()
    ax.plot([0,1,2],[0,1,4]); ax.set_xlabel("Time (s)"); ax.set_ylabel("Signal")
    return fig
```
调用 `python3 scripts/export_artwork.py requirements.json draw.py .` 后产出：
- `fig1.tif`：宽 8.3/2.54×300 ≈ 980 px、高 6.0/2.54×300 ≈ 709 px，LZW 压缩，RGB；
- `preflight.json`：checks 含 format/tiff、pixel_size、dpi、color_mode、compression、file_size、max_bytes，`all_pass=true`；
- `result.json`：`"status":"ok"`、`"artifacts":["fig1.tif","preflight.json"]`。

已知限制：环境无 matplotlib/PIL 时脚本会报错，此时在 result.json 里写 `failed` 与原因，不要伪造 preflight 数值。
