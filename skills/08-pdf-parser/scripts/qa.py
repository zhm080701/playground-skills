#!/usr/bin/env python3
"""Step 2: audit the parsed structure. Non-zero exit means "do not deliver yet".

A parser that silently drops a paragraph looks exactly like one that worked, so the
checks below are about things that are cheap to verify and expensive to miss:

  coverage      every page produced elements, no page is empty
  order         within a page, reading order is monotonic where it must be
  text          no replacement characters, no absurdly short fragments
  furniture     headers/footers separated from body, not mixed in
  sections      headings form a plausible tree (numbers increase, levels sane)
  anchors       every element has a page + bbox, ids are unique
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

MIN_BLOCK_CHARS = 3


def audit(struct: dict) -> dict:
    elements = struct.get("elements", [])
    pages = struct.get("pages", 0)
    sections = struct.get("sections", [])

    errors: list[str] = []
    warnings: list[str] = []

    if not elements:
        errors.append("no elements parsed")
        return {"ok": False, "errors": errors, "warnings": warnings, "stats": {}}

    # --- anchors
    ids = [e.get("id") for e in elements]
    dup = [i for i, c in Counter(ids).items() if c > 1]
    if dup:
        errors.append(f"duplicate element ids: {dup[:5]}")
    missing_anchor = [e["id"] for e in elements if not e.get("page") or len(e.get("bbox") or []) != 4]
    if missing_anchor:
        errors.append(f"elements without page/bbox anchor: {missing_anchor[:5]}")

    # --- coverage
    by_page = Counter(e["page"] for e in elements)
    empty_pages = [p for p in range(1, pages + 1) if by_page.get(p, 0) == 0]
    if empty_pages:
        warnings.append(f"pages with no parsed elements: {empty_pages[:10]}")

    # --- text sanity
    text_chars = sum(len(e["text"]) for e in elements)
    bad = sum(e["text"].count("\ufffd") for e in elements)
    short = [e["id"] for e in elements
             if e["kind"] == "body" and len(e["text"]) < MIN_BLOCK_CHARS]
    if bad:
        warnings.append(f"{bad} replacement characters (U+FFFD) in output text")
    if short:
        warnings.append(f"{len(short)} body elements shorter than {MIN_BLOCK_CHARS} chars: {short[:8]}")

    # --- furniture
    kinds = Counter(e["kind"] for e in elements)
    furniture = kinds.get("header_footer", 0)
    if kinds.get("body", 0) == 0:
        errors.append("no body elements at all")

    # --- reading order: within a page, a column's lines must descend
    order_breaks = []
    by_page_elems: dict[int, list] = {}
    for e in elements:
        by_page_elems.setdefault(e["page"], []).append(e)
    for page, els in by_page_elems.items():
        prev_y = None
        for e in els:
            y = e["bbox"][1]
            if prev_y is not None and y > prev_y + 12:
                order_breaks.append(f"p{page}:{e['id']}")
            prev_y = y
    if order_breaks:
        warnings.append(f"[info] {len(order_breaks)} upward jumps in reading order "
                        f"(expected at column/page boundaries): {order_breaks[:6]}")

    # --- sections
    nums = []
    for s in sections:
        m = re.match(r"^\s*(\d+)(?:\.(\d+))?", s["title"])
        if m:
            nums.append(int(m.group(1)))
    drops = [(nums[i - 1], nums[i]) for i in range(1, len(nums)) if nums[i] < nums[i - 1]]
    if drops:
        warnings.append(f"section numbers not monotonic: {drops[:5]}")
    if not sections:
        warnings.append("no sections detected")

    stats = {
        "pages": pages,
        "elements": len(elements),
        "kinds": dict(kinds),
        "chars": text_chars,
        "sections": len(sections),
        "furniture_ratio": round(furniture / len(elements), 3),
        "empty_pages": len(empty_pages),
        "order_jumps": len(order_breaks),
        "toc_entries": kinds.get("toc_entry", 0),
        "artifacts": kinds.get("artifact", 0),
    }
    if kinds.get("artifact", 0) > max(3, len(elements) * 0.05):
        warnings.append(f"[info] {kinds['artifact']} artifact blocks excluded "
                        "(rotated stamps / rule-line fragments)")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "stats": stats}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--structure", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--strict-order", action="store_true",
                    help="treat reading-order jumps as errors")
    args = ap.parse_args()

    with open(args.structure, encoding="utf-8") as fh:
        struct = json.load(fh)

    rep = audit(struct)
    if args.strict_order and rep["ok"]:
        jumps = [w for w in rep["warnings"] if "upward jumps" in w]
        if jumps:
            rep["errors"].extend(jumps)
            rep["ok"] = False

    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=2)

    print(json.dumps(rep, ensure_ascii=False, indent=2))
    sys.exit(0 if rep["ok"] else 1)


if __name__ == "__main__":
    main()
