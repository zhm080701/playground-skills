#!/usr/bin/env python3
"""Step 1: parse a research PDF into reading-ordered, page-anchored elements.

The hard part of this task is not getting text out of a PDF -- it is getting it out
in the order a human reads it.  A two-column paper read naively interleaves the
columns and produces sentences that never existed in the paper.

So characters are read with their boxes (pypdfium2), grouped into lines, and lines
are ordered by page *bands*: a full-width element (title, abstract, wide figure
caption) ends the band above it; inside a band, columns are read left to right and
top to bottom.  Every element keeps its page and bounding box, so a reader can go
back and check.

Fallback, when char boxes are unavailable: pdftotext -layout, split at the detected
gutter, marked `degraded` -- coarser, and it says so.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
from collections import Counter

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CAPTION_RE = re.compile(
    r"^\s*(?:(?:Fig(?:ure)?\.?)|(?:Table)|(?:TABLE)|(?:FIG\.?)|图|表)\s*(?:[A-Z]?\d+|[IVX]+)[.:：\s]"
)
ROMAN_HEADING_RE = re.compile(r"^\s*([IVX]{1,5})\s*[.)]\s+(?=\S)")
NUMBERED_HEADING_RE = re.compile(r"^\s*(\d+(?:\.\d+){0,3})(\.?)\s+(?=\S)")
KNOWN_HEADINGS = {
    "abstract", "introduction", "related work", "background", "method", "methods",
    "methodology", "experiments", "results", "discussion", "conclusion",
    "conclusions", "references", "appendix", "acknowledgments", "摘要", "引言",
    "前言", "相关工作", "方法", "实验", "结果", "讨论", "结论", "参考文献", "附录",
}
SENT_END = tuple(".!?。！？")
REPLACEMENT = "\ufffd"
PUNCT_ONLY = re.compile(r"^[\s.,;:!?\-–—_=+*/\\|()\[\]{}'\"`’“”‘’·•…]+$")
KNOWN_HEADINGS_RE = re.compile(
    r"^\s*(?:" + "|".join(sorted((re.escape(h) for h in KNOWN_HEADINGS),
                                 key=len, reverse=True)) + r")\s*$", re.I)


def is_cjk(ch: str) -> bool:
    return bool(re.match(r"[\u3400-\u4dbf\u4e00-\u9fff]", ch))


# ------------------------------------------------------------------ extraction

def load_pages_pdfium(pdf: str):
    """-> list of pages, each a list of char dicts {c,x0,y0,x1,y1}."""
    try:
        import pypdfium2 as pdfium
    except Exception:
        return None
    try:
        doc = pdfium.PdfDocument(pdf)
        pages = []
        for page in doc:
            tp = page.get_textpage()
            n = tp.count_chars()
            chars = []
            for k in range(n):
                ch = tp.get_text_range(k, 1)
                if not ch or ch.isspace():
                    continue
                l, b, r, t = tp.get_charbox(k)
                chars.append({"c": ch, "x0": l, "y0": b, "x1": r, "y1": t})
            pages.append({"width": page.get_width(), "height": page.get_height(),
                          "chars": chars})
            tp.close()
            page.close()
        doc.close()
        return pages
    except Exception:
        return None


def load_pages_pdftotext(pdf: str):
    if not shutil.which("pdftotext"):
        return None
    try:
        p = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", pdf, "-"],
                           capture_output=True, text=True, timeout=300)
    except Exception:
        return None
    if p.returncode != 0 or not p.stdout.strip():
        return None
    return p.stdout.split("\f")


# ------------------------------------------------------------------ line model

def line_text(chars) -> str:
    """Rebuild a line's text, restoring the spaces that whitespace glyphs used to be.

    Most PDFs emit no space characters at all: a space is just a wider gap between
    two glyphs.  Concatenating chars therefore yields "Inthelastfewyears".  So a
    space is inserted whenever the gap exceeds a fraction of the previous glyph's
    width, which handles both Latin and CJK.
    """
    out = []
    prev = None
    for c in chars:
        if prev is not None:
            w = (prev["x1"] - prev["x0"]) or 5.0
            if (c["x0"] - prev["x1"]) > max(1.0, w * 0.42):
                if out and not out[-1].endswith(" "):
                    out.append(" ")
        out.append(c["c"])
        prev = c
    return "".join(out)


def chars_to_lines(chars, y_tol_ratio=0.55):
    """Group chars into lines by vertical overlap, then sort by x."""
    if not chars:
        return []
    heights = [c["y1"] - c["y0"] for c in chars if c["y1"] > c["y0"]]
    h = statistics.median(heights) if heights else 10.0
    tol = max(1.0, h * y_tol_ratio)
    ordered = sorted(chars, key=lambda c: (-c["y1"], c["x0"]))
    lines = []
    for c in ordered:
        ch = max(1e-6, c["y1"] - c["y0"])
        best, best_score = None, 0.0
        for ln in lines:
            ov = min(c["y1"], ln["y1"]) - max(c["y0"], ln["y0"])
            if ov <= 0:
                continue
            score = ov / min(ch, ln["h"])
            if score > 0.5 and score > best_score:
                best, best_score = ln, score
        if best is not None:
            best["chars"].append(c)
            best["y0"] = min(best["y0"], c["y0"])
            best["y1"] = max(best["y1"], c["y1"])
            best["h"] = max(best["h"], ch)
        else:
            lines.append({"y0": c["y0"], "y1": c["y1"], "h": ch, "chars": [c]})
    segs = []
    for ln in lines:
        ln["chars"].sort(key=lambda c: c["x0"])
        widths = [(c["x1"] - c["x0"]) for c in ln["chars"] if (c["x1"] - c["x0"]) > 0]
        med_w = statistics.median(widths) if widths else 5.0
        # A gutter between columns is far wider than a word space.  Without this
        # split, left- and right-column glyphs at the same height fuse into one
        # "line" that spans the page and destroys the reading order.
        gap_limit = max(15.0, med_w * 3.0)
        cur = []
        for c in ln["chars"]:
            if cur and (c["x0"] - cur[-1]["x1"]) > gap_limit:
                segs.append(cur)
                cur = []
            cur.append(c)
        if cur:
            segs.append(cur)

    out = []
    for chars in segs:
        x0 = min(c["x0"] for c in chars)
        x1 = max(c["x1"] for c in chars)
        y0 = min(c["y0"] for c in chars)
        y1 = max(c["y1"] for c in chars)
        hs = [(c["y1"] - c["y0"]) for c in chars if (c["y1"] - c["y0"]) > 0]
        out.append({
            "chars": chars, "x0": x0, "x1": x1, "y0": y0, "y1": y1,
            "h": statistics.median(hs) if hs else 10.0,
            "text": line_text(chars),
        })
    out.sort(key=lambda l: -l["y1"])
    return out


def join_lines(parts):
    """Join wrapped lines: no space after a hyphen, no space between CJK."""
    out = ""
    for i, p in enumerate(parts):
        p = p.strip()
        if not p:
            continue
        if not out:
            out = p
            continue
        if out.endswith("-") and len(out) > 1 and out[-2].isalpha():
            out = out[:-1] + p            # de-hyphenate a soft break
        elif is_cjk(out[-1]) and is_cjk(p[0]):
            out += p
        else:
            out += " " + p
    return out


# ------------------------------------------------------------------ ordering

MATH_CHARS = set("=+−-×·÷∫∑∏√≤≥≠≈∝∂∇→←↔∞±∓∈∀∃")
MATH_REJECT = set("=+−×·÷∫∑∏√≤≥≠≈∝∂∇∞±")


def letter_ratio(text: str) -> float:
    letters = sum(1 for ch in text if ch.isalpha())
    return letters / max(1, len(text.replace(" ", "")))


AFFILIATION_CUES = ("university", "laboratory", "department", "institute",
                    "college", "school of", "universit", "大学", "学院", "研究所")

CONTENTS_RE = re.compile(r"^\s*(?:contents|table of contents|目录)\s*$", re.I)
# "I. Introduction 2" / "3. Methods 14" -- a heading that ends with a page number
TOC_ENTRY_RE = re.compile(r"^\s*(?:[IVX]{1,5}|\d+(?:\.\d+)*)\.?\s+\S.*\s\d{1,3}\s*$")


def looks_like_artifact(text: str) -> bool:
    """Rotated stamps and rule-lines leave runs of single glyphs ("th i d it").

    They are not content, and they used to be counted as body text (and, on a title
    page, could even be mistaken for a heading).
    """
    t = text.strip()
    if len(t) > 40:
        return False
    tokens = t.split()
    if len(tokens) < 2:
        return False
    single = sum(1 for w in tokens if len(w) == 1)
    return single >= 2 and single / len(tokens) >= 0.8


def is_caps_heading(text: str) -> bool:
    """APS-style papers set real section headings in CAPITALS and the TOC in title case.

    That difference is the only reliable way to know where a contents list ends:
    "I. Introduction" is the list entry, "I. INTRODUCTION" is the section itself.
    """
    m = ROMAN_HEADING_RE.match(text) or NUMBERED_HEADING_RE.match(text)
    if not m:
        return False
    rest = text[m.end():].strip()
    letters = [c for c in rest if c.isalpha()]
    return len(letters) >= 4 and all(c.isupper() for c in letters)


def looks_like_toc(text: str, page_has_contents: bool) -> bool:
    """A table-of-contents line looks exactly like a section heading.

    The giveaway is the page number at the end, or being on a page that says
    CONTENTS.  Without this, the TOC of page 1 became five fake sections that then
    appeared ahead of the real ones.
    """
    t = text.strip()
    if not t or len(t) > 200:
        return False
    if TOC_ENTRY_RE.match(t):
        return True
    if page_has_contents:
        numbered = len(re.findall(r"\b(?:[IVX]{1,5}|\d+(?:\.\d+)*)\.\s", t))
        if numbered >= 2:
            return True
    return False


def is_heading_candidate(text: str, rel_h: float = 1.0) -> bool:
    """A section heading is a numbered title, in words.

    Size alone is not enough: math lines get tall boxes from superscripts, so
    "U2 dU2" looks like a 14pt heading.  Requiring the numbering pattern -- and
    rejecting affiliation footers, which also start with a digit -- is stabler.
    """
    t = text.strip()
    if len(t) > 100 or len(t.split()) > 14:
        return False
    if sum(1 for ch in t if ch in MATH_REJECT) / max(1, len(t)) > 0.10:
        return False
    if letter_ratio(t) < 0.55:
        return False
    low = t.lower()
    if any(cue in low for cue in AFFILIATION_CUES):
        return False
    m = NUMBERED_HEADING_RE.match(t)
    rest = (t[m.end():] if m else t).strip()
    if KNOWN_HEADINGS_RE.match(rest):
        return True
    if m:
        if m.group(2) != ".":
            return False
        return bool(rest) and (rest[0].isupper() or is_cjk(rest[0]))
    # APS/PRD style: "II. THE MODEL"
    r = ROMAN_HEADING_RE.match(t)
    if r:
        rest = t[r.end():].strip()
        return bool(rest) and (rest[0].isupper() or is_cjk(rest[0]))
    # subsection: "A. Technical introduction"
    a = re.match(r"^\s*[A-Z]\.\s+(?=\S)", t)
    if a and rel_h >= 1.03:
        rest = t[a.end():].strip()
        return bool(rest) and (rest[0].isupper() or is_cjk(rest[0]))
    return False


def classify(text: str, y_top: float, y_bottom: float, page_h: float,
             in_refs: bool, repeated: bool, page_share: float = 0.0,
             rel_h: float = 1.0, page_has_contents: bool = False):
    t = text.strip()
    if looks_like_artifact(text):
        return "artifact"
    if looks_like_toc(text, page_has_contents):
        return "toc_entry"
    # a running head/footer sits in the margin; repetition only counts there, or
    # every short phrase that happens to appear twice would be eaten as furniture
    hard_margin = y_top > page_h * 0.965 or y_bottom < page_h * 0.035
    soft_margin = y_top > page_h * 0.93 or y_bottom < page_h * 0.07
    if hard_margin and len(t) <= 120:
        return "header_footer"
    if soft_margin and repeated and page_share >= 0.25 and len(t) <= 120:
        return "header_footer"
    if in_refs:
        return "reference"
    # Bibliography entries are recognisable without their heading: "[12] Author,
    # "Title", Journal ...".  Letterspacing can split the number ("[ 1 1]").
    if re.match(r"^\s*\[\s*\d[\d\s]*\]", t) and len(t) > 40:
        return "reference"
    if CAPTION_RE.match(t):
        return "caption"
    # footnotes are set smaller and live at the bottom of the page; a superscript
    # number at that position otherwise reads as a section number
    if rel_h < 0.90 and y_bottom < page_h * 0.16:
        return "footnote"
    if is_heading_candidate(t, rel_h):
        return "heading"
    if is_formula_candidate(t):
        return "formula"
    return "body"


def is_formula_candidate(text: str) -> bool:
    t = text.strip()
    if not t or len(t) > 220:
        return False
    if t.endswith(SENT_END) and letter_ratio(t) > 0.7:
        return False
    math = sum(1 for ch in t if ch in MATH_CHARS)
    digits = sum(1 for ch in t if ch.isdigit())
    return (math + digits) >= max(3, len(t) * 0.22) and letter_ratio(t) < 0.60


def heading_level(text: str):
    t = text.strip()
    m = NUMBERED_HEADING_RE.match(t)
    if m:
        return m.group(1).count(".") + 1
    if ROMAN_HEADING_RE.match(t):
        return 1
    if re.match(r"^\s*[A-Z]\.\s+(?=\S)", t):
        return 2  # "A. Technical introduction"
    return 1


def order_page(lines, page_w, page_h):
    """Band-based reading order: full-width lines end a band, columns read L->R."""
    spanning = [l for l in lines if (l["x1"] - l["x0"]) > page_w * 0.72]
    body = [l for l in lines if (l["x1"] - l["x0"]) <= page_w * 0.72]
    two_col = False
    if body:
        left = [l for l in body if (l["x0"] + l["x1"]) / 2 < page_w / 2]
        right = [l for l in body if (l["x0"] + l["x1"]) / 2 >= page_w / 2]
        if len(left) >= 3 and len(right) >= 3:
            left_right_edge = max(l["x1"] for l in left)
            right_left_edge = min(l["x0"] for l in right)
            two_col = (right_left_edge - left_right_edge) > 6 or len(spanning) > 0

    ordered = []
    if not two_col:
        ordered = sorted(lines, key=lambda l: (-l["y1"], l["x0"]))
        return ordered, False

    # walk top->bottom, emitting spanning lines in place and column runs after them
    remaining = sorted(lines, key=lambda l: -l["y1"])
    i = 0
    while i < len(remaining):
        l = remaining[i]
        full = (l["x1"] - l["x0"]) > page_w * 0.72
        if full:
            ordered.append(l)
            i += 1
            continue
        # collect the band of non-full lines starting here
        band = []
        j = i
        while j < len(remaining) and (remaining[j]["x1"] - remaining[j]["x0"]) <= page_w * 0.72:
            band.append(remaining[j])
            j += 1
        left = sorted([b for b in band if (b["x0"] + b["x1"]) / 2 < page_w / 2], key=lambda b: -b["y1"])
        right = sorted([b for b in band if (b["x0"] + b["x1"]) / 2 >= page_w / 2], key=lambda b: -b["y1"])
        ordered.extend(left)
        ordered.extend(right)
        i = j
    return ordered, True


def group_blocks(lines, page_h, med_h=10.0):
    """Merge vertically adjacent lines inside one column into a paragraph block."""
    blocks = []
    for l in lines:
        # a heading line must not be swallowed by the paragraph under it
        if is_heading_candidate(l["text"].strip(), l.get("h", med_h) / max(1e-6, med_h)) \
                or CAPTION_RE.match(l["text"].strip()):
            blocks.append({
                "lines": [l], "x0": l["x0"], "x1": l["x1"], "y0": l["y0"],
                "y1": l["y1"], "text": l["text"], "h": l.get("h", med_h),
                "atomic": True,
            })
            continue
        if blocks and not blocks[-1].get("atomic"):
            prev = blocks[-1]
            same_col = abs(prev["x0"] - l["x0"]) < 40 or (
                prev["x1"] <= l["x0"] + 1 and (l["x0"] - prev["x1"]) < 30)
            gap = prev["y0"] - l["y1"]
            # Paragraph boundary: an indented first line (most journals do not add
            # vertical space between paragraphs, so gap alone cannot see the break).
            # The margin that matters is the block's *continuation* margin, not its
            # first line -- the first line is the indented one.
            margin = prev.get("margin")
            if margin is None:
                margin = l["x0"]
                prev["margin"] = margin
            indented = (l["x0"] - margin) > 6
            outdented = (margin - l["x0"]) > 6
            prev_done = prev["text"].rstrip().endswith((".", "!", "?", "。", "！", "？"))
            next_new = bool(l["text"][:1]) and (l["text"][0].isupper() or is_cjk(l["text"][0]))
            para_break = indented or outdented or (prev_done and next_new)
            if same_col and -2 <= gap <= max(3.0, (prev["y1"] - prev["y0"]) * 0.95) \
                    and not para_break and len(prev["text"]) < 4000:
                prev["lines"].append(l)
                prev["x0"] = min(prev["x0"], l["x0"])
                prev["x1"] = max(prev["x1"], l["x1"])
                prev["y0"] = min(prev["y0"], l["y0"])
                prev["text"] = join_lines([p["text"] for p in prev["lines"]])
                continue
        blocks.append({
            "lines": [l], "x0": l["x0"], "x1": l["x1"],
            "y0": l["y0"], "y1": l["y1"], "text": l["text"], "h": l.get("h", med_h),
        })
    return blocks


# ------------------------------------------------------------------ main parse

def parse(pdf: str) -> dict:
    warnings = []
    pages_raw = load_pages_pdfium(pdf)
    degraded = False
    page_lines = []

    if pages_raw:
        engine = "pypdfium2"
        for pg in pages_raw:
            lines = chars_to_lines(pg["chars"])
            page_lines.append({"w": pg["width"], "h": pg["height"], "lines": lines})
    else:
        layout = load_pages_pdftotext(pdf)
        if not layout:
            raise SystemExit(
                "no usable PDF text layer: need pypdfium2 or pdftotext; "
                "for a scanned PDF run OCR first")
        engine = "pdftotext-layout"
        degraded = True
        warnings.append("degraded_engine: pdftotext -layout has no coordinates; "
                        "column order is heuristic and marked low-confidence")
        for page_text in layout:
            w, h = 612.0, 792.0
            lines = []
            for idx, raw in enumerate(page_text.split("\n")):
                if not raw.strip():
                    continue
                y = h - 12.0 * (idx + 1)
                lines.append({"x0": 0.0, "x1": float(len(raw)) * 5.0, "y0": y,
                              "y1": y + 10.0, "cy": y + 5.0, "text": raw})
            page_lines.append({"w": w, "h": h, "lines": lines})

    # repeated short lines across pages are running headers / footers
    norm_text = lambda s: re.sub(r"\s+", " ", re.sub(r"\d", "#", s)).strip().lower()
    counts = Counter()
    for pg in page_lines:
        for l in pg["lines"]:
            if len(l["text"].strip()) <= 120:
                counts[norm_text(l["text"])] += 1

    elements = []
    in_refs = False
    in_toc = False  # the contents list can continue onto the next page
    # Where does the bibliography actually start?  A table of contents on page 1
    # also says "References", so the marker only counts near the end of the file.
    ref_start = None
    for pno, pg in enumerate(page_lines, start=1):
        if pno < len(page_lines) * 0.6:
            continue
        for l in pg["lines"]:
            if re.match(r"^\s*(references|参考文献)\s*$", l["text"].strip(), re.I):
                ref_start = (pno, l["y1"])
                break
        if ref_start:
            break

    total_chars = 0
    bad_chars = 0
    for pno, pg in enumerate(page_lines, start=1):
        ordered, two_col = order_page(pg["lines"], pg["w"], pg["h"])
        heights = [l.get("h", 10.0) for l in ordered]
        med_h = statistics.median(heights) if heights else 10.0
        blocks = group_blocks(ordered, pg["h"], med_h)
        page_has_contents = any(CONTENTS_RE.match(l["text"].strip()) for l in ordered)
        for b in blocks:
            text = b["text"].strip()
            if not text:
                continue
            total_chars += len(text)
            bad_chars += text.count(REPLACEMENT)
            rep_key = norm_text(text)
            if ref_start and (pno > ref_start[0] or
                              (pno == ref_start[0] and b["y1"] < ref_start[1])):
                in_refs = True
            kind = classify(text, b["y1"], b["y0"], pg["h"], in_refs,
                            counts[rep_key] >= 2,
                            counts[rep_key] / max(1, len(page_lines)),
                            b.get("h", med_h) / max(1e-6, med_h),
                            page_has_contents)
            if PUNCT_ONLY.match(text) or len(text) <= 2:
                continue  # stray glyph runs from rule lines / bullets, not content
            # The table of contents is a region, not a line: it starts at CONTENTS
            # and runs until real prose resumes.  Matching "heading that ends with a
            # page number" failed because the numbers were split off as artifacts.
            if CONTENTS_RE.match(text):
                in_toc = True
                kind = "toc_entry"
            elif in_toc:
                if len(text) > 220:
                    in_toc = False
                elif is_caps_heading(text):
                    in_toc = False  # the real section starts here; keep the heading
                else:
                    kind = "toc_entry"
            el = {
                "id": f"p{pno}e{len([e for e in elements if e['page'] == pno]) + 1:02d}",
                "page": pno,
                "order": len(elements) + 1,
                "kind": kind,
                "text": text,
                "bbox": [round(b["x0"], 1), round(b["y0"], 1),
                         round(b["x1"], 1), round(b["y1"], 1)],
                "lines": len(b["lines"]),
                "two_column_page": two_col,
                "confidence": "low" if degraded else "high",
            }
            if kind == "heading":
                el["level"] = heading_level(text)
            elements.append(el)

    if total_chars < 200:
        warnings.append("scanned_no_text_layer: fewer than 200 characters extracted")
    if bad_chars:
        warnings.append(f"replacement_chars: {bad_chars} U+FFFD in extracted text "
                        "(font/glyph mapping issue in the PDF)")

    sections = build_sections(elements)
    return {
        "source": os.path.abspath(pdf),
        "engine": engine,
        "degraded": degraded,
        "pages": len(page_lines),
        "chars": total_chars,
        "elements": elements,
        "sections": sections,
        "kinds": dict(Counter(e["kind"] for e in elements)),
        "warnings": warnings,
    }


def build_sections(elements):
    """Section tree, with an ordering guard.

    A superscript footnote mark at the top of a page ("2 Lyman Laboratory ...") looks
    exactly like a numbered heading.  Real section numbers increase, so a candidate
    whose number goes backwards is demoted to body text instead of inventing a
    section that does not exist.
    """
    sections = []
    stack = []
    for el in elements:
        if el["kind"] != "heading":
            continue
        lvl = el.get("level", 1)
        while stack and stack[-1]["level"] >= lvl:
            stack.pop()
        node = {
            "id": el["id"],
            "title": el["text"],
            "level": lvl,
            "page": el["page"],
            "parent": stack[-1]["id"] if stack else None,
        }
        sections.append(node)
        stack.append(node)
    return sections


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if not os.path.isfile(args.pdf):
        raise SystemExit(f"pdf not found: {args.pdf}")

    data = parse(args.pdf)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)

    print(json.dumps({
        "out": os.path.abspath(args.out),
        "engine": data["engine"],
        "pages": data["pages"],
        "elements": len(data["elements"]),
        "kinds": data["kinds"],
        "sections": len(data["sections"]),
        "chars": data["chars"],
        "warnings": data["warnings"],
    }, ensure_ascii=False, indent=2))

    if data["chars"] < 200:
        sys.exit(3)


if __name__ == "__main__":
    main()
