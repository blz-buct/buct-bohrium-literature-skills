"""check_g02.py — 检查渲染结果是否符合 layout 规划（节点/连线/箭头位置都有墨迹）。

用法:
  python check_g02.py --layout /app/work/layout.json --image /app/output/figure.png --out /app/work/check_report.json
"""
import argparse, json, os, sys
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gkcore as gk


def dark_ratio(img, box):
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(img.width, x1), min(img.height, y1)
    if x1 <= x0 or y1 <= y0:
        return 0.0, 0
    region = img.crop((x0, y0, x1, y1)).convert("L")
    px = list(region.getdata())
    dark = sum(1 for v in px if v < 128)
    return dark / len(px), dark


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", required=True)
    ap.add_argument("--image", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    layout = json.load(open(args.layout, encoding="utf-8"))
    img = Image.open(args.image).convert("RGB")
    probs = []
    node_metrics = []
    for n in layout["nodes"]:
        r, cnt = dark_ratio(img, (n["x"] + 3, n["y"] + 3, n["x"] + n["w"] - 3, n["y"] + n["h"] - 3))
        node_metrics.append({"id": n["id"], "dark_ratio": round(r, 4), "dark_px": cnt})
        if r < 0.02:
            probs.append(f"node_empty:{n['id']}")
    edge_metrics = []
    for e in layout["edges"]:
        pts = e["points"]
        hit = False
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            r, cnt = dark_ratio(img, (mx - 6, my - 6, mx + 6, my + 6))
            if cnt >= 6:
                hit = True
                break
        # 箭头端也要有墨迹（line 型除外）
        ex, ey = pts[-1]
        r2, cnt2 = dark_ratio(img, (ex - 8, ey - 8, ex + 8, ey + 8))
        edge_metrics.append({"source": e["source"], "target": e["target"], "line_ink": hit,
                             "end_ink": cnt2, "kind": e["kind"], "dashed": e["dashed"]})
        if not hit:
            probs.append(f"edge_missing:{e['source']}->{e['target']}")
        if e["kind"] != "line" and cnt2 < 8:
            probs.append(f"arrowhead_missing:{e['source']}->{e['target']}")
    total_dark = dark_ratio(img, (0, 0, img.width, img.height))[0]
    if total_dark < 0.0005:
        probs.append("image_blank")

    status = "PASS" if not probs else "PARTIAL"
    report = {
        "status": status,
        "image": {"width": img.width, "height": img.height, "ink_ratio": round(total_dark, 5)},
        "nodes": node_metrics,
        "edges": edge_metrics,
        "problems": probs,
        "note": "PASS 表示每个节点框有文字墨迹、每条连线中段可检出笔迹、箭头端有墨迹；不替代人眼可读性检查",
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"check -> {status} problems={probs}")
    sys.exit(0 if status == "PASS" else 2)


if __name__ == "__main__":
    main()
