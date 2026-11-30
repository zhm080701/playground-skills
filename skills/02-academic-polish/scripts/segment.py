#!/usr/bin/env python3
"""Step 1: cut the manuscript into addressable sentence units.

Polish edits have to be auditable one sentence at a time, so every unit gets a stable
id (S001 ...).  Paragraph membership is kept because "the same term drifts between
paragraphs" is a whole-document property, not a sentence property.

Handles .tex, .md and plain text.  LaTeX is not parsed properly -- commands are kept
verbatim so that a rewrite cannot silently drop a \\cite or a \\ref.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z\u4e00-\u9fff(\[])")
# keep these intact so a sentence never ends inside a citation or an abbreviation
PROTECT = [
    # keep the abbreviation's text, only neutralise its dot so the splitter does not
    # treat "Fig. 3" as a sentence end
    (r"\b(?:e\.g|i\.e|et al|Fig|Figs|Eq|Eqs|Ref|Refs|Sec|Table|vs|approx)\.",
     lambda m: m.group(0)[:-1] + "\x01"),
    (r"\[[^\]]*\]", lambda m: m.group(0).replace(".", "\x01")),
    (r"\\[a-zA-Z]+\{[^}]*\}", lambda m: m.group(0).replace(".", "\x01")),
]


def protect(text: str) -> str:
    out = text
    for pat, repl in PROTECT:
        out = re.sub(pat, repl, out)
    return out


def restore(text: str) -> str:
    return text.replace("\x00", ".").replace("\x01", ".")


def split_units(text: str):
    units = []
    for p_idx, para in enumerate(re.split(r"\n\s*\n", text), start=1):
        para = para.strip()
        if not para:
            continue
        safe = protect(para)
        parts = SENT_SPLIT.split(safe)
        for part in parts:
            part = restore(part).strip()
            if part:
                units.append({"id": f"S{len(units) + 1:03d}", "paragraph": p_idx,
                              "text": part})
    return units


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if not os.path.isfile(args.source):
        raise SystemExit(f"source not found: {args.source}")
    text = open(args.source, encoding="utf-8", errors="replace").read()
    units = split_units(text)
    if not units:
        raise SystemExit("no text units found")

    payload = {"source": os.path.abspath(args.source),
               "kind": os.path.splitext(args.source)[1].lstrip("."),
               "units": len(units), "data": units}
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"out": args.out, "units": len(units),
                      "paragraphs": max(u["paragraph"] for u in units)},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
