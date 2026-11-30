#!/usr/bin/env python3
"""Step 3: ship the polished text together with the evidence that nothing was broken.

`changes.csv` is the point of the exercise: every edit carries original text, revised
text, a type and a reason, so a reviewer can reject an edit they disagree with instead
of re-reading the whole manuscript.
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
    ap.add_argument("--units", required=True)
    ap.add_argument("--edits", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None)
    args = ap.parse_args()

    units_doc = load(args.units)
    units = units_doc["data"]
    ed = load(args.edits)
    edits = {e["id"]: e for e in (ed if isinstance(ed, list) else ed.get("edits", []))}
    rep = load(args.report)
    case = load(args.case) if args.case and os.path.isfile(args.case) else {}
    case_id = case.get("case_id") or "unknown"

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    # --- polished text, paragraph by paragraph
    paras = {}
    for u in units:
        e = edits.get(u["id"], {})
        paras.setdefault(u["paragraph"], []).append((e.get("after") or u["text"]).strip())
    body = "\n\n".join(" ".join(parts) for _, parts in sorted(paras.items()))
    with open(os.path.join(out, "polished.md"), "w", encoding="utf-8") as fh:
        fh.write(body + "\n")

    # --- diff + change table
    rows = []
    for u in units:
        e = edits.get(u["id"], {})
        after = (e.get("after") or u["text"]).strip()
        before = u["text"].strip()
        for c in (e.get("changes") or []):
            rows.append({"unit": u["id"], "type": c.get("type", ""),
                         "reason": c.get("reason", ""), "before": before, "after": after})
        if after != before and not (e.get("changes") or []):
            rows.append({"unit": u["id"], "type": "unclassified",
                         "reason": "", "before": before, "after": after})

    with open(os.path.join(out, "changes.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["unit", "type", "reason", "before", "after"])
        w.writeheader()
        w.writerows(rows)

    md = ["# 润色对照", ""]
    md.append(f"- 单元数：{len(units)}，改动单元：{rep.get('changed')}，未改动：{rep.get('unchanged')}")
    md.append(f"- 守卫结论：{'通过' if rep.get('ok') else '未通过'}")
    md.append("")
    shown = 0
    for u in units:
        e = edits.get(u["id"], {})
        after = (e.get("after") or u["text"]).strip()
        if after == u["text"].strip():
            continue
        shown += 1
        md.append(f"## `{u['id']}`（第 {u['paragraph']} 段）")
        md.append("")
        md.append(f"**原文**：{u['text'].strip()}")
        md.append("")
        md.append(f"**改文**：{after}")
        md.append("")
        for c in (e.get("changes") or []):
            md.append(f"- `{c.get('type', '')}`：{c.get('reason', '')}")
        md.append("")
    if not shown:
        md.append("（无改动）")
    with open(os.path.join(out, "diff.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    # --- result
    if rep.get("ok") and rows:
        status = "success"
    elif rep.get("ok") and not rows:
        status = "partial"  # nothing edited: honest but not a polish
    else:
        status = "partial"

    uncertainty = []
    if not rep.get("ok"):
        bad = [i for i in rep.get("issues", []) if i["code"] in
               ("number_lost", "citation_lost", "certainty_escalation",
                "causal_overreach", "negation_lost")]
        uncertainty.append(f"{len(bad)} 处改动触及事实/限定强度，需要人工复核：" +
                           ", ".join(sorted({i["code"] for i in bad}))[:200])
    if not rows:
        uncertainty.append("本次没有产生任何改动")

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "task": "学术语言润色（最小编辑 + 语义守卫 + 改动可审）",
        "source": units_doc.get("source"),
        "stats": {
            "units": len(units),
            "changed": rep.get("changed"),
            "unchanged": rep.get("unchanged"),
            "edits": len(rows),
            "change_types": sorted({r["type"] for r in rows if r["type"]}),
        },
        "guard": {"ok": rep.get("ok"), "counts": rep.get("counts", {}),
                  "issues": rep.get("issues", [])[:60]},
        "artifacts": ["polished.md", "diff.md", "changes.csv"],
        "uncertainty": uncertainty,
    }
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("# 变更记录\n\n")
        fh.write(f"- 生成时间：{result['generated_at']}\n")
        fh.write(f"- 源文件：{units_doc.get('source')}\n")
        fh.write(f"- 单元 {len(units)}，改动 {rep.get('changed')}，改动条目 {len(rows)}\n")
        fh.write(f"- 守卫：{'通过' if rep.get('ok') else '未通过'}，"
                 f"问题计数 {rep.get('counts')}\n\n")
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
