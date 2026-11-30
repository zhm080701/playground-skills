#!/usr/bin/env python3
"""Step 2: render the cards as readable notes and as a comparable table.

`cards.csv` is the reusable artifact: one row per card with its page and quote, so two
papers can be put side by side in a spreadsheet without losing the ability to jump back.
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

FIELD_ORDER = ["question", "data", "method", "findings", "limitations", "concept", "other"]
FIELD_ZH = {"question": "研究问题", "data": "数据", "method": "方法",
            "findings": "主要发现", "limitations": "局限", "concept": "概念"}


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None)
    args = ap.parse_args()

    rep = load(args.report)
    case = load(args.case) if args.case and os.path.isfile(args.case) else {}
    case_id = case.get("case_id") or "unknown"
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    rows = rep.get("rows", [])
    paper = rep.get("paper", {}) or {}

    # --- notes.md
    md = ["# 论文笔记卡", ""]
    if paper.get("title"):
        md.append(f"**{paper['title']}**  ")
        bits = [str(paper.get(k)) for k in ("authors", "year", "venue") if paper.get(k)]
        if bits:
            md.append(" · ".join(bits))
        md.append("")
    order = {f: i for i, f in enumerate(FIELD_ORDER)}
    for field in sorted({r["field"] for r in rows}, key=lambda f: order.get(f, 99)):
        md.append(f"## {FIELD_ZH.get(field, field)}")
        md.append("")
        for r in [x for x in rows if x["field"] == field]:
            flag = "" if r["status"] == "ok" else f"  ⚠️ `{r['status']}`"
            md.append(f"- {r['text']}{flag}")
            md.append(f"  <sub>`{r['id']}` · p.{r['page']} · 原文：{r['quote'][:160]}</sub>")
        md.append("")
    with open(os.path.join(out, "notes.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    # --- cards.csv
    with open(os.path.join(out, "cards.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "field", "page", "match", "status", "text", "quote"])
        for r in rows:
            w.writerow([r["id"], r["field"], r["page"], r.get("match", ""),
                        r["status"], r["text"], r["quote"]])

    # --- coverage.md
    issues = rep.get("issues", [])
    cv = ["# 覆盖与锚点", ""]
    cv.append(f"- 卡片：{rep.get('cards')}，锚点通过：{rep.get('anchored')}")
    cv.append(f"- 字段覆盖：{rep.get('fields')}")
    if rep.get("missing_fields"):
        cv.append(f"- 缺少字段：{rep['missing_fields']}")
    cv.append(f"- 结论：{'通过' if rep.get('ok') else '未通过'}")
    cv.append("")
    if issues:
        cv.append("| 卡片 | 类别 | 说明 |")
        cv.append("|-|-|-|")
        for i in issues:
            cv.append(f"| {i['card']} | {i['code']} | {i['detail']} |")
    else:
        cv.append("无问题。")
    with open(os.path.join(out, "coverage.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(cv) + "\n")

    status = "success" if rep.get("ok") else "partial"
    fuzzy = [r["id"] for r in rows if r.get("match") == "fuzzy"]
    if fuzzy:
        status = "partial"   # accepted, but not verbatim: say so rather than hide it
    if not rows:
        status = "failed"

    uncertainty = []
    if rep.get("missing_fields"):
        uncertainty.append("缺少字段卡：" + "、".join(rep["missing_fields"]))
    unanchored = [r["id"] for r in rows if r["status"] != "ok"]
    if unanchored:
        uncertainty.append(f"{len(unanchored)} 张卡片锚点未通过：{unanchored[:8]}")
    if fuzzy:
        uncertainty.append(f"{len(fuzzy)} 张卡片为近似匹配（非逐字）：{fuzzy[:8]}")
    loose = [r["id"] for r in rows if r.get("match") == "loose"]
    if loose:
        uncertainty.append(f"{len(loose)} 张卡片经格式归一后匹配（连字符/连字/破折号差异）：{loose[:8]}")

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "task": "文献总结与结构化笔记（卡片 + 页级锚点）",
        "paper": paper,
        "stats": {
            "cards": rep.get("cards"),
            "anchored": rep.get("anchored"),
            "anchored_ratio": round(rep.get("anchored", 0) / max(1, rep.get("cards", 1)), 4),
            "fields": rep.get("fields"),
        },
        "counts": rep.get("counts", {}),
        "artifacts": ["notes.md", "cards.csv", "coverage.md"],
        "uncertainty": uncertainty,
    }
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("# 变更记录\n\n")
        fh.write(f"- 生成时间：{result['generated_at']}\n")
        fh.write(f"- 卡片 {rep.get('cards')}，锚点通过 {rep.get('anchored')}\n")
        fh.write(f"- 结论：{status}，{rep.get('counts', {})}\n\n")
        fh.write("## 需人工确认\n\n")
        if not uncertainty:
            fh.write("- 无\n")
        for u in uncertainty:
            fh.write(f"- {u}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if status == "failed":
        sys.exit(2)


if __name__ == "__main__":
    main()
