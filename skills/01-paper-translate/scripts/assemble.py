#!/usr/bin/env python3
"""Step 5: assemble the bilingual deliverable and the machine-readable result.

Outputs are line-addressable: every Chinese paragraph carries the block id and the
page of the sentence it came from, so a reviewer can jump back to the source
instead of trusting the translation.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from verify import audit  # noqa: E402
except Exception:  # pragma: no cover
    audit = None


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def sha16(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--blocks", required=True)
    ap.add_argument("--glossary", required=True)
    ap.add_argument("--translations", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None)
    ap.add_argument("--title", default=None)
    args = ap.parse_args()

    blocks = load(args.blocks)
    glossary = load(args.glossary)
    tr_raw = load(args.translations)
    translations = tr_raw if isinstance(tr_raw, list) else tr_raw.get("translations", [])
    rows = {r.get("block_id"): r for r in translations}

    case = load(args.case) if args.case and os.path.isfile(args.case) else {}
    case_id = case.get("case_id") or glossary.get("case_id") or "unknown"

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    # --- bilingual markdown
    md = []
    title = args.title or os.path.basename(blocks.get("source", "")) or "bilingual"
    md.append(f"# 双语对照：{title}\n")
    md.append(f"> 源文件 `{blocks.get('source', '')}`，抽取器 `{blocks.get('extractor')}`，"
              f"共 {blocks.get('block_count')} 段。每段标注 `块号` 与来源页码。\n")
    for b in blocks["blocks"]:
        r = rows.get(b["block_id"], {})
        zh = (r.get("zh") or "（未译）").strip()
        note = (r.get("notes") or "").strip()
        md.append(f"### `{b['block_id']}` · p.{b['page']} · {b['kind']}\n")
        md.append(f"**原文**  \n{(' ' + b['text'].strip())}\n")
        md.append(f"**译文**  \n{zh}\n")
        if note:
            md.append(f"**译注**：{note}\n")
        md.append("")
    with open(os.path.join(out, "bilingual.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))

    # --- paragraph-aligned TSV (machine readable, one row per block)
    with open(os.path.join(out, "bilingual.tsv"), "w", encoding="utf-8", newline="") as fh:
        fh.write("block_id\tpage\tkind\tsource\tchinese\tnotes\tstatus\n")
        for b in blocks["blocks"]:
            r = rows.get(b["block_id"], {})
            cells = [
                b["block_id"], str(b["page"]), b["kind"],
                b["text"].replace("\t", " ").replace("\n", " "),
                (r.get("zh") or "").replace("\t", " ").replace("\n", " "),
                (r.get("notes") or "").replace("\t", " ").replace("\n", " "),
                r.get("status") or ("missing" if b["block_id"] not in rows else "ok"),
            ]
            fh.write("\t".join(cells) + "\n")

    # --- glossary
    g = ["# 术语表\n", "| 原文 | 译名 | 说明 | 首次出现 |", "|-|-|-|-|"]
    for t in glossary.get("terms", []):
        g.append(f"| {t.get('src', '')} | {t.get('zh', '')} | {t.get('note', '')} | {t.get('first_page', '')} |")
    with open(os.path.join(out, "glossary.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(g) + "\n")

    # --- translator notes
    n = ["# 译注\n"]
    any_note = False
    for b in blocks["blocks"]:
        r = rows.get(b["block_id"], {})
        if (r.get("notes") or "").strip():
            any_note = True
            n.append(f"- `{b['block_id']}` (p.{b['page']})：{r['notes'].strip()}")
    if not any_note:
        n.append("- 无")
    with open(os.path.join(out, "notes.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(n) + "\n")

    # --- audit + result
    report = audit(blocks, glossary, translations) if audit else {"status": "unknown"}
    status = report.get("status", "unknown")

    artifacts = []
    for name in ("bilingual.md", "bilingual.tsv", "glossary.md", "notes.md"):
        p = os.path.join(out, name)
        if os.path.isfile(p):
            artifacts.append({"path": name, "bytes": os.path.getsize(p), "sha256_16": sha16(p)})

    uncertainty = []
    if report.get("coverage", {}).get("missing"):
        uncertainty.append(f"{report['coverage']['missing']} 段尚未翻译")
    for issue in report.get("issues", []):
        if issue["kind"] == "number_gap":
            uncertainty.append(f"{issue['count']} 段的数字未在译文中全部保留")
        if issue["kind"] == "citation_gap":
            uncertainty.append(f"{issue['count']} 段的图表/文献编号未保留")
        if issue["kind"] == "glossary_terms_unused":
            uncertainty.append(f"{issue['count']} 个术语表条目在正文中未出现")

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "task": "文献翻译（双语对照）",
        "source": {
            "pdf": blocks.get("source"),
            "extractor": blocks.get("extractor"),
            "pages": blocks.get("page_count"),
            "blocks": blocks.get("block_count"),
        },
        "coverage": report.get("coverage"),
        "checks": report.get("checks"),
        "artifacts": artifacts,
        "hard_failures": report.get("hard_failures", []),
        "issues": report.get("issues", []),
        "uncertainty": uncertainty,
        "glossary_terms": len(glossary.get("terms", [])),
        "change_log": [],
    }

    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("# 变更记录\n\n")
        fh.write(f"- 生成时间：{result['generated_at']}\n")
        fh.write(f"- 源文件：{blocks.get('source')}\n")
        fh.write(f"- 抽取器：{blocks.get('extractor')}，{blocks.get('page_count')} 页 / "
                 f"{blocks.get('block_count')} 段\n")
        fh.write(f"- 术语表：{len(glossary.get('terms', []))} 条\n")
        fh.write(f"- 覆盖率：{report.get('coverage')}\n")
        fh.write(f"- 状态：{status}\n\n")
        fh.write("## 未处理项\n\n")
        if not uncertainty:
            fh.write("- 无\n")
        for u in uncertainty:
            fh.write(f"- {u}\n")
        if blocks.get("warnings"):
            fh.write("\n## 抽取告警\n\n")
            for w in blocks["warnings"]:
                fh.write(f"- {w}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if status == "failed":
        sys.exit(2)


if __name__ == "__main__":
    main()
