"""plan_g02.py — 把 inspect_report.json 规划成可绘制的 layout.json（分列布局 + 正交连线）。

用法:
  python plan_g02.py --inspect-report /app/work/inspect_report.json --out /app/work/layout.json

布局规则:
  - 层级 = 从源点出发的最长路径（循环边按反馈处理，不参与分层）
  - 每层一列，节点按输入顺序排列，列内垂直居中
  - 前向边走正交折线；同列/反馈边走底部虚线绕行
"""
import argparse, json, math, os

PAD = 48
COL_GAP = 96
ROW_GAP = 36
MIN_W, MAX_W = 150, 320
LINE_H = 26


def wrap(label, max_chars):
    label = (label or "").strip()
    if not label:
        return [""]
    lines, cur = [], ""
    for ch in label:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        cur += ch
        if len(cur) >= max_chars:
            lines.append(cur)
            cur = ""
    if cur:
        lines.append(cur)
    return lines or [""]


def node_size(label):
    lines = wrap(label, 14)
    w = min(MAX_W, max(MIN_W, max(len(l) for l in lines) * 20 + 40))
    h = 30 + len(lines) * LINE_H
    return w, h, lines


def rank_nodes(nodes, edges):
    ids = [n["id"] for n in nodes]
    rank = {i: 0 for i in ids}
    adj = {i: [] for i in ids}
    fwd_pairs = []
    for e in edges:
        if e["source"] in adj and e["target"] in adj and e["source"] != e["target"]:
            adj[e["source"]].append(e["target"])
            fwd_pairs.append((e["source"], e["target"]))
    # 最长路径分层（限次松弛，循环自然截断）
    for _ in range(len(ids) + 2):
        changed = False
        for s, t in fwd_pairs:
            if rank[t] < rank[s] + 1:
                rank[t] = rank[s] + 1
                changed = True
        if not changed:
            break
    # 孤立节点单独一列（第一列之后）
    used = {r for r in rank.values()}
    return rank


def edge_route(n, m, rank, layout_xy):
    """返回折线点列表、是否虚线、箭头端。"""
    x1, y1, w1, h1 = layout_xy[n["id"]]
    x2, y2, w2, h2 = layout_xy[m["id"]]
    src_r, dst_r = rank[n["id"]], rank[m["id"]]
    dash = src_r >= dst_r  # 反馈/同层
    if dash:
        # 底部绕行
        by = max(y1 + h1, y2 + h2) + 44
        pts = [(x1 + w1 / 2, y1 + h1), (x1 + w1 / 2, by), (x2 + w2 / 2, by), (x2 + w2 / 2, y2 + h2)]
        end = "target"
        dash = True
    else:
        mx = (x1 + w1 + x2) / 2
        pts = [(x1 + w1, y1 + h1 / 2), (mx, y1 + h1 / 2), (mx, y2 + h2 / 2), (x2, y2 + h2 / 2)]
        end = "target"
    return pts, dash, end


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inspect-report", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--col-gap", type=int, default=COL_GAP)
    ap.add_argument("--row-gap", type=int, default=ROW_GAP)
    args = ap.parse_args()

    with open(args.inspect_report, "r", encoding="utf-8") as f:
        rep = json.load(f)
    nodes = rep["nodes"]
    edges = rep["edges"]
    rank = rank_nodes(nodes, edges)

    cols = {}
    for idx, n in enumerate(nodes):
        cols.setdefault(rank[n["id"]], []).append((idx, n))
    for r in cols:
        cols[r].sort(key=lambda t: t[0])

    # 预计算列宽/列高
    col_w = {}
    for r, items in cols.items():
        col_w[r] = max(node_size(n["label"])[0] for _, n in items)
    col_x = {}
    x = PAD
    for r in sorted(cols):
        col_x[r] = x
        x += col_w[r] + args.col_gap
    canvas_w = x - args.col_gap + PAD

    # 列内 y 起点：整列居中，画布高取最大列高
    col_h = {r: sum(node_size(n["label"])[1] for _, n in items) + args.row_gap * (len(items) - 1)
             for r, items in cols.items()}
    canvas_h_each = {r: 2 * PAD + col_h[r] for r in cols}
    canvas_h = max(canvas_h_each.values()) if canvas_h_each else 2 * PAD

    layout_xy = {}
    for r, items in cols.items():
        top = (canvas_h - col_h[r]) / 2
        y = top
        for _, n in items:
            w, h, _ = node_size(n["label"])
            layout_xy[n["id"]] = (col_x[r], y, w, h)
            y += h + args.row_gap

    out_nodes = []
    for n in nodes:
        x0, y0, w, h = layout_xy[n["id"]]
        _, _, lines = node_size(n["label"])
        out_nodes.append({"id": n["id"], "label": n["label"], "x": round(x0, 1), "y": round(y0, 1),
                          "w": round(w, 1), "h": round(h, 1), "lines": lines,
                          "rank": rank[n["id"]]})

    out_edges = []
    for e in edges:
        s, t = e["source"], e["target"]
        if s not in layout_xy or t not in layout_xy:
            continue
        kind = (e.get("kind") or "arrow").lower()
        dash = kind in ("dashed", "feedback", "虚线") or (rank[s] >= rank[t] and s != t)
        if kind in ("none", "line", "undirected", "无"):
            kind = "line"
        elif kind in ("t_end", "tee", "|-|"):
            kind = "t_end"
        elif kind in ("bidirectional", "double", "<->"):
            kind = "bidirectional"
        else:
            kind = "arrow"
        pts, dash_route, _ = edge_route({"id": s}, {"id": t}, rank, layout_xy)
        out_edges.append({"source": s, "target": t, "kind": kind, "label": e.get("label") or "",
                          "points": [(round(p[0], 1), round(p[1], 1)) for p in pts],
                          "dashed": bool(dash or dash_route)})

    layout = {
        "canvas": {"width": int(math.ceil(canvas_w)), "height": int(math.ceil(canvas_h))},
        "nodes": out_nodes,
        "edges": out_edges,
        "meta": {"ranks": sorted(cols), "columns": len(cols), "node_count": len(out_nodes),
                 "edge_count": len(out_edges), "longest_rank": (max(rank.values()) if rank else 0)},
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(layout, f, ensure_ascii=False, indent=2)
    print(f"plan -> {args.out} canvas={layout['canvas']} nodes={len(out_nodes)} edges={len(out_edges)}")


if __name__ == "__main__":
    main()
