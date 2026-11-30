#!/usr/bin/env python3
"""Step 3: turn a page-level plan (deck_spec.json) into a real, editable deck.

Everything the plan asks for is rendered here: claim per slide, bullets, a figure
slot or a table, a footer carrying the evidence locator, and speaker notes that
live in the .pptx notes pane (so they travel with the file, not in a sidecar only).

The builder never invents content.  It verifies every evidence quote against the
extracted blocks, records what it had to shrink or truncate, and writes
result.json so a reviewer can see exactly which quotes were unverifiable.
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

SLIDE_W_IN, SLIDE_H_IN = 13.333, 7.5
MARGIN_IN = 0.62
TITLE_TOP_IN = 0.42
TITLE_H_IN = 1.15
BODY_TOP_IN = 1.82
BODY_H_IN = 4.75
FOOTER_TOP_IN = 6.78

FONT_STACK = [
    "Noto Sans CJK SC", "Source Han Sans SC", "Noto Sans SC",
    "Microsoft YaHei", "PingFang SC", "WenQuanYi Micro Hei",
    "DejaVu Sans", "Arial",
]
FONT_SEARCH_DIRS = [
    "/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
    "C:/Windows/Fonts", "/System/Library/Fonts", "/Library/Fonts",
]

TITLE_MAX, TITLE_MIN = 30, 19
BODY_MAX, BODY_MIN = 21, 12
TABLE_MAX, TABLE_MIN = 12, 8


# ---------------------------------------------------------------- text metrics

class Measurer:
    """Text width in points, using a real TTF when one is available."""

    def __init__(self, font_path: str | None):
        self.font_path = font_path
        self._cache: dict = {}

    def _pil(self, pt: float):
        if not self.font_path:
            return None
        if pt not in self._cache:
            try:
                from PIL import ImageFont
                self._cache[pt] = ImageFont.truetype(self.font_path, int(pt * 4))
            except Exception:
                self._cache[pt] = None
        return self._cache[pt]

    def width(self, text: str, pt: float) -> float:
        font = self._pil(pt)
        if font is not None:
            try:
                return font.getlength(text) / 4.0
            except Exception:
                pass
        # heuristic: CJK is about one em, latin about half
        total = 0.0
        for ch in text:
            if ch.isspace():
                total += 0.28 * pt
            elif ord(ch) > 0x2E7F:
                total += 1.0 * pt
            else:
                total += 0.53 * pt
        return total

    def wrap(self, text: str, pt: float, max_pt: float) -> list[str]:
        lines, cur = [], ""
        for ch in text:
            if self.width(cur + ch, pt) <= max_pt or not cur:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
        return lines or [""]

    def fitting_size(self, text: str, max_pt: float, box_pt: float,
                     hi: float, lo: float, line_gap: float = 1.22) -> tuple[float, int]:
        size = hi
        while size >= lo:
            lines = self.wrap(text, size, max_pt)
            if len(lines) * size * line_gap <= box_pt:
                return size, len(lines)
            size -= 1
        return lo, len(self.wrap(text, lo, max_pt))


def find_font() -> tuple[str, str | None]:
    """Return (family, file path or None) from the stack, best effort."""
    try:
        import glob
        index = []
        for root in FONT_SEARCH_DIRS:
            if not os.path.isdir(root):
                continue
            for pattern in ("**/*.ttc", "**/*.ttf", "**/*.otf"):
                index.extend(glob.glob(os.path.join(root, pattern), recursive=True))
        norm = [(p, re.sub(r"[^a-z0-9]", "", os.path.basename(p).lower())) for p in index]
        for family in FONT_STACK:
            key = re.sub(r"[^a-z0-9]", "", family.lower())
            for path, base in norm:
                if key and key in base:
                    return family, path
        # any CJK-capable looking file
        for path, base in norm:
            if any(k in base for k in ("notosanscjk", "wqy", "sourcehansans", "msyh")):
                return FONT_STACK[0], path
        return (FONT_STACK[-1], None)
    except Exception:
        return (FONT_STACK[-1], None)


# ---------------------------------------------------------------- helpers

def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def hex_color(value: str, default: RGBColor) -> RGBColor:
    try:
        v = (value or "").lstrip("#")
        return RGBColor.from_string(v.upper()) if len(v) == 6 else default
    except Exception:
        return default


def set_font(run, family: str, size: float, bold: bool = False, color=None):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = family
    if color is not None:
        run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = rPr.makeelement(qn(tag), {})
            rPr.append(el)
        el.set("typeface", family)


def add_textbox(slide, x, y, w, h):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    return box, tf


def safe_image(path: str):
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- builder

class DeckBuilder:
    def __init__(self, spec: dict, blocks: dict, outdir: str, case: dict | None,
                 template: str | None = None):
        self.spec = spec
        self.deck = spec.get("deck", {}) or {}
        self.slides = spec.get("slides", []) or []
        self.blocks = blocks
        self.outdir = outdir
        self.case = case or {}
        self.changes: list[str] = []
        self.warnings: list[str] = []
        self.uncertainty: list[str] = []
        self.evidence_rows: list[dict] = []
        self.overflows: list[dict] = []
        self._current_slide_id = ""
        self.template = template

        self.family, self.font_path = find_font()
        if not self.font_path:
            self.warnings.append(
                f"font_file_not_found: rendered with heuristic metrics for '{self.family}'; "
                "preview may differ from the real font"
            )
        self.meas = Measurer(self.font_path)

        theme = self.deck.get("theme", {}) or {}
        self.accent = hex_color(theme.get("accent", "1F4E79"), RGBColor(0x1F, 0x4E, 0x79))
        self.ink = hex_color(theme.get("ink", "1A1A1A"), RGBColor(0x1A, 0x1A, 0x1A))
        self.muted = hex_color(theme.get("muted", "6B6B6B"), RGBColor(0x6B, 0x6B, 0x6B))
        self.bg = hex_color(theme.get("bg", "FFFFFF"), RGBColor(0xFF, 0xFF, 0xFF))

        self.prs = Presentation(template) if template and os.path.isfile(template) else Presentation()
        if not template:
            self.prs.slide_width = Inches(SLIDE_W_IN)
            self.prs.slide_height = Inches(SLIDE_H_IN)
        else:
            self.changes.append(f"used organizer template {os.path.basename(template)} as the base")
            for rel in list(self.prs.slides._sldIdLst):
                self.prs.part.drop_rel(rel.rId)
                self.prs.slides._sldIdLst.remove(rel)
            # Every coordinate below is computed for 13.333x7.5in.  A template with a
            # different canvas would push content past the edge, so the canvas is
            # normalised and the change is recorded rather than silently broken.
            tw = self.prs.slide_width / 914400
            th = self.prs.slide_height / 914400
            if abs(tw - SLIDE_W_IN) > 0.02 or abs(th - SLIDE_H_IN) > 0.02:
                self.changes.append(
                    "template canvas %.2fx%.2fin normalised to %.2fx%.2fin for layout"
                    % (tw, th, SLIDE_W_IN, SLIDE_H_IN))
                self.prs.slide_width = Inches(SLIDE_W_IN)
                self.prs.slide_height = Inches(SLIDE_H_IN)

    # -- evidence ---------------------------------------------------------

    def verify(self, ev: dict) -> tuple[bool, str]:
        quote = norm(ev.get("quote", ""))
        if not quote:
            return False, "empty_quote"
        hits = [b for b in self.blocks.get("blocks", []) if quote in norm(b["text"])]
        if not hits:
            return False, "quote_not_in_source"
        want = ev.get("page")
        if isinstance(want, int) and not any(b["page"] == want for b in hits):
            return False, f"quote_on_page_{hits[0]['page']}_not_{want}"
        return True, f"p{hits[0]['page']}"

    # -- drawing ----------------------------------------------------------

    def blank(self):
        layout = self.prs.slide_layouts[6] if len(self.prs.slide_layouts) > 6 else self.prs.slide_layouts[-1]
        return self.prs.slides.add_slide(layout)

    def footer(self, slide, locator: str, idx: int, total: int):
        box, tf = add_textbox(slide, MARGIN_IN, FOOTER_TOP_IN, SLIDE_W_IN - 2 * MARGIN_IN, 0.36)
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = locator[:150]
        set_font(r, self.family, 9.5, color=self.muted)
        num, tf2 = add_textbox(slide, SLIDE_W_IN - MARGIN_IN - 1.1, FOOTER_TOP_IN, 1.1, 0.36)
        p2 = tf2.paragraphs[0]
        p2.alignment = PP_ALIGN.RIGHT
        r2 = p2.add_run()
        r2.text = f"{idx}/{total}"
        set_font(r2, self.family, 9.5, color=self.muted)

    def accent_bar(self, slide):
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0),
                                     Inches(0.16), Inches(SLIDE_H_IN))
        bar.fill.solid()
        bar.fill.fore_color.rgb = self.accent
        bar.line.fill.background()
        bar.shadow.inherit = False

    def title_block(self, slide, claim: str):
        box, tf = add_textbox(slide, MARGIN_IN, TITLE_TOP_IN,
                              SLIDE_W_IN - 2 * MARGIN_IN, TITLE_H_IN)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        size, lines = self.meas.fitting_size(
            claim, (SLIDE_W_IN - 2 * MARGIN_IN - 0.15) * 72, TITLE_H_IN * 72 * 0.92,
            TITLE_MAX, TITLE_MIN, line_gap=1.18,
        )
        if size <= TITLE_MIN and self.meas.width(claim, TITLE_MIN) > (SLIDE_W_IN - 2 * MARGIN_IN) * 72 * len(lines) * 0.98:
            self.changes.append(f"title shrunk to {size:.0f}pt: {claim[:40]}…")
        r = p.add_run()
        r.text = claim
        set_font(r, self.family, size, bold=True, color=self.ink)

        rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(MARGIN_IN),
                                      Inches(TITLE_TOP_IN + TITLE_H_IN - 0.06),
                                      Inches(1.5), Inches(0.045))
        rule.fill.solid()
        rule.fill.fore_color.rgb = self.accent
        rule.line.fill.background()
        rule.shadow.inherit = False

    def bullets(self, slide, items: list[str], x, y, w, h, base: float = BODY_MAX,
                valign=None):
        if not items:
            return
        box, tf = add_textbox(slide, x, y, w, h)
        if valign is not None:
            tf.vertical_anchor = valign
        size = base
        total = 0.0
        while size > BODY_MIN:
            total = 0.0
            for it in items:
                lines = self.meas.wrap(it, size, (w - 0.28) * 72)
                total += len(lines) * size * 1.30
            if total <= h * 72:
                break
            size -= 1
        if size <= BODY_MIN:
            self.changes.append(f"bullets reduced to {BODY_MIN}pt on slide (density high)")
        # record the fit so the caller can report a genuine overflow instead of
        # letting text run past the slide edge unnoticed
        if total > h * 72 * 1.06:
            self.overflows.append({
                "slide_id": getattr(self, "_current_slide_id", ""),
                "kind": "bullets",
                "needed_pt": round(total, 1),
                "box_pt": round(h * 72, 1),
            })
        for i, item in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(size * 0.55)
            p.line_spacing = 1.12
            r = p.add_run()
            r.text = "· " + item
            set_font(r, self.family, size, color=self.ink)

    def figure_slot(self, slide, figs, x, y, w, h):
        """One to three images side by side, each with its own caption."""
        if isinstance(figs, dict):
            figs = [figs]
        figs = [f for f in (figs or []) if isinstance(f, dict)][:3]
        if not figs:
            return
        n = len(figs)
        gap = 0.18
        cell_w = (w - gap * (n - 1)) / n
        box_h = h - 0.62

        # Measure each image so the image+caption block can be centred as a whole.
        # Top-aligning alone left the bottom half of the slide empty.
        heights = []
        for fig in figs:
            p = fig.get("path")
            hh = None
            if p and os.path.isfile(p) and safe_image(p):
                try:
                    from PIL import Image
                    with Image.open(p) as im:
                        iw, ih = im.size
                    hh = min(box_h, cell_w * ih / max(1, iw))
                except Exception:
                    hh = None
            heights.append(hh or box_h)
        block_h = max(heights) + 0.55
        y0 = y + max(0.0, (box_h - block_h) / 2)

        for i, fig in enumerate(figs):
            cx = x + i * (cell_w + gap)
            path = fig.get("path")
            kind = fig.get("kind", "")
            img_bottom = y0
            if path and os.path.isfile(path) and safe_image(path):
                pic = slide.shapes.add_picture(path, Inches(cx), Inches(y0), width=Inches(cell_w))
                cap_h = Emu(int(box_h * 914400))
                if pic.height > cap_h:
                    ratio = cap_h.__float__() / pic.height
                    pic.height = int(pic.height * ratio)
                    pic.width = int(pic.width * ratio)
                # top-align: an image floating in the middle of the column leaves a
                # dead band above it that reads as a layout bug
                pic.left = Inches(cx + (cell_w - pic.width / 914400) / 2)
                pic.top = Inches(y0)
                img_bottom = y0 + pic.height / 914400
                if fig.get("confidence") == "low":
                    self.changes.append(
                        "figure %s was auto-cropped with low confidence: %s"
                        % (fig.get("id", i), (fig.get("caption") or "")[:40]))
            else:
                ph = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(cx), Inches(y0),
                                            Inches(cell_w), Inches(box_h))
                ph.fill.solid()
                ph.fill.fore_color.rgb = RGBColor(0xF2, 0xF4, 0xF7)
                ph.line.color.rgb = RGBColor(0xC9, 0xD1, 0xDB)
                ph.shadow.inherit = False
                tf = ph.text_frame
                tf.word_wrap = True
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.CENTER
                r = p.add_run()
                r.text = "原图未随材料提供\n仅保留题注与出处（不作实验数据）" \
                    if kind in ("caption_only", "") else "原图未随材料提供"
                set_font(r, self.family, 10, color=self.muted)
                img_bottom = y0 + box_h
                self.changes.append(
                    "figure placeholder used for '%s': no extractable image"
                    % ((fig.get("caption") or "untitled")[:40]))

            cap = (fig.get("caption") or "").strip()
            if cap:
                cap_y = min(img_bottom + 0.06, y + box_h + 0.06)
                cb, ctf = add_textbox(slide, cx, cap_y, cell_w, 0.55)
                ctf.word_wrap = True
                cp = ctf.paragraphs[0]
                r = cp.add_run()
                r.text = cap if len(cap) <= 90 else cap[:87] + "…"
                set_font(r, self.family, 9, color=self.muted)

    def table_slot(self, slide, tbl: dict, x, y, w, h):
        cols = tbl.get("columns") or []
        rows = tbl.get("rows") or []
        if not cols or not rows:
            return
        max_cols, max_rows = 12, 14
        n_cols = min(len(cols), max_cols)
        shown = rows[:max_rows]
        if len(rows) > max_rows or len(cols) > max_cols:
            self.changes.append(
                "table truncated to %d rows x %d cols (source had %d x %d); "
                "split it across slides to keep every row"
                % (len(shown), n_cols, len(rows), len(cols)))
        n_rows = len(shown) + 1
        shape = slide.shapes.add_table(n_rows, n_cols, Inches(x), Inches(y),
                                       Inches(w), Inches(min(h, 0.34 * n_rows)))
        table = shape.table
        size = TABLE_MAX
        while size > TABLE_MIN and n_rows * size * 1.9 > h * 72:
            size -= 1
        for c, name in enumerate(cols[:n_cols]):
            cell = table.cell(0, c)
            cell.text = ""
            p = cell.text_frame.paragraphs[0]
            r = p.add_run()
            r.text = str(name)
            set_font(r, self.family, size, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
            cell.fill.solid()
            cell.fill.fore_color.rgb = self.accent
        for ri, row in enumerate(shown, start=1):
            for c in range(n_cols):
                cell = table.cell(ri, c)
                cell.text = ""
                p = cell.text_frame.paragraphs[0]
                r = p.add_run()
                r.text = str(row[c]) if c < len(row) else ""
                set_font(r, self.family, size, color=self.ink)
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xFF) if ri % 2 else RGBColor(0xF6, 0xF8, 0xFA)
        self.changes.append(f"table rendered with {n_rows - 1} rows around {size}pt")

    # -- slides -----------------------------------------------------------

    def title_slide(self, s: dict, idx: int, total: int):
        slide = self.blank()
        # With an organizer template the master already paints the page; drawing our
        # own full-bleed rectangle on top would hide the template's own artwork.
        if not self.template:
            bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0,
                                        self.prs.slide_width, self.prs.slide_height)
            bg.fill.solid()
            bg.fill.fore_color.rgb = self.bg
            bg.line.fill.background()
            bg.shadow.inherit = False
        self.accent_bar(slide)
        box, tf = add_textbox(slide, MARGIN_IN + 0.15, 2.1, SLIDE_W_IN - 2 * MARGIN_IN - 0.3, 2.0)
        p = tf.paragraphs[0]
        size, _ = self.meas.fitting_size(s.get("claim", ""), (SLIDE_W_IN - 2.6) * 72, 1.9 * 72, 40, 24)
        r = p.add_run()
        r.text = s.get("claim", "")
        set_font(r, self.family, size, bold=True, color=self.ink)

        sub = self.deck.get("subtitle") or self.deck.get("authors") or ""
        if sub:
            b2, tf2 = add_textbox(slide, MARGIN_IN + 0.15, 4.25, SLIDE_W_IN - 2 * MARGIN_IN - 0.3, 0.9)
            r2 = tf2.paragraphs[0].add_run()
            r2.text = sub
            set_font(r2, self.family, 15, color=self.muted)
        venue = self.deck.get("venue")
        if venue:
            b3, tf3 = add_textbox(slide, MARGIN_IN + 0.15, 5.2, SLIDE_W_IN - 2 * MARGIN_IN - 0.3, 0.5)
            r3 = tf3.paragraphs[0].add_run()
            r3.text = venue
            set_font(r3, self.family, 12, color=self.muted)
        self.footer(slide, "", idx, total)
        return slide

    def section_slide(self, s: dict, idx: int, total: int):
        slide = self.blank()
        self.accent_bar(slide)
        box, tf = add_textbox(slide, MARGIN_IN + 0.2, 2.9, SLIDE_W_IN - 2 * MARGIN_IN, 1.4)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        r = tf.paragraphs[0].add_run()
        r.text = s.get("claim", "")
        set_font(r, self.family, 32, bold=True, color=self.accent)
        if s.get("bullets"):
            b2, tf2 = add_textbox(slide, MARGIN_IN + 0.2, 4.3, SLIDE_W_IN - 2 * MARGIN_IN, 0.9)
            r2 = tf2.paragraphs[0].add_run()
            r2.text = " / ".join(s["bullets"][:3])
            set_font(r2, self.family, 13, color=self.muted)
        self.footer(slide, self.locator(s), idx, total)
        return slide

    def content_slide(self, s: dict, idx: int, total: int):
        slide = self.blank()
        self.accent_bar(slide)
        self.title_block(slide, s.get("claim", ""))
        layout = s.get("layout", "claim_text")
        figs = s.get("figures")
        if figs is None:
            f = s.get("figure")
            figs = f if isinstance(f, list) else ([f] if f else [])
        has_fig = layout in ("claim_figure", "claim_figures", "figure_left", "two_col") and figs
        has_tbl = layout == "table" and s.get("table")
        items = s.get("bullets") or []
        x = MARGIN_IN
        w = SLIDE_W_IN - 2 * MARGIN_IN

        if has_fig:
            many = len(figs) > 1
            fig_w = w * (0.60 if many else 0.50)
            self.figure_slot(slide, figs, x + w - fig_w, BODY_TOP_IN, fig_w, BODY_H_IN)
            self.bullets(slide, items, x, BODY_TOP_IN, w - fig_w - 0.35, BODY_H_IN)
        elif has_tbl:
            self.bullets(slide, items, x, BODY_TOP_IN, w, 1.25, base=15)
            self.table_slot(slide, s["table"], x, BODY_TOP_IN + 1.35, w, BODY_H_IN - 1.35)
        else:
            self.bullets(slide, items, x, BODY_TOP_IN, w * 0.92, BODY_H_IN,
                         valign=MSO_ANCHOR.MIDDLE if len(items) <= 4 else None)
        self.footer(slide, self.locator(s), idx, total)
        return slide

    def locator(self, s: dict) -> str:
        parts = []
        for ev in s.get("evidence", []) or []:
            ref = ev.get("ref") or ev.get("kind", "")
            page = ev.get("page")
            parts.append(f"{ref}" + (f"（p.{page}）" if page else ""))
        return "源：" + "；".join(parts) if parts else "源：未标注"

    def notes_for(self, s: dict) -> str:
        n = s.get("notes", {}) or {}
        chunks = []
        if n.get("say"):
            chunks.append(n["say"])
        if n.get("transition"):
            chunks.append("【过渡】" + n["transition"])
        if n.get("backup"):
            chunks.append("【备答】" + n["backup"])
        return "\n".join(chunks)

    # -- run --------------------------------------------------------------

    def run(self) -> dict:
        total = len(self.slides)
        limit = self.deck.get("slide_limit")
        violations = []
        if isinstance(limit, int) and total > limit:
            violations.append(f"slide_limit_exceeded: {total} slides planned, limit {limit}")

        for i, s in enumerate(self.slides, start=1):
            self._current_slide_id = s.get("slide_id", f"S{i:02d}")
            layout = s.get("layout", "claim_text")
            if layout == "title" or i == 1 and layout == "title":
                slide = self.title_slide(s, i, total)
            elif layout == "section":
                slide = self.section_slide(s, i, total)
            else:
                slide = self.content_slide(s, i, total)

            note = self.notes_for(s)
            slide.notes_slide.notes_text_frame.text = note
            if not note.strip():
                self.warnings.append(f"slide {s.get('slide_id', i)} has empty speaker notes")

            evs = s.get("evidence", []) or []
            if not evs:
                self.warnings.append(f"slide {s.get('slide_id', i)} has no evidence")
            for ev in evs:
                ok, detail = self.verify(ev)
                self.evidence_rows.append({
                    "slide_id": s.get("slide_id", f"S{i:02d}"),
                    "deck_page": i,
                    "claim": s.get("claim", ""),
                    "evidence_kind": ev.get("kind", ""),
                    "ref": ev.get("ref", ""),
                    "source_page": ev.get("page", ""),
                    "locator": ev.get("locator", detail),
                    "quote": ev.get("quote", ""),
                    "verified": "true" if ok else "false",
                    "verify_note": detail,
                })
                if not ok:
                    self.warnings.append(
                        f"unverified evidence on slide {s.get('slide_id', i)}: {detail}")

            # notes must not repeat slide text
            say = norm((s.get("notes") or {}).get("say", ""))
            for b in s.get("bullets") or []:
                if say and norm(b) and norm(b) in say:
                    self.changes.append(
                        f"slide {s.get('slide_id', i)}: a bullet is repeated verbatim in notes.say")

        os.makedirs(self.outdir, exist_ok=True)
        pptx_path = os.path.join(self.outdir, "deck.pptx")
        self.prs.save(pptx_path)

        # the blocks file travels with the deck: a reviewer re-checks quotes against it
        try:
            with open(os.path.join(self.outdir, "paper_blocks.json"), "w", encoding="utf-8") as fh:
                json.dump(self.blocks, fh, ensure_ascii=False, indent=2)
        except Exception as exc:
            self.warnings.append(f"could not copy paper_blocks.json into output: {exc}")

        self.write_notes()
        self.write_evidence()
        return self.write_result(pptx_path, violations)

    def write_notes(self):
        lines = ["# 讲稿（与 deck.pptx 备注一致）", ""]
        for i, s in enumerate(self.slides, start=1):
            lines.append(f"## {i}. {s.get('claim', '')}")
            lines.append("")
            lines.append(self.notes_for(s) or "（无）")
            lines.append("")
        with open(os.path.join(self.outdir, "notes.md"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))

    def write_evidence(self):
        cols = ["slide_id", "deck_page", "claim", "evidence_kind", "ref",
                "source_page", "locator", "quote", "verified", "verify_note"]
        csv_path = os.path.join(self.outdir, "evidence_map.csv")
        with open(csv_path, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(self.evidence_rows)
        with open(os.path.join(self.outdir, "evidence_map.json"), "w", encoding="utf-8") as fh:
            json.dump(self.evidence_rows, fh, ensure_ascii=False, indent=2)

    def write_result(self, pptx_path: str, violations: list[str]) -> dict:
        rows = self.evidence_rows
        verified = sum(1 for r in rows if r["verified"] == "true")
        ratio = (verified / len(rows)) if rows else 0.0
        no_evidence = [s.get("slide_id") for s in self.slides if not s.get("evidence")]
        if violations or (rows and ratio < 1.0):
            status = "partial"
        elif no_evidence:
            status = "partial"
        elif self.overflows:
            status = "partial"
        else:
            status = "success"
        if not rows:
            status = "partial"

        if self.overflows:
            self.uncertainty.append(
                f"{len(self.overflows)} 页内容在最小字号下仍可能溢出，"
                "需要减少要点或拆页")

        case_id = self.case.get("case_id") or self.deck.get("case_id") or "unknown"
        artifacts = []
        for name in ("deck.pptx", "notes.md", "evidence_map.csv", "evidence_map.json"):
            p = os.path.join(self.outdir, name)
            if os.path.isfile(p):
                with open(p, "rb") as fh:
                    digest = hashlib.sha256(fh.read()).hexdigest()[:16]
                artifacts.append({"path": name, "bytes": os.path.getsize(p), "sha256_16": digest})

        if ratio < 1.0:
            self.uncertainty.append(
                f"{len(rows) - verified} of {len(rows)} evidence rows could not be matched "
                "verbatim against the extracted text; treat those slides as unverified")

        result = {
            "case_id": case_id,
            "status": status,
            "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "deck": {
                "file": "deck.pptx",
                "slides": len(self.slides),
                "slide_limit": self.deck.get("slide_limit"),
                "font_family": self.family,
                "font_file": self.font_path,
                "template": os.path.basename(self.template) if self.template else None,
            },
            "artifacts": artifacts,
            "evidence": {
                "rows": len(rows),
                "verified": verified,
                "verified_ratio": round(ratio, 4),
                "slides_without_evidence": no_evidence,
            },
            "violations": violations,
            "overflows": self.overflows,
            "warnings": self.warnings,
            "uncertainty": self.uncertainty,
            "change_log": self.changes,
            "sources": {
                "paper_blocks": "paper_blocks.json",
                "extractor": self.blocks.get("extractor"),
                "source_pdf": self.blocks.get("source"),
                "page_count": self.blocks.get("page_count"),
            },
            "environment": {
                "slide_size_in": [SLIDE_W_IN, SLIDE_H_IN],
                "measured_with_real_font": bool(self.font_path),
            },
        }
        with open(os.path.join(self.outdir, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)

        with open(os.path.join(self.outdir, "change_log.md"), "w", encoding="utf-8") as fh:
            fh.write("# 变更记录\n\n")
            fh.write(f"- 生成时间：{result['generated_at']}\n")
            fh.write(f"- 页数：{len(self.slides)}（上限 {self.deck.get('slide_limit')}）\n")
            fh.write(f"- 字体：{self.family}（文件：{self.font_path or '未找到'}）\n")
            fh.write(f"- 证据核验：{verified}/{len(rows)}\n\n")
            fh.write("## 偏离与处理\n\n")
            if not self.changes:
                fh.write("- 无\n")
            for c in self.changes:
                fh.write(f"- {c}\n")
            if violations or self.warnings:
                fh.write("\n## 警告\n\n")
                for w in violations + self.warnings:
                    fh.write(f"- {w}\n")
        return result


def load_json(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--blocks", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None)
    ap.add_argument("--template", default=None)
    args = ap.parse_args()

    spec = load_json(args.spec)
    blocks = load_json(args.blocks)
    case = load_json(args.case) if args.case and os.path.isfile(args.case) else {}

    if not spec.get("slides"):
        raise SystemExit("deck_spec.json has no slides")

    builder = DeckBuilder(spec, blocks, args.out, case, args.template)
    result = builder.run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] == "failed":
        sys.exit(2)


if __name__ == "__main__":
    main()
