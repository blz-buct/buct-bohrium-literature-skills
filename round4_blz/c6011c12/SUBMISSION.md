# SUBMISSION — challenge c6011c12（科研绘图 · G01 系列图的素材与风格统一）

## 一、好任务

这道题把「科研绘图」里最容易被模型糊弄的部分变成了硬约束：

- **输入是真实的多源异构状态**：已有图稿、待增补图、参考样式、显式 brief、
  对象与素材清单同时存在，且三张图往往各用一套配色、字体、字号、线宽。
- **评分维度可以逐条核验**：对象/素材数量与对应关系、系列画法/图标/配色/
  字体统一、原有科学内容完整准确、SVG 可编辑 + 可复用 style 配置。没有
  「看起来差不多」的模糊地带。
- **最关键的约束是零篡改**：数值、文字、节点数、连接、朝向不能动。这迫使
  方案必须把「视觉重排」和「科学内容」分离，而不是让模型重画一张漂亮的图。
- **交付契约明确**：`output_contract` 规定必填字段，`result.json` 必须反映
  实际写出的文件，而不是愿望清单。

因此它是一个适合用「确定性脚本 + 有限模型判断」解决的任务：模型负责发现、
锁定风格、解释素材对应和处理异常；脚本负责可复现的改色/改字/吸附阶梯/审计。

## 二、好作品

包内是一套可执行的工作流，而不是一段提示词：

| 层 | 交付 | 作用 |
|---|---|---|
| 契约层 | `SKILL.md` | 带 YAML frontmatter 的完整流程：发现 → 锁 style → 锁 asset_mapping → 逐图重排 → 机械核验 → 视觉核验 → 组装 result.json；含 64 请求/900 秒预算、CJK 回退、失败与 limitation 规则 |
| 执行层 | `scripts/` 8 个 Python 脚本 | 仅标准库；`inventory` 分类与哈希，`style_tokens` 提取/校验/输出 STYLE BLOCK，`apply_style` 确定性重排 + 硬核验，`check_consistency` 审计，`assemble_result` 按契约组装，`render_preview` 只在有渲染器时出 PNG，`preflight` 包自检 |
| 复用层 | `resources/` | style/asset 模板、Okabe-Ito 色盲安全调色板、提示词模板、brief 模板、核验清单 |
| 证据层 | `examples/` | 三张风格冲突的 SVG + case.json + style brief + 可复现命令 + 负测试说明 |

几个关键设计：

1. **硬保真门**：`apply_style.py` 在写文件前比较源/输出的 path `d`、元素
   数量与顺序、除面板标签外的全部文本、结构化指纹；任一不一致即 exit 1，
   且不落盘。不是「事后提醒」，而是「不通过就不写」。
2. **可解释的颜色映射**：显式 `color_map` 优先；否则 CIE76 ΔE 最近色，
   灰色按亮度，近白归背景；每个改动写进 `change_log.json`，审计报告给出
   最近色与 ΔE，而不是只说 PASS/FAIL。
3. **跨图审计**：画布一致、字体族唯一、字号/线宽在阶梯内、每图单面板时
   按 a/b/c 序列检查、`data-asset` 全系列计数与 case 对齐、CJK 回退检查、
   以及基于 `change_log` 指纹的篡改检测。
4. **诚实的边界**：没有 cairosvg/rsvg-convert/inkscape 就不生成 PNG，写
   `SKIPPED` 和 limitation；PNG 输入不会被改名成 SVG；缺失素材不会被
   相似图标替代；契约字段填不上就进 `unfilled_contract_fields`。
5. **预算内可完成**：脚本本身不消耗模型请求；每张图的模型预算封顶，超时
   或超预算就交付已验证子集并标 `partial`。

## 三、好效果

在仓库自带的 `examples/input` 上做了端到端验证：

- `inventory.py`：7 个文件 → 3 figures / 2 assets / 2 configs，0 重复、
  0 unresolved；
- `style_tokens.py extract` + `validate --strict`：6 色、Arial + CJK fallback、
  字号 [9,11,13,16]、线宽 [1,2,3]，PASS；
- `apply_style.py`：3 张图、177 处改动，硬保真核验通过，exit 0；
- `check_consistency.py`：3/3 PASS，0 error / 0 warning，画布、调色板、字体、
  字号、线宽、面板序列、素材计数全部通过；
- `assemble_result.py`：`status: complete`，`case_id` 正确，7 个必填字段
  全部填充，0 unfilled / 0 missing；
- **负测试**：手工把 `78.4%` 改成 `88.4%` 并改动一段 path `d`，审计立即
  报 `content-tampered` 且 exit 1，证明保真门真实生效；
- `preflight.py`：18 项检查全绿、0 warning；26 个文件、214.5 KB，满足
  ≤50 文件 / ≤500 KB 单文件 / ≤2 MB 总量。

已知限制（如实记录）：

1. 当前容器没有 SVG 渲染器，因此没有生成 PNG 预览；交付的是可编辑 SVG，
   没有用改名文件冒充 PNG。若评分环境有 cairosvg/rsvg-convert/inkscape，
   `render_preview.py` 会直接出 1440 px 预览。
2. 未安装的字体不会被嵌入；CJK 只在 `font-family` 中声明回退栈，最终字形
   取决于渲染环境。这是矢量交付的常规边界，已在 SKILL.md 中写明。
3. 示例只覆盖 3 张图；更多图时按同一脚本批量处理，模型预算按图数分摊。
