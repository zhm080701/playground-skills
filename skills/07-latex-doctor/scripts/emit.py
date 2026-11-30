#!/usr/bin/env python3
"""Step 3: merge static and compiled findings into the deliverable.

The report is deliberately ordered by severity and every row keeps its file:line, so
a reader can open the source at the exact spot instead of searching the log.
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
    if p and os.path.isfile(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", required=True)
    ap.add_argument("--build", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None)
    args = ap.parse_args()

    chk = load(args.check)
    bld = load(args.build) if args.build else {}
    case = load(args.case) if args.case else {}
    case_id = case.get("case_id") or chk.get("case_id") or "unknown"

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    issues = []
    for it in chk.get("issues", []):
        issues.append({**it, "source": "static"})
    for it in bld.get("issues", []):
        issues.append({**it, "source": "compile"})

    order = {"error": 0, "warning": 1, "info": 2}
    issues.sort(key=lambda i: (order.get(i.get("severity"), 3),
                               i.get("file") or "", i.get("line") or 0))

    errors = [i for i in issues if i.get("severity") == "error"]
    warnings = [i for i in issues if i.get("severity") == "warning"]

    build_status = bld.get("status")
    if errors and not bld.get("pdf"):
        status = "failed"
    elif errors:
        status = "partial"
    elif build_status == "no_tex":
        status = "partial"
    elif build_status == "failed":
        status = "failed"
    elif not chk.get("ok"):
        status = "partial"
    elif warnings:
        status = "partial"
    else:
        status = "success"

    uncertainty = []
    if build_status == "no_tex":
        uncertainty.append("no TeX distribution available: compile could not be verified, "
                           "only static checks were run")
    if build_status == "success":
        uncertainty.append(f"compiled with {bld.get('engine')} in {bld.get('passes')} pass(es)")
    roots = {}
    for i in issues:
        roots[i.get("root_cause", "other")] = roots.get(i.get("root_cause", "other"), 0) + 1

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "task": "LaTeX 写作与编译（静态检查 + 编译诊断）",
        "inputs": {"root": chk.get("root"), "files": chk.get("files", []),
                   "bib_files": chk.get("bib_files", [])},
        "build": {
            "engine": bld.get("engine"), "status": build_status,
            "passes": bld.get("passes"), "pdf": os.path.basename(bld["pdf"]) if bld.get("pdf") else None,
            "ok": bld.get("ok"),
        },
        "stats": chk.get("stats", {}),
        "findings": {"total": len(issues), "errors": len(errors), "warnings": len(warnings),
                     "by_root_cause": roots},
        "uncertainty": uncertainty,
    }

    # --- report.md
    md = ["# LaTeX 构建诊断报告", ""]
    md.append(f"- 主文件：`{chk.get('root')}`")
    md.append(f"- 引擎：`{bld.get('engine') or '未找到'}`，状态 `{build_status}`，"
              f"编译轮次 `{bld.get('passes')}`")
    md.append(f"- 静态检查：{'通过' if chk.get('ok') else '未通过'}")
    md.append(f"- 结论：**{status}** —— 错误 {len(errors)}，警告 {len(warnings)}")
    md.append("")
    if issues:
        md.append("| 级别 | 位置 | 问题 | 根因类别 | 来源 |")
        md.append("|-|-|-|-|-|")
        for i in issues:
            loc = f"{i.get('file') or '-'}:{i.get('line') if i.get('line') is not None else '-'}"
            md.append(f"| {i.get('severity')} | `{loc}` | {i.get('message', '')} | "
                      f"{i.get('root_cause')} | {i.get('source')} |")
    else:
        md.append("没有问题。")
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    # --- issues.csv
    with open(os.path.join(out, "issues.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["severity", "file", "line", "root_cause", "source", "message"])
        for i in issues:
            w.writerow([i.get("severity"), i.get("file"), i.get("line"),
                        i.get("root_cause"), i.get("source"), i.get("message")])

    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("# 变更记录\n\n")
        fh.write(f"- 生成时间：{result['generated_at']}\n")
        fh.write(f"- 主文件：{chk.get('root')}\n")
        fh.write(f"- 引擎：{bld.get('engine') or '未找到'}；状态：{build_status}；"
                 f"轮次：{bld.get('passes')}\n")
        fh.write(f"- 结论：{status}\n\n")
        fh.write("## 未验证项\n\n")
        if not uncertainty:
            fh.write("- 无\n")
        for u in uncertainty:
            fh.write(f"- {u}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if status == "failed":
        sys.exit(2)


if __name__ == "__main__":
    main()
