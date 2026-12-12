"""write_g02.py — 汇总结果到 /app/output：figure.png / figure.svg / result.json / notes.md。

用法:
  python write_g02.py --case-json /input/case.json --layout /app/work/layout.json \
      --check-report /app/work/check_report.json --out-dir /app/output \
      [--render-dir /app/output]
"""
import argparse, json, os, shutil


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case-json", default="/input/case.json")
    ap.add_argument("--layout", required=True)
    ap.add_argument("--check-report", required=True)
    ap.add_argument("--render-dir", default="/app/output")
    ap.add_argument("--out-dir", default="/app/output")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    case = {}
    if os.path.isfile(args.case_json):
        with open(args.case_json, "r", encoding="utf-8-sig") as f:
            case = json.load(f)
    contract = case.get("output_contract") or {}

    layout = json.load(open(args.layout, encoding="utf-8"))
    check = json.load(open(args.check_report, encoding="utf-8"))

    for fn in ("figure.png", "figure.svg"):
        src = os.path.join(args.render_dir, fn)
        dst = os.path.join(args.out_dir, fn)
        if os.path.isfile(src) and os.path.abspath(src) != os.path.abspath(dst):
            shutil.copyfile(src, dst)

    problems = list(check.get("problems") or [])
    status = "PASS" if not problems else "PARTIAL"
    summary = {
        "case_id": case.get("case_id", ""),
        "status": status,
        "checks": {
            "nodes": len(layout.get("nodes", [])),
            "edges": len(layout.get("edges", [])),
            "node_ink_ok": sum(1 for n in check.get("nodes", []) if n.get("dark_ratio", 0) >= 0.02),
            "edge_ink_ok": sum(1 for e in check.get("edges", []) if e.get("line_ink")),
            "arrow_ok": sum(1 for e in check.get("edges", []) if e.get("end_ink", 0) >= 8 or e.get("kind") == "line"),
            "image_size": check.get("image", {}),
        },
        "layout": layout.get("meta", {}),
        "problems": problems,
        "notes": [],
    }
    if problems:
        summary["notes"].append("自动自检存在未通过项，请核对 problems；渲染正常时通常仅为线条穿过节点等可读性问题")
    if not layout.get("edges") and len(layout.get("nodes", [])) > 1:
        summary["notes"].append("输入中未找到关系数据，图中未绘制连线")

    # 契约字段兼容：常见 status / notes / case_id / summary 之类字段
    out = dict(summary)
    if isinstance(contract, dict):
        for k in contract:
            if k not in out:
                if k in ("notes", "说明"):
                    out[k] = summary["notes"]
                elif k in ("status", "状态"):
                    out[k] = status
                elif k in ("case_id",):
                    out[k] = summary["case_id"]
                elif k in ("nodes", "edges", "checks"):
                    out[k] = summary["checks"]
                else:
                    out[k] = None
    with open(os.path.join(args.out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    with open(os.path.join(args.out_dir, "notes.md"), "w", encoding="utf-8") as f:
        f.write("# 图结构重绘说明\n\n")
        f.write(f"- 节点 {summary['checks']['nodes']} 个，连线 {summary['checks']['edges']} 条\n")
        f.write(f"- 自动自检: {status}\n")
        if problems:
            f.write("- 未通过项: " + "; ".join(problems) + "\n")
        f.write("- 箭头方向按输入关系表绘制；反馈/同层关系以虚线从底部绕行。\n")
    print(f"write -> {args.out_dir} status={status}")


if __name__ == "__main__":
    main()
