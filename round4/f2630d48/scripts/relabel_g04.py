"""relabel_g04.py — 图内文字修正 / 中英双语排版（确定性 PIL 管线）。

用法:
  python relabel_g04.py --input-dir /input --out-dir /app/output \
      [--work-dir /app/work]

输入（按优先级）:
  case.json / task.json 里的 image|figure|原图 指定图片路径（相对 /input）
  terms|translations|对照表 (list[{source,target}] 或 {source: target})
  labels|texts|text_boxes (list[{text,bbox:[x0,y0,x1,y1],font_size?}])

两种模式:
  A. 有 labels 的 bbox：按 bbox 白底覆盖后写双语/译文，字号自适应（保持原位置、不遮挡）。
  B. 只有术语表：在图片底部追加「双语对照栏」，不改图内区域（result.notes 说明）。

输出:
  <原图名>_fixed.png / figure.png、labels_check.md、result.json
"""
import argparse, json, os, sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gkcore as gk


def _load_json(path):
    for name in ("case.json", "task.json"):
        p = os.path.join(path, name)
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8-sig") as f:
                return json.load(f)
    return {}


def _find_image(inp, case):
    cands = []
    for key in ("image", "figure", "image_path", "原图", "input_image"):
        v = case.get(key)
        if isinstance(v, str):
            cands.append(v)
    for fn in os.listdir(inp):
        if fn.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            cands.append(fn)
    for c in cands:
        p = c if os.path.isabs(c) else os.path.join(inp, c)
        if os.path.isfile(p):
            return p
    raise SystemExit("未找到输入图片")


def _terms(case):
    raw = case.get("terms") or case.get("translations") or case.get("对照表") or []
    out = []
    if isinstance(raw, dict):
        raw = [{"source": k, "target": v} for k, v in raw.items()]
    for t in raw or []:
        if isinstance(t, dict):
            s = t.get("source") or t.get("src") or t.get("zh") or t.get("中文") or ""
            d = t.get("target") or t.get("dst") or t.get("en") or t.get("英文") or ""
            if s and d:
                out.append({"source": str(s), "target": str(d)})
    return out


def _labels(case):
    raw = case.get("labels") or case.get("texts") or case.get("text_boxes") or []
    out = []
    for t in raw or []:
        if not isinstance(t, dict):
            continue
        bbox = t.get("bbox") or t.get("box")
        text = t.get("text") or t.get("label") or ""
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4 and text:
            out.append({"text": str(text), "bbox": [int(v) for v in bbox],
                        "font_size": int(t.get("font_size") or 0)})
    return out


def _bilingual(src, terms):
    for t in terms:
        if t["source"] in src or src in t["source"]:
            if t["target"] in src:
                continue
            return f"{src}（{t['target']}）" if src == t["source"] else src.replace(t["source"], f"{t['source']}（{t['target']}）")
    return src


def _fit_text(draw, text, box_w, box_h, start):
    size = start
    while size >= 8:
        font = gk.find_font(size)
        bb = draw.textbbox((0, 0), text, font=font)
        if bb[2] - bb[0] <= box_w and bb[3] - bb[1] <= box_h:
            return font, size
        size -= 1
    return gk.find_font(8), 8


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--work-dir", default="/app/work")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    os.makedirs(args.work_dir, exist_ok=True)

    case = _load_json(args.input_dir)
    terms = _terms(case)
    labels = _labels(case)
    src_path = _find_image(args.input_dir, case)
    img = Image.open(src_path).convert("RGB")
    draw = ImageDraw.Draw(img)

    changes, uncertainties, applied = [], [], []
    mode = "inplace" if labels else "legend"

    for lab in labels:
        x0, y0, x1, y1 = lab["bbox"]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(img.width, x1), min(img.height, y1)
        if x1 - x0 < 4 or y1 - y0 < 4:
            uncertainties.append(f"bbox 过小，跳过：{lab['text']}")
            continue
        new_text = _bilingual(lab["text"], terms)
        draw.rectangle([x0, y0, x1, y1], fill=(255, 255, 255))
        font, size = _fit_text(draw, new_text, x1 - x0 - 4, y1 - y0 - 2, lab.get("font_size") or max(10, int((y1 - y0) * 0.6)))
        bb = draw.textbbox((0, 0), new_text, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = x0 + max(0, (x1 - x0 - tw) / 2)
        ty = y0 + max(0, (y1 - y0 - th) / 2) - bb[1]
        draw.text((tx, ty), new_text, font=font, fill=(20, 20, 20))
        changes.append({"text": lab["text"], "new_text": new_text, "bbox": [x0, y0, x1, y1], "font_size": size})
        applied.append({"source": lab["text"], "target": new_text})

    if mode == "legend" and terms:
        # 不改图内区域，底部追加双语对照栏（面积小、不遮挡图形）
        row_h = 30
        pad = 12
        h = pad * 2 + row_h * len(terms) + 24
        canvas = Image.new("RGB", (img.width, img.height + h), (255, 255, 255))
        canvas.paste(img, (0, 0))
        d2 = ImageDraw.Draw(canvas)
        y = img.height + pad + 6
        d2.text((pad, y - 6), "Bilingual labels / 双语对照", font=gk.find_font(16), fill=(20, 20, 20))
        y += 22
        f = gk.find_font(15)
        for t in terms:
            line = f"{t['source']}  →  {t['target']}"
            d2.text((pad + 6, y), line, font=f, fill=(40, 40, 40))
            y += row_h - 6
            applied.append({"source": t["source"], "target": t["target"]})
        img = canvas
        uncertainties.append("输入未提供图内文字 bbox，未改动图内区域；改用底部双语对照栏（如需原位替换，请在 case.json 提供 labels[].bbox）")

    name = "figure.png"
    out_img = os.path.join(args.out_dir, name)
    img.save(out_img)

    status = "PASS" if (labels or terms) and not uncertainties else ("PARTIAL" if (labels or terms) else "FAIL")
    result = {
        "case_id": case.get("case_id", ""),
        "status": status,
        "mode": mode,
        "image": name,
        "terms": applied,
        "changes": changes,
        "uncertainties": uncertainties,
        "summary": f"{'原位替换' if mode=='inplace' else '对照栏'}；术语 {len(terms)} 条，处理标签 {len(labels)} 个",
    }
    with open(os.path.join(args.out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out_dir, "labels_check.md"), "w", encoding="utf-8") as f:
        f.write("# 标签核对\n\n| 原文字 | 处理后 | 方式 |\n| --- | --- | --- |\n")
        for a in applied:
            f.write(f"| {a['source']} | {a['target']} | {mode} |\n")
        if uncertainties:
            f.write("\n## 未处理 / 不确定\n\n")
            for u in uncertainties:
                f.write(f"- {u}\n")
    print(f"relabel -> {out_img} status={status} mode={mode} terms={len(applied)}")


if __name__ == "__main__":
    main()
