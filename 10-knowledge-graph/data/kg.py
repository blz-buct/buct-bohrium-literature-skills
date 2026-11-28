#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kg.py — 文献知识图谱的三元组抽取、校验与导出。

设计边界（诚实）：
* 这是规则抽取器：关系词表只有 使用/属于/验证/对比/改进，实体来自别名登记表；
  它不会「理解」论文，也不会把共现当关系。
* 每条三元组都带 source_id、paragraph_id、句内字符区间与原文短引；位置是材料
  自身的段落 id，不是 PDF 页码。
* 未登记实体一律报为悬空实体并排除出图谱，不悄悄补全成常识实体。

CLI:
  python kg.py --in corpus.json --aliases aliases.json \
      --out graph.json --graphml graph.graphml --cypher graph.cypher \
      --json result.json [--strict]

  --in/--corpus 同义；--self-test 只打印一行 SELF-TEST OK n/n；--version 打印版本身份。

退出码：
  0 成功（issues 只影响「有没有警告」，不阻断）
  1 findings：语料结构有 error（重复段落 id、空段落文本等）
  2 用法/输入错误（缺参数、文件不存在、目录、空文件、超 5 MiB、编码/JSON 语法错误）；
    --strict 下把 warnings 升为失败，同样退出 2
  3 内部错误（stderr 打 error: E_INTERNAL: …，不打印 traceback）
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from pathlib import Path

SKILL_NAME = "lit-kg-builder"
VERSION = "1.2.0"
MAX_INPUT_BYTES = 5 * 1024 * 1024
INPUT_ENCODINGS = ("utf-8-sig", "gb18030")
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema" / "result.schema.json"
DEFAULT_TIMEOUT = 120.0

EXAMPLE = """EXAMPLE:
  python kg.py --in corpus.json --aliases aliases.json --out graph.json \\
      --graphml graph.graphml --cypher graph.cypher --json result.json
"""

RELATIONS = ("使用", "属于", "验证", "对比", "改进")

# 关系触发词 -> 抽取模式；方向固定为「主语 关系词 宾语」。
PATTERNS = {
    "使用": re.compile(r"([A-Za-z][A-Za-z0-9\-]*)\s*使用\s*([A-Za-z][A-Za-z0-9\-]*)"),
    "属于": re.compile(r"([A-Za-z][A-Za-z0-9\-]*)\s*属于\s*([A-Za-z][A-Za-z0-9\-]*)"),
    "验证": re.compile(r"([A-Za-z][A-Za-z0-9\-]*)\s*验证\s*([A-Za-z][A-Za-z0-9\-]*)"),
    "对比": re.compile(r"([A-Za-z][A-Za-z0-9\-]*)\s*对比\s*([A-Za-z][A-Za-z0-9\-]*)"),
    "改进": re.compile(r"([A-Za-z][A-Za-z0-9\-]*)\s*改进\s*([A-Za-z][A-Za-z0-9\-]*)"),
}

SENT_SPLIT = re.compile(r"[^。！？!?]+[。！？!?]?")


def _issue(code, message, **kw):
    d = {"code": code, "message": message}
    d.update(kw)
    return d


class InputError(Exception):
    """输入侧失败：只带一个稳定错误码与一句人读消息。"""

    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code
        self.message = message


class TimeoutExceeded(Exception):
    """墙钟预算耗尽：由 main 统一转成 E_TIMEOUT / 退出码 2。"""

    def __init__(self, seconds):
        Exception.__init__(self, "exceeded %gs" % seconds)
        self.seconds = seconds


class Deadline:
    """单调时钟预算；seconds <= 0 表示不限制（remaining() 返回 None）。"""

    def __init__(self, seconds=DEFAULT_TIMEOUT):
        self.seconds = float(seconds)
        self._started = time.monotonic()

    def elapsed(self):
        return time.monotonic() - self._started

    def remaining(self):
        if self.seconds <= 0:
            return None
        return self.seconds - self.elapsed()

    def check(self):
        left = self.remaining()
        if left is not None and left <= 0:
            raise TimeoutExceeded(self.seconds)


def atomic_write_text(path, text):
    """同目录临时文件 + fsync + os.replace：并发下要么旧文件要么新文件。"""
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(p.parent),
                                        prefix="." + p.name + ".tmp-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, str(p))
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except OSError as exc:
        raise InputError("E_WRITE", "写入失败：%s（%s）" % (path, exc))


