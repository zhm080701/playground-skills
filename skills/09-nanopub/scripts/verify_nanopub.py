#!/usr/bin/env python3
"""Step 1: validate atomic assertions against the paper they came from.

A nanopublication is only worth publishing if the assertion is (a) atomic enough to be
true or false on its own, (b) linked to the minimal evidence that supports it, and
(c) no stronger than that evidence.  The last one is the subtle failure: turning
"may indicate" into "indicates" produces a clean, quotable, wrong fact.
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

NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(%|[a-zA-Zµμ°]{1,6})?(?![\w.])")
MARKER_RE = re.compile(r"\[\[p\.?(\d+)\]\]", re.I)

HEDGES = ["may", "might", "could", "can", "would", "should", "suggest", "suggests",
          "suggested", "indicate", "indicates", "indicated", "appear", "appears",
          "seem", "seems", "likely", "probably", "possibly", "plausible", "arguably",
          "potential", "potentially", "approximately", "roughly", "about",
          "consistent with", "associated with", "we believe", "presumably",
          "tends to", "tend to", "conjecture", "conjectured", "conjectures",
          "speculate", "speculates", "speculated", "in our view", "in our opinion",
          "it is plausible", "it seems", "it appears", "we argue", "we expect",
          "expected to", "believed to", "remains open", "remains unclear"]

# clauses that quietly add a second claim to what is supposed to be one assertion
CLAUSE_MARKERS = [" which ", " while ", " whereas ", " although ", " but ",
                  " thereby ", " so that ", " and thus ", " and therefore "]
UNIVERSAL = ["all", "every", "always", "any", "所有", "全部", "任何", "总是", "必然", "均"]
EXISTENTIAL = ["some", "certain", "several", "many", "某些", "一些", "部分", "若干"]

REQUIRED = {
    "assertion": ["subject", "predicate", "object", "text"],
    "evidence": ["page", "quote", "kind"],
    "provenance": ["section"],
    "pubinfo": ["paper_title", "authors", "year", "source_id"],
}


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def hits(text, words):
    low = " " + (text or "").lower() + " "
    return [w for w in words if re.search(r"\b" + re.escape(w) + r"\b", low)]


def numbers(text):
    # every digit counts here: "3 times larger" is a fabricated quantity even though
    # it is a single digit
    return {t for t, _u in NUM_RE.findall(text or "")}


def load_pages(structure=None, text=None):
    pages = {}
    if structure and os.path.isfile(structure):
        data = json.load(open(structure, encoding="utf-8"))
        for el in data.get("elements", []):
            pages.setdefault(int(el["page"]), []).append(el.get("text", ""))
        return {p: norm(" ".join(v)) for p, v in pages.items()}

    raw = open(text, encoding="utf-8", errors="replace").read()
    parts = MARKER_RE.split(raw)
    for i in range(1, len(parts) - 1, 2):
        try:
            pages.setdefault(int(parts[i]), []).append(parts[i + 1])
        except ValueError:
            continue
    return {p: norm(" ".join(v)) for p, v in pages.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--nanopubs", required=True)
    ap.add_argument("--structure", default=None)
    ap.add_argument("--text", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if not args.structure and not args.text:
        raise SystemExit("need --structure or --text")
    pages = load_pages(args.structure, args.text)

    raw = json.load(open(args.nanopubs, encoding="utf-8"))
    items = raw if isinstance(raw, list) else raw.get("nanopubs", [])

    issues, rows = [], []
    seen = {}

    for np in items:
        nid = np.get("id", "?")
        a = np.get("assertion") or {}
        ev = np.get("evidence") or {}
        pv = np.get("provenance") or {}
        pi = np.get("pubinfo") or {}
        text = a.get("text", "")

        missing = []
        for block, fields in REQUIRED.items():
            src = {"assertion": a, "evidence": ev, "provenance": pv, "pubinfo": pi}[block]
            for f in fields:
                if not src.get(f):
                    missing.append(block + "." + f)
        if missing:
            issues.append({"np": nid, "code": "schema_incomplete",
                           "detail": "缺少字段：" + ", ".join(missing)})

        page, quote = ev.get("page"), ev.get("quote", "")
        if page and quote:
            q = norm(quote)
            if q not in pages.get(int(page), ""):
                else_where = [p for p, t in pages.items() if q in t]
                issues.append({"np": nid, "code": "evidence_not_on_page",
                               "detail": "证据不在第 %s 页%s" % (
                                   page, ("；实际在第 %s 页" % else_where[:3]) if else_where else "")})
            bad = numbers(text) - numbers(quote)
            if bad:
                issues.append({"np": nid, "code": "number_not_in_evidence",
                               "detail": "断言含证据中没有的数值：" + str(sorted(bad)[:5])})

            hedge_ev = hits(quote, HEDGES)
            hedge_as = hits(text, HEDGES)
            if hedge_ev and not hedge_as:
                issues.append({"np": nid, "code": "hedge_escalation",
                               "detail": "证据含限定词 %s，断言写成确定表述" % hedge_ev[:4]})

            uni_as = hits(text, UNIVERSAL)
            uni_ev = hits(quote, UNIVERSAL)
            if uni_as and not uni_ev:
                issues.append({"np": nid, "code": "overgeneralized",
                               "detail": "断言用了全称词 %s，证据中没有" % uni_as[:4]})
            exi_ev = hits(quote, EXISTENTIAL)
            if uni_as and exi_ev and not uni_ev:
                issues.append({"np": nid, "code": "quantifier_strengthened",
                               "detail": "证据是存在量词 %s，断言改成全称 %s" % (exi_ev[:2], uni_as[:2])})

        clauses = len(re.findall(r",\s*and\s+|；|;\s", text))
        subordinate = any(m in (" " + text.lower() + " ") for m in CLAUSE_MARKERS)
        if (clauses >= 1 or subordinate) and len(text) > 40:
            reason = "并列/多子句" if clauses >= 1 else "含从句（which/while/but 等）"
            issues.append({"np": nid, "code": "not_atomic",
                           "detail": "断言" + reason + "，建议拆成多条"})

        key = norm(text)
        if key and key in seen:
            issues.append({"np": nid, "code": "duplicate_assertion",
                           "detail": "与 " + seen[key] + " 重复"})
        seen.setdefault(key, nid)

        rows.append({
            "id": nid, "subject": a.get("subject", ""), "predicate": a.get("predicate", ""),
            "object": a.get("object", ""), "page": page, "kind": ev.get("kind"),
            "text": text, "quote": quote,
        })

    errors = [i for i in issues if i["code"] in
              ("schema_incomplete", "evidence_not_on_page", "number_not_in_evidence",
               "hedge_escalation", "overgeneralized", "quantifier_strengthened")]
    report = {
        "ok": not errors,
        "nanopubs": len(items),
        "counts": dict(Counter(i["code"] for i in issues)),
        "issues": issues,
        "rows": rows,
        "pubinfo": (items[0].get("pubinfo") if items else {}) or {},
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(json.dumps({k: report[k] for k in ("ok", "nanopubs", "counts")},
                     ensure_ascii=False, indent=2))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
