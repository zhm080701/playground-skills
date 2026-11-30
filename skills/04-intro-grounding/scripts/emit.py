#!/usr/bin/env python3
"""Step 2: ship the draft together with the claim ledger that justifies it.

`claims.csv` is the deliverable a reviewer actually needs: one row per sentence, with
what it cites, whether it is a strong claim, and which fact backs it.  A strong claim
with an empty evidence column is visible at a glance -- which is the point.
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
    ap.add_argument("--bib", default=None)
    args = ap.parse_args()

    rep = load(args.report)
    case = load(args.case) if args.case and os.path.isfile(args.case) else {}
    case_id = case.get("case_id") or "unknown"
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    draft = open(args.draft, encoding="utf-8", errors="replace").read()
    with open(os.path.join(out, "intro.md"), "w", encoding="utf-8") as fh:
        fh.write(draft)

    rows = rep.get("rows", [])
    with open(os.path.join(out, "claims.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "cites", "strong_claim", "has_number", "judgement",
                    "evidence_verified", "evidence_quote", "sentence"])
        for r in rows:
            w.writerow([r["id"], ";".join(r["cites"]), r["strong_claim"], r["has_number"],
                        r["judgement"], r["evidence_verified"], r["evidence_quote"],
                        r["sentence"]])

    issues = rep.get("issues", [])
    cov = ["# 覆盖与问题", ""]
    cov.append(f"- 句数：{rep.get('sentences')}，引用键：{rep.get('cites')}，"
               f"文献库：{rep.get('bib_keys')}")
    cov.append(f"- 结论：{'通过' if rep.get('ok') else '未通过'}")
    cov.append("")
    if issues:
        cov.append("| 句号 | 类别 | 说明 |")
        cov.append("|-|-|-|")
        for i in issues:
            cov.append(f"| {i['sentence']} | {i['code']} | {i['detail']} |")
    else:
        cov.append("无问题。")
    with open(os.path.join(out, "coverage.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(cov) + "\n")

    status = "success" if rep.get("ok") else "partial"
    if not rows:
        status = "failed"

    unsupported = [i for i in issues if i["code"] in ("unsupported_claim", "unknown_citation",
                                                      "evidence_not_found")]
    uncertainty = []
    if unsupported:
        uncertainty.append(f"{len(unsupported)} 处断言/引用未通过核验，需人工确认或补证据")
    filler = [i for i in issues if i["code"] == "filler_background"]
    if filler:
        uncertainty.append(f"{len(filler)} 句为空转铺垫，建议改写为具体问题")
    if any(i["code"] == "uncited_reference" for i in issues):
        uncertainty.append("文献库中存在未被引用的条目")

    strong_unbacked = [r["id"] for r in rows
                       if r["strong_claim"] and not r["judgement"] and not r["evidence_verified"]]

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "task": "引言与相关工作（断言有据 + 引用可核）",
        "stats": {
            "sentences": rep.get("sentences"),
            "citations": rep.get("cites"),
            "bib_keys": rep.get("bib_keys"),
            "strong_claims": sum(1 for r in rows if r["strong_claim"]),
            "strong_claims_unbacked": len(strong_unbacked),
            "judgement_marked": sum(1 for r in rows if r["judgement"]),
        },
        "counts": rep.get("counts", {}),
        "artifacts": ["intro.md", "claims.csv", "coverage.md"],
        "uncertainty": uncertainty,
    }
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("# 变更记录\n\n")
        fh.write(f"- 生成时间：{result['generated_at']}\n")
        fh.write(f"- 句数 {rep.get('sentences')}，引用 {rep.get('cites')}，"
                 f"文献库 {rep.get('bib_keys')}\n")
        fh.write(f"- 结论：{status}，{rep.get('counts', {})}\n\n")
        fh.write("## 需人工确认\n\n")
        if not uncertainty:
            fh.write("- 无\n")
        for u in uncertainty:
            fh.write(f"- {u}\n")
        if strong_unbacked:
            fh.write("\n## 无证据的强断言\n\n")
            for sid in strong_unbacked:
                fh.write(f"- {sid}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if status == "failed":
        sys.exit(2)


if __name__ == "__main__":
    main()
