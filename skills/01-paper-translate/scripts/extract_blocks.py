#!/usr/bin/env python3
"""Step 1: split a paper PDF into numbered source blocks with page anchors.

Translation needs a unit smaller than "the paper" and larger than "a sentence":
a paragraph.  Each block gets a stable id (`p3b02`) so the translation file, the
bilingual output and the QA report all refer to the same thing.

Extractor chain: pdftotext (poppler) -> pypdfium2 -> pypdf.  The first one that
returns text wins and is recorded, so a reviewer can reproduce the same blocks.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CAPTION_RE = re.compile(
    r"^\s*(?:(?:Fig(?:ure)?\.?)|(?:Table)|(?:TABLE)|(?:FIG\.?)|图|表)\s*(?:[A-Z]?\d+|[IVX]+)[.:：\s]",
)
HEADING_NUM_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+\S")
KNOWN_HEADINGS = {
    "abstract", "introduction", "related work", "background", "method", "methods",
    "methodology", "experiments", "experimental setup", "results", "discussion",
    "conclusion", "conclusions", "references", "appendix", "acknowledgments",
    "摘要", "引言", "前言", "相关工作", "方法", "实验", "结果", "讨论", "结论",
    "参考文献", "附录", "致谢",
}
SENT_END = tuple(".!?。！？；;:：")


def run(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        return p.returncode, p.stdout
    except Exception:
        return 1, ""


def extract_pdftotext(pdf):
    if not shutil.which("pdftotext"):
        return None
    rc, out = run(["pdftotext", "-layout", "-enc", "UTF-8", pdf, "-"])
    return out.split("\f") if rc == 0 and out.strip() else None


def extract_pypdfium2(pdf):
    try:
        import pypdfium2 as pdfium
    except Exception:
        return None
    try:
        doc = pdfium.PdfDocument(pdf)
        pages = []
        for page in doc:
            tp = page.get_textpage()
            pages.append(tp.get_text_bounded() or "")
            tp.close()
            page.close()
        doc.close()
        return pages if any(p.strip() for p in pages) else None
    except Exception:
        return None


def extract_pypdf(pdf):
    try:
        from pypdf import PdfReader
    except Exception:
        try:
            from PyPDF2 import PdfReader
        except Exception:
            return None
    try:
        pages = [(p.extract_text() or "") for p in PdfReader(pdf).pages]
        return pages if any(p.strip() for p in pages) else None
    except Exception:
        return None


def extract(pdf):
    warnings = []
    for name, fn in (("pdftotext", extract_pdftotext),
                     ("pypdfium2", extract_pypdfium2),
                     ("pypdf", extract_pypdf)):
        pages = fn(pdf)
        if pages:
            return name, pages, warnings
        warnings.append(f"extractor {name} unavailable or returned no text")
    raise SystemExit("no working PDF text extractor (install poppler-utils or pypdfium2)")


def classify(text: str, in_refs: bool) -> str:
    s = text.strip()
    if in_refs:
        return "reference"
    if CAPTION_RE.match(s):
        return "caption"
    if len(s) <= 90:
        if s.rstrip(".:： ").lower() in KNOWN_HEADINGS:
            return "heading"
        if HEADING_NUM_RE.match(s) and len(s.split()) <= 12:
            return "heading"
    return "body"


def split_blocks(page_text: str):
    text = page_text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = []
    for chunk in re.split(r"\n\s*\n", text):
        lines = [ln.strip() for ln in chunk.split("\n") if ln.strip()]
        if not lines:
            continue
        merged = []
        for ln in lines:
            continues = False
            if merged:
                prev = merged[-1]
                continues = ((not prev.endswith(SENT_END) and len(prev) > 25)
                             or ln[:1].islower()) and not CAPTION_RE.match(ln)
            if continues:
                merged[-1] = merged[-1] + " " + ln
            else:
                merged.append(ln)
        blocks.extend(merged)
    return blocks


def build(pdf: str) -> dict:
    extractor, pages, warnings = extract(pdf)
    blocks = []
    in_refs = False
    chars = 0
    for pno, page_text in enumerate(pages, start=1):
        for text in split_blocks(page_text):
            chars += len(text)
            if re.match(r"^\s*(references|参考文献)\s*$", text.strip(), re.I):
                in_refs = True
            kind = classify(text, in_refs)
            n = len([b for b in blocks if b["page"] == pno]) + 1
            blocks.append({
                "block_id": f"p{pno}b{n:02d}",
                "page": pno,
                "kind": kind,
                "order": len(blocks) + 1,
                "chars": len(text),
                "text": text.strip(),
            })

    if chars < 200:
        warnings.append("scanned_no_text_layer: fewer than 200 characters extracted; "
                        "OCR is required before translating")

    return {
        "source": os.path.abspath(pdf),
        "extractor": extractor,
        "page_count": len(pages),
        "char_count": chars,
        "block_count": len(blocks),
        "warnings": warnings,
        "blocks": blocks,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--emit-brief", metavar="FILE",
                    help="compact digest (id + first 200 chars) for planning")
    args = ap.parse_args()

    if not os.path.isfile(args.pdf):
        raise SystemExit(f"pdf not found: {args.pdf}")

    data = build(args.pdf)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)

    if args.emit_brief:
        with open(args.emit_brief, "w", encoding="utf-8") as fh:
            for b in data["blocks"]:
                if b["kind"] == "reference":
                    continue
                t = b["text"] if len(b["text"]) <= 200 else b["text"][:200] + " …"
                fh.write(f"[{b['block_id']} p{b['page']} {b['kind']}] {t}\n")

    print(json.dumps({
        "out": os.path.abspath(args.out),
        "extractor": data["extractor"],
        "pages": data["page_count"],
        "blocks": data["block_count"],
        "chars": data["char_count"],
        "warnings": data["warnings"],
    }, ensure_ascii=False, indent=2))

    if data["char_count"] < 200:
        sys.exit(3)


if __name__ == "__main__":
    main()
