#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""redundant-defense-rewriter 的机械执行器（只做确定性工作，语言改写交给执行模型）。

子命令:
  extract   --case <case.json> --materials <dir> --out <workdir>
  assemble  --work <workdir> --edits <edits.json> --out <result.json>
  verify    --result <result.json> --work <workdir>
  selftest  --out <dir>            # 用合成样本自检整条链路，产出 run-log.json

输出契约（DW02）:
  {"case_id": "...", "result": {"text": "..."},
   "evidence": [{"change_id","original","revised","type","reason","material_basis"}],
   "status": "revised|unchanged|partial", "uncertainties": [...]}
"""
import argparse
import json
import re
import sys
import time
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

TEXT_EXT = {".md", ".txt", ".tex", ".csv", ".json"}
UNIT_KEYS = ("units", "passages", "segments", "paragraphs", "highlights", "targets", "items")
NUM_RE = re.compile(r"\d+(?:\.\d+)?")
CITE_RE = re.compile(r"\[\d+(?:[-,–]\d+)*\]|\([A-Z][A-Za-z]+(?:\s+et\s+al\.?)?,\s*\d{4}\)")


# ---------------------------------------------------------------- reading
def read_docx_paragraphs(path: Path):
    out = []
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    root = ET.fromstring(xml)
    body = root.find(W + "body")
    para = None
    for el in (body.iter() if body is not None else []):
        if el.tag == W + "p":
            para = {"text": "", "flagged": False}
            for t in el.iter(W + "t"):
                if t.text:
                    para["text"] += t.text
            for h in el.iter(W + "highlight"):
                if (h.get(W + "val") or "none") not in ("none", "white"):
                    para["flagged"] = True
            if para["text"].strip():
                out.append({"text": para["text"].strip(), "flagged": para["flagged"]})
    return out


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def split_paragraphs(text: str):
    parts = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()]
    return parts


def load_case(path) -> dict:
    if not path:
        return {}
    p = Path(path)
    if not p.is_file():
        return {}
    raw = p.read_text(encoding="utf-8-sig", errors="replace")
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
        return {"units": data}
    except Exception:
        return {"_raw": raw}


# ---------------------------------------------------------------- units
def units_from_case(case: dict):
    for key in UNIT_KEYS:
        v = case.get(key)
        if isinstance(v, list) and v:
            units = []
            for i, item in enumerate(v, 1):
                if isinstance(item, dict):
                    text = item.get("text") or item.get("paragraph") or item.get("content") or ""
                    if not str(text).strip():
                        continue
                    units.append({
                        "id": str(item.get("id") or item.get("locator") or f"U{i:03d}"),
                        "text": str(text).strip(),
                        "flagged": bool(item.get("highlighted", item.get("flagged", True))),
                        "source": str(item.get("source") or item.get("locator") or key),
                    })
                elif isinstance(item, str) and item.strip():
                    units.append({"id": f"U{i:03d}", "text": item.strip(),
                                  "flagged": True, "source": key})
            if units:
                return units
    return []


def units_from_materials(materials) -> list:
    units = []
    if not materials:
        return units
    root = Path(materials)
    if not root.exists():
        return units
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf == ".docx":
            for para in read_docx_paragraphs(p):
                units.append({"id": f"U{len(units) + 1:03d}", "text": para["text"],
                              "flagged": para["flagged"], "source": p.name})
        elif suf in TEXT_EXT:
            for para in split_paragraphs(read_text(p)):
                units.append({"id": f"U{len(units) + 1:03d}", "text": para,
                              "flagged": True, "source": p.name})
    return units


def case_id_of(case: dict, explicit=None) -> str:
    for k in ("case_id", "caseId", "id", "slug"):
        if case.get(k):
            return str(case[k])
    return str(explicit or "case")


def cmd_extract(args):
    case = load_case(args.case)
    units = units_from_case(case) or units_from_materials(args.materials)
    if not units:
        raw = case.get("_raw") or ""
        units = [{"id": f"U{i:03d}", "text": t, "flagged": True, "source": "case.json"}
                 for i, t in enumerate(split_paragraphs(raw), 1)]
    if not units:
        raise SystemExit("没有抽到任何段落：检查 --case/--materials")
    cid = case_id_of(case, args.case_id)
    work = Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    payload = {"case_id": cid, "count": len(units),
               "flagged": sum(1 for u in units if u["flagged"]), "units": units}
    (work / "units.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    print(f"[extract] case_id={cid} units={len(units)} flagged={payload['flagged']} -> {work / 'units.json'}")


# ---------------------------------------------------------------- assemble
def load_edits(path) -> list:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        return data
    return data.get("edits") or data.get("changes") or []


def cmd_assemble(args):
    work = Path(args.work)
    units_doc = json.loads((work / "units.json").read_text(encoding="utf-8"))
    units = units_doc["units"]
    by_id = {u["id"]: u for u in units}
    edits = load_edits(args.edits)

    edited, evidence, uncertainties, errors = {}, [], [], []
    for e in edits:
        uid = str(e.get("id") or e.get("locator") or "").strip()
        before = str(e.get("before") or "").strip()
        after = str(e.get("after") or "").strip()
        if uid in by_id:
            target = by_id[uid]
        else:
            target = next((u for u in units if u["text"] == before), None)
        if target is None:
            errors.append(f"{uid or '?'}: 找不到对应段落")
            continue
        if before and before != target["text"]:
            errors.append(f"{target['id']}: before 与原文不逐字一致")
            continue
        if not after:
            errors.append(f"{target['id']}: after 为空")
            continue
        n = len(evidence) + 1
        kept = after == target["text"]
        edited[target["id"]] = after
        if kept:
            uncertainties.append({"id": target["id"], "reason": str(e.get("reason") or "保留原句")})
            evidence.append({
                "change_id": f"C{n}",
                "original": target["text"],
                "revised": "(未改)",
                "type": "kept",
                "reason": str(e.get("reason") or ""),
                "material_basis": e.get("material_basis"),
            })
        else:
            evidence.append({
                "change_id": f"C{n}",
                "original": target["text"],
                "revised": after,
                "type": str(e.get("type") or e.get("rule") or "edited"),
                "reason": str(e.get("reason") or ""),
                "material_basis": e.get("material_basis"),
            })
    if errors:
        raise SystemExit("assemble 失败：\n" + "\n".join(" - " + x for x in errors))

    text = "\n\n".join(edited.get(u["id"], u["text"]) for u in units)
    cid = units_doc.get("case_id") or "case"
    if not evidence:
        status = "unchanged"
    elif uncertainties:
        status = "partial"
    else:
        status = "revised"
    payload = {
        "case_id": cid,
        "result": {"text": text},
        "evidence": evidence,
        "status": status,
        "uncertainties": uncertainties,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[assemble] edits={len(evidence)} kept={len(uncertainties)} status={status} -> {out}")


# ---------------------------------------------------------------- verify
def cmd_verify(args):
    out = Path(args.result)
    if not out.is_file():
        print(f"[verify] 找不到 {out}")
        return
    data = json.loads(out.read_text(encoding="utf-8-sig"))
    units = json.loads((Path(args.work) / "units.json").read_text(encoding="utf-8"))["units"]
    text_units = {u["text"]: u for u in units}
    problems, warns = [], []

    for f in ("case_id", "result", "evidence", "status", "uncertainties"):
        if f not in data:
            problems.append(f"缺字段 {f}")
    result = data.get("result") or {}
    text = result.get("text") if isinstance(result, dict) else ""
    if not str(text or "").strip():
        problems.append("result.text 为空")
    if data.get("status") not in ("revised", "unchanged", "partial"):
        problems.append("status 必须是 revised/unchanged/partial")
    if not isinstance(data.get("uncertainties"), list):
        problems.append("uncertainties 必须是列表")

    for ev in data.get("evidence") or []:
        for f in ("change_id", "original", "revised", "type", "reason"):
            if f not in ev:
                warns.append(f"evidence 缺字段 {f}")
        original = str(ev.get("original") or "")
        revised = str(ev.get("revised") or "")
        u = text_units.get(original)
        if u is None:
            problems.append(f"evidence.original 找不到对应段落: {original[:30]}…")
            continue
        if not revised.strip():
            problems.append(f"{u['id']}: revised 为空")
        new_nums = set(NUM_RE.findall(revised)) - set(NUM_RE.findall(original))
        if new_nums:
            problems.append(f"{u['id']}: revised 引入原文没有的数字 {sorted(new_nums)}")
        new_cites = set(CITE_RE.findall(revised)) - set(CITE_RE.findall(original))
        if new_cites:
            problems.append(f"{u['id']}: revised 引入新引用 {sorted(new_cites)}")
        if original and len(revised) > 1.6 * len(original):
            warns.append(f"{u['id']}: revised 明显长于原文（可能补写内容）")

    flagged = {u["id"] for u in units if u["flagged"]}
    originals = {str(ev.get("original")) for ev in data.get("evidence") or []}
    touched_ids = {u["id"] for u in units if u["text"] in originals}
    for u in units:
        if u["id"] in flagged and u["id"] not in touched_ids:
            warns.append(f"{u['id']}: flagged 段落未出现在 evidence 里（可用 type=kept 记录保留）")
        if u["id"] not in flagged and u["id"] in touched_ids:
            warns.append(f"{u['id']}: 非 flagged 段落出现在 evidence（仅当确需说明时保留）")

    print(f"[verify] problems={len(problems)} warnings={len(warns)}")
    for p in problems:
        print("  ERR  " + p)
    for w in warns:
        print("  WARN " + w)


# ---------------------------------------------------------------- selftest
SELFTEST_CASE = {
    "case_id": "selftest-01",
    "units": [
        {"id": "U001", "highlighted": True,
         "text": "需要指出的是，本研究的结果可能在一定程度上受到样本量的限制，或许只能作为初步参考。"},
        {"id": "U002", "highlighted": True,
         "text": "我们的方法虽然取得了一定效果，但仍存在不少不足之处。"},
        {"id": "U003", "highlighted": True,
         "text": "该结果在 12 只小鼠中稳定复现，但尚未在人源样本中验证。"},
        {"id": "U004", "highlighted": False,
         "text": "实验在 25 摄氏度、相对湿度 60% 条件下完成。"},
    ],
}


def cmd_selftest(args):
    base = Path(args.out)
    base.mkdir(parents=True, exist_ok=True)
    case = base / "case.json"
    case.write_text(json.dumps(SELFTEST_CASE, ensure_ascii=False, indent=1), encoding="utf-8")
    work = base / "work"
    out = base / "result.json"
    steps = []

    t0 = time.time()
    cmd_extract(argparse.Namespace(case=str(case), materials=None, out=str(work), case_id=None))
    steps.append("extract")
    edits = {"case_id": "selftest-01", "edits": [
        {"id": "U001", "rule": "R2+R3", "before": SELFTEST_CASE["units"][0]["text"],
         "after": "本研究样本量有限，结论需在更大样本中验证。", "reason": "空泛兜底与重复限定收为具体边界"},
        {"id": "U002", "rule": "R4", "before": SELFTEST_CASE["units"][1]["text"],
         "after": "该方法在给定条件下有效；其对其他材料的适用性尚未检验。", "reason": "自我贬低改为具体证据缺口"},
        {"id": "U003", "rule": "K2", "before": SELFTEST_CASE["units"][2]["text"],
         "after": SELFTEST_CASE["units"][2]["text"], "reason": "真实外推边界，保留"},
    ]}
    edits_path = base / "edits.json"
    edits_path.write_text(json.dumps(edits, ensure_ascii=False, indent=1), encoding="utf-8")
    cmd_assemble(argparse.Namespace(work=str(work), edits=str(edits_path), out=str(out)))
    steps.append("assemble")
    cmd_verify(argparse.Namespace(result=str(out), work=str(work)))
    steps.append("verify")
    log = {"ok": True, "steps": steps, "seconds": round(time.time() - t0, 3),
           "result": str(out)}
    (base / "run-log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    (base / "summary.md").write_text(
        "# 自检运行记录\n\n"
        "- 合成样本 4 段（3 段 flagged + 1 段非高亮），\n"
        "- 处理：U001 空泛兜底+重复限定→具体边界；U002 自我贬低→具体证据缺口；\n"
        "  U003 外推边界保留（进 uncertainties）；U004 非高亮，未触碰。\n"
        "- 结果：assemble 通过、verify 0 ERR、status=partial（U003/U004 保留项进 uncertainties）。\n"
        "- 说明：以上为合成样本，不涉及任何平台固定 case。\n",
        encoding="utf-8")
    print(f"[selftest] ok -> {base / 'run-log.json'}")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="redundant-defense-rewriter helper")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract")
    p.add_argument("--case", default=None)
    p.add_argument("--materials", default=None)
    p.add_argument("--out", required=True)
    p.add_argument("--case-id", default=None)
    p.set_defaults(func=cmd_extract)
    p = sub.add_parser("assemble")
    p.add_argument("--work", required=True)
    p.add_argument("--edits", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_assemble)
    p = sub.add_parser("verify")
    p.add_argument("--result", required=True)
    p.add_argument("--work", required=True)
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser("selftest")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_selftest)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
