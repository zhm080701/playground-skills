#!/usr/bin/env python3
"""Step 2: export the validated graph and answer a few real queries over it.

The queries are part of the deliverable on purpose: a graph nobody can query is a
drawing.  Each answer lists the edges used and the quote behind each edge, so a
surprising result can be traced to the sentence that produced it.
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CONTEXT = {
    "np": "https://example.org/kg/",
    "label": "rdfs:label",
    "type": "@type",
    "source": {"@id": "np:source", "@type": "@id"},
    "target": {"@id": "np:target", "@type": "@id"},
    "relation": "np:relation",
    "evidence": {"@id": "np:evidence", "@type": "@id"},
    "page": "np:page",
    "quote": "np:quote",
}


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def run_query(q, by_id, edges):
    kind = q.get("kind")
    if kind == "neighbors":
        nid = q.get("node")
        hits = [e for e in edges if e.get("source") == nid or e.get("target") == nid]
        return {"query": q, "edges": hits,
                "answer": [by_id[e["target"] if e["source"] == nid else e["source"]].get("label", "")
                           for e in hits if e["source"] in by_id and e["target"] in by_id]}
    if kind == "by_relation":
        rel = q.get("relation")
        hits = [e for e in edges if e.get("relation") == rel]
        return {"query": q, "edges": hits,
                "answer": [f"{by_id.get(e['source'], {}).get('label', e['source'])}"
                           f" -{rel}-> {by_id.get(e['target'], {}).get('label', e['target'])}"
                           for e in hits]}
    if kind == "between":
        s, t = q.get("source"), q.get("target")
        hits = [e for e in edges if e.get("source") == s and e.get("target") == t]
        return {"query": q, "edges": hits,
                "answer": [e.get("relation") for e in hits] or ["（无直接关系）"]}
    if kind == "path":
        s, t = q.get("source"), q.get("target")
        max_depth = int(q.get("depth", 3))
        adj = {}
        for e in edges:
            adj.setdefault(e["source"], []).append((e["target"], e))
            adj.setdefault(e["target"], []).append((e["source"], e))
        prev = {s: (None, None)}
        queue = [(s, 0)]
        while queue:
            cur, d = queue.pop(0)
            if cur == t or d >= max_depth:
                continue
            for nxt, e in adj.get(cur, []):
                if nxt not in prev:
                    prev[nxt] = (cur, e)
                    queue.append((nxt, d + 1))
        if t not in prev:
            return {"query": q, "edges": [], "answer": ["（%d 跳内无路径）" % max_depth]}
        chain, used = [t], []
        cur = t
        while prev[cur][0] is not None:
            p, e = prev[cur]
            used.append(e)
            chain.append(p)
            cur = p
        chain.reverse()
        used.reverse()
        names = [by_id.get(x, {}).get("label", x) for x in chain]
        return {"query": q, "edges": used, "answer": [" → ".join(map(str, names))]}
    return {"query": q, "edges": [], "answer": ["未知查询类型：" + str(kind)]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", required=True)
    ap.add_argument("--graph", required=True)
    ap.add_argument("--queries", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None)
    args = ap.parse_args()

    rep = load(args.report)
    g = load(args.graph)
    case = load(args.case) if args.case and os.path.isfile(args.case) else {}
    case_id = case.get("case_id") or "unknown"
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    nodes = g.get("nodes", [])
    edges = g.get("edges", [])
    by_id = {n["id"]: n for n in nodes}

    # --- JSON-LD
    doc = {"@context": CONTEXT,
           "@graph": [dict({"@id": "np:" + n["id"], "@type": n.get("type"),
                            "label": n.get("label")}, **({"np:aliases": n["aliases"]}
                                                         if n.get("aliases") else {}))
                      for n in nodes] +
                     [{"@id": "np:" + (e.get("id") or f"{e['source']}-{e['relation']}-{e['target']}"),
                       "@type": "np:Relation",
                       "source": "np:" + e["source"], "target": "np:" + e["target"],
                       "relation": e.get("relation"),
                       "evidence": {"page": (e.get("evidence") or {}).get("page"),
                                    "quote": (e.get("evidence") or {}).get("quote")}}
                      for e in edges]}
    with open(os.path.join(out, "graph.jsonld"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)

    # --- CSV
    with open(os.path.join(out, "nodes.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "label", "type", "aliases"])
        for n in nodes:
            w.writerow([n["id"], n.get("label"), n.get("type"),
                        ";".join(n.get("aliases", []) or [])])

    with open(os.path.join(out, "edges.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "source", "relation", "target", "page", "quote"])
        for e in edges:
            ev = e.get("evidence") or {}
            w.writerow([e.get("id", ""), e.get("source"), e.get("relation"),
                        e.get("target"), ev.get("page"), ev.get("quote")])

    # --- Graphviz
    dot = ["digraph G {", '  rankdir=LR;', '  node [shape=box, style=rounded];']
    for n in nodes:
        dot.append(f'  "{n["id"]}" [label="{n.get("label","")}\\n({n.get("type","")})"];')
    for e in edges:
        dot.append(f'  "{e["source"]}" -> "{e["target"]}" [label="{e.get("relation","")}"];')
    dot.append("}")
    with open(os.path.join(out, "graph.dot"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(dot) + "\n")

    # --- queries
    qs = []
    if args.queries and os.path.isfile(args.queries):
        qs = load(args.queries)
        qs = qs if isinstance(qs, list) else qs.get("queries", [])
    results = [run_query(q, by_id, edges) for q in qs]

    md = ["# 图谱查询", ""]
    for r in results:
        q = r["query"]
        md.append(f"## {q.get('id', '?')} · {q.get('kind')} {q.get('node') or q.get('relation') or ''}")
        md.append("")
        md.append("答案：" + ("; ".join(map(str, r["answer"])) or "（空）"))
        if r["edges"]:
            md.append("")
            md.append("| 边 | 关系 | 证据 |")
            md.append("|-|-|-|")
            for e in r["edges"]:
                ev = e.get("evidence") or {}
                md.append(f"| {e['source']} → {e['target']} | {e.get('relation')} | "
                          f"p.{ev.get('page')} “{(ev.get('quote') or '')[:80]}” |")
        md.append("")
    with open(os.path.join(out, "queries.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    # --- report
    issues = rep.get("issues", [])
    rm = ["# 图谱质量报告", ""]
    rm.append(f"- 节点 {rep.get('nodes')}，边 {rep.get('edges')}，问题 {rep.get('counts')}")
    rm.append(f"- 结论：{'通过' if rep.get('ok') else '未通过'}")
    rm.append("")
    if issues:
        rm.append("| 级别 | 类别 | 对象 | 说明 |")
        rm.append("|-|-|-|-|")
        for i in issues:
            rm.append(f"| {i['severity']} | {i['code']} | {i.get('ref') or ''} | {i['detail']} |")
    else:
        rm.append("无问题。")
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(rm) + "\n")

    status = "success" if rep.get("ok") else "partial"
    if not nodes:
        status = "failed"

    uncertainty = []
    for i in issues:
        if i["severity"] == "error":
            uncertainty.append(f"{i['code']}: {i['detail']}")

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "task": "文献知识图谱（实体关系 + 证据绑定 + 查询）",
        "meta": rep.get("meta", {}),
        "stats": {
            "nodes": rep.get("nodes"),
            "edges": rep.get("edges"),
            "relations": len({e.get("relation") for e in edges}),
            "queries": len(results),
        },
        "counts": rep.get("counts", {}),
        "artifacts": ["graph.jsonld", "nodes.csv", "edges.csv", "graph.dot", "queries.md"],
        "uncertainty": uncertainty,
    }
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("# 变更记录\n\n")
        fh.write(f"- 生成时间：{result['generated_at']}\n")
        fh.write(f"- 节点 {rep.get('nodes')}，边 {rep.get('edges')}，查询 {len(results)}\n")
        fh.write(f"- 结论：{status}，{rep.get('counts', {})}\n\n")
        fh.write("## 需人工确认\n\n")
        if not uncertainty:
            fh.write("- 无\n")
        for u in uncertainty:
            fh.write(f"- {u}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if status == "failed":
        sys.exit(2)


if __name__ == "__main__":
    main()
