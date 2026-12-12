"""inspect_g02.py — 读取案例输入，产出规范化图数据 inspect_report.json。

用法:
  python inspect_g02.py --input-dir /input --out /app/work/inspect_report.json

识别顺序:
  1. graph.json / nodes.csv / edges.csv（结构化）
  2. case.json 的 nodes/edges（或 node_list/links/relations）
  3. task.md 中的 Markdown 表格（节点/关系）或 "A -> B" 行
  4. 编号列表（每行一个节点，含箭头则视为边）
"""
import argparse, csv, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gkcore as gk


def _read(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return f.read()
    except OSError:
        return ""


def _load_json(path):
    try:
        return json.loads(_read(path))
    except Exception:
        return None


def _first(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and k in d and d[k] not in (None, ""):
            return d[k]
    return default


def uniq(seq):
    out, seen = [], set()
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def norm_nodes(raw):
    nodes = []
    for i, n in enumerate(raw or []):
        if isinstance(n, str):
            n = {"id": n, "label": n}
        if not isinstance(n, dict):
            continue
        nid = str(_first(n, "id", "node_id", "name", "key", default=f"N{i+1}"))
        label = str(_first(n, "label", "标题", "text", "title", "name", "内容", default=nid))
        nodes.append({"id": nid, "label": label})
    return nodes


def norm_edges(raw):
    edges, seen = [], set()
    for e in raw or []:
        if isinstance(e, str):
            m = re.split(r"\s*(?:->|→|⇒|—>|-(?:\|>|>))\s*", e.strip())
            if len(m) >= 2:
                e = {"source": m[0].strip(), "target": m[1].strip(),
                     "label": m[2].strip() if len(m) > 2 else ""}
            else:
                continue
        if not isinstance(e, dict):
            continue
        src = str(_first(e, "source", "from", "src", "起点", "源", "开始"))
        dst = str(_first(e, "target", "to", "dst", "终点", "目标", "结束"))
        if not src or not dst or src == "None" or dst == "None":
            continue
        kind = str(_first(e, "kind", "type", "style", "arrow", "箭头", default="arrow"))
        label = str(_first(e, "label", "text", "备注", "说明", default=""))
        key = (src, dst, label)
        if key in seen:
            continue
        seen.add(key)
        edges.append({"source": src, "target": dst, "kind": kind, "label": label})
    return edges


def parse_tables(md):
    """解析 Markdown 表格：返回 (节点表行, 边表行)。"""
    lines = md.splitlines()
    node_rows, edge_rows = [], []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|?$", lines[i + 1].strip()):
            rows = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                rows.append(cells)
                j += 1
            header = [c.strip() for c in line.strip("|").split("|")]
            joined = " ".join(header)
            if re.search(r"节点|实体|模块|步骤|环节|对象", joined):
                node_rows.extend(rows)
            elif re.search(r"关系|连线|箭头|边|链路|依赖|方向", joined) or (
                    len(header) >= 2 and re.search(r"源|起点|from|开始", header[0] + header[1])):
                edge_rows.extend(rows)
            i = j
        else:
            i += 1
    return node_rows, edge_rows


def parse_task_text(md):
    nodes, edges = [], []
    for line in md.splitlines():
        s = line.strip()
        if not s:
            continue
        # 箭头行： A -> B / A→B / A -|> B / A ..> B
        m = re.match(r"^[-*\d.\s]*([^:：\n]{1,40}?)\s*(->|→|⇒|-(?:\|>)|\.{2,}>|—>)\s*([^:：\n]{1,40}?)(?:\s*[:：]\s*(.+))?$", s)
        if m:
            src, op, dst, lab = m.group(1).strip(" *-"), m.group(2), m.group(3).strip(" *-"), (m.group(4) or "").strip()
            if src and dst:
                kind = "t_end" if "|>" in op else ("dashed" if "..>" in op else "arrow")
                edges.append({"source": src, "target": dst, "kind": kind, "label": lab})
            continue
        # 节点行： "1. 标题" 或 "- 标题"
        m = re.match(r"^(?:\d+[.)、]|[-*])\s+(.{1,60})$", s)
        if m:
            text = m.group(1).strip()
            if "->" in text or "→" in text:
                continue
            nodes.append(text)
    return nodes, edges


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--out", default="/app/work/inspect_report.json")
    args = ap.parse_args()
    ind = args.input_dir
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)

    case = _load_json(os.path.join(ind, "case.json")) or {}
    task_md = _read(os.path.join(ind, "task.md"))

    nodes, edges, sources = [], [], {}

    # 1) 结构化图文件
    g = _load_json(os.path.join(ind, "graph.json"))
    if g:
        nodes = norm_nodes(_first(g, "nodes", "node_list", default=[]))
        edges = norm_edges(_first(g, "edges", "links", "relations", default=[]))
        sources["graph"] = "graph.json"

    # 2) case.json 内嵌
    if not nodes:
        nodes = norm_nodes(_first(case, "nodes", "node_list", "entities", default=[]))
        edges = edges or norm_edges(_first(case, "edges", "links", "relations", "connectors", default=[]))
        if nodes:
            sources["graph"] = "case.json"

    # 2b) csv
    if not nodes:
        for name in ("nodes.csv", "node.csv"):
            p = os.path.join(ind, name)
            if os.path.isfile(p):
                with open(p, "r", encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.DictReader(f))
                nodes = norm_nodes(rows)
                sources["graph"] = name
                for en in ("edges.csv", "links.csv"):
                    pe = os.path.join(ind, en)
                    if os.path.isfile(pe):
                        with open(pe, "r", encoding="utf-8-sig", newline="") as f:
                            edges = norm_edges(list(csv.DictReader(f)))
                        sources["graph"] += "+" + en
                break

    # 3) task.md 表格
    if not nodes:
        nrows, erows = parse_tables(task_md)
        if nrows:
            nodes = [{"id": r[0], "label": r[1] if len(r) > 1 else r[0]} for r in nrows if r and r[0]]
        if erows:
            edges = [{"source": r[0], "target": r[1], "kind": "arrow",
                      "label": r[2] if len(r) > 2 else ""} for r in erows if len(r) >= 2 and r[0] and r[1]]
        if nodes:
            sources["graph"] = "task.md 表格"

    # 4) 文本箭头/列表
    if not nodes:
        tn, te = parse_task_text(task_md)
        if tn:
            nodes = [{"id": f"N{i+1}", "label": t} for i, t in enumerate(tn)]
        for e in te:
            src = next((n["id"] for n in nodes if n["label"] == e["source"]), e["source"])
            dst = next((n["id"] for n in nodes if n["label"] == e["target"]), e["target"])
            edges.append({"source": src, "target": dst, "kind": e["kind"], "label": e["label"]})
        if nodes:
            sources["graph"] = "task.md 文本"

    # 5) 仍无图：把 task.md 的编号条目当节点
    if not nodes:
        tn, _ = parse_task_text(task_md)
        nodes = [{"id": f"N{i+1}", "label": t} for i, t in enumerate(tn)]
        sources["graph"] = "task.md 列表（无关系）"

    # id 去重、保序
    seen = set()
    clean = []
    for n in nodes:
        if n["id"] in seen:
            continue
        seen.add(n["id"])
        clean.append(n)
    nodes = clean
    label_to_id = {n["label"]: n["id"] for n in nodes}
    for e in edges:
        e["source"] = label_to_id.get(e["source"], e["source"])
        e["target"] = label_to_id.get(e["target"], e["target"])

    # 素材
    for key in ("source_image", "diagram", "image", "template", "style_image", "reference_image", "原图"):
        for n in nodes:
            pass
    files = sorted(os.listdir(ind)) if os.path.isdir(ind) else []
    imgs = [f for f in files if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg", ".pdf"))]
    for f in imgs:
        low = f.lower()
        if "ref" in low or "template" in low or "style" in low:
            sources.setdefault("style", f)
        else:
            sources.setdefault("diagram", f)
    if task_md:
        for m in re.finditer(r"(?:底图|原图|输入图|参考图|样式图|风格图|模板)[:：]?\s*([\w\-.]+\.(?:png|jpg|jpeg|webp|svg|pdf))", task_md, re.I):
            name = m.group(1)
            if name in imgs:
                sources.setdefault("diagram", name)

    report = {
        "case_id": case.get("case_id") or _first(case, "id", "title") or "",
        "nodes": nodes,
        "edges": edges,
        "sources": sources,
        "output_contract": case.get("output_contract") or _first(case, "outputs", default=None),
        "notes": [],
    }
    if not nodes:
        report["notes"].append("未从输入中解析出图结构，需人工确认 task.md 的图数据格式")
    if not edges and len(nodes) > 1:
        report["notes"].append("只有节点没有关系边；将按节点顺序绘制（未连接）")
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"inspect -> {args.out} nodes={len(nodes)} edges={len(edges)} sources={sources}")


if __name__ == "__main__":
    main()
