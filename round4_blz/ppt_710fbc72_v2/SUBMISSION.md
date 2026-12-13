# 学术 PPT 模板与格式适配（Academic Presentation Template and Layout Adaptation）提交说明

## 一、好任务

将科研论文或既有演示稿套用/迁移至指定 PPTX/POTX 学术模板时，常规 Agent 面临的核心障碍不仅在于 `python-pptx` API 复杂，更在于**纯文本推理 Agent 无法“看见”LibreOffice 渲染后的真实画面**：
1. 静态估算字体换行常常偏离实际 PDF 渲染结果，导致真实 PDF 中文字块与插图重叠、溢框甚至与母版校徽 Logo/页眉色带碰撞；
2. Linux 渲染缺少 `<a:ea>` 属性或模板指定商用字体未安装时，LibreOffice 会静默回退成其他字体，引发全册排版错位；
3. 遇到“基于起始演示稿进行模板适配”的工况时，若误清原稿内容或遗漏原始数字/图表引用，会严重损伤科学保真度；
4. 缺乏逐页母版主题色沿用、结论式标题及图文并重设计时，产物即使通过格式校验也难获科研汇报高分。

## 二、好作品

本作品针对 `academic-ppt-template-adapter` 构建了 **v4.0“渲染几何眼（Post-Render Geometry Eye）+ 科学汇报工艺”** 一体化方案：
1. **深度母版与起始稿勘察（`scripts/ppt_geometry_eye.py deep-inspect`）**：解析目标模板 `theme/theme1.xml` 主题色板（`dk1`, `accent1..6`）与字体、全部版式占位符精确坐标、母版/版式非占位符装饰保护区 `keep_out_zones[]`（Logo/页眉/页脚禁区），以及起始稿的关键数字/图表引用与推荐版式映射。
2. **渲染后真 PDF 几何视觉审计（`scripts/ppt_geometry_eye.py render-and-see`）**：调用 `soffice` + `pdftoppm` 导出真实 PDF/PNG 后，利用 `PyMuPDF`/`pdfplumber` 提取每页**实际渲染文字/图片边界框与嵌入字体**，精准向纯文本 Agent 回报文字重叠坐标、边界溢出像素、母版装饰区碰撞、隐性字体替换、图片拉伸畸变率、未删空占位符、`<a:ea>` 缺失及起始稿数字遗漏率，形成“渲染 → 几何眼反馈 → 微修 → 重渲染”的闭环修正机制。
3. **精简高密度自包含核心指南（`SKILL.md` + `references/`）**：直接内联无封装限制的原生 `python-pptx` 核心片段、Assertion-Evidence 结论标题规范、主题色沿用与图文锚点设计原则、16 项自检清单与分级回退策略。

## 三、好效果

相比无 Skill 基础 Agent 与仅依赖静态 XML 检查的常规方案：
1. **让纯文本 Agent “看见”实际渲染缺陷**：能够直接捕获并清零 `soffice` 渲染后的字块重叠、边界溢框与隐性字体替换；
2. **母版、主题与原稿内容双保真**：100% 继承真实母版版式（无 `Blank` 伪适配、0 个幽灵空占位符）、严格保护起始稿实验数字与引用无遗漏、图表等比缩放误差 `< 0.5%`；
3. **科学表达与批量一致性兼具**：全册统一页眉页脚出处、主题配色、互补演讲备注与可独立复核的 `slide_evidence_mapping`。
