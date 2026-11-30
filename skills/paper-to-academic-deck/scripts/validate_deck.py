#!/usr/bin/env python3
"""Step 4b: structural self-check. Non-zero exit means "do not submit yet".

This deliberately checks the contract, not the science: page-level evidence,
notes presence, deck integrity, preview coverage, and honest status.  It cannot
tell you whether the deck is a good talk; it can tell you whether it is a
complete, reviewable one.
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

MIN_FONT_PT = 11.0
REQUIRED = ["result.json", "deck.pptx", "evidence_map.csv", "notes.md",
            "change_log.md", "paper_blocks.json"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--require-preview", action="store_true",
                    help="treat missing previews as an error (only where a renderer exists)")
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    errors: list[str] = []
    warnings: list[str] = []
    info: dict = {}

    for name in REQUIRED:
        if not os.path.isfile(os.path.join(out, name)):
            errors.append(f"missing artifact: {name}")

    result = {}
    if os.path.isfile(os.path.join(out, "result.json")):
        try:
            with open(os.path.join(out, "result.json"), encoding="utf-8") as fh:
                result = json.load(fh)
        except Exception as exc:
            errors.append(f"result.json is not valid JSON: {exc}")
        else:
            if not result.get("case_id") or result["case_id"] == "unknown":
                warnings.append("result.json has no real case_id")
            if result.get("status") not in ("success", "partial", "failed"):
                errors.append("result.json status must be success/partial/failed")

    # deck integrity
    n_slides = 0
    pptx_path = os.path.join(out, "deck.pptx")
    if os.path.isfile(pptx_path):
        try:
            from pptx import Presentation
            prs = Presentation(pptx_path)
            n_slides = len(prs.slides)
            info["slides"] = n_slides
            empty_notes = []
            small = []
            for i, slide in enumerate(prs.slides, start=1):
                note = ""
                if slide.has_notes_slide:
                    note = slide.notes_slide.notes_text_frame.text or ""
                if not note.strip():
                    empty_notes.append(i)
                for shape in slide.shapes:
                    if not shape.has_text_frame:
                        continue
                    # footers and page numbers are allowed to be smaller than body text
                    try:
                        if shape.top is not None and shape.top / 914400 >= 6.5:
                            continue
                    except Exception:
                        pass
                    # figure captions are set smaller on purpose; do not report them
                    body = (shape.text_frame.text or "").strip()
                    if body.startswith(("FIG", "Fig", "Figure", "Table", "表", "图")):
                        continue
                    for para in shape.text_frame.paragraphs:
                        for run in para.runs:
                            if run.font.size and run.font.size.pt < MIN_FONT_PT and run.text.strip():
                                small.append((i, run.font.size.pt))
            if empty_notes:
                errors.append(f"slides without speaker notes: {empty_notes}")
            if small:
                warnings.append(f"text below {MIN_FONT_PT}pt on slides: {small[:6]}")
            if isinstance(result.get("deck", {}).get("slides"), int) and \
                    result["deck"]["slides"] != n_slides:
                errors.append(f"result.json says {result['deck']['slides']} slides, pptx has {n_slides}")
        except Exception as exc:
            errors.append(f"deck.pptx cannot be opened: {exc}")
    else:
        errors.append("deck.pptx missing")

    # evidence coverage
    csv_path = os.path.join(out, "evidence_map.csv")
    if os.path.isfile(csv_path):
        with open(csv_path, encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        info["evidence_rows"] = len(rows)
        pages = {int(r["deck_page"]) for r in rows if str(r.get("deck_page", "")).isdigit()}
        missing = [i for i in range(1, n_slides + 1) if i not in pages]
        if missing:
            errors.append(f"slides with no evidence row: {missing}")
        unverified = [r for r in rows if r.get("verified") != "true"]
        info["verified"] = len(rows) - len(unverified)
        if unverified:
            warnings.append(f"{len(unverified)} evidence rows failed verbatim verification")
        info["verified_ratio"] = round((len(rows) - len(unverified)) / len(rows), 3) if rows else 0.0

    # previews
    previews = sorted(glob.glob(os.path.join(out, "preview", "*.png")))
    info["preview_pages"] = len(previews)
    if previews and n_slides and len(previews) != n_slides:
        errors.append(f"preview has {len(previews)} pages for a {n_slides}-slide deck")
    if not previews:
        msg = "no rendered previews present"
        (errors if args.require_preview else warnings).append(msg)
        if result.get("status") == "success":
            warnings.append("status is 'success' but rendering is missing: it should be 'partial'")

    ok = not errors
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings, "info": info},
                     ensure_ascii=False, indent=2))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
