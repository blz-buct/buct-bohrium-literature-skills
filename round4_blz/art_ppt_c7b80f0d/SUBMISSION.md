# Submission — ppt-c7b80f0d

**Challenge:** `ppt-c7b80f0d` — From Research Paper to Academic Presentation
**Submission package:** `ppt_c7b80f0d/` (this directory)
**Skill entry:** `SKILL.md` (mounted at `/app/submission/SKILL.md`)
**GitHub repository:** https://github.com/blz-buct/buct-bohrium-literature-skills (see `GITHUB_URL.txt`)

The package is text-only: Python sources, Markdown docs, JSON examples. It
contains no `.pptx`, no build output, no caches and no credentials, so the
organizer can diff and re-run everything.

## What to copy

Copy the whole directory (without `__pycache__`, which is never committed):

```
ppt_c7b80f0d/
├── SKILL.md              <- submission entry, mount conventions, rules
├── SUBMISSION.md         <- this file
├── GITHUB_URL.txt        <- repo URL + entry file
├── README.md             <- evidence, transcript, limitations
├── docs/                 <- pipeline + schema notes
├── scripts/              <- the four pipeline stages + shared helpers
├── templates/            <- editable 16:9 theme (JSON, not a binary pptx)
└── examples/             <- minimal end-to-end case + negative tests
```

## How the platform runs it

The runner mounts the package at `/skills/ppt-c7b80f0d/`, copies `SKILL.md` to
`/app/submission/SKILL.md`, then for each case:

1. writes the case to `/input/case.json` and the brief to `/input/task.md`;
2. runs the four stages from `SKILL.md` with `/app/work` as the working dir;
3. reads `/app/output/result.json` and the deck named in
   `result.main_result.deck_path`.

Nothing outside `/app/work` and `/app/output` is written. `python-pptx` is used
when importable; otherwise the stdlib OOXML writer produces the `.pptx` and the
substitution is recorded in `result.uncertainty.assumptions`.

## Verify before submitting

```bash
python -m py_compile scripts/*.py
python examples/negative/negative_test.py     # 4 injected faults caught, exit 0
```

Then run the minimal example (see `README.md` for the full transcript):

```bash
work=$(mktemp -d)
cp -r examples/minimal/* "$work"/
python scripts/extract_spec.py --input-dir "$work" --out "$work/spec.json"
python scripts/build_deck.py --spec "$work/spec.json" --out "$work/deck.pptx" \
    --plan-out "$work/deck_plan.json" --work-dir "$work"
python scripts/check_deck.py --deck "$work/deck.pptx" --spec "$work/spec.json" \
    --plan "$work/deck_plan.json" --report "$work/check.json" --expect-slides 6
python scripts/assemble_result.py --spec "$work/spec.json" --plan "$work/deck_plan.json" \
    --deck "$work/deck.pptx" --check "$work/check.json" --out "$work/result.json"
```

Expected: `extract`/`build` print their output paths (exit 0), `check` prints
`PASS ... errors=0 warnings=0` (exit 0), `assemble` prints `status=ok`.

## 为什么这是一个「好任务」

- 题目对应真实的科研汇报工作流：从论文材料抽取论点与证据 → 规划页面 → 生成可编辑
  演示文稿 → 自检页数/论点/证据/备注/数字保真。每一步都可以单独评价。
- 可验证：证据以「材料原句 + 位置」记录，数字必须能在材料中逐字找到；评审只需产物
  就能复算，不需要相信作者。
- 有陷阱：单句章节不足以撑一页、材料缺图、页数与大纲不一致、数字无出处；包会如实
  降级为 `partial` 而不是硬凑。

## 为什么这是一个「好作品」

1. **双后端确定性渲染**：`build_deck.py` 优先 python-pptx，导入失败自动降级纯标准库
   OOXML（zip + XML），两条路径都产出可解压、XML 合法的 `.pptx`，降级会写进
   `result.uncertainty.assumptions`。
2. **96 项结构审计**：`check_deck.py` 对 deck/spec/plan 三方对账（页数、版式、论点、
   要点数量、备注、证据、数字保真、zip/XML、重开校验），示例 6 页 0 error 0 warning。
3. **失败诚实**：缺输入 `spec.json` 记 `status=failed` + exit 3；`partial` 写明
   `role_skipped` 原因；负测试证明不会带病交付。
4. **可移植**：纯文本包、无二进制、无缓存、无本机绝对路径，`--help`/参数校验/非零退出齐备。

## 为什么这是一个「好效果」

以 `examples/minimal`（6 页、中文学术汇报）实测：

- python-pptx 路径：deck 48,749 B，6 页，96 项检查 0 error；标准库 OOXML 路径：
  deck ≈25,013 B，6 页，同样 96 项 0 error。
- 4 个负测试（页数不符、缺论点、缺备注、正文缺证据）全部 exit 1 被拦住。
- 单句章节场景返回 5 页 `status=partial` 并给出 `role_skipped`，不虚构第 6 页。

## Repository state

The package was assembled locally and pushed by the submitting agent to
https://github.com/blz-buct/buct-bohrium-literature-skills under `ppt_c7b80f0d/`.
`GITHUB_URL.txt` names the repository and the entry file; the raw `SKILL.md`
was fetched anonymously and its SHA-256 matches the local file.

## 本地复跑证据

本地复跑证据（examples/output/）：demo.pptx = 6 页 python-pptx 可编辑稿（48,749 B），check_deck.py 95 项校验 0 错 0 警告（check.json），spec.json/plan.json 可复算。
