#!/usr/bin/env python3
"""Step 1b: lift figure images out of the PDF, next to their captions.

Without this the deck can only ever show "原图未随材料提供" placeholders: a plan can
say `figure.path` but nothing in a paper PDF hands you a PNG.

How a figure region is found
----------------------------
In a normal flow the content above a caption *in the same column* is the figure
itself, so the figure's top edge is the bottom edge of the nearest text line above
the caption.  The region is then rendered at high DPI and trimmed to its ink, which
removes the whitespace and most of the "we grabbed one line of body text" failure.

When the geometry is not trustworthy the script says so and produces nothing for that
caption -- a wrong picture is worse than a placeholder.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CAPTION_RE = re.compile(
    r"^\s*(?:(?:Fig(?:ure)?\.?)|(?:FIG\.?)|(?:Table)|(?:TABLE))\s*"
    r"(?:[A-Z]?\d+|[IVX]+)[.:：\s]",
    re.I,
)
MIN_CAPTION_CHARS = 12
PAD_PT = 4.0


def load_chars(pdf):
    try:
        import pypdfium2 as pdfium
    except Exception as exc:
        raise RuntimeError("pypdfium2 import failed: %s" % exc)
    try:
        doc = pdfium.PdfDocument(pdf)
    except Exception as exc:
        raise RuntimeError("cannot open PDF: %s" % exc)
    try:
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
            pages.append({"w": page.get_width(), "h": page.get_height(), "chars": chars})
            tp.close()
            page.close()
        doc.close()
        return pages
    except Exception as exc:
        raise RuntimeError("character geometry extraction failed: %s" % exc)


def to_lines(chars):
    lines = []
    for c in sorted(chars, key=lambda c: (-c["y1"], c["x0"])):
        h = max(1e-6, c["y1"] - c["y0"])
        best, score = None, 0.0
        for ln in lines:
            ov = min(c["y1"], ln["y1"]) - max(c["y0"], ln["y0"])
            if ov <= 0:
                continue
            s = ov / min(h, ln["h"])
            if s > 0.5 and s > score:
                best, score = ln, s
        if best is not None:
            best["chars"].append(c)
            best["y0"] = min(best["y0"], c["y0"])
            best["y1"] = max(best["y1"], c["y1"])
            best["h"] = max(best["h"], h)
        else:
            lines.append({"y0": c["y0"], "y1": c["y1"], "h": h, "chars": [c]})

    for ln in lines:
        ln["chars"].sort(key=lambda c: c["x0"])
        ln["x0"] = min(c["x0"] for c in ln["chars"])
        ln["x1"] = max(c["x1"] for c in ln["chars"])
        out, prev = [], None
        for c in ln["chars"]:
            if prev is not None:
                w = (prev["x1"] - prev["x0"]) or 5.0
                if (c["x0"] - prev["x1"]) > max(0.8, w * 0.42) and out and not out[-1].endswith(" "):
                    out.append(" ")
            out.append(c["c"])
            prev = c
        ln["text"] = "".join(out)
    return lines


def overlaps(a0, a1, b0, b1):
    return min(a1, b1) - max(a0, b0)


def find_regions(lines, page_w, page_h):
    """-> list of (x0, y0, x1, y1, caption_text) in PDF points, y up."""
    out = []
    for ln in lines:
        text = ln["text"].strip()
        if len(text) < MIN_CAPTION_CHARS or not CAPTION_RE.match(text):
            continue
        x0 = max(0.0, ln["x0"] - PAD_PT)
        x1 = min(page_w, ln["x1"] + PAD_PT)
        top = page_h - 18.0  # page margin
        # Nearest *prose* line above the caption.  Short lines are skipped on
        # purpose: axis labels and annotations inside the figure are also "text
        # above the caption", and treating them as the boundary slices the figure
        # in half (this happened on the first run and produced only the top arcs).
        for other in lines:
            if other is ln:
                continue
            if other["y0"] <= ln["y1"] + 1:      # not above
                continue
            if overlaps(other["x0"], other["x1"], x0, x1) <= 0:
                continue
            if len(other["text"].strip()) < 25:
                continue
            top = min(top, other["y0"])
        if top <= ln["y1"] + 20:
            continue  # no room above the caption: probably not a figure
        # A very short band means the boundary we found is probably a label inside
        # the figure, not prose above it.  Fall back to the page margin and mark
        # the crop low-confidence instead of silently shipping a sliced figure.
        fallback = (top - ln["y1"]) < page_h * 0.15
        if fallback:
            # stop below the running header: otherwise a page number lands in the crop
            top = page_h - 60.0
        top = min(top, page_h - 60.0)  # never reach into the header band
        out.append({"x0": x0, "y0": ln["y1"] + PAD_PT, "x1": x1,
                    "y1": top - PAD_PT, "caption": text, "low_confidence": fallback})
    return out


def render_crop(pdf, page_index, region, out_path, dpi=200):
    import pypdfium2 as pdfium
    from PIL import Image, ImageChops

    doc = pdfium.PdfDocument(pdf)
    page = doc[page_index]
    scale = dpi / 72.0
    bitmap = page.render(scale=scale)
    img = bitmap.to_pil().convert("RGB")
    page.close()
    doc.close()

    ph = img.height / scale
    left = int(region["x0"] * scale)
    right = int(region["x1"] * scale)
    top = int((ph - region["y1"]) * scale)
    bottom = int((ph - region["y0"]) * scale)
    crop = img.crop((max(0, left), max(0, top),
                     min(img.width, right), min(img.height, bottom)))

    # trim near-white border so the slide gets the figure, not the page margin
    gray = crop.convert("L")
    bg = Image.new("L", gray.size, 255)
    diff = ImageChops.difference(gray, bg)
    box = diff.point(lambda v: 255 if v > 12 else 0).getbbox()
    if box:
        crop = crop.crop(box)
    if crop.width < 60 or crop.height < 60:
        return None
    crop.save(out_path)
    return crop.size


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--max", type=int, default=30)
    args = ap.parse_args()

    if not os.path.isfile(args.pdf):
        raise SystemExit("pdf not found: %s" % os.path.abspath(args.pdf))

    try:
        pages = load_chars(args.pdf)
    except RuntimeError as exc:
        print(json.dumps({"figures": [], "reason": "no_char_geometry", "message": str(exc)},
                         ensure_ascii=False, indent=2))
        sys.exit(4)

    os.makedirs(args.out, exist_ok=True)
    figures = []
    for pno, pg in enumerate(pages, start=1):
        lines = to_lines(pg["chars"])
        for region in find_regions(lines, pg["w"], pg["h"]):
            if len(figures) >= args.max:
                break
            fid = f"f{len(figures) + 1:02d}"
            path = os.path.join(args.out, fid + ".png")
            size = None
            try:
                size = render_crop(args.pdf, pno - 1, region, path, args.dpi)
            except Exception as exc:
                print(f"[figures] page {pno}: crop failed: {exc}", file=sys.stderr)
            if not size:
                continue
            figures.append({
                "id": fid, "page": pno, "caption": region["caption"],
                "path": os.path.abspath(path), "width": size[0], "height": size[1],
                "bbox": [round(region["x0"], 1), round(region["y0"], 1),
                         round(region["x1"], 1), round(region["y1"], 1)],
                "confidence": "low" if (region.get("low_confidence") or
                                        size[0] / max(1, size[1]) > 7) else "high",
            })

    payload = {"source": os.path.abspath(args.pdf), "dpi": args.dpi,
               "figures": figures, "count": len(figures)}
    with open(os.path.join(args.out, "figures.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"out": os.path.join(args.out, "figures.json"),
                      "count": len(figures),
                      "pages": sorted({f["page"] for f in figures})},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