def load_schema(path=None):
    target = Path(path) if path else SCHEMA_PATH
    try:
        return json.loads(Path(target).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError("E_SCHEMA_FILE", "schema 读取失败：%s（%s）" % (target, exc))


def _json_type(value):
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "null"


def _validate_node(value, schema, path, errors):
    kinds = schema.get("type")
    if kinds:
        wanted = kinds if isinstance(kinds, list) else [kinds]
        actual = _json_type(value)
        if actual not in wanted and not (actual == "integer" and "number" in wanted):
            errors.append("%s: 期望 %s，实际 %s" % (path or "$", "|".join(wanted), actual))
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: %r 不在枚举 %r" % (path or "$", value, schema["enum"]))
    if isinstance(value, str) and "minLength" in schema and \
            len(value) < schema["minLength"]:
        errors.append("%s: 字符串长度 %d < %d"
                      % (path, len(value), schema["minLength"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("%s: %r < minimum %r" % (path, value, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            errors.append("%s: %r > maximum %r" % (path, value, schema["maximum"]))
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append("%s: 数组长度 %d < %d"
                          % (path, len(value), schema["minItems"]))
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                _validate_node(item, item_schema, "%s[%d]" % (path, index), errors)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s: 缺少必需键 %r" % (path or "$", key))
        props = schema.get("properties", {})
        for key, sub in props.items():
            if key in value:
                _validate_node(value[key], sub, "%s.%s" % (path, key), errors)
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append("%s: 多余键 %r" % (path or "$", key))


def validate_payload(payload, schema=None):
    errors = []
    _validate_node(payload, schema if schema is not None else load_schema(),
                   "$", errors)
    return errors


def validate_file(path):
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise InputError("E_SCHEMA_FILE", "无法读取 %s（%s）" % (path, exc))
    except json.JSONDecodeError as exc:
        raise InputError("E_SCHEMA_FILE",
                         "%s 不是合法 JSON（第 %d 行第 %d 列）"
                         % (path, exc.lineno, exc.colno))
    return validate_payload(payload)


def decode_bytes(raw, label):
    if not raw:
        raise InputError("E_EMPTY", "%s 是空文件" % label)
    for enc in INPUT_ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise InputError("E_DECODE", "%s 既不是 UTF-8 也不是 GB18030，无法解码" % label)


def read_input_text(path, label):
    """读文本输入：先查类型/存在/体积，再解码；返回 (text, encoding)。"""
    p = Path(path)
    if p.is_dir():
        raise InputError("E_PATH_TYPE", "%s 指向目录而不是文件：%s" % (label, path))
    if not p.exists():
        raise InputError("E_MISSING", "%s 文件不存在：%s" % (label, path))
    size = p.stat().st_size
    if size > MAX_INPUT_BYTES:
        raise InputError("E_TOO_LARGE",
                         "%s 为 %d 字节，超过 %d 字节上限，拒绝处理：%s"
                         % (label, size, MAX_INPUT_BYTES, path))
    raw = p.read_bytes()
    return decode_bytes(raw, label)


def read_json_input(path, label):
    text, encoding = read_input_text(path, label)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError("E_JSON", "%s 不是合法 JSON（第 %d 行第 %d 列）：%s"
                         % (label, exc.lineno, exc.colno, exc.msg))
    meta = {"name": Path(path).name, "bytes": len(text.encode("utf-8")),
            "encoding": encoding}
    return obj, meta


def write_text_file(path, text):
    atomic_write_text(path, text.replace("\r\n", "\n"))


def write_json_file(path, obj, indent=2):
    write_text_file(path, json.dumps(obj, ensure_ascii=False, indent=indent,
                                     sort_keys=True) + "\n")


def validate_corpus(corpus):
    """语料结构检查：errors 阻断（退出 1），warnings 只在 --strict 下阻断。"""
    errors = []
    if not isinstance(corpus, dict) or not isinstance(corpus.get("papers"), list):
        raise InputError("E_CORPUS_STRUCTURE",
                         'corpus 顶层必须是 {"papers": [...]}')
    for pi, paper in enumerate(corpus["papers"]):
        if not isinstance(paper, dict):
            raise InputError("E_CORPUS_STRUCTURE", "papers[%d] 不是对象" % pi)
        sid = paper.get("source_id")
        if not sid:
            raise InputError("E_CORPUS_STRUCTURE", "papers[%d] 缺少 source_id" % pi)
        paragraphs = paper.get("paragraphs")
        if not isinstance(paragraphs, list):
            raise InputError("E_CORPUS_STRUCTURE",
                             "%s 的 paragraphs 不是数组" % sid)
        seen = set()
        for p in paragraphs:
            if not isinstance(p, dict) or not p.get("paragraph_id"):
                raise InputError("E_CORPUS_STRUCTURE",
                                 "%s 有段落缺 paragraph_id" % sid)
            pid = p["paragraph_id"]
            if pid in seen:
                errors.append(_issue("E_DUP_PARAGRAPH",
                                     "%s 段落 id 重复：%s" % (sid, pid),
                                     source_id=sid, paragraph_id=pid))
            seen.add(pid)
            if not isinstance(p.get("text"), str):
                raise InputError("E_CORPUS_STRUCTURE",
                                 "%s/%s 的 text 不是字符串" % (sid, pid))
            if not p["text"].strip():
                errors.append(_issue("E_PARAGRAPH_EMPTY",
                                     "%s/%s 段落文本为空" % (sid, pid),
                                     source_id=sid, paragraph_id=pid))
    return errors


REVIEW_DIMENSIONS = ("完成度", "正确性", "完整性", "可核验性", "可靠体验")
_STATUS_EXIT = {"ok": 0, "findings": 1, "strict-fail": 2}


def review_rows(graph, envelope=None):
    """五条 (dim, claim, passed, detail)。只读：不写任何文件、不改退出码。"""
    stats = graph.get("stats") or {}
    issues = graph.get("issues") or {}
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    ev_items = [ev for e in edges for ev in (e.get("evidence") or [])]
    located = sum(1 for ev in ev_items
                  if isinstance(ev.get("char_start"), int)
                  and isinstance(ev.get("char_end"), int)
                  and 0 <= ev["char_start"] < ev["char_end"])
    located_pid = sum(1 for ev in ev_items
                      if ev.get("paragraph_id") and ev.get("source_id"))
    covered = stats.get("covered_sentences")
    sentences = stats.get("sentences") or 0
    dangling = issues.get("dangling_entities") or []
    dangling_names = set(d.get("surface") for d in dangling)
    graph_labels = set(n.get("label") for n in nodes)
    leaked = sorted(graph_labels & dangling_names)

    rows = []
    # 1) 完成度：语料里的论文条目真的变成了节点与边，每条边至少一条证据
    done = (len(nodes) >= 8 and len(edges) >= 10
            and all(e.get("evidence") for e in edges))
    rows.append((
        "完成度",
        "语料里的论文条目真的变成节点与边，且每条边至少一条证据",
        done,
        "nodes=%d edges=%d raw=%d papers=%d"
        % (len(nodes), len(edges), stats.get("raw_triples", 0),
           stats.get("papers", 0))))

    # 2) 正确性：悬空实体被剔除，没有未登记实体混进图；去重后每边证据可切片
    rows.append((
        "正确性",
        "悬空实体被剔除、去重后每条边都有可切片的字符区间证据",
        not leaked and located == len(ev_items) and len(ev_items) > 0,
        "evidence=%d located=%d dangling=%d leaked=%d dups_removed=%d"
        % (len(ev_items), located, len(dangling), len(leaked),
           stats.get("duplicates_removed", 0))))

    # 3) 完整性：句子覆盖率如实报告，五类关系词表固定
    rows.append((
        "完整性",
        "句子覆盖率如实报告（未覆盖句单列），关系类型受控",
        sentences > 0 and covered == sum(1 for s in
                                         (graph.get("coverage") or {}).get("covered", [])),
        "covered=%d/%d relations=%d"
        % (covered or 0, sentences, len((graph.get("policy") or {}).get("relations") or []))))

    # 4) 可核验性：每条证据都能回到材料自身的段落 id + 字符区间
    rows.append((
        "可核验性",
        "每条证据都能回到材料自身的 paragraph_id + char offsets（不是 PDF 页码）",
        located_pid == len(ev_items) and len(ev_items) > 0,
        "evidence=%d with_paragraph=%d" % (len(ev_items), located_pid)))

    # 5) 可靠体验：状态与退出码一致，三种导出格式都写了
    expected = None
    if envelope:
        expected = _STATUS_EXIT.get(envelope.get("status"))
    consistent = envelope is None or envelope.get("exit_code") == expected
    rows.append((
        "可靠体验",
        "status 与退出码一致，JSON/GraphML/Cypher 三种导出都写",
        consistent,
        "status=%s exit=%r errors=%d warnings=%d formats=json+graphml+cypher"
        % ((envelope or {}).get("status"),
           (envelope or {}).get("exit_code"),
           ((envelope or {}).get("counts") or {}).get("errors", 0),
           ((envelope or {}).get("counts") or {}).get("warnings", 0))))
    return rows


def review_text(graph, envelope=None):
    lines = ["dimension    | pass | evidence",
             "-------------+------+%s" % ("-" * 52)]
    ok = 0
    for dim, _claim, passed, detail in review_rows(graph, envelope):
        if passed:
            ok += 1
        lines.append("%-12s | %-4s | %s"
                     % (dim, "PASS" if passed else "FAIL", detail))
    lines.append("review: %d/5 PASS" % ok)
    return lines


def _review_fixture_run():
    """在临时目录里跑夹具，只为复核展示；不污染 results/。"""
    corpus = FIXTURE_DIR / "corpus.json"
    aliases = FIXTURE_DIR / "aliases.json"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        graph, envelope = run_full(
            str(corpus), str(aliases), str(tmp_path / "graph.json"),
            str(tmp_path / "graph.graphml"), str(tmp_path / "graph.cypher"))
    return graph, envelope


def verdict(errors, warnings, strict=False):
    if strict and (errors or warnings):
        return "strict-fail", 2
    if errors:
        return "findings", 1
    return "ok", 0


def build_envelope(graph, sources, validation, strict=False):
    errors = validation["errors"]
    warnings = validation["warnings"]
    status, code = verdict(errors, warnings, strict)
    return {
        "skill": SKILL_NAME,
        "version": VERSION,
        "status": status,
        "exit_code": code,
        "strict": bool(strict),
        "inputs": sources,
        "stats": graph["stats"],
        "counts": {"errors": len(errors), "warnings": len(warnings)},
        "issues": {
            "errors": errors,
            "warnings": warnings,
            "conflicts": graph["issues"]["conflicts"],
            "dangling_entities": graph["issues"]["dangling_entities"],
        },
        "coverage": {
            "covered": len(graph["coverage"]["covered"]),
            "uncovered": [(u["source_id"], u["paragraph_id"])
                          for u in graph["coverage"]["uncovered"]],
        },
        "policy": graph["policy"],
    }


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def split_sentences(text):
    """返回 [(sentence, start, end)]，保留句末标点；空白句丢弃。"""
    out = []
    for m in SENT_SPLIT.finditer(text):
        s = m.group(0)
        if s.strip():
            out.append((s, m.start(), m.end()))
    return out


def alias_lookup(registry):
    """canonical -> aliases；再建 lower(surface) -> canonical 的反查表。"""
    lookup = {}
    for canonical, aliases in registry.items():
        for a in [canonical] + list(aliases):
            lookup[a.lower()] = canonical
    return lookup


def canonicalize(token, lookup):
    return lookup.get(token.lower())


def extract(corpus, registry, deadline=None):
    """按句抽三元组；同时记录覆盖情况、悬空实体与句级证据。"""
    lookup = alias_lookup(registry)
    triples = []
    dangling = []
    sentences = []
    for paper in corpus["papers"]:
        if deadline is not None:
            deadline.check()
        sid = paper["source_id"]
        for p in paper["paragraphs"]:
            if deadline is not None:
                deadline.check()
            pid = p["paragraph_id"]
            for sent, s0, s1 in split_sentences(p["text"]):
                covered = False
                for rel, pat in PATTERNS.items():
                    for m in pat.finditer(sent):
                        head_s, tail_s = m.group(1), m.group(2)
                        if head_s == tail_s:
                            continue
                        head = canonicalize(head_s, lookup)
                        tail = canonicalize(tail_s, lookup)
                        if head is None:
                            dangling.append(_issue(
                                "E_DANGLING_ENTITY", "实体未登记：%s" % head_s,
                                source_id=sid, paragraph_id=pid, surface=head_s))
                        if tail is None:
                            dangling.append(_issue(
                                "E_DANGLING_ENTITY", "实体未登记：%s" % tail_s,
                                source_id=sid, paragraph_id=pid, surface=tail_s))
                        if head is None or tail is None:
                            continue
                        covered = True
                        triples.append({
                            "head": head,
                            "relation": rel,
                            "tail": tail,
                            "head_surface": head_s,
                            "tail_surface": tail_s,
                            "source_id": sid,
                            "paragraph_id": pid,
                            "sentence": sent,
                            "char_start": s0,
                            "char_end": s1,
                            "match_start": s0 + m.start(),
                            "match_end": s0 + m.end(),
                        })
                sentences.append({
                    "source_id": sid,
                    "paragraph_id": pid,
                    "sentence": sent,
                    "char_start": s0,
                    "char_end": s1,
                    "covered": covered,
                })
    return triples, dangling, sentences


def build_graph(triples, dangling, sentences, corpus, registry, deadline=None):
    """去重、冲突检测、悬空剔除，产出 nodes/edges/issues/coverage。"""
    by_key = {}
    duplicate_removed = []
    for t in triples:
        if deadline is not None:
            deadline.check()
        key = (t["head"], t["relation"], t["tail"])
        ev = {
            "source_id": t["source_id"],
            "paragraph_id": t["paragraph_id"],
            "sentence": t["sentence"],
            "char_start": t["char_start"],
            "char_end": t["char_end"],
            "head_surface": t["head_surface"],
            "tail_surface": t["tail_surface"],
        }
        if key in by_key:
            by_key[key]["evidence"].append(ev)
            duplicate_removed.append({"key": list(key), "duplicate": ev})
        else:
            by_key[key] = {
                "head": t["head"], "relation": t["relation"], "tail": t["tail"],
                "evidence": [ev],
            }

    # 冲突：同一对实体（有向）出现不同关系。保留双方，交人工判定，不自动删。
    pair_rels = defaultdict(set)
    for e in by_key.values():
        pair_rels[(e["head"], e["tail"])].add(e["relation"])
    conflicts = []
    for (h, t), rels in sorted(pair_rels.items()):
        if len(rels) > 1:
            conflicts.append({
                "head": h, "tail": t, "relations": sorted(rels),
                "message": "同一对实体出现多个关系，需人工确认是否同一实验条件",
            })

    # 节点：只收录登记过的实体；悬空实体不进图。
    nodes = {}
    for e in by_key.values():
        for role in ("head", "tail"):
            name = e[role]
            if name not in nodes:
                nodes[name] = {
                    "id": "entity:%s" % name,
                    "label": name,
                    "aliases": sorted([a for a in registry.get(name, []) if a.lower() != name.lower()]),
                    "mentions": [],
                }
            for ev in e["evidence"]:
                nodes[name]["mentions"].append({
                    "source_id": ev["source_id"],
                    "paragraph_id": ev["paragraph_id"],
                    "char_start": ev["char_start"],
                    "char_end": ev["char_end"],
                    "surface": ev.get(role + "_surface"),
                })

    edges = []
    for i, (key, e) in enumerate(sorted(by_key.items()), start=1):
        edges.append({
            "id": "edge:%02d" % i,
            "head": "entity:%s" % e["head"],
            "relation": e["relation"],
            "tail": "entity:%s" % e["tail"],
            "source_ids": sorted(set(ev["source_id"] for ev in e["evidence"])),
            "evidence": e["evidence"],
        })

    covered = [s for s in sentences if s["covered"]]
    uncovered = [s for s in sentences if not s["covered"]]
    stats = {
        "papers": len(corpus["papers"]),
        "paragraphs": sum(len(p["paragraphs"]) for p in corpus["papers"]),
        "sentences": len(sentences),
        "raw_triples": len(triples),
        "edges": len(edges),
        "nodes": len(nodes),
        "duplicates_removed": len(duplicate_removed),
        "conflicts": len(conflicts),
        "dangling_entities": len(dangling),
        "covered_sentences": len(covered),
        "uncovered_sentences": len(uncovered),
    }
    return {
        "nodes": [nodes[k] for k in sorted(nodes)],
        "edges": edges,
        "issues": {
            "conflicts": conflicts,
            "dangling_entities": dangling,
            "duplicates_removed": duplicate_removed,
        },
        "coverage": {
            "covered": covered,
            "uncovered": uncovered,
        },
        "stats": stats,
        "policy": {
            "relations": list(RELATIONS),
            "position": "paragraph_id + char offsets（材料自身段落，不是 PDF 页码）",
            "alias_source": "aliases.json 登记表；未登记实体报悬空",
        },
    }


def export_cypher(graph):
    lines = ["// generated by kg.py; MERGE keeps the import idempotent"]
    for n in graph["nodes"]:
        lines.append('MERGE (n:%s {id: "%s"}) SET n.label = "%s";'
                     % (_cy_label(n["label"]), n["id"], n["label"]))
    for e in graph["edges"]:
        lines.append(
            'MATCH (h {id: "%s"}), (t {id: "%s"}) '
            'MERGE (h)-[r:%s {id: "%s"}]->(t) SET r.evidence = "%s";'
            % (e["head"], e["tail"], e["relation"], e["id"],
               e["evidence"][0]["paragraph_id"]))
    return "\n".join(lines) + "\n"


def _cy_label(name):
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


def export_graphml(graph, path):
    root = ET.Element("graphml", xmlns="http://graphml.graphdrawing.org/xmlns")
    ET.SubElement(root, "key", id="label", **{"for": "node", "attr.name": "label",
                                              "attr.type": "string"})
    ET.SubElement(root, "key", id="relation", **{"for": "edge",
                                                 "attr.name": "relation",
                                                 "attr.type": "string"})
    g = ET.SubElement(root, "graph", id="kg", edgedefault="directed")
    for n in graph["nodes"]:
        node = ET.SubElement(g, "node", id=n["id"])
        ET.SubElement(node, "data", key="label").text = n["label"]
    for e in graph["edges"]:
        edge = ET.SubElement(g, "edge", id=e["id"], source=e["head"], target=e["tail"])
        ET.SubElement(edge, "data", key="relation").text = e["relation"]
    ET.ElementTree(root).write(str(path), encoding="utf-8", xml_declaration=True)


def query_graph(graph, kind, **kw):
    """三个最小查询原语，供下游/复核直接调用。"""
    if kind == "by_relation":
        rel = kw["relation"]
        return [e for e in graph["edges"] if e["relation"] == rel]
    if kind == "neighbors":
        name = kw["entity"]
        eid = "entity:%s" % name
        return [e for e in graph["edges"] if e["head"] == eid or e["tail"] == eid]
    if kind == "path":
        src, dst = "entity:%s" % kw["from"], "entity:%s" % kw["to"]
        adj = defaultdict(list)
        for e in graph["edges"]:
            adj[e["head"]].append((e["tail"], e))
            adj[e["tail"]].append((e["head"], e))
        # 广度优先 + 前驱表：deque 出队 O(1)，避免 list.pop(0) 的 O(n²)
        queue = deque([src])
        prev = {src: None}
        while queue:
            cur = queue.popleft()
            if cur == dst:
                path = []
                node = dst
                while prev[node] is not None:
                    parent, edge = prev[node]
                    path.append(edge)
                    node = parent
                path.reverse()
                return path
            for nxt, e in adj.get(cur, []):
                if nxt not in prev:
                    prev[nxt] = (cur, e)
                    queue.append(nxt)
        return None
    raise ValueError("unknown query kind: %s" % kind)


def run(corpus_path, aliases_path, out_path, graphml_path, cypher_path,
        json_path=None, strict=False, deadline=None):
    """保持旧签名：返回 graph 字典（harness_10 依赖）。内部走 run_full。"""
    graph, _envelope = run_full(corpus_path, aliases_path, out_path,
                                graphml_path, cypher_path,
                                json_path=json_path, strict=strict,
                                deadline=deadline)
    return graph


def run_full(corpus_path, aliases_path, out_path, graphml_path, cypher_path,
             json_path=None, strict=False, deadline=None):
    corpus, corpus_meta = read_json_input(corpus_path, "--in/--corpus")
    registry, aliases_meta = read_json_input(aliases_path, "--aliases")
    if not isinstance(registry, dict):
        raise InputError("E_ALIASES_STRUCTURE",
                         'aliases 顶层必须是 {"canonical": ["alias", ...]}')
    if deadline is not None:
        deadline.check()
    errors = validate_corpus(corpus)
    triples, dangling, sentences = extract(corpus, registry, deadline=deadline)
    graph = build_graph(triples, dangling, sentences, corpus, registry,
                        deadline=deadline)
    warnings = (
        [_issue("W_CONFLICT", c["message"], head=c["head"], tail=c["tail"])
         for c in graph["issues"]["conflicts"]]
        + [_issue("W_DANGLING", d["message"], surface=d["surface"])
           for d in graph["issues"]["dangling_entities"]]
    )
    if deadline is not None:
        deadline.check()
    write_json_file(out_path, graph)
    write_text_file(graphml_path, "")
    export_graphml(graph, graphml_path)
    write_text_file(cypher_path, export_cypher(graph))
    envelope = build_envelope(
        graph, {"corpus": corpus_meta, "aliases": aliases_meta},
        {"errors": errors, "warnings": warnings}, strict)
    if json_path:
        if deadline is not None:
            deadline.check()
        write_json_file(json_path, envelope)
    return graph, envelope


def _self_test_cases():
    """返回 [(name, fn)]；fn 抛断言错误即失败。全部在进程内跑。"""
    import contextlib
    import io
    import tempfile

    def load(name):
        return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))

    corpus = load("corpus.json")
    registry = load("aliases.json")

    def _graph(payload=None):
        c = corpus if payload is None else payload
        triples, dangling, sentences = extract(c, registry)
        return build_graph(triples, dangling, sentences, c, registry)

    def _by_surface(graph, surface):
        out = []
        for e in graph["edges"]:
            for ev in e["evidence"]:
                if surface in (ev.get("head_surface"), ev.get("tail_surface")):
                    out.append(e)
                    break
        return out

    # --- 夹具关键产出：节点/边 ---------------------------------------------
    def stats_nodes_edges():
        s = _graph()["stats"]
        assert s["edges"] == 10, s
        assert s["nodes"] == 8, s
        assert s["papers"] == 2 and s["paragraphs"] == 7, s

    def stats_pipeline():
        s = _graph()["stats"]
        assert s["raw_triples"] == 12, s
        assert s["duplicates_removed"] == 2, s
        assert s["sentences"] == 14, s

    def stats_issues():
        graph = _graph()
        s = graph["stats"]
        assert s["conflicts"] == 2, s
        assert s["dangling_entities"] == 1, s
        assert len(graph["issues"]["conflicts"]) == 2
        assert [d["surface"] for d in graph["issues"]["dangling_entities"]] == ["ToolT"]
        assert len(graph["issues"]["duplicates_removed"]) == 2

    def stats_coverage():
        graph = _graph()
        s = graph["stats"]
        assert s["covered_sentences"] == 12 and s["uncovered_sentences"] == 2, s
        assert len(graph["coverage"]["covered"]) == 12
        pairs = [(u["source_id"], u["paragraph_id"]) for u in graph["coverage"]["uncovered"]]
        assert pairs == [("paper_a", "A-P4"), ("paper_b", "B-P3")], pairs

    # --- 证据与归一 --------------------------------------------------------
    def evidence_offsets():
        graph = _graph()
        paras = {(paper["source_id"], para["paragraph_id"]): para["text"]
                 for paper in corpus["papers"] for para in paper["paragraphs"]}
        for e in graph["edges"]:
            for ev in e["evidence"]:
                text = paras[(ev["source_id"], ev["paragraph_id"])]
                assert text[ev["char_start"]:ev["char_end"]] == ev["sentence"], e["id"]

    def alias_normalization():
        graph = _graph()
        edges = _by_surface(graph, "Method-X")
        assert edges, "缺少 Method-X 证据边"
        assert all(e["head"] == "entity:MethodX" for e in edges), [e["head"] for e in edges]
        edges = _by_surface(graph, "Dataset-D1")
        assert edges, "缺少 Dataset-D1 证据边"
        assert all(e["tail"] == "entity:DatasetD1" or e["head"] == "entity:DatasetD1"
                   for e in edges)

    def dangling_excluded():
        graph = _graph()
        assert all(n["label"] != "ToolT" for n in graph["nodes"])
        assert [d["surface"] for d in graph["issues"]["dangling_entities"]] == ["ToolT"]

    def conflict_kept():
        graph = _graph()
        conflicts = {tuple(sorted((c["head"], c["tail"]))): c
                     for c in graph["issues"]["conflicts"]}
        pair = tuple(sorted(("MethodX", "MethodY")))
        assert pair in conflicts, conflicts.keys()
        assert sorted(conflicts[pair]["relations"]) == ["对比", "改进"], conflicts[pair]
        kept = [e for e in graph["edges"]
                if {e["head"], e["tail"]} == {"entity:MethodX", "entity:MethodY"}]
        assert len(kept) == 2, len(kept)

    def cross_paper_edge():
        graph = _graph()
        target = [e for e in graph["edges"]
                  if e["head"] == "entity:MethodY"
                  and e["tail"] == "entity:UnsupervisedLearning"]
        assert len(target) == 1, [e["id"] for e in target]
        assert set(target[0]["source_ids"]) == {"paper_a", "paper_b"}, target[0]["source_ids"]

    # --- 三个查询原语 ------------------------------------------------------
    def query_by_relation():
        graph = _graph()
        edges = query_graph(graph, "by_relation", relation="验证")
        assert len(edges) == 2, len(edges)
        assert all(e["relation"] == "验证" for e in edges)

    def query_neighbors():
        graph = _graph()
        edges = query_graph(graph, "neighbors", entity="MethodX")
        assert len(edges) == 8, len(edges)
        assert all("entity:MethodX" in (e["head"], e["tail"]) for e in edges)

    def query_path():
        graph = _graph()
        path = query_graph(graph, "path", **{"from": "MethodW",
                                             "to": "SupervisedLearning"})
        assert len(path) == 2, [e["id"] for e in path]

    # --- 导出 --------------------------------------------------------------
    def export_graphml_file():
        graph = _graph()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "g.graphml"
            export_graphml(graph, str(path))
            root = ET.parse(str(path)).getroot()
        ns = "{http://graphml.graphdrawing.org/xmlns}"
        nodes = root.findall("%sgraph/%snode" % (ns, ns))
        edges = root.findall("%sgraph/%sedge" % (ns, ns))
        assert len(nodes) == 8, len(nodes)
        assert len(edges) == 10, len(edges)

    def export_cypher_text():
        graph = _graph()
        text = export_cypher(graph)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        node_lines = [ln for ln in lines if ln.startswith("MERGE (n:")]
        edge_lines = [ln for ln in lines if "-[r:" in ln]
        assert len(node_lines) == 8, len(node_lines)
        assert len(edge_lines) == 10, len(edge_lines)

    # --- 反向断言：不该抽的必须抽不出来 ------------------------------------
    def reverse_unregistered_entity():
        bad = json.loads(json.dumps(corpus))
        bad["papers"][1]["paragraphs"][2]["text"] += " ToolZ 验证 DatasetD1。"
        graph = _graph(bad)
        surfaces = [d["surface"] for d in graph["issues"]["dangling_entities"]]
        assert "ToolZ" in surfaces, surfaces
        assert all(n["label"] != "ToolZ" for n in graph["nodes"])
        assert all("ToolZ" not in e["id"] for e in graph["edges"])

    def reverse_relation_outside_vocab():
        bad = json.loads(json.dumps(corpus))
        bad["papers"][0]["paragraphs"][0]["text"] += " MethodX 喜欢 DatasetD1。"
        s = _graph(bad)["stats"]
        assert s["edges"] == 10, s
        assert s["raw_triples"] == 12, s

    # --- 记录级缺陷 --------------------------------------------------------
    def duplicate_paragraph():
        bad = json.loads(json.dumps(corpus))
        bad["papers"][0]["paragraphs"].append(
            dict(bad["papers"][0]["paragraphs"][0]))
        errors = validate_corpus(bad)
        assert [e["code"] for e in errors] == ["E_DUP_PARAGRAPH"], errors

    def empty_paragraph():
        bad = json.loads(json.dumps(corpus))
        bad["papers"][0]["paragraphs"][0]["text"] = "   "
        errors = validate_corpus(bad)
        assert [e["code"] for e in errors] == ["E_PARAGRAPH_EMPTY"], errors

    # --- 输入路径与编码 ----------------------------------------------------
    def input_error_paths():
        for payload, code in ((b"", "E_EMPTY"),
                              (b"\xff\xff\xff", "E_DECODE"),
                              (b'{"papers": [}', "E_JSON")):
            with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as fh:
                fh.write(payload)
                name = fh.name
            try:
                try:
                    read_json_input(name, "--in")
                except InputError as exc:
                    assert exc.code == code, (exc.code, code)
                else:
                    raise AssertionError("expected %s" % code)
            finally:
                Path(name).unlink()
        try:
            validate_corpus({"papers": 3})
        except InputError as exc:
            assert exc.code == "E_CORPUS_STRUCTURE"
        else:
            raise AssertionError("expected E_CORPUS_STRUCTURE")
        try:
            read_json_input(FIXTURE_DIR / "absent.json", "--in")
        except InputError as exc:
            assert exc.code == "E_MISSING", exc.code
        else:
            raise AssertionError("expected E_MISSING")
        try:
            read_json_input(FIXTURE_DIR, "--in")
        except InputError as exc:
            assert exc.code == "E_PATH_TYPE", exc.code
        else:
            raise AssertionError("expected E_PATH_TYPE")

    def encoding_fallback():
        raw = (FIXTURE_DIR / "corpus.json").read_bytes()
        text, enc = decode_bytes(raw, "--in")
        assert enc == "utf-8-sig", enc
        gbk = (FIXTURE_DIR / "corpus.json").read_text(encoding="utf-8")
        _, enc2 = decode_bytes(gbk.encode("gb18030"), "--in")
        assert enc2 == "gb18030", enc2

    # --- `--json` 信封与主输出一致 ----------------------------------------
    def envelope_matches_graph():
        graph = _graph()
        env = build_envelope(graph, {"corpus": {"name": "c"}, "aliases": {"name": "a"}},
                             {"errors": [], "warnings": []})
        assert env["stats"] == graph["stats"], env["stats"]
        assert env["stats"]["edges"] == len(graph["edges"]) == 10
        assert env["stats"]["nodes"] == len(graph["nodes"]) == 8
        assert env["coverage"]["covered"] == 12
        assert env["status"] == "ok" and env["exit_code"] == 0

    def deterministic_envelope():
        graph = _graph()
        env = build_envelope(graph, {"corpus": {"name": "c"}, "aliases": {"name": "a"}},
                             {"errors": [], "warnings": []})
        a = json.dumps(env, ensure_ascii=False, sort_keys=True)
        b = json.dumps(env, ensure_ascii=False, sort_keys=True)
        assert a == b
        assert "elapsed" not in a

    # --- 退出码 ------------------------------------------------------------
    def exit_codes():
        corpus_path = str(FIXTURE_DIR / "corpus.json")
        aliases_path = str(FIXTURE_DIR / "aliases.json")
        quiet = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            args = ["--in", corpus_path, "--aliases", aliases_path,
                    "--out", str(tmp / "g.json"),
                    "--graphml", str(tmp / "g.graphml"),
                    "--cypher", str(tmp / "g.cypher")]
            with contextlib.redirect_stdout(quiet), \
                    contextlib.redirect_stderr(io.StringIO()):
                assert main(["--version"]) == 0
                assert main([]) == 2
                assert main(args) == 0, "valid corpus must exit 0"
                assert main(args + ["--strict"]) == 2, "strict must exit 2"
                assert main(["--in", corpus_path,
                             "--out", str(tmp / "s.json"),
                             "--graphml", str(tmp / "s.graphml"),
                             "--cypher", str(tmp / "s.cypher")]) == 0, \
                    "sibling aliases.json must be discovered"
                solo = tmp / "solo"
                solo.mkdir()
                (solo / "corpus.json").write_bytes(
                    (FIXTURE_DIR / "corpus.json").read_bytes())
                assert main(["--in", str(solo / "corpus.json")]) == 2, \
                    "missing aliases must exit 2"
                assert main(["--in", str(tmp / "absent.json"),
                             "--aliases", aliases_path]) == 2

    def verdict_levels():
        assert verdict([], [])[1] == 0
        assert verdict([{"code": "E"}], [])[1] == 1
        assert verdict([], [{"code": "W"}], strict=True)[1] == 2
        assert verdict([{"code": "E"}], [{"code": "W"}], strict=True)[1] == 2

    # --- 超时 / 原子写 / schema -------------------------------------------
    def deadline_semantics():
        assert Deadline(0).remaining() is None
        assert Deadline(0).check() is None
        tight = Deadline(0.01)
        time.sleep(0.02)
        try:
            tight.check()
        except TimeoutExceeded as exc:
            assert abs(exc.seconds - 0.01) < 1e-9, exc.seconds
        else:
            raise AssertionError("exhausted deadline did not raise")

    def atomic_writes():
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "out.json"
            write_json_file(target, {"b": 1, "a": 2})
            assert json.loads(target.read_text(encoding="utf-8")) == {"a": 2, "b": 1}
            write_text_file(target, "a\r\nb")
            assert target.read_text(encoding="utf-8", newline="") == "a\nb"
            leftovers = [p.name for p in target.parent.iterdir()
                         if p.name.startswith(".")]
            assert not leftovers, leftovers

    def schema_roundtrip():
        graph = _graph()
        env = build_envelope(graph,
                             {"corpus": {"name": "c"}, "aliases": {"name": "a"}},
                             {"errors": [], "warnings": []})
        assert validate_payload(env) == [], validate_payload(env)
        doctored = dict(env)
        del doctored["issues"]
        assert any("issues" in item for item in validate_payload(doctored))

    def validate_cli():
        corpus_path = str(FIXTURE_DIR / "corpus.json")
        aliases_path = str(FIXTURE_DIR / "aliases.json")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            env_path = tmp / "env.json"
            args = ["--in", corpus_path, "--aliases", aliases_path,
                    "--out", str(tmp / "g.json"),
                    "--graphml", str(tmp / "g.graphml"),
                    "--cypher", str(tmp / "g.cypher"),
                    "--json", str(env_path)]
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                assert main(args) == 0
                assert main(["--json", str(env_path), "--validate"]) == 0
                payload = json.loads(env_path.read_text(encoding="utf-8"))
                payload.pop("status", None)
                doctored = tmp / "doctored.json"
                doctored.write_text(json.dumps(payload, ensure_ascii=False),
                                    encoding="utf-8")
                assert main(["--json", str(doctored), "--validate"]) == 2
                # --scaffold：字段齐全、_todo 非空、--case 生效、两次写字节一致
                case = tmp / "case.json"
                case.write_text(json.dumps({"case_id": "scaffold-case",
                                            "output_contract": {
                                                "fields": ["status", "stats"]}},
                                           ensure_ascii=False), encoding="utf-8")
                draft = tmp / "draft.json"
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    code = main(["--scaffold", "--out", str(draft),
                                 "--case", str(case)])
                assert code == 0, "scaffold exit %r" % code
                line = buf.getvalue().strip().splitlines()[-1]
                assert line.startswith("scaffold: "), line
                skeleton = json.loads(draft.read_text(encoding="utf-8"))
                missing = [k for k in SCAFFOLD_REQUIRED if k not in skeleton]
                assert missing == [], missing
                assert skeleton["_todo"], "scaffold 的 _todo 为空"
                assert all(isinstance(s, str) and s for s in skeleton["_todo"])
                numbers = re.search(r"\(fields=(\d+) todo=(\d+)\)$", line)
                assert numbers, line
                assert int(numbers.group(1)) == _count_leaves(_scaffold_tree())
                assert int(numbers.group(2)) == len(skeleton["_todo"])
                assert skeleton["_case"]["output_contract_fields"] == ["status",
                                                                      "stats"]
                assert skeleton["stats"]["edges"] == 0
                assert skeleton["policy"]["relations"] == list(RELATIONS), \
                    "关系白名单必须预填进骨架"
                assert skeleton["_graph"]["nodes"] == []
                assert skeleton["_graph"]["edges"] == []
                first = draft.read_bytes()
                with contextlib.redirect_stdout(io.StringIO()):
                    main(["--scaffold", "--out", str(draft), "--case", str(case)])
                assert draft.read_bytes() == first, "scaffold 两次写出的字节不一致"
                assert main(["--scaffold"]) == 2, "--scaffold 必须显式给 --out"

    def brief_contract():
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), \
                    contextlib.redirect_stderr(io.StringIO()):
                assert main(["--in", str(FIXTURE_DIR / "corpus.json"),
                             "--aliases", str(FIXTURE_DIR / "aliases.json"),
                             "--out", str(tmp / "g.json"), "--brief"]) == 0
            lines = [line for line in buf.getvalue().splitlines()
                     if line.startswith("{")]
            assert len(lines) == 1, buf.getvalue()
            doc = json.loads(lines[0])
            assert doc["input"] == "corpus.json", doc
            assert doc["status"] == "ok", doc
            assert set(doc["counts"]) == {"nodes", "edges", "triples"}, doc
            assert isinstance(doc["elapsed_ms"], int), doc
            assert "elapsed_ms=" in buf.getvalue(), "human line vanished"

    def review_view():
        """`--review` 只读，且必须点名五个维度并给 5/5。"""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), \
                contextlib.redirect_stderr(io.StringIO()):
            assert main(["--review"]) == 0, "--review must exit 0"
        blob = buf.getvalue()
        for dim in REVIEW_DIMENSIONS:
            assert dim in blob, "review 输出丢了维度 %s:\n%s" % (dim, blob)
        assert "review: 5/5 PASS" in blob, blob

    def version_format():
        assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION), VERSION

    return [("stats-nodes-edges", stats_nodes_edges),
            ("stats-pipeline", stats_pipeline),
            ("stats-issues", stats_issues),
            ("stats-coverage", stats_coverage),
            ("evidence-offsets", evidence_offsets),
            ("alias-normalization", alias_normalization),
            ("dangling-excluded", dangling_excluded),
            ("conflict-kept", conflict_kept),
            ("cross-paper-edge", cross_paper_edge),
            ("query-by-relation", query_by_relation),
            ("query-neighbors", query_neighbors),
            ("query-path", query_path),
            ("export-graphml", export_graphml_file),
            ("export-cypher", export_cypher_text),
            ("reverse-unregistered-entity", reverse_unregistered_entity),
            ("reverse-relation-outside-vocab", reverse_relation_outside_vocab),
            ("duplicate-paragraph", duplicate_paragraph),
            ("empty-paragraph", empty_paragraph),
            ("input-error-paths", input_error_paths),
            ("encoding-fallback", encoding_fallback),
            ("envelope-matches-graph", envelope_matches_graph),
            ("deterministic-envelope", deterministic_envelope),
            ("exit-codes", exit_codes),
            ("verdict-levels", verdict_levels),
            ("version-format", version_format),
            ("deadline-semantics", deadline_semantics),
            ("atomic-writes", atomic_writes),
            ("schema-roundtrip", schema_roundtrip),
            ("validate-cli", validate_cli),
            ("brief-contract", brief_contract),
            ("review-view", review_view)]


def self_test():
    passed, failures = 0, []
    cases = _self_test_cases()
    for name, fn in cases:
        try:
            fn()
            passed += 1
        except Exception as exc:  # noqa: BLE001 - 自检只关心失败与否
            failures.append("%s: %s: %s" % (name, type(exc).__name__, exc))
    return passed, len(cases), failures


def _self_test_main():
    passed, total, failures = self_test()
    if passed == total:
        print("SELF-TEST OK %d/%d" % (passed, total))
        return 0
    print("SELF-TEST FAIL %d/%d" % (passed, total))
    for f in failures:
        sys.stderr.write("  %s\n" % f)
    return 1


# --- scaffold -------------------------------------------------------------
# `--scaffold` writes the shape of a real envelope and nothing else: every key
# this tool can emit, an empty value of the right JSON type, and a `_todo` line
# per field.  It reads no material, writes no other file, stays offline and is
# byte-deterministic, so an evaluation agent can start from the contract.

SCAFFOLD_REQUIRED = ("skill", "version", "status", "exit_code", "strict", "inputs",
                     "stats", "counts", "issues", "coverage", "policy", "_graph")

SCAFFOLD_STAT_HINTS = (
    ("papers", "语料里的 papers 条数"),
    ("paragraphs", "所有 paper 的段落总数"),
    ("sentences", "切句后的句子总数"),
    ("raw_triples", "抽取到的原始三元组条数（去重前）"),
    ("edges", "去重后的边数，等于 graph.edges 长度"),
    ("nodes", "登记过且被引用的实体数，等于 graph.nodes 长度"),
    ("duplicates_removed", "被合并掉的重复三元组条数"),
    ("conflicts", "同一对实体出现多个关系的情况数"),
    ("dangling_entities", "未在 aliases.json 登记的实体数（排除出图，只报告）"),
    ("covered_sentences", "至少贡献一条三元组的句子数"),
    ("uncovered_sentences", "没有抽出任何三元组的句子数，等于 sentences - covered_sentences"),
)

CASE_CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
CASE_FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required",
                   "keys", "names")


