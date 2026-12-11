## 好任务

面向「规范导出与文件检查」：输入是稿约 JSON + 提供 `make_figure()` 的作图脚本，产出按指定物理尺寸、dpi、颜色模式、压缩、字体与大小上限导出的 TIFF/PDF/EPS，外加基于真实文件读取的 `preflight.json`。明确不处理：重做科学分析、重设计图稿内容、用中转转换假装原生导出。

## 好作品

入口 `SKILL.md` 把流程拆成「抄录要求 → 直接导出 → 重新打开实测 → 报告」四步，`scripts/export_artwork.py` 负责 Agg 导入、按英寸×dpi 设图幅、按目标格式直写、并回读 TIFF/PDF/EPS 校验尺寸/dpi/模式/压缩/字体嵌入/大小。判断规则强调：不中转、不插值冒充原生分辨率、缺失字体或 CMYK 不支持时如实标 false，不写「已验证某软件兼容」。

## 好效果

用 `examples/example-1.md` 的合成 requirements（8.3 cm、300 dpi、LZW TIFF）逐条走查：脚本按扩展名选格式、按物理尺寸换算像素、导出后回读并生成 checks；依据规则核对 preflight 形状与 required 覆盖率。未在评测容器内运行，也未验证外部软件兼容性，故不声称这些。已知限制：环境缺少 matplotlib/PIL 时脚本报错并写 failed；CMYK 依赖 PIL 能力，不支持时如实降级。

GitHub 链接见根目录 GITHUB_URL.txt。
