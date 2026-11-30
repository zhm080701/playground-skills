#!/usr/bin/env python3
"""Step 1: validate a paper-derived knowledge graph against its sources.

A graph's failure mode is different from a document's: one fabricated edge silently
connects two real entities, and every downstream query over that graph returns a
wrong answer with a straight face.

So edges are checked harder than nodes: type must be in the vocabulary, endpoints must
exist, and every edge must carry a page plus a verbatim quote that really occurs there.
Nodes whose labels collapse to the same string are reported, because that is either an
alias to merge or two different things -- the tool must not decide which.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

MARKER_RE = re.compile(r"\[\[p\.?(\d+)\]\]", re.I)

DEFAULT_VOCAB = {
    "node_types": ["Researcher", "Theory", "Geometry", "Method", "Task",
                   "Metric", "Result", "Dataset", "Concept"],
    "relation_types": ["uses", "proposes", "supports", "contradicts", "compares_with",
                       "outperforms", "part_of", "derived_from", "consistent_with",
                       "applies_to", "measures"],
}


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def key(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", (s or "").lower())


def acronym(label: str) -> str:
    """Initials of the substantial words: "super-Yang-Mills" -> SYM.

    Single letters are skipped so that "N=4 U(N) super-Yang-Mills" does not become
    NUSYM; math symbols are dropped for the same reason.
    """
    words = re.split(r"[\s\-_/]+", label or "")
    letters = [w[0].upper() for w in words if len(w) >= 3 and w[0].isalpha()]
    return "".join(letters)


def is_acronym_token(label: str) -> bool:
    t = (label or "").strip()
    return 2 <= len(t) <= 6 and t.isupper() and t.isalpha()


def suggest_type(bad: str, known: list) -> str:
    from difflib import get_close_matches
    hits = get_close_matches(bad or "", known, n=1, cutoff=0.6)
    return hits[0] if hits else ""


def load_pages(structure=None, text=None):
    pages = {}
    if structure and os.path.isfile(structure):
        data = json.load(open(structure, encoding="utf-8"))
        for el in data.get("elements", []):
            pages.setdefault(int(el["page"]), []).append(el.get("text", ""))
        return {p: norm(" ".join(v)).lower() for p, v in pages.items()}
    raw = open(text, encoding="utf-8", errors="replace").read()
    parts = MARKER_RE.split(raw)
    for i in range(1, len(parts) - 1, 2):
        try:
            pages.setdefault(int(parts[i]), []).append(parts[i + 1])
        except ValueError:
            continue
    return {p: norm(" ".join(v)).lower() for p, v in pages.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--graph", required=True)
    ap.add_argument("--structure", default=None)
    ap.add_argument("--text", default=None)
    ap.add_argument("--vocab", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if not args.structure and not args.text:
        raise SystemExit("need --structure or --text")
    pages = load_pages(args.structure, args.text)

    vocab = dict(DEFAULT_VOCAB)
    if args.vocab and os.path.isfile(args.vocab):
        vocab.update(json.load(open(args.vocab, encoding="utf-8")))

    g = json.load(open(args.graph, encoding="utf-8"))
    nodes = g.get("nodes", [])
    edges = g.get("edges", [])
    by_id = {n["id"]: n for n in nodes}

    issues = []
    def add(code, detail, ref=None, sev="error"):
        issues.append({"severity": sev, "code": code, "ref": ref, "detail": detail})

    # --- nodes
    seen_ids = set()
    for n in nodes:
        nid = n.get("id")
        if nid in seen_ids:
            add("duplicate_node_id", "节点 id 重复", nid)
        seen_ids.add(nid)
        if n.get("type") not in vocab["node_types"]:
            hint = suggest_type(n.get("type", ""), vocab["node_types"])
            add("invalid_node_type",
                f"类型 '{n.get('type')}' 不在词表中" + (f"（可能是 '{hint}'）" if hint else ""),
                nid)
        if not n.get("label"):
            add("node_without_label", "节点缺 label", nid)

    # --- aliases: same normalised label, different ids
    by_key = defaultdict(list)
    for n in nodes:
        by_key[key(n.get("label", ""))].append(n.get("id"))
    for k, ids in by_key.items():
        if len(ids) > 1:
            add("possible_alias_split",
                "标签归一后相同但节点不同：" + ", ".join(map(str, ids)),
                None, "warning")

    # acronym vs expansion: "SYM" and "super-Yang-Mills" are probably one entity.
    # Reported, never merged -- same policy as the plain alias check.
    by_acronym = defaultdict(list)
    for n in nodes:
        a = acronym(n.get("label", ""))
        if len(a) >= 2:
            by_acronym[a].append(n.get("id"))
    for n in nodes:
        lab = (n.get("label") or "").strip()
        if is_acronym_token(lab):
            others = [i for i in by_acronym.get(lab, []) if i != n.get("id")]
            if others:
                add("possible_acronym_match",
                    "'%s' 可能是 %s 的缩写（未合并，需人工确认）" % (lab, ", ".join(others)),
                    n.get("id"), "warning")

    # --- edges
    seen_triples = set()
    touched = set()
    for e in edges:
        eid = e.get("id") or f"{e.get('source')}->{e.get('target')}"
        s, t = e.get("source"), e.get("target")
        touched.update([s, t])
        if s not in by_id:
            add("dangling_edge", f"起点 {s} 不存在", eid)
        if t not in by_id:
            add("dangling_edge", f"终点 {t} 不存在", eid)
        if s and s == t:
            add("self_loop", "自环边", eid)
        if e.get("relation") not in vocab["relation_types"]:
            add("invalid_relation", f"关系类型 '{e.get('relation')}' 不在词表中", eid)

        triple = (s, e.get("relation"), t)
        if triple in seen_triples:
            add("duplicate_edge", "同一三元组重复出现", eid)
        seen_triples.add(triple)

        ev = e.get("evidence") or {}
        page, quote = ev.get("page"), ev.get("quote")
        if not page or not quote:
            add("edge_without_evidence", "边缺少页码或原文摘句", eid)
        else:
            q = norm(quote).lower()
            if q not in pages.get(int(page), ""):
                elsewhere = [p for p, tx in pages.items() if q in tx]
                add("evidence_not_on_page",
                    f"证据不在第 {page} 页" +
                    (f"；实际在第 {elsewhere[:3]} 页" if elsewhere else ""), eid)

    for n in nodes:
        if n.get("id") not in touched:
            add("orphan_node", "节点未连接任何边", n.get("id"), "warning")

    errors = [i for i in issues if i["severity"] == "error"]
    report = {
        "ok": not errors,
        "nodes": len(nodes),
        "edges": len(edges),
        "counts": dict(Counter(i["code"] for i in issues)),
        "issues": issues,
        "meta": g.get("meta", {}),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(json.dumps({k: report[k] for k in ("ok", "nodes", "edges", "counts")},
                     ensure_ascii=False, indent=2))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