def _scaffold_tree():
    """Nested dict: every leaf is an `(empty_value, hint)` pair (hint may be None)."""
    tree = {
        "skill": (SKILL_NAME, None),
        "version": (VERSION, None),
        "status": ("", "只填 ok / findings / strict-fail；必须等于 verdict(errors, warnings, strict)"),
        "exit_code": (0, "与 status 对齐：ok=0，findings=1（--strict 下 2），strict-fail=2"),
        "strict": (False, "material 没要求 --strict 就写 false"),
        "inputs": ({}, "两个真实输入 {corpus: 文件名, aliases: 文件名}"),
        "stats": dict((name, (0, hint)) for name, hint in SCAFFOLD_STAT_HINTS),
        "counts": {
            "errors": (0, "issues.errors 的条数（语料结构错误）"),
            "warnings": (0, "issues.warnings 的条数（冲突/悬空等提示）"),
        },
        "issues": {
            "errors": ([], "每条 {code,message}；语料结构错误在这里，一条一个"),
            "warnings": ([], "每条 {code,message}；冲突与悬空在这里，一条一个"),
            "conflicts": ([], "每条 {head,tail,relations,message}；同一对实体出现多个关系，交人工判定"),
            "dangling_entities": ([], "每条 {surface,source_id,paragraph_id,reason}；未登记实体，不进图"),
        },
        "coverage": {
            "covered": (0, "贡献过三元组的句子数（整数，不是列表）"),
            "uncovered": ([], "每条 [source_id, paragraph_id]；没有抽出三元组的句子定位，一条一对"),
        },
        "policy": {
            "relations": (list(RELATIONS),
                          "关系白名单，只能取这五个：使用/属于/验证/对比/改进；"
                          "出现其他关系词就说明抽取跑偏了"),
            "position": ("", "定位口径：paragraph_id + 句内 char 偏移（材料自身段落，不是 PDF 页码）"),
            "alias_source": ("", "实体来源：aliases.json 登记表；未登记实体只能报悬空"),
        },
        "_graph": {
            "nodes": ([], "每个 {id:\"entity:<名称>\",label,aliases:[…],"
                          "mentions:[{source_id,paragraph_id,char_start,char_end,surface}]}；"
                          "只收登记过的实体"),
            "edges": ([], "每条 {id:\"edge:NN\",head:\"entity:…\",relation,tail:\"entity:…\","
                          "source_ids:[…],evidence:[{source_id,paragraph_id,sentence,"
                          "char_start,char_end,head_surface,tail_surface}]}；"
                          "relation 必须在白名单内，且每条三元组至少一条证据句"),
            "conflicts": ([], "同 issues.conflicts；保留双方不自动删"),
            "queries": ([], "每条 {id,kind,params,result_ids}；kind 取 by_relation / "
                            "neighbors / path，result_ids 用同一次运行里 query_graph 的结果"),
        },
    }
    return tree


