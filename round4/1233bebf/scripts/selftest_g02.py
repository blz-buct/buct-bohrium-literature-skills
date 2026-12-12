"""selftest_g02.py — 三条合成用例回归（不依赖 /input，可在打包前跑）。

用法:
  python scripts/selftest_g02.py [--work /tmp/g02-selftest]

断言:
  A: 5 节点链 + 反馈虚线 + T 型连接 → check PASS
  B: 8 节点链 + 双向边 → check PASS
  C: task.md 表格输入（无 case.json 图数据）→ 解析出 4 节点 3 边
"""
import argparse, json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

CASES = {
    "A": {
        "case.json": {
            "case_id": "G02-A",
            "nodes": [
                {"id": "s1", "label": "用户上传原始流程图"},
                {"id": "s2", "label": "节点识别与去重"},
                {"id": "s3", "label": "箭头关系解析"},
                {"id": "s4", "label": "布局重排"},
                {"id": "s5", "label": "箭头方向自检"},
            ],
            "edges": [
                {"source": "s1", "target": "s2"},
                {"source": "s2", "target": "s3"},
                {"source": "s3", "target": "s4", "kind": "arrow"},
                {"source": "s3", "target": "s4", "kind": "t_end"},
                {"source": "s4", "target": "s5"},
                {"source": "s5", "target": "s2", "label": "回退修正", "kind": "dashed"},
            ],
            "output_contract": {"status": "PASS|PARTIAL", "notes": "说明"},
        },
        "task.md": "# 案例 A\n按 case.json 的节点/关系重画流程图，箭头方向严格照抄关系表。\n",
    },
    "B": {
        "case.json": {
            "case_id": "G02-B",
            "nodes": [{"id": f"n{i}", "label": f"阶段{i}：实验流程步骤"} for i in range(1, 9)],
            "edges": [{"source": f"n{i}", "target": f"n{i+1}",
                       "kind": "bidirectional" if i == 4 else "arrow"} for i in range(1, 8)],
        },
        "task.md": "# 案例 B\n八步链式流程。\n",
    },
    "C": {
        "task.md": "# 案例 C\n\n| 节点 | 说明 |\n| --- | --- |\n| 采样 | 现场采样 |\n| 预处理 | 干燥研磨 |\n| 检测 | 仪器检测 |\n| 报告 | 出具报告 |\n\n| 源 | 目标 | 备注 |\n| --- | --- | --- |\n| 采样 | 预处理 | 冷链 |\n| 预处理 | 检测 | |\n| 检测 | 报告 | 复核 |\n",
    },
    "D": {
        "case.json": {
            "case_id": "G02-D",
            "nodes": [{"id": "a", "label": "收集数据"}, {"id": "b", "label": "清洗与校验"}, {"id": "c", "label": "出图"}],
            "edges": [
                {"source": "a", "target": "b", "kind": "t_end", "label": "T型连接"},
                {"source": "b", "target": "c", "kind": "dashed"},
            ],
        },
        "task.md": "# 案例 D\nT 型连接与虚线。\n",
    },
}


def run(script, *args):
    p = subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True)
    if p.returncode not in (0, 2):
        raise SystemExit(f"{script} failed rc={p.returncode}\n{p.stdout}\n{p.stderr}")
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=os.path.join(tempfile.gettempdir(), "g02-selftest"))
    args = ap.parse_args()
    root = args.work
    ok = 0
    for name, files in CASES.items():
        base = os.path.join(root, name)
        inp, work, out = os.path.join(base, "input"), os.path.join(base, "work"), os.path.join(base, "output")
        for d in (inp, work, out):
            os.makedirs(d, exist_ok=True)
        for fn, content in files.items():
            with open(os.path.join(inp, fn), "w", encoding="utf-8") as f:
                f.write(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2))
        run("inspect_g02.py", "--input-dir", inp, "--out", os.path.join(work, "inspect.json"))
        ins = json.load(open(os.path.join(work, "inspect.json"), encoding="utf-8"))
        if name == "C":
            assert len(ins["nodes"]) == 4 and len(ins["edges"]) == 3, ins
            print(f"[{name}] inspect OK nodes={len(ins['nodes'])} edges={len(ins['edges'])}")
            ok += 1
            continue
        run("plan_g02.py", "--inspect-report", os.path.join(work, "inspect.json"),
            "--out", os.path.join(work, "layout.json"))
        run("render_g02.py", "--layout", os.path.join(work, "layout.json"), "--out-dir", out)
        p = run("check_g02.py", "--layout", os.path.join(work, "layout.json"),
                "--image", os.path.join(out, "figure.png"), "--out", os.path.join(work, "check.json"))
        chk = json.load(open(os.path.join(work, "check.json"), encoding="utf-8"))
        assert chk["status"] == "PASS", chk["problems"]
        run("write_g02.py", "--case-json", os.path.join(inp, "case.json"),
            "--layout", os.path.join(work, "layout.json"),
            "--check-report", os.path.join(work, "check.json"),
            "--render-dir", out, "--out-dir", out)
        res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
        assert res["status"] == "PASS" and res["checks"]["nodes"] == len(ins["nodes"]), res
        print(f"[{name}] PASS canvas={res['checks']['image_size']} nodes={res['checks']['nodes']} edges={res['checks']['edges']}")
        ok += 1
    print(f"selftest: {ok}/{len(CASES)} passed")
    sys.exit(0 if ok == len(CASES) else 1)


if __name__ == "__main__":
    main()
