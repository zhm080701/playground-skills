#!/usr/bin/env python3
"""Step 2: propose glossary candidates from the source blocks.

It only proposes. Frequency and shape get a term onto the shortlist; whether it is
a *term* and what it should be called in Chinese is the translator's decision, and
that decision is what gets locked in glossary.json and enforced from then on.

Why bother: an agent translating 60 paragraphs one at a time drifts — "gauge field"
becomes 规范场 in §2 and 规范域 in §4. A locked table checked by verify.py turns
drift into a reported violation instead of a quiet quality loss.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,7}\b")
CAPS_RE = re.compile(r"\b([A-Z][a-z]{2,}(?:\s+(?:of|the|and)?\s*[A-Z][a-z]{2,}){0,3})\b")
HYPHEN_RE = re.compile(r"\b([a-z]{3,}(?:-[a-z]{3,}){1,2})\b")
GREEK_RE = re.compile(r"[α-ωΑ-Ω][\w_]*")
STOP = {
    "The", "This", "That", "These", "Those", "We", "It", "In", "For", "As", "On",
    "At", "By", "With", "From", "Here", "There", "However", "Therefore", "Thus",
    "Figure", "Table", "Section", "Appendix", "References", "Abstract",
    "Introduction", "Conclusion", "Conclusions", "Discussion",
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--blocks", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--top", type=int, default=60)
    args = ap.parse_args()

    with open(args.blocks, encoding="utf-8") as fh:
        data = json.load(fh)

    freq = Counter()
    first_page = {}
    for b in data["blocks"]:
        if b["kind"] == "reference":
            continue
        text = b["text"]
        for m in ACRONYM_RE.finditer(text):
            t = m.group(0)
            if len(t) >= 2:
                freq[t] += 1
                first_page.setdefault(t, b["page"])
        for m in CAPS_RE.finditer(text):
            t = re.sub(r"\s+", " ", m.group(1)).strip()
            if t.split()[0] in STOP or len(t) < 4:
                continue
            freq[t] += 1
            first_page.setdefault(t, b["page"])
        for m in HYPHEN_RE.finditer(text):
            t = m.group(1)
            freq[t] += 1
            first_page.setdefault(t, b["page"])
        for m in GREEK_RE.finditer(text):
            t = m.group(0)
            if len(t) > 1:
                freq[t] += 1
                first_page.setdefault(t, b["page"])

    ranked = [t for t, c in freq.most_common(args.top * 3) if c >= 2][: args.top]

    terms = [{
        "src": t,
        "zh": "",
        "note": "",
        "first_page": first_page.get(t, ""),
        "count": freq[t],
    } for t in ranked]

    payload = {
        "case_id": data.get("case_id", "unknown"),
        "note": "候选术语，需人工/模型确认译名后把 scope 置为 locked 才参与强制校验",
        "terms": terms,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    print(json.dumps({
        "out": args.out,
        "candidates": len(terms),
        "top10": [(t["src"], t["count"]) for t in terms[:10]],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
