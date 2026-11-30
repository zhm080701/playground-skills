#!/usr/bin/env python3
"""Step 1: extract a paper PDF into page-numbered, kind-tagged text blocks.

Design notes
------------
* Extractor chain: pdftotext (poppler) -> pypdfium2 -> pypdf.  The first one that
  yields text wins; the choice is recorded in the output so a later reviewer can
  reproduce the same blocks.
* Blocks keep the page they came from.  Every downstream claim is expected to
  cite `page` + `quote`, so page fidelity matters more than pretty paragraphs.
* Nothing here interprets the paper.  Classification is structural only
  (heading / caption / body / reference) from line shape and cue words.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

# --- cue patterns ------------------------------------------------------------

CAPTION_RE = re.compile(
    r"^\s*(?:(?:Fig(?:ure)?\.?)|(?:Table)|(?:TABLE)|(?:FIG\.?)|图|表)\s*"
    r"(?:[A-Z]?\d+|[IVX]+)[.:：\s]",
)
HEADING_NUM_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+\S")
KNOWN_HEADINGS = {
    "abstract", "introduction", "related work", "background", "method",
    "methods", "methodology", "experiments", "experimental setup", "results",
    "discussion", "conclusion", "conclusions", "references", "appendix",
    "摘要", "引言", "前言", "相关工作", "方法", "实验", "结果", "讨论",
    "结论", "参考文献", "附录",
}
SENT_END = tuple(".!?。！？；;:：")
REF_START_RE = re.compile(r"^\s*(\[\d+\]|\d+\.\s+[A-Z][a-z]+)")


def run(cmd: list[str]) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        return p.returncode, p.stdout, p.stderr
    except Exception as exc:  # missing binary, timeout, ...
        return 1, "", str(exc)


# --- extractors -------------------------------------------------------------

def extract_pdftotext(pdf: str) -> list[str] | None:
    if not shutil.which("pdftotext"):
        return None
    rc, out, err = run(["pdftotext", "-layout", "-enc", "UTF-8", pdf, "-"])
    if rc != 0 or not out.strip():
        return None
    return out.split("\f")  # form feed separates pages


def extract_pypdfium2(pdf: str) -> list[str] | None:
    try:
        import pypdfium2 as pdfium  # type: ignore
    except Exception:
        return None
    try:
        doc = pdfium.PdfDocument(pdf)
        pages = []
        for page in doc:
            textpage = page.get_textpage()
            pages.append(textpage.get_text_bounded() or "")
            textpage.close()
            page.close()
        doc.close()
        return pages if any(p.strip() for p in pages) else None
    except Exception:
        return None


def extract_pypdf(pdf: str) -> list[str] | None:
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except Exception:
            return None
    try:
        reader = PdfReader(pdf)
        pages = [(pg.extract_text() or "") for pg in reader.pages]
        return pages if any(p.strip() for p in pages) else None
    except Exception:
        return None


EXTRACTORS = [
    ("pdftotext", extract_pdftotext),
    ("pypdfium2", extract_pypdfium2),
    ("pypdf", extract_pypdf),
]


def extract(pdf: str) -> tuple[str, list[str], list[str]]:
    warnings: list[str] = []
    for name, fn in EXTRACTORS:
        pages = fn(pdf)
        if pages:
            return name, pages, warnings
        warnings.append(f"extractor {name} unavailable or returned no text")
    raise SystemExit(
        "no working PDF text extractor; install poppler-utils or pypdfium2\n"
        + "\n".join(warnings)
    )


# --- structure --------------------------------------------------------------

def classify(text: str, in_refs: bool) -> str:
    stripped = text.strip()
    if in_refs:
        return "reference"
    if CAPTION_RE.match(stripped):
        return "caption"
    if len(stripped) <= 90:
        low = stripped.rstrip(".:： ").lower()
        if low in KNOWN_HEADINGS:
            return "heading"
        if HEADING_NUM_RE.match(stripped) and len(stripped.split()) <= 12:
            return "heading"
    return "body"


def split_blocks(page_text: str) -> list[str]:
    """Paragraph-ish split that survives both blank-line and hard-wrapped PDFs."""
    text = page_text.replace("\r\n", "\n").replace("\r", "\n")
    raw_chunks = re.split(r"\n\s*\n", text)
    blocks: list[str] = []
    for chunk in raw_chunks:
        lines = [ln.strip() for ln in chunk.split("\n") if ln.strip()]
        if not lines:
            continue
        # Merge hard-wrapped lines.  A continuation is either a previous line that
        # did not end a sentence, or a line that starts lowercase (titles and
        # captions wrap mid-phrase without punctuation).  Caption lines never
        # absorb the next line: their own wrap is handled by the same rule later.
        merged: list[str] = []
        for ln in lines:
            continues = False
            if merged:
                prev = merged[-1]
                continues = (
                    (not prev.endswith(SENT_END) and len(prev) > 25)
                    or ln[:1].islower()
                ) and not CAPTION_RE.match(ln)
            if continues:
                merged[-1] = merged[-1] + " " + ln
            else:
                merged.append(ln)
        blocks.extend(merged)
    return blocks


def build(pdf: str) -> dict:
    extractor, pages, warnings = extract(pdf)
    blocks: list[dict] = []
    in_refs = False
    total_chars = 0
    for pno, page_text in enumerate(pages, start=1):
        for text in split_blocks(page_text):
            total_chars += len(text)
            if re.match(r"^\s*(references|参考文献)\s*$", text.strip(), re.I):
                in_refs = True
            kind = classify(text, in_refs)
            blocks.append({
                "block_id": f"p{pno}b{len([b for b in blocks if b['page'] == pno]) + 1}",
                "page": pno,
                "kind": kind,
                "text": text.strip(),
            })

    if total_chars < 200:
        warnings.append(
            "scanned_no_text_layer: fewer than 200 characters extracted; "
            "the PDF is probably an image scan and needs OCR before planning"
        )

    caption_count = sum(1 for b in blocks if b["kind"] == "caption")
    if caption_count == 0 and blocks:
        warnings.append("no_captions_found: figure/table captions were not detected")

    return {
        "source": os.path.abspath(pdf),
        "extractor": extractor,
        "page_count": len(pages),
        "char_count": total_chars,
        "caption_count": caption_count,
        "warnings": warnings,
        "blocks": blocks,
    }


def emit_brief(data: dict) -> str:
    """Compact digest: headings + captions + first sentence of each body block."""
    out: list[str] = []
    for b in data["blocks"]:
        if b["kind"] == "reference":
            continue
        text = b["text"]
        if b["kind"] == "body" and len(text) > 220:
            cut = text[:220].rsplit(" ", 1)[0]
            text = cut + " …"
        out.append(f"[p{b['page']} {b['kind']}] {text}")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--emit-brief", metavar="FILE",
                    help="also write a compact digest for planning")
    args = ap.parse_args()

    if not os.path.isfile(args.pdf):
        raise SystemExit(f"pdf not found: {args.pdf}")

    data = build(args.pdf)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)

    if args.emit_brief:
        with open(args.emit_brief, "w", encoding="utf-8") as fh:
            fh.write(emit_brief(data))

    print(json.dumps({
        "out": os.path.abspath(args.out),
        "extractor": data["extractor"],
        "page_count": data["page_count"],
        "blocks": len(data["blocks"]),
        "captions": data["caption_count"],
        "char_count": data["char_count"],
        "warnings": data["warnings"],
    }, ensure_ascii=False, indent=2))

    if data["char_count"] < 200:
        sys.exit(3)  # distinct code: extracted but unusable


if __name__ == "__main__":
    main()
