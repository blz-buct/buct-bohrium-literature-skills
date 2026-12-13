# termbank-builder

科研写作 C03 的「专业领域中英术语库建设」Skill 包。给定离线材料后，脚本抽取候选术语、
核对中英概念对应、回查逐字证据、维护旧表，并交付可复核的术语表与待补证表。

本包是 `4ca18f1d` 旧包的重写版；**只做本地构建，未提交、未 push、未联网**。

## 快速开始

```bash
# 1. 构建（默认在 out 目录写七件套）
python scripts/build_terms.py --case examples/demo/case.json --out /tmp/termbank-demo

# 2. 独立检查（重新读来源，重算每条 quote）
python scripts/check_terms.py --case examples/demo/case.json --out /tmp/termbank-demo

# 3. 组装 result.json，并做带 result 的复检
python scripts/assemble_result.py --case examples/demo/case.json --out /tmp/termbank-demo
python scripts/check_terms.py --case examples/demo/case.json --out /tmp/termbank-demo --result
```

平台路径约定：

- Skill 根目录：`/skills/termbank-builder/`
- 提交入口：`/app/submission/SKILL.md`
- 输入：`/input/case.json`（必需）、`/input/task.md`（可选）
- 工作目录：`/app/work`
- 最终结果：`/app/output/result.json`
- 预算：64 请求 / 900 秒 / 16384 token

## 交付物

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 平台入口：挂载约定、输入输出契约、执行流程、红线、退出码 |
| `SUBMISSION.md` | 「好任务 / 好作品 / 好效果」三块 + 实际命令、数字、负测试与限制 |
| `GITHUB_URL.txt` | 第一行仓库地址，第二行 `SKILL.md` |
| `references/termbank-rules.md` | 概念/词形/证据规范、pending reason、质量清单 |
| `scripts/termbank_lib.py` | 共享解析、定位、校验 |
| `scripts/build_terms.py` | 构建七件套并做 quote 自检 |
| `scripts/check_terms.py` | 独立复核；篡改 quote 时 exit 1 |
| `scripts/assemble_result.py` | 写 `result.json` 并复检 |
| `examples/demo/` | 最小中英材料样例（合成演示，非真实文献） |
| `examples/expected/` | 样例的期望产物（8 个文件，可逐字节对照） |

## 本机实测数字

```text
build: terms=6 pending=2 evidence=10 changes=8 sources=2
check: verified=6 target 6/6 met=True result: PASS
assemble: status=partial
expected: byte-identical (8/8)
negative test: result: FAIL, exit 1
```

`status=partial` 是刻意保留的：2 条 pending 没有被隐藏，也没有用假条目凑数。

## 关键约束

- 纯 Python 标准库；确定性输出；不联网；不写材料文件。
- 每条 `evidence.quote` 必须能在声明的来源原文中逐字 `find` 到，否则构建/检查退出非零。
- `definition` / `usage_boundary` 必须是证据子串；没有边界句时用固定说明。
- 旧表条目必须有去向（保留/合并/更新/标记错配/待补证），不静默删除或覆盖。
- 凭证样式字符串会被检查器扫描；本包不含任何 API key / token / password。

## 已知限制

- `examples/demo` 是**自编合成样例**，不对应真实文献；官方 C03 `input.json` 不在本地，
  正式提交前需替换真实材料重跑。
- 规则式抽取对复杂排版、跨句指代、英文缩写歧义仍可能漏判，需领域专家复核。
- 当前只实现中英配对；换语言对需改抽取与校验逻辑。

## 文档

- 平台执行细节：[SKILL.md](SKILL.md)
- 提交说明与完整证据：[SUBMISSION.md](SUBMISSION.md)
- 术语规范：[references/termbank-rules.md](references/termbank-rules.md)
- 样例复现与负测试：[examples/README.md](examples/README.md)
