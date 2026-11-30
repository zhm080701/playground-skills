#!/usr/bin/env python3
"""Step 2: deliver the section with a number-provenance table.

`numbers.csv` answers, for every numeric token in the prose, "where did this come
from?" -- file and line.  A reviewer can check the claim without re-reading the config.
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


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--draft", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None)
    args = ap.parse_args()

    rep = load(args.report)
    case = load(args.case) if args.case and os.path.isfile(args.case) else {}
    case_id = case.get("case_id") or "unknown"
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    with open(os.path.join(out, "methods.md"), "w", encoding="utf-8") as fh:
        fh.write(open(args.draft, encoding="utf-8", errors="replace").read())

    with open(os.path.join(out, "numbers.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["value", "unit", "status", "source", "context"])
        for r in rep.get("rows", []):
            w.writerow([r["value"], r["unit"], r["status"], r["source"], r["context"]])

    issues = rep.get("issues", [])
    cl = ["# 应报项与问题", ""]
    cl.append(f"- 数值：{rep.get('numbers')} 个，已溯源 {rep.get('traced')} 个")
    cl.append(f"- 应报项：{rep.get('checklist', {}).get('items')} 项，"
              f"缺失 {len(rep.get('checklist', {}).get('missing', []))} 项")
    cl.append(f"- 结论：{'通过' if rep.get('ok') else '未通过'}")
    cl.append("")
    if rep.get("checklist", {}).get("missing"):
        cl.append("## 缺失应报项\n")
        for m in rep["checklist"]["missing"]:
            cl.append(f"- {m}")
        cl.append("")
    if issues:
        cl.append("| 类别 | 说明 |")
        cl.append("|-|-|")
        for i in issues:
            cl.append(f"| {i['code']} | {i['detail']} |")
    else:
        cl.append("无问题。")
    with open(os.path.join(out, "checklist.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(cl) + "\n")

    status = "success" if rep.get("ok") else "partial"
    if not rep.get("rows"):
        status = "failed"

    untraced = [i for i in issues if i["code"] == "untraced_number"]
    mism = [i for i in issues if i["code"] == "unit_mismatch"]
    uncertainty = []
    if untraced:
        uncertainty.append(f"{len(untraced)} 个数值在材料中找不到出处，需作者确认或删除")
    if mism:
        uncertainty.append(f"{len(mism)} 处单位与材料不一致")
    if rep.get("checklist", {}).get("missing"):
        uncertainty.append("缺少应报项：" + "、".join(rep["checklist"]["missing"][:6]))

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "task": "方法与实验章节（数值溯源 + 应报项检查）",
        "stats": {
            "numbers": rep.get("numbers"),
            "traced": rep.get("traced"),
            "traced_ratio": round(rep.get("traced", 0) / max(1, rep.get("numbers", 1)), 4),
            "checklist_items": rep.get("checklist", {}).get("items"),
            "checklist_missing": len(rep.get("checklist", {}).get("missing", [])),
        },
        "counts": rep.get("counts", {}),
        "artifacts": ["methods.md", "numbers.csv", "checklist.md"],
        "uncertainty": uncertainty,
    }
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("# 变更记录\n\n")
        fh.write(f"- 生成时间：{result['generated_at']}\n")
        fh.write(f"- 数值 {rep.get('numbers')}，溯源 {rep.get('traced')}\n")
        fh.write(f"- 结论：{status}，{rep.get('counts', {})}\n\n")
        fh.write("## 需作者确认\n\n")
        if not uncertainty:
            fh.write("- 无\n")
        for u in uncertainty:
            fh.write(f"- {u}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if status == "failed":
        sys.exit(2)


if __name__ == "__main__":
    main()