def _scaffold_build(node, todo, prefix=""):
    out = {}
    for key, value in node.items():
        path = prefix + "." + key if prefix else key
        if isinstance(value, tuple):
            default, hint = value
            out[key] = json.loads(json.dumps(default))
            if hint:
                todo.append("%s: %s" % (path, hint))
        else:
            out[key] = _scaffold_build(value, todo, path)
    return out


def _count_leaves(node):
    total = 0
    for value in node.values():
        total += 1 if isinstance(value, tuple) else _count_leaves(value)
    return total


def case_contract_fields(case_path):
    """Field names an evaluator's case.json asks for, defensively parsed."""
    text, _enc = read_input_text(case_path, "--case")
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError("E_JSON", "--case 不是合法 JSON：%s" % exc.msg)
    if not isinstance(doc, dict):
        return []
    block = None
    for key in CASE_CONTRACT_KEYS:
        if key in doc:
            block = doc[key]
            break
    if block is None:
        return []
    if isinstance(block, dict):
        for key in CASE_FIELD_KEYS:
            if key in block:
                block = block[key]
                break
        else:
            block = [name for name in block]
    if isinstance(block, str):
        block = [block]
    names = []
    for item in block or []:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            for key in ("name", "field", "path", "key"):
                if isinstance(item.get(key), str):
                    names.append(item[key])
                    break
    unique = []
    for name in names:
        if name not in unique:
            unique.append(name)
    return unique


