# G04｜文字修正与中英双语排版 — 提交说明

## 好任务

本 Skill 面向科研论文与汇报配图中的高频痛点——**既有位图科研图的精准文字修正与中英双语排版**（对应 G04 全部四类核心场景）：
1. **定点错字/术语修正**（如 `G04-R01` 关节炎症图 `MAPs → MMPs`）；
2. **按已确认词表转中文或中英双语**（如 `G04-R02` 算法流程图配合 `terms.json`）；
3. **多处文字与科学公式/符号修正**（如 `G04-R03` 横版流程图中的希腊字母、上下标、不等号与单位）；
4. **长标题双行排版与冗余阈值删除**（如 `G04-R04` 完整保留科学限定语的长标题换行，以及局部阈值标注的无痕擦除）。

- **典型输入**：`/input/original.png`（高分辨率位图科研图）、`/input/task.md`、`/input/case.json`、`/input/font_rules.json`、`/input/capability_scope.json`、可选 `/input/terms.json`，以及运行时 `environment/resources.yaml`。
- **期望产出**：`/app/output/figure.png`（严格符合目标语言版本且保留非目标图形与关系）、`/app/output/labels_check.json`（逐条标签核对记录）和符合 `output_contract` 的 `/app/output/result.json`。
- **能力边界（明确不处理）**：不擅自决定未给定期望译法的专业术语翻译；不为缩短长度而删减科学限定语或单位；不因中文题面提示而擅自把要求保持英文的原图翻译为中文；不重绘整张科研图的结构或数据曲线。
- **任务价值**：科研人员在投稿、返修、国自然申报和中文汇报时，经常仅需改动位图中的少量错字、符号或语言版本，若直接用通用生图模型容易出现“整图重画跑偏、中英文误翻、公式乱码、长标题裁切”。通过把语言锁死、场景模板、定量像素审计与合约门控固化为可复用 Skill，可显著降低返工成本。

## 好作品

本 Skill 采用 **`SKILL.md` 总控 + 5 个零 `cv2` 确定性 Python 工具 + 规则参考文档** 的模块化架构，专为纯文本终端代理（DeepSeek Harness）设计：

| 文件 | 职责与分工 |
|---|---|
| `SKILL.md` | 入口指令：强制第 0 步读取全部输入与 `environment/resources.yaml`，按 5 步闭环（剖析 → 锁定计划 → 生图/局部修补 → 定量审计与可选 VLM/OCR 回读 → 合约落盘）执行 |
| `scripts/inspect_g04.py` | 剖析原图尺寸、纵横比、背景色、主色调、系统可用 CJK/Latin 字体，解析 `font_rules.json`、`capability_scope.json`、`terms.json` 与 `resources.yaml`（内置无 PyYAML 兜底解析） |
| `scripts/build_edit_plan.py` | 自动锁定目标语言版本（防中文题面导致误翻英文图）、深度递归提取多 schema `terms.json` 与 `font_rules.json`/`capability_scope.json`、将每一条术语、公式符号（希腊字母、上下标 `CO₂`/`R²`/`10⁻⁶`、`≤`/`≥`/`±` 与单位）及删除项编成编号清单写入 `edit_plan.json` 与 `image_edit_prompt.txt` |
| `scripts/patch_label_pil.py` | 纯 `PIL + numpy` 局部外科修补兜底工具：自适应边缘背景采样抹除、自动 CJK/Latin 字体匹配、双行换行与字号拟合、阈值无痕删除 |
| `scripts/verify_g04.py` | 纯 `PIL + numpy + scipy.ndimage` 定量像素审计（**零 `cv2`**）：检测尺寸/纵横比、低频网格相关性（`grid_corr`）、主色直方图余弦相似度（`color_hist_cosine`）、改动像素占比与连通域聚类框（`changed_regions`）、2px 边缘裁切与空白损坏检测，防止生图模型整图重画跑偏 |
| `scripts/write_g04_outputs.py` | 写出包含 `case_id`、`target_language`、`all_verified`、`total_labels`、`verified_count`、`edit_method`、`pixel_audit` 与逐条 `labels[]` 的 `/app/output/labels_check.json`，容错解析 `output_contract` 并校验必选产物存在且非空，写出 `allow_nan=False` 的 `/app/output/result.json` |
| `references/PROMPT_AND_RULES.md` | 四类场景生图提示词模板、希腊字母/上下标/单位防乱码规范、中英双语字号层级与换行规则 |

