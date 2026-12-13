# examples：最小材料样例与端到端复现

## 1. 这个样例是什么

`demo/` 是一个**合成演示**，不对应真实文献或实验，只用于验证流程：

- `task.md`：维护任务说明（旧表 4 条，其中 1 条英文错配、1 条重复；目标补到 6 条）；
- `brief.json`：范围、概念、排除项、消歧说明；
- `sources.json` + `source-cards/`：2 张来源卡（术语表 + 实验记录）；
- `existing-library.json` / `existing-evidence.json`：旧表与旧证据；
- `change-requests.json`：3 条显式变更请求（merge / update / flag_mismatch）；
- `case.json`：把上述文件串起来的入口。

`expected/` 是对同一输入运行三条脚本得到的期望产物，可直接逐字节对照。
样例里的作者、年份、出版信息都标了“合成演示”，**不可作为真实文献引用**。

## 2. 从零复现

在包根执行：

```bash
rm -rf /tmp/termbank_demo_v2
cp -r examples/demo /tmp/termbank_demo_v2
OUT=/tmp/termbank_demo_v2/out

python scripts/build_terms.py \
  --case /tmp/termbank_demo_v2/case.json --out "$OUT"
python scripts/check_terms.py \
  --case /tmp/termbank_demo_v2/case.json --out "$OUT"
python scripts/assemble_result.py \
  --case /tmp/termbank_demo_v2/case.json --out "$OUT"
python scripts/check_terms.py \
  --case /tmp/termbank_demo_v2/case.json --out "$OUT" --result
```

实际输出（2026-12-13，Windows + Python 3，逐字摘录）：

```text
build: terms=6 pending=2 evidence=10 changes=8 sources=2
build_exit=0
check: terms=6 pending=2 evidence=10 changes=8 sources=2 verified=6
target: 6/6 met=True
result: PASS
check_exit=0
assemble: status=partial terms=6 pending=2 evidence=10 changes=8 sources=2
assemble_exit=0
final_check_exit=0
```

`status=partial` 是设计使然：`pending.json` 有 2 条未确认项（`definition_missing`、
`concept_mismatch`），脚本不会为了“好看”把 status 写成 `ok`，也不会用假条目凑满 6 条。

## 3. 与 expected 逐字节对照

```bash
for f in terms.json pending.json sources.json evidence.json changes.json run-log.json summary.md result.json; do
  cmp "examples/expected/$f" "/tmp/termbank_demo_v2/out/$f" || exit 1
done
echo "expected: byte-identical"
```

`run-log.json` 的 `run_id` 由 `case_id + 来源卡 sha256` 决定，不含机器路径，
因此在同一输入上重复运行是确定的。

## 4. 负测试：篡改 quote 必须被检出

```bash
rm -rf /tmp/termbank_negative_v2
cp -r examples/demo /tmp/termbank_negative_v2
python scripts/build_terms.py --case /tmp/termbank_negative_v2/case.json --out /tmp/termbank_negative_v2/out

python - <<'PY'
import json
from pathlib import Path
p = Path('/tmp/termbank_negative_v2/out/evidence.json')
data = json.loads(p.read_text(encoding='utf-8'))
data[0]['quote'] = '__TAMPERED_QUOTE__'
p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print('tampered: EV-001 quote -> __TAMPERED_QUOTE__')
PY

python scripts/check_terms.py \
  --case /tmp/termbank_negative_v2/case.json \
  --out /tmp/termbank_negative_v2/out
echo "negative_exit=$?"
```

实际输出（stderr 关键行）：

```text
tampered: EV-001 quote -> __TAMPERED_QUOTE__
check: terms=6 pending=2 evidence=10 changes=8 sources=2
target: 6/6 met=True
result: FAIL
ERR: evidence EV-001 quote not found verbatim in source-cards/S-001.md: __TAMPERED_QUOTE__
negative_exit=1
```

这说明 `check_terms.py` 不信任构建器写出的锚点，会重新加载来源并重算 `find`；
篡改后即使计数和 target 仍然“看起来正常”，也会以非零退出码拒绝。

## 5. 期望计数为什么是这些

| 项目 | 数量 | 说明 |
|---|---:|---|
| terms | 6 | 4 条旧表条目去向：1 条保留并合并重复、1 条补齐边界、1 条错配进 pending、1 条保留；新增 4 条 |
| pending | 2 | `微孔填充 / micropore filling` 缺定义；`孔容 / pore size` 概念错配 |
| evidence | 10 | 6 条术语的证据；旧表回源 + 表格/正文双证据 |
| changes | 8 | merge 1、update 2、flag_mismatch 1、add 4 |
| sources | 2 | 按文件去重，来源卡与 `sources.json` 不重复计数 |

## 6. 已知限制

- 材料是合成的，规模只有 2 张卡；它证明流程可复现，不证明真实领域覆盖度。
- 当前只实现中英配对；换其他语言对需要改抽取与检查逻辑。
- 定义/边界抽取是规则式的，学术判断仍需领域专家复核；`verified` 只表示“在给定材料中逐字核对通过”。
- 正式提交时应把本目录替换为公开 C03 的 `input.json` 与真实来源卡，再跑同一套命令；不要沿用演示数据冒充真实案例。
