#!/usr/bin/env python3
"""Step 1: check that every claim in an introduction is either sourced or declared.

An introduction fails in two ways that both survive a spell-check:

  说得实   a strong claim ("we are the first to ...") with nothing behind it
  对得上   a citation key that does not exist in the bibliography

So each sentence is checked against three things: the fact base (a quote must appear
verbatim), the bibliography (every \\cite key must resolve), and the claim ledger
(the author's own declarations, which are allowed to be opinion but must say so).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z\u4e00-\u9fff(\[])")
CITE_RE = re.compile(r"\\[cC]ite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}")
BIBKEY_RE = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,")

STRONG = [
    "first", "novel", "unprecedented", "for the first time", "no existing",
    "no prior", "outperform", "state-of-the-art", "significantly", "superior",
    "proves", "demonstrates that", "beyond the state of the art", "unmatched",
    "unrivaled", "to our knowledge", "record-breaking", "first-of-its-kind",
    "首次", "首个", "国际领先", "显著优于", "证明了", "突破了", "领先于",
]
FILLER = [
    "has attracted", "have attracted", "has drawn", "widely studied",
    "in recent years", "recently, there has been", "great attention",
    "more and more", "plays an important role", "is of great significance",
    "has long been", "long-standing", "hot topic", "research hotspot",
    "considerable attention", "increasing attention", "growing interest",
    "近年来", "受到广泛关注", "日益重要", "具有重要的意义", "研究热点",
    "备受关注", "长期以来", "方兴未艾", "日益受到",
]
# A sentence that only asserts importance -- no citation, no number, no name --
# is filler even when it is phrased in words the list above does not contain.
IMPORTANCE_WORDS = [
    "important", "significant", "crucial", "key", "attention", "interest",
    "hot", "promising", "fundamental", "essential", "重要", "关键", "关注",
    "热点", "意义", "价值",
]
JUDGMENT_MARKERS = ["[author-judgment]", "[判断]", "（作者判断）", "[judgment]"]

# "et al." / "Fig." / "J. Maldacena" must not end a sentence, and a fragment that a
# splitter produces anyway must not be dropped (that silently loses the initial).
ABBREV_RE = re.compile(
    r"\b(?:e\.g|i\.e|et al|Fig|Figs|Eq|Eqs|Ref|Refs|Sec|Tab|vs|cf|approx|Dr|Prof|No)\.",
    re.I,
)
INITIAL_RE = re.compile(r"\b([A-Z])\.(?=\s+[A-Z][a-z]{2,})")


def _protect(text: str) -> str:
    text = ABBREV_RE.sub(lambda m: m.group(0)[:-1] + "\u0001", text)
    text = INITIAL_RE.sub(lambda m: m.group(1) + "\u0001", text)
    return text


def _restore(text: str) -> str:
    return text.replace("\u0001", ".")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def split_sentences(text: str):
    out = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para or para.startswith("#"):
            continue
        parts = SENT_SPLIT.split(_protect(para))
        for s in parts:
            s = _restore(s).strip()
            if not s:
                continue
            if len(s) <= 3 and out:
                # a splitter can still yield a stub ("J."); dropping it loses the
                # initial, so glue it back onto the sentence it belongs to
                out[-1] = out[-1] + " " + s
                continue
            if len(s) > 3:
                out.append(s)
    return out


def hits(text: str, words):
    low = " " + text.lower() + " "
    return [w for w in words if re.search(r"\b" + re.escape(w) + r"\b", low)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--draft", required=True)
    ap.add_argument("--facts", required=True)
    ap.add_argument("--bib", default=None)
    ap.add_argument("--claims", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    draft = open(args.draft, encoding="utf-8", errors="replace").read()
    facts_raw = open(args.facts, encoding="utf-8", errors="replace").read()
    facts_norm = norm(facts_raw)

    bib_keys = set()
    if args.bib and os.path.isfile(args.bib):
        bib_text = open(args.bib, encoding="utf-8", errors="replace").read()
        bib_keys = {m.group(1) for m in BIBKEY_RE.finditer(bib_text)}

    ledger = {}
    if args.claims and os.path.isfile(args.claims):
        raw = json.load(open(args.claims, encoding="utf-8"))
        items = raw if isinstance(raw, list) else raw.get("claims", [])
        for it in items:
            ledger[it.get("id")] = it

    sentences = split_sentences(draft)
    issues = []
    rows = []

    for idx, s in enumerate(sentences, start=1):
        sid = f"C{idx:03d}"
        entry = ledger.get(sid, {})
        cites = [k.strip() for m in CITE_RE.finditer(s) for k in m.group(1).split(",") if k.strip()]
        judgement = any(m in s for m in JUDGMENT_MARKERS) or entry.get("source") == "author-judgment"
        strong = hits(s, STRONG)
        filler = hits(s, FILLER)
        nums = re.findall(r"(?<![\w.])\d+(?:\.\d+)?%?", s)

        for k in cites:
            if bib_keys and k not in bib_keys:
                issues.append({"sentence": sid, "code": "unknown_citation",
                               "detail": f"\\cite{{{k}}} 不在文献库中"})

        if filler:
            issues.append({"sentence": sid, "code": "filler_background",
                           "detail": f"空转铺垫：{filler[:3]}"})
        elif not cites and not nums and hits(s, IMPORTANCE_WORDS):
            # paraphrased filler: nothing to check it against -- no citation, no
            # number, no proper noun -- only an assertion that the topic matters
            issues.append({"sentence": sid, "code": "filler_background",
                           "detail": "只有重要性断言，没有引用/数据/专名可核"})

        needs_evidence = bool(strong or nums) and not judgement
        quote = entry.get("evidence_quote", "")
        verified = bool(quote) and norm(quote) in facts_norm
        if needs_evidence and not verified:
            issues.append({"sentence": sid, "code": "unsupported_claim",
                           "detail": ("强断言/含数字但无可核验出处：" + ",".join(strong[:3])) if strong
                                     else "含数字但无可核验出处"})
        if entry and quote and not verified:
            issues.append({"sentence": sid, "code": "evidence_not_found",
                           "detail": "声明的证据摘句在事实底稿中找不到"})
        if not entry:
            issues.append({"sentence": sid, "code": "unmapped_sentence",
                           "detail": "该句未在 claims 账本中登记"})

        rows.append({
            "id": sid, "sentence": s, "cites": cites,
            "strong_claim": bool(strong), "judgement": judgement,
            "evidence_quote": quote, "evidence_verified": verified,
            "has_number": bool(nums),
        })

    cited_all = {k for r in rows for k in r["cites"]}
    uncited = sorted(bib_keys - cited_all) if bib_keys else []
    if uncited:
        issues.append({"sentence": "-", "code": "uncited_reference",
                       "detail": f"{len(uncited)} 条文献未被引用：{uncited[:8]}"})

    errors = [i for i in issues if i["code"] in
              ("unknown_citation", "unsupported_claim", "evidence_not_found",
               "unmapped_sentence")]
    report = {
        "ok": not errors,
        "sentences": len(sentences),
        "cites": len(cited_all),
        "bib_keys": len(bib_keys),
        "counts": dict(Counter(i["code"] for i in issues)),
        "issues": issues,
        "rows": rows,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(json.dumps({k: report[k] for k in ("ok", "sentences", "cites", "bib_keys", "counts")},
                     ensure_ascii=False, indent=2))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
