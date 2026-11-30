#!/usr/bin/env python3
"""Step 4a: render the deck to PDF and per-slide PNG previews.

A preview that is not really rendered is worse than no preview: it claims a layout
nobody has seen.  So this script either produces real bytes from real converters,
or it exits non-zero and says which converter is missing.  It never draws a
"preview" itself.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SOFFICE_CANDIDATES = [
    "soffice", "libreoffice",
    "/usr/bin/soffice", "/usr/local/bin/soffice",
    "/opt/libreoffice/program/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
]


def find_soffice() -> str | None:
    for cand in SOFFICE_CANDIDATES:
        p = shutil.which(cand) if not os.path.isabs(cand) else (cand if os.path.isfile(cand) else None)
        if p:
            return p
    return None


def run(cmd: list[str], timeout: int = 240) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as exc:
        return 1, str(exc)


def to_pdf(soffice: str, pptx: str, outdir: str) -> str | None:
    before = set(glob.glob(os.path.join(outdir, "*.pdf")))
    rc, log = run([soffice, "--headless", "--norestore", "--convert-to", "pdf",
                   "--outdir", outdir, pptx])
    after = set(glob.glob(os.path.join(outdir, "*.pdf")))
    new = sorted(after - before) or sorted(after)
    if rc != 0 or not new:
        print(f"[render] soffice failed rc={rc}\n{log[:800]}", file=sys.stderr)
        return None
    return new[0]


def pdf_to_pngs(pdf: str, preview_dir: str) -> tuple[int, str]:
    os.makedirs(preview_dir, exist_ok=True)
    if shutil.which("pdftoppm"):
        rc, log = run(["pdftoppm", "-r", "110", "-png", pdf,
                       os.path.join(preview_dir, "slide")])
        if rc == 0:
            files = sorted(glob.glob(os.path.join(preview_dir, "slide*.png")))
            # normalise names to slide-01.png ...
            for i, f in enumerate(files, start=1):
                target = os.path.join(preview_dir, f"slide-{i:02d}.png")
                if f != target:
                    os.replace(f, target)
            return len(files), "pdftoppm"
        print(f"[render] pdftoppm failed: {log[:400]}", file=sys.stderr)

    try:  # pypdfium2 fallback
        import pypdfium2 as pdfium  # type: ignore
        doc = pdfium.PdfDocument(pdf)
        n = len(doc)
        for i in range(n):
            page = doc[i]
            bitmap = page.render(scale=110 / 72)
            bitmap.to_pil().save(os.path.join(preview_dir, f"slide-{i + 1:02d}.png"))
            page.close()
        doc.close()
        return n, "pypdfium2"
    except Exception as exc:
        print(f"[render] pypdfium2 fallback failed: {exc}", file=sys.stderr)
        return 0, "none"


def update_result(outdir: str, patch: dict) -> None:
    path = os.path.join(outdir, "result.json")
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        data.setdefault("artifacts", [])
        names = {a.get("path") for a in data["artifacts"]}
        for name in patch.get("artifacts", []):
            if name not in names:
                data["artifacts"].append({"path": name, "bytes": os.path.getsize(os.path.join(outdir, name))})
        data.setdefault("uncertainty", [])
        for u in patch.get("uncertainty", []):
            if u not in data["uncertainty"]:
                data["uncertainty"].append(u)
        if patch.get("status") == "partial" and data.get("status") == "success":
            data["status"] = "partial"
        data.setdefault("rendering", {}).update(patch.get("rendering", {}))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[render] could not update result.json: {exc}", file=sys.stderr)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dpi", type=int, default=110)
    args = ap.parse_args()

    pptx = os.path.abspath(args.pptx)
    outdir = os.path.abspath(args.out)
    if not os.path.isfile(pptx):
        raise SystemExit(f"pptx not found: {pptx}")

    soffice = find_soffice()
    if not soffice:
        msg = ("no renderer found (soffice/libreoffice). Preview not produced; "
               "report status=partial and state that no render was possible.")
        print(json.dumps({"rendered": False, "reason": "no_office_renderer",
                          "message": msg}, ensure_ascii=False, indent=2))
        update_result(outdir, {"status": "partial",
                               "uncertainty": ["no office renderer available: PDF/PNG preview not produced"],
                               "rendering": {"pdf": None, "preview_pages": 0, "renderer": None}})
        sys.exit(4)

    pdf = to_pdf(soffice, pptx, outdir)
    if not pdf:
        update_result(outdir, {"status": "partial",
                               "uncertainty": ["pptx -> pdf conversion failed"],
                               "rendering": {"pdf": None, "preview_pages": 0, "renderer": soffice}})
        sys.exit(5)

    preview_dir = os.path.join(outdir, "preview")
    n, how = pdf_to_pngs(pdf, preview_dir)
    payload = {
        "rendered": n > 0,
        "pdf": os.path.basename(pdf),
        "preview_pages": n,
        "renderer": os.path.basename(soffice),
        "pdf_to_png": how,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))

    patch = {
        "artifacts": [os.path.basename(pdf)],
        "rendering": {"pdf": os.path.basename(pdf), "preview_pages": n,
                      "renderer": os.path.basename(soffice), "pdf_to_png": how},
    }
    if n == 0:
        patch["status"] = "partial"
        patch["uncertainty"] = ["pdf produced but rasterisation failed: no PNG previews"]
    update_result(outdir, patch)
    if n == 0:
        sys.exit(6)


if __name__ == "__main__":
    main()