**复用方式**：挂载至 `/skills/weekly-skill` 后，对任意新案例只需按 `SKILL.md` 依次执行 5 条命令（并在 Step 3 调用 `environment/resources.yaml` 提供的生图/改图模型，若环境有 VLM/OCR 工具则在 Step 4 叠加文字回读核对）即可复用。

## 好效果

已基于 4 个公开 `case.json`（`G04-R01` ~ `G04-R04`）的结构构建自动化测试夹具（`tests/test_g04.py`，运行时生成临时合成流程图 PNG，不污染提交包），并执行以下真实本地验证：

1. **端到端与回归单元测试（`pytest -v tests/test_g04.py`）**：**12 / 12 全部通过（3.82s）**：
   - `test_r01_targeted_typo_and_language_lock`：验证中文题面下 `MAPs → MMPs` 定点修正正确锁定 `target_language="en"`，阻止误翻中文，完成全闭环并生成合规 `result.json` 与 `labels_check.json`；
   - `test_r02_glossary_translate_to_zh`：验证 `terms.json` 词表解析、场景分类为 `glossary_translate`、CJK 渲染与像素审计通过；
   - `test_r03_formula_fix_and_no_accidental_translation`：验证 `α-SMA`、`R² ≥ 0.95`、`10 μm` 三处公式修正且不误翻中文；
   - `test_r04_long_title_wrap_and_threshold_delete`：验证长标题自动换行与阈值删除（`action="delete"`）及像素审计通过；
   - `test_verify_intercepts_global_redraw_drift`：验证整图重画/配色跑偏时 `verify_g04.py` 准确返回 `FAIL`；
   - `test_verify_intercepts_identical_no_change`：验证未产生可见改动时 `verify_g04.py` 准确返回 `FAIL`；
   - `test_write_outputs_intercepts_missing_figure`：验证缺失 `figure.png` 时 `write_g04_outputs.py` 准确拦截报错；
   - `test_zero_cv2_dependency_regression`：通过 `monkeypatch.setitem(sys.modules, "cv2", None)` 证实全链路零 `cv2` 依赖；
   - `test_multi_schema_terms_and_formula_deletion_checklists`：验证嵌套/列表/词典多 schema `terms.json` 提取，以及 `CO₂`、`R²`、`10⁻⁶`、`≤`、`μm` 与删除项编号清单完整写入 `edit_plan.json` 和提示词；
   - `test_labels_check_full_schema_and_truthful_all_verified`：验证 `labels_check.json` 顶层与逐条字段完整，且存在未核验条目时如实将 `all_verified` 置为 `false`；
   - `test_formula_checklist_never_preserves_replaced_old_symbol`：验证 `β-SMA → α-SMA` 与删除 `p < 0.05` 时，保留清单仅含目标符号 `α` 与未改符号 `CO₂`，绝不把旧错误符号 `β` 或已删除阈值放入保留清单；
   - `test_truthful_all_verified_requires_per_label_readback_and_plan_coverage`：验证仅像素审计无逐条回读时如实标注 `pixel_audit_only` 且 `all_verified=false`，仅当覆盖全部计划 `edit_id` 且每条 `observed_text`/`erased` 与目标一致时才置 `all_verified=true`。
2. **提交包合规检查（`tools/pack_check.py`）**：确认 `skill/` 下全部为纯 UTF-8 文本文件、无二进制/无 `__pycache__`/无 `.pyc`/无符号链接/无凭证泄漏、数量与体积远低于 Harbor 上限。

**已知限制与诚实说明**：
- 本地环境未包含真实隐藏测试集图片（仅公开 `case.json` 元数据）与平台在线生图/VLM 服务，因此上述验证覆盖的是确定性脚本闭环、语言锁定、局部 PIL 修补、像素漂移拦截与输出合约门控；真实生图模型的文字渲染清晰度与复杂渐变背景修补效果取决于平台运行时 `environment/resources.yaml` 提供的具体生图与 VLM/OCR 模型能力。
- 当目标文字叠加在复杂纹理/渐变背景上且运行环境完全缺少生图模型时，`patch_label_pil.py` 的局部单色背景采样仅能作为应急兜底，可能留下轻微色块边界。
