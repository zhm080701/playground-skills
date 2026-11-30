#!/usr/bin/env python3
"""Step 2: export the assertions in a shape a downstream program can just parse.

`nanopubs.jsonld` carries a small explicit @context -- not a full ontology, but enough
that a consumer knows what `assertion`, `evidence` and `pubinfo` mean without reading
this repository.  `assertions.csv` is the flat form for spreadsheets and diffing.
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

CONTEXT = {
    "np": "https://w3id.org/np/RA/",
    "assertion": {"@id": "np:assertion", "@type": "@id"},
    "evidence": {"@id": "np:evidence", "@type": "@id"},
    "provenance": {"@id": "np:provenance", "@type": "@id"},
    "pubinfo": {"@id": "np:pubinfo", "@type": "@id"},
    "subject": "np:subject",
    "predicate": "np:predicate",
    "object": "np:object",
    "text": "np:text",
    "page": "np:page",
    "quote": "np:quote",
    "kind": "np:evidenceKind",
    "section": "np:section",
    "paper_title": "np:paperTitle",
    "authors": "np:authors",
    "year": "np:year",
    "source_id": "np:sourceId",
}


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", required=True)
    ap.add_argument("--nanopubs", required=True, help="original nanopubs file")
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None)
    args = ap.parse_args()

    rep = load(args.report)
    case = load(args.case) if args.case and os.path.isfile(args.case) else {}
    case_id = case.get("case_id") or "unknown"
    raw = load(args.nanopubs)
    items = raw if isinstance(raw, list) else raw.get("nanopubs", [])
    status_by_id = {}
    issues_by_id = {}
    for i in rep.get("issues", []):
        issues_by_id.setdefault(i["np"], []).append(i["code"])
    for r in rep.get("rows", []):
        status_by_id[r["id"]] = "ok" if not issues_by_id.get(r["id"]) else "flagged"

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    graph = []
    for n in items:
        nid = n.get("id", "?")
        graph.append({
            "@id": "np:" + str(nid),
            "@type": "np:Assertion",
            "assertion": n.get("assertion", {}),
            "evidence": n.get("evidence", {}),
            "provenance": n.get("provenance", {}),
            "pubinfo": n.get("pubinfo", {}),
            "np:validation": status_by_id.get(nid, "unchecked"),
        })
    doc = {
        "@context": CONTEXT,
        "@graph": graph,
    }
    with open(os.path.join(out, "nanopubs.jsonld"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "assertions.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "subject", "predicate", "object", "page", "kind",
                    "validation", "text", "quote"])
        for r in rep.get("rows", []):
            w.writerow([r["id"], r["subject"], r["predicate"], r["object"], r["page"],
                        r["kind"], status_by_id.get(r["id"], ""), r["text"], r["quote"]])

    issues = rep.get("issues", [])
    md = ["# 断言质量报告", ""]
    md.append(f"- 断言数：{rep.get('nanopubs')}，问题类别：{rep.get('counts')}")
    md.append(f"- 结论：{'通过' if rep.get('ok') else '未通过'}")
    md.append("")
    if issues:
        md.append("| 断言 | 类别 | 说明 |")
        md.append("|-|-|-|")
        for i in issues:
            md.append(f"| {i['np']} | {i['code']} | {i['detail']} |")
    else:
        md.append("无问题。")
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    status = "success" if rep.get("ok") else "partial"
    if not items:
        status = "failed"

    uncertainty = []
    for i in issues:
        if i["code"] in ("hedge_escalation", "overgeneralized", "quantifier_strengthened"):
            uncertainty.append(f"{i['np']}：{i['detail']}")

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "task": "Nanopublication（断言拆解 + 证据绑定 + 强度守卫）",
        "pubinfo": rep.get("pubinfo", {}),
        "stats": {
            "nanopubs": rep.get("nanopubs"),
            "flagged": sum(1 for v in status_by_id.values() if v != "ok"),
        },
        "counts": rep.get("counts", {}),
        "artifacts": ["nanopubs.jsonld", "assertions.csv", "report.md"],
        "uncertainty": uncertainty,
    }
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("# 变更记录\n\n")
        fh.write(f"- 生成时间：{result['generated_at']}\n")
        fh.write(f"- 断言 {rep.get('nanopubs')}，问题 {rep.get('counts')}\n")
        fh.write(f"- 结论：{status}\n\n")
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
