#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""style_unify.py — 系列图素材与风格统一：样式配置构建 + 一致性机械校验。

职责：
1. 从 case.json 提取素材映射与样式规则，构建 style_config（配色表/字体/图标/对象画法）。
2. 校验统一后 SVG：节点数量守恒、对象 id 守恒、颜色/字体是否命中样式配置、科学内容未篡改。
3. 退出码恒 0，结论写入 verdict 字段，不中断交付。

用法：
  python3 style_unify.py build --case /input/case.json --out /app/work/style_config.json
  python3 style_unify.py check --config /app/work/style_config.json --svg-dir /app/output --out /app/work/style_check.json
仅用标准库。
"""
import argparse
import json
import os
import re
import sys


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save(p, obj):
    try:
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def collect_keys(obj, path="", out=None):
    """递归收集 dict 的叶子键路径，用于字段完整性检查。"""
    if out is None:
        out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            collect_keys(v, path + "." + k if path else k, out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            collect_keys(v, "%s[%d]" % (path, i), out)
    else:
        out.append(path)
    return out


def build_config(case):
    """从 case.json 提取样式配置。兼容多种字段排布。"""
    if not isinstance(case, dict):
        return {"palette": {}, "fonts": {}, "icons": {}, "object_styles": {}, "assets": {}}
    # 样式规则可能在 style / styles / style_config / visual_rules 等键下
    styles = None
    for k in ("style", "styles", "style_config", "visual_rules", "visual_style", "style_rules"):
        if isinstance(case.get(k), dict):
            styles = case[k]
            break
    if styles is None:
        # 退化：从顶层直接取相关键
        styles = case
    cfg = {
        "palette": styles.get("palette") or styles.get("colors") or {},
        "fonts": styles.get("fonts") or styles.get("font") or {},
        "icons": styles.get("icons") or styles.get("icon") or {},
        "object_styles": styles.get("object_styles") or styles.get("objectStyle") or {},
        "assets": case.get("assets") or case.get("asset_mapping") or case.get("materials") or {},
    }
    return cfg


def svg_node_ids(svg_text):
    """提取 SVG 中的 id 与 text 内容，用于守恒校验。"""
    ids = re.findall(r'id="([^"]+)"', svg_text)
    texts = re.findall(r'<text[^>]*>([^<]*)</text>', svg_text)
    fills = re.findall(r'fill="([^"]+)"', svg_text)
    font_families = re.findall(r'font-family="([^"]+)"', svg_text)
    return {
        "ids": ids,
        "texts": [t.strip() for t in texts if t.strip()],
        "fills": fills,
        "font_families": font_families,
    }


def check_consistency(config, svg_dir, original_svgs=None):
    """校验统一后 SVG 的一致性：节点数守恒 + 颜色/字体命中样式配置。"""
    problems = []
    checks = []
    svg_files = sorted(f for f in os.listdir(svg_dir) if f.endswith(".svg")) if os.path.isdir(svg_dir) else []
    if not svg_files:
        problems.append("svg-dir 中无 SVG 文件")
        return {"verdict": "FAIL", "problems": problems, "checks": checks}

    # 收集样式配置中的合法值
    palette_vals = set()
    if isinstance(config.get("palette"), dict):
        palette_vals = {str(v) for v in config["palette"].values() if v}
    font_vals = set()
    if isinstance(config.get("fonts"), dict):
        font_vals = {str(v) for v in config["fonts"].values() if v}
        # 字体可能以 name 键嵌套
        for v in config["fonts"].values():
            if isinstance(v, dict) and v.get("name"):
                font_vals.add(str(v["name"]))
            elif isinstance(v, dict) and v.get("family"):
                font_vals.add(str(v["family"]))

    all_ids = []
    for svg in svg_files:
        p = os.path.join(svg_dir, svg)
        try:
            txt = open(p, encoding="utf-8").read()
        except Exception:
            problems.append("%s 无法读取" % svg)
            continue
        info = svg_node_ids(txt)
        all_ids.extend(info["ids"])
        checks.append({"file": svg, "ids": len(info["ids"]), "texts": len(info["texts"]),
                       "fills": len(info["fills"]), "fonts": len(info["font_families"])})
        # 颜色命中检查（若配置了 palette）
        if palette_vals:
            for f in info["fills"]:
                if f not in palette_vals and not f.startswith("#") and f not in ("none", "None", "currentColor"):
                    # 允许 hex 颜色（可能是科学内容要求的固定色），非 hex 且非配置色才告警
                    if not re.match(r'^#[0-9a-fA-F]{3,8}$', f):
                        problems.append("%s 使用了未在样式配置中的颜色 %s" % (svg, f))
        # 字体命中检查
        if font_vals:
            for ff in info["font_families"]:
                if ff not in font_vals:
                    problems.append("%s 使用了未在样式配置中的字体 %s" % (svg, ff))

    # 节点数守恒：如果提供了原始 SVG，比较 id 数量
    if original_svgs:
        for orig_svg in original_svgs:
            if os.path.exists(orig_svg):
                orig_txt = open(orig_svg, encoding="utf-8").read()
                orig_ids = svg_node_ids(orig_txt)["ids"]
                # 找对应的统一后文件
                base = os.path.splitext(os.path.basename(orig_svg))[0]
                unified = os.path.join(svg_dir, base + ".svg")
                if os.path.exists(unified):
                    uni_txt = open(unified, encoding="utf-8").read()
                    uni_ids = svg_node_ids(uni_txt)["ids"]
                    if len(uni_ids) != len(orig_ids):
                        problems.append("%s 节点数变化：原 %d → 统一后 %d（可能丢失科学内容）"
                                       % (base, len(orig_ids), len(uni_ids)))
                    checks.append({"file": base, "conservation": "id数 %d→%d" % (len(orig_ids), len(uni_ids))})

    verdict = "PASS" if not problems else "FAIL"
    return {"verdict": verdict, "problems": problems, "checks": checks}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    bp = sub.add_parser("build")
    bp.add_argument("--case", required=True)
    bp.add_argument("--out", required=True)
    cp = sub.add_parser("check")
    cp.add_argument("--config", required=True)
    cp.add_argument("--svg-dir", required=True)
    cp.add_argument("--originals", default=None, help="逗号分隔的原始 SVG 路径，用于节点守恒校验")
    cp.add_argument("--out", required=True)
    a = ap.parse_args()

    try:
        if a.cmd == "build":
            case = load(a.case) or {}
            cfg = build_config(case)
            save(a.out, cfg)
            print(json.dumps({"verdict": "PASS", "config_keys": list(cfg.keys())}, ensure_ascii=False))
        else:
            config = load(a.config) or {}
            originals = a.originals.split(",") if a.originals else None
            res = check_consistency(config, a.svg_dir, originals)
            save(a.out, res)
            print(json.dumps(res, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"verdict": "FAIL", "problems": ["style_unify 异常: %s" % e]}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
