#!/usr/bin/env python3
"""Step 3: turn structure.json into reviewable deliverables.

Everything keeps the element id and page, because the point of this skill is that a
reader can check any sentence against the paper without re-running the parser.
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from qa import audit  # noqa: E402
except Exception:
    audit = None


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--structure", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None)
    args = ap.parse_args()

    s = load(args.structure)
    case = load(args.case) if args.case and os.path.isfile(args.case) else {}
    case_id = case.get("case_id") or s.get("case_id") or "unknown"
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    report = audit(s) if audit else {"ok": True, "errors": [], "warnings": [], "stats": {}}

    # --- document.md
    md = ["# 结构化解析结果", ""]
    md.append(f"> 源文件 `{s.get('source', '')}` · 引擎 `{s.get('engine')}` · "
              f"{s.get('pages')} 页 · {len(s.get('elements', []))} 个结构元素。"
              f"每个元素带 `id` 与页码，可回查原文。")
    md.append("")
    cur = None
    for e in s["elements"]:
        if e["page"] != cur:
            cur = e["page"]
            md.append(f"## 第 {cur} 页")
            md.append("")
        tag = e["kind"]
        if e.get("level"):
            tag += f" L{e['level']}"
        md.append(f"**`{e['id']}`** · {tag} · bbox={e['bbox']}")
        md.append("")
        md.append(e["text"])
        md.append("")
    with open(os.path.join(out, "document.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))

    # --- elements.csv
    with open(os.path.join(out, "elements.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "page", "order", "kind", "level", "chars", "bbox_x0",
                    "bbox_y0", "bbox_x1", "bbox_y1", "two_column_page", "text"])
        for e in s["elements"]:
            w.writerow([e["id"], e["page"], e["order"], e["kind"], e.get("level", ""),
                        len(e["text"]), *e["bbox"], e.get("two_column_page", ""),
                        e["text"].replace("\n", " ")])

    # --- sections.md
    sm = ["# 章节结构", "", "| 层级 | 标题 | 页码 | id |", "|-|-|-|-|"]
    for sec in s.get("sections", []):
        indent = "　" * (sec["level"] - 1)
        sm.append(f"| {sec['level']} | {indent}{sec['title']} | {sec['page']} | `{sec['id']}` |")
    with open(os.path.join(out, "sections.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(sm) + "\n")

    # --- result.json
    stats = report.get("stats", {})
    effective = [w for w in report.get("warnings", []) if not str(w).startswith("[info]")]
    status = "success"
    if report.get("errors"):
        status = "partial"
    if effective:
        status = "partial"
    if not s.get("elements"):
        status = "failed"

    two_col_pages = sorted({e["page"] for e in s["elements"] if e.get("two_column_page")})
    artifacts = []
    for name in ("document.md", "elements.csv", "sections.md"):
        p = os.path.join(out, name)
        if os.path.isfile(p):
            artifacts.append({"path": name, "bytes": os.path.getsize(p)})

    uncertainty = []
    if s.get("degraded"):
        uncertainty.append("degraded engine: no glyph coordinates, column order is heuristic")
    if two_col_pages:
        uncertainty.append(f"two-column layout detected on pages {two_col_pages[:12]}")
    for w in s.get("warnings", []):
        uncertainty.append(w)

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "task": "文献文档解析（结构元素 + 阅读顺序 + 页码锚点）",
        "source": {
            "pdf": s.get("source"),
            "engine": s.get("engine"),
            "pages": s.get("pages"),
            "chars": s.get("chars"),
        },
        "stats": stats,
        "two_column_pages": two_col_pages,
        "sections": len(s.get("sections", [])),
        "artifacts": artifacts,
        "qa": {"ok": report.get("ok"), "errors": report.get("errors", []),
               "warnings": report.get("warnings", [])},
        "uncertainty": uncertainty,
        "change_log": [],
    }
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("# 变更记录\n\n")
        fh.write(f"- 生成时间：{result['generated_at']}\n")
        fh.write(f"- 源：{s.get('source')}（{s.get('pages')} 页，引擎 {s.get('engine')}）\n")
        fh.write(f"- 元素：{len(s.get('elements', []))}，章节：{len(s.get('sections', []))}\n")
        fh.write(f"- 双栏页：{two_col_pages if two_col_pages else '无'}\n")
        fh.write(f"- 状态：{status}\n\n")
        fh.write("## 已知问题\n\n")
        items = report.get("errors", []) + report.get("warnings", []) + s.get("warnings", [])
        if not items:
            fh.write("- 无\n")
        for i in items:
            fh.write(f"- {i}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if status == "failed":
        sys.exit(2)


if __name__ == "__main__":
    main()
