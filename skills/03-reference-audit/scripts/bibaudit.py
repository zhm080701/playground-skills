#!/usr/bin/env python3
"""Step 1: parse .bib + .tex and audit the reference set.

Reference management fails in ways that are invisible in a compiled PDF: an entry
that nothing cites, one key cited twice with different metadata, a year typed as "82"
that renders silently as (82).  The PDF looks fine; the bibliography is wrong.

Checks are deliberately conservative -- each one is a fact about the files, not a
style opinion.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ENTRY_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s}]+)\s*,", re.I)
CITE_RE = re.compile(r"\\[cC]ite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}")
BIBLIO_RE = re.compile(r"\\bibliography\{([^}]*)\}|\\addbibresource(?:\[[^\]]*\])?\{([^}]*)\}")

REQUIRED = {
    "article": ["author", "title", "journal", "year"],
    "book": ["author", "title", "publisher", "year"],
    "inproceedings": ["author", "title", "booktitle", "year"],
    "phdthesis": ["author", "title", "school", "year"],
    "misc": ["title"],
}
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
ARXIV_RE = re.compile(r"^(?:arXiv:)?(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})$", re.I)


def resolve_value(raw: str, macros: dict) -> str:
    """Resolve @string macros and `#` concatenation ("prl # \" 71\"").

    Without this, `journal = prl` stays the literal "prl" and every rendered
    reference reads "prl, 71, (2020)" instead of the journal's name.
    """
    if not raw:
        return ""
    parts = []
    for chunk in raw.split("#"):
        p = chunk.strip()
        if len(p) >= 2 and ((p[0] == "{" and p[-1] == "}") or
                            (p[0] == '"' and p[-1] == '"')):
            parts.append(p[1:-1])
        elif re.fullmatch(r"[A-Za-z][\w-]*", p or ""):
            parts.append(macros.get(p.lower(), p))
        else:
            parts.append(p.strip('{}"'))
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def first_surname(entry) -> str:
    a = (entry.get("fields", {}).get("author") or "").strip()
    if not a:
        return ""
    first = re.split(r"\s+and\s+", a)[0].strip()
    if "," in first:
        return first.split(",")[0].strip().lower()
    parts = first.split()
    return parts[-1].lower() if parts else ""


def parse_fields(body: str, macros: dict | None = None):
    """Tolerant field parser: handles {..} with nesting, "..", and bare values."""
    macros = macros or {}
    fields = {}
    i, n = 0, len(body)
    while i < n:
        m = re.match(r"\s*([A-Za-z][\w-]*)\s*=", body[i:])
        if not m:
            i += 1
            continue
        name = m.group(1).lower()
        i += m.end()
        while i < n and body[i].isspace():
            i += 1
        if i >= n:
            break
        if body[i] == "{":
            depth, j = 0, i
            while j < n:
                if body[j] == "{":
                    depth += 1
                elif body[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            value = body[i + 1:j]
            i = j + 1
        elif body[i] == '"':
            j = body.find('"', i + 1)
            j = n - 1 if j < 0 else j
            value = body[i + 1:j]
            i = j + 1
        else:
            m2 = re.match(r"[^,}]+", body[i:])
            value = (m2.group(0) if m2 else "").strip()
            i += m2.end() if m2 else 0
        fields[name] = resolve_value(value, macros)
    return fields


def parse_bib(text: str):
    macros = {}
    for m in re.finditer(r"@string\s*\{\s*([\w-]+)\s*=\s*([^}]*)\}", text, re.I):
        macros[m.group(1).lower()] = m.group(2).strip().strip('{}"')
    entries = []
    for m in ENTRY_RE.finditer(text):
        etype, key = m.group(1).lower(), m.group(2)
        if etype == "string":
            continue
        # walk from the entry's opening brace, not from the comma after the key:
        # starting at the comma closes the first field and truncates the body
        open_idx = text.index("{", m.start())
        depth, j = 0, open_idx
        while j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        body = text[open_idx + 1:j]
        entries.append({"type": etype, "key": key, "fields": parse_fields(body, macros)})
    return entries


def normalize_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def audit(entries, cited, tex_files):
    issues = []

    def add(sev, code, msg, key=None):
        issues.append({"severity": sev, "code": code, "key": key, "message": msg})

    by_key = {}
    for e in entries:
        if e["key"] in by_key:
            add("error", "duplicate_key", f"键 '{e['key']}' 定义多次", e["key"])
        by_key.setdefault(e["key"], e)

    # same work under two keys
    seen_doi, seen_title = {}, {}
    for e in entries:
        doi = (e["fields"].get("doi") or "").strip()
        if doi:
            if doi in seen_doi:
                add("error", "duplicate_entry", f"DOI {doi} 与 '{seen_doi[doi]}' 重复", e["key"])
            seen_doi.setdefault(doi, e["key"])
        t = normalize_title(e["fields"].get("title", ""))
        if t and len(t) > 12:
            prev = seen_title.get(t)
            if prev:
                prev_key, prev_author = prev
                author = first_surname(e)
                if author and prev_author and author != prev_author:
                    # same title, different first author: probably a different paper
                    # (or a wrongly attributed key), not a duplicate entry
                    add("warning", "possible_duplicate_title",
                        f"标题与 '{prev_key}' 相同，但第一作者不同"
                        f"（{prev_author} vs {author}）", e["key"])
                else:
                    add("error", "duplicate_entry",
                        f"标题与 '{prev_key}' 重复（同一第一作者）", e["key"])
            else:
                seen_title[t] = (e["key"], first_surname(e))

    for e in entries:
        f, k = e["fields"], e["key"]
        req = REQUIRED.get(e["type"], [])
        for field in req:
            if not f.get(field):
                add("error", "missing_field", f"{e['type']} 缺少必填字段 '{field}'", k)
        year = f.get("year", "")
        if year and not re.fullmatch(r"(?:19|20)\d{2}", year):
            add("error", "bad_year", f"年份 '{year}' 不是四位年份（会原样渲染）", k)
        doi = f.get("doi", "")
        if doi and not DOI_RE.match(doi):
            add("error", "bad_doi", f"DOI 格式不合法：{doi}", k)
        arx = f.get("eprint", "") or f.get("arxiv", "")
        if arx and not ARXIV_RE.match(arx):
            add("warning", "bad_arxiv", f"arXiv 号格式可疑：{arx}", k)
        pages = f.get("pages", "")
        m = re.fullmatch(r"(\d+)\s*[-–]+\s*(\d+)", pages)
        if m and int(m.group(1)) > int(m.group(2)):
            add("error", "pages_reversed", f"页码范围倒置：{pages}", k)

    for key in cited:
        if key not in by_key:
            add("error", "missing_entry", f"正文引用 '{key}' 但 .bib 中不存在", key)
    for e in entries:
        if cited and e["key"] not in cited:
            add("warning", "uncited_entry", f"条目 '{e['key']}' 未被正文引用", e["key"])

    # one finding per (code, key): a duplicated pair trips both DOI and title checks
    seen_pairs, deduped = set(), []
    for i in issues:
        pair = (i["code"], i.get("key"))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        deduped.append(i)
    return deduped


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True, help="main .tex")
    ap.add_argument("--out", required=True, help="graph.json")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    base = os.path.dirname(root)
    if not os.path.isfile(root):
        raise SystemExit(f"main tex not found: {root}")

    tex_files, cite_order = [], []
    for name in sorted(os.listdir(base)):
        if name.endswith((".tex", ".ltx")):
            try:
                tex_files.append((name, open(os.path.join(base, name),
                                             encoding="utf-8", errors="replace").read()))
            except OSError:
                pass
    for _, text in tex_files:
        for m in CITE_RE.finditer(text):
            for k in m.group(1).split(","):
                k = k.strip()
                if k and k not in cite_order:
                    cite_order.append(k)

    bibs = []
    for name in sorted(os.listdir(base)):
        if name.endswith(".bib"):
            try:
                bibs.append((name, open(os.path.join(base, name),
                                        encoding="utf-8", errors="replace").read()))
            except OSError:
                pass

    entries = []
    for name, text in bibs:
        for e in parse_bib(text):
            e["bib_file"] = name
            entries.append(e)

    issues = audit(entries, set(cite_order), tex_files)
    sev = Counter(i["severity"] for i in issues)

    graph = {
        "root": root,
        "bib_files": [n for n, _ in bibs],
        "tex_files": [n for n, _ in tex_files],
        "entries": entries,
        "cite_order": cite_order,
        "cited": len(cite_order),
        "issues": issues,
        "counts": dict(sev),
        "ok": sev.get("error", 0) == 0,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(graph, fh, ensure_ascii=False, indent=2)

    print(json.dumps({
        "entries": len(entries), "cited": len(cite_order),
        "counts": graph["counts"],
        "codes": dict(Counter(i["code"] for i in issues)),
        "ok": graph["ok"],
    }, ensure_ascii=False, indent=2))
    sys.exit(0 if graph["ok"] else 1)


if __name__ == "__main__":
    main()