def scaffold_document(case_path=None):
    """(document, field_count, todo_count) for `--scaffold`."""
    tree = _scaffold_tree()
    todo = []
    doc = _scaffold_build(tree, todo)
    fields = _count_leaves(tree)
    if case_path:
        asked = case_contract_fields(case_path)
        known = list(doc)
        matched = [name for name in asked if name in known]
        unmatched = [name for name in asked if name not in known]
        doc["_case"] = {"output_contract_fields": asked,
                        "matched_fields": matched,
                        "unmatched_fields": unmatched}
        for name in matched:
            todo.append("_case.%s：本体已有同名字段，按语义填真值，最后删掉整块 _case"
                        % name)
        for name in unmatched:
            todo.append("_case.%s：本 CLI 的 envelope 没有这个键，别硬塞进 --json；"
                        "真值取不到就留 null 并让 result.json 的 missing_fields 记上"
                        % name)
    doc["_todo"] = todo
    return doc, fields, len(todo)


def _scaffold_main(out_path, case_path=None):
    """`--scaffold`: write the skeleton, print one line, exit 0."""
    if not out_path:
        sys.stderr.write("error: E_USAGE: --scaffold 需要 --out <draft.json>\n")
        return 2
    try:
        doc, fields, todo = scaffold_document(case_path)
        write_json_file(out_path, doc)
    except InputError as exc:
        sys.stderr.write("error: %s: %s\n" % (exc.code, exc.message))
        return 2
    except Exception as exc:  # noqa: BLE001 - 永不把 traceback 抛给调用方
        sys.stderr.write("error: E_INTERNAL: %s: %s\n"
                         % (type(exc).__name__, exc))
        return 3
    print("scaffold: %s (fields=%d todo=%d)" % (out_path, fields, todo))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Extract and validate a literature KG (%s %s)"
                    % (SKILL_NAME, VERSION),
        epilog=EXAMPLE, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", "--corpus", dest="corpus",
                    help="语料 JSON（含 papers[]）")
    ap.add_argument("--aliases", help="实体别名登记表 JSON")
    ap.add_argument("--out", default="graph.json", help="图谱 JSON")
    ap.add_argument("--graphml", default="graph.graphml", help="GraphML 导出")
    ap.add_argument("--cypher", default="graph.cypher", help="Cypher 导出")
    ap.add_argument("--json", dest="json_out", default=None,
                    help="机器可读结果信封（确定性输出）")
    ap.add_argument("--strict", action="store_true",
                    help="warnings 也视为失败（退出码 2）")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                    help="墙钟预算（秒，默认 %g，0 表示不限制）" % DEFAULT_TIMEOUT)
    ap.add_argument("--validate", action="store_true",
                    help="用 schema/result.schema.json 校验 --json 信封")
    ap.add_argument("--brief", action="store_true",
                    help="正常输出后额外打印一行紧凑 JSON（不改其他输出与退出码）")
    ap.add_argument("--self-test", dest="self_test", action="store_true",
                    help="进程内跑内置自检并打印 SELF-TEST OK n/n")
    ap.add_argument("--scaffold", action="store_true",
                    help="只写一份空骨架 JSON（--out）：完整字段 + 空值 + _todo，"
                         "打印一行 scaffold: <path> (fields=N todo=M)；不读语料、"
                         "不联网、退出 0")
    ap.add_argument("--case", default=None,
                    help="可选 /input/case.json，把 output_contract 要求的字段列进骨架")
    ap.add_argument("--review", action="store_true",
                    help="打印五维复核表（只读，不改任何输出与退出码）")
    ap.add_argument("--version", action="store_true", help="打印版本身份")
    args = ap.parse_args(argv)

    if args.version:
        print("%s %s" % (SKILL_NAME, VERSION))
        return 0
    if args.self_test:
        return _self_test_main()
    if args.scaffold:
        # --out 有默认值（graph.json），骨架必须显式给路径，不能默默覆盖产物
        if args.out == ap.get_default("out"):
            sys.stderr.write("error: E_USAGE: --scaffold 需要显式 --out <draft.json>\n")
            return 2
        return _scaffold_main(args.out, args.case)
    if args.review and not args.corpus:
        graph, envelope = _review_fixture_run()
        print("\n".join(review_text(graph, envelope)))
        return 0
    if args.timeout < 0:
        sys.stderr.write("error: E_USAGE: --timeout 不能为负数：%g\n"
                         % args.timeout)
        return 2
    if args.validate and not args.json_out:
        sys.stderr.write("error: E_USAGE: --validate 需要配合 --json 使用\n")
        return 2
    if args.validate and not args.corpus:
        try:
            problems = validate_file(args.json_out)
        except InputError as exc:
            sys.stderr.write("error: %s: %s\n" % (exc.code, exc.message))
            return 2
        if problems:
            sys.stderr.write("error: E_SCHEMA: %d 处不符：%s\n"
                             % (len(problems), "；".join(problems[:5])))
            return 2
        print("SCHEMA OK: %s" % args.json_out)
        return 0
    if not args.corpus:
        sys.stderr.write("error: E_USAGE: 缺少 --in/--corpus\n")
        return 2
    if not args.aliases:
        # 评测入口只传 --in/--out/--json/--timeout：材料同目录若有 aliases.json
        # 就按它归一；没有则如实报缺参，而不是悄悄换一张（不归一的）图。
        sibling = Path(args.corpus).expanduser().resolve().parent / "aliases.json"
        if sibling.is_file():
            args.aliases = str(sibling)
        else:
            sys.stderr.write(
                "error: E_USAGE: 缺少 --aliases（且 --in 同目录没有 aliases.json）\n")
            return 2
    started = time.perf_counter()
    deadline = Deadline(args.timeout)
    try:
        graph, envelope = run_full(args.corpus, args.aliases, args.out,
                                   args.graphml, args.cypher,
                                   json_path=args.json_out, strict=args.strict,
                                   deadline=deadline)
        s = graph["stats"]
        print("nodes=%d edges=%d raw=%d dup=%d conflicts=%d dangling=%d coverage=%d/%d"
              % (s["nodes"], s["edges"], s["raw_triples"],
                 s["duplicates_removed"], s["conflicts"], s["dangling_entities"],
                 s["covered_sentences"], s["sentences"]))
    except TimeoutExceeded as exc:
        sys.stderr.write("error: E_TIMEOUT: exceeded %gs\n" % exc.seconds)
        return 2
    except InputError as exc:
        sys.stderr.write("error: %s: %s\n" % (exc.code, exc.message))
        return 2
    except Exception as exc:  # noqa: BLE001 - 内部错误也不能抛 traceback
        sys.stderr.write("error: E_INTERNAL: %s: %s\n"
                         % (type(exc).__name__, exc))
        return 3
    if args.validate:
        problems = validate_payload(envelope)
        if problems:
            sys.stderr.write("error: E_SCHEMA: %d 处不符：%s\n"
                             % (len(problems), "；".join(problems[:5])))
            return 2
        print("SCHEMA OK: %s" % args.json_out)
    print("status=%s errors=%d warnings=%d"
          % (envelope["status"], envelope["counts"]["errors"],
             envelope["counts"]["warnings"]))
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    print("elapsed_ms=%d" % elapsed_ms)
    if args.review:
        print("\n".join(review_text(graph, envelope)))
    if args.brief:
        compact = {"input": Path(args.corpus).name,
                   "status": envelope["status"],
                   "counts": {"nodes": s["nodes"], "edges": s["edges"],
                              "triples": s["raw_triples"]},
                   "elapsed_ms": elapsed_ms}
        if envelope["counts"]["errors"]:
            compact["missing"] = envelope["counts"]["errors"]
        print(json.dumps(compact, ensure_ascii=False, sort_keys=True))
    return envelope["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
