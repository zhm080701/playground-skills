#!/usr/bin/env python3
"""Step 1: verify that every note card is anchored to something that exists.

A note card is only useful if it can be sent back to the page it came from.  So each
card must carry a page and a verbatim quote, the quote must actually occur on that
page, and any number the card asserts must occur inside that quote -- a note may not
introduce a figure the source does not state at that spot.

Accepts either a parser structure.json (elements with page + text) or plain text with
[[p.N]] page markers.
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
REQUIRED_FIELDS = ["question", "data", "method", "findings", "limitations"]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


LIGATURES = {"\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff", "\ufb03": "ffi",
             "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st"}
DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"


def loose(s: str) -> str:
    """Normalisation for *matching only*, never for display.

    A verbatim quote from a PDF rarely survives a strict comparison: the PDF wraps
    "super-" / "conformal" across lines, sets fi as the ligature "ﬁ", and uses an
    en-dash where the author typed a hyphen.  None of that changes the sentence, so
    matching should not be defeated by it.  The original text is still what gets
    stored and shown.
    """
    t = s or ""
    for lig, rep in LIGATURES.items():
        t = t.replace(lig, rep)
    for dash in DASHES:
        t = t.replace(dash, "-")
    t = t.replace("\u00ad", "")          # soft hyphen
    t = re.sub(r"-\s*\n\s*", "", t)      # hyphen at a line break
    t = re.sub(r"-\s+", "", t)           # hyphen followed by whitespace (wrapped)
    t = t.replace("\u00a0", " ")
    t = re.sub(r"[\u201c\u201d\u201e\u201f\u00ab\u00bb]", '"', t)
    t = re.sub(r"[\u2018\u2019\u201a\u201b]", "'", t)
    return norm(t)


def sentences(text: str):
    return [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", text or "") if s.strip()]


def fuzzy_ratio(a: str, b: str) -> float:
    from difflib import SequenceMatcher
    return SequenceMatcher(None, a, b).ratio()


def load_pages(structure=None, text=None):
    """-> {page: normalized text}, and the full text."""
    pages = {}
    if structure and os.path.isfile(structure):
        data = json.load(open(structure, encoding="utf-8"))
        for el in data.get("elements", []):
            pages.setdefault(int(el["page"]), []).append(el.get("text", ""))
        pages = {p: norm(" ".join(v)) for p, v in pages.items()}
        return pages, norm(" ".join(pages.values()))

    raw = open(text, encoding="utf-8", errors="replace").read()
    parts = MARKER_RE.split(raw)
    # parts: [pre, page, body, page, body, ...]
    for i in range(1, len(parts) - 1, 2):
        try:
            p = int(parts[i])
        except ValueError:
            continue
        pages.setdefault(p, []).append(parts[i + 1])
    pages = {p: norm(" ".join(v)) for p, v in pages.items()}
    return pages, norm(" ".join(pages.values()))


def numbers(text: str):
    return {t for t, _u in NUM_RE.findall(text) if len(t) >= 2 or "." in t}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cards", required=True)
    ap.add_argument("--structure", default=None)
    ap.add_argument("--text", default=None)
    ap.add_argument("--fields", default=",".join(REQUIRED_FIELDS),
                    help="required card fields, comma separated")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    required = [f.strip() for f in args.fields.split(",") if f.strip()]

    if not args.structure and not args.text:
        raise SystemExit("need --structure or --text as the source")

    pages, all_text = load_pages(args.structure, args.text)
    raw = json.load(open(args.cards, encoding="utf-8"))
    cards = raw if isinstance(raw, list) else raw.get("cards", [])
    meta = {} if isinstance(raw, list) else raw.get("paper", {})

    issues, rows = [], []
    seen_text = {}

    for c in cards:
        cid = c.get("id", "?")
        field = c.get("field", "")
        text = c.get("text", "")
        anchor = c.get("anchor") or {}
        page = anchor.get("page")
        quote = anchor.get("quote", "")

        if not page or not quote:
            issues.append({"card": cid, "code": "missing_anchor",
                           "detail": "缺少页码或原文摘句"})
            rows.append({"id": cid, "field": field, "page": page or "",
                         "status": "unanchored", "text": text, "quote": quote})
            continue

        page_text = pages.get(int(page), "")
        match = "none"
        matched = ""
        q_strict, q_loose = norm(quote), loose(quote)

        if q_strict and q_strict in page_text:
            match = "exact"
        elif q_loose and q_loose in loose(page_text):
            match = "loose"      # hyphenation / ligature / dash differences only
        elif len(q_loose) >= 25:
            # last resort: the quote may differ by a couple of characters (OCR noise,
            # a dropped glyph).  Accept it but say so -- never silently.
            best, best_sent = 0.0, ""
            for sent in sentences(page_text):
                r = fuzzy_ratio(q_loose, loose(sent))
                if r > best:
                    best, best_sent = r, sent
            if best >= 0.90:
                match, matched = "fuzzy", best_sent

        if match == "none":
            hit_pages = [p for p, t in pages.items() if q_loose and q_loose in loose(t)]
            detail = ("摘句不在第 %s 页" % page) + \
                     (("；实际在第 %s 页" % hit_pages[:3]) if hit_pages else "；全文中也找不到")
            issues.append({"card": cid, "code": "quote_not_found", "detail": detail})
            rows.append({"id": cid, "field": field, "page": page, "match": "none",
                         "status": "misplaced", "text": text, "quote": quote})
            continue

        if match == "fuzzy":
            issues.append({"card": cid, "code": "fuzzy_match",
                           "detail": "摘句与原文近似匹配（可能有个别字符差异）"})

        bad_nums = numbers(text) - numbers(quote)
        if bad_nums:
            issues.append({"card": cid, "code": "unsupported_number",
                           "detail": "卡片文本含摘句中没有的数值：" + str(sorted(bad_nums)[:5])})

        key = norm(text)
        if key and key in seen_text:
            issues.append({"card": cid, "code": "duplicate_card",
                           "detail": "与 " + seen_text[key] + " 内容重复"})
        seen_text.setdefault(key, cid)

        rows.append({"id": cid, "field": field, "page": page, "match": match,
                     "status": "ok", "matched_text": matched,
                     "text": text, "quote": quote})

    present = Counter(r["field"] for r in rows)
    missing_fields = [f for f in required if present.get(f, 0) == 0]
    if missing_fields:
        issues.append({"card": "-", "code": "field_gap",
                       "detail": "缺少字段卡片：" + str(missing_fields)})

    errors = [i for i in issues if i["code"] in
              ("missing_anchor", "quote_not_found", "unsupported_number", "field_gap")]
    report = {
        "ok": not errors,
        "paper": meta,
        "cards": len(cards),
        "anchored": sum(1 for r in rows if r["status"] == "ok"),
        "counts": dict(Counter(i["code"] for i in issues)),
        "fields": dict(present),
        "missing_fields": missing_fields,
        "issues": issues,
        "rows": rows,
        "source_pages": len(pages),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(json.dumps({k: report[k] for k in ("ok", "cards", "anchored", "counts",
                                             "missing_fields")},
                     ensure_ascii=False, indent=2))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
