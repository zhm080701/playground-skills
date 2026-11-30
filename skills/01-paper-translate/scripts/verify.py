#!/usr/bin/env python3
"""Step 4: audit the translation against the source. This is the part that decides
whether the deliverable is trustworthy, so it checks things a reader cannot eyeball
at scale:

  coverage      every source block translated exactly once
  numbers       numeric tokens survive with the same multiplicity
  citations     [12] / Fig. 3 / Eq. (4) / Table 2 labels survive
  glossary      every locked term keeps its locked rendering
  untranslated  a block whose "translation" is still the English source
  leftovers     a Chinese field with no Chinese characters at all

Exit code is non-zero only for hard failures (missing/duplicate blocks, unlocked
term used inconsistently).  Softer issues are reported and downgrade status.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?:[%‰])?")
CITE_RE = re.compile(
    r"(?:Fig(?:ure)?|FIG(?:URE)?|Table|TABLE|Eq(?:uation)?|Eqs?\.|Ref\.|Section|Sec\.|Appendix)"
    r"\.?\s*\(?\d+(?:[a-z])?(?:[–-]\d+)?\)?"
)
BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def numbers(text: str):
    """Numeric tokens worth protecting: skip bare single digits that appear as words."""
    out = []
    for m in NUM_RE.findall(text or ""):
        t = m.strip()
        if len(t) >= 2 or "." in t:
            out.append(t)
    return out


def citations(text: str):
    t = norm(text)
    return [norm(x) for x in CITE_RE.findall(t)] + [norm(x) for x in BRACKET_RE.findall(t)]


def cjk_ratio(text: str) -> float:
    if not text:
        return 0.0
    return len(CJK_RE.findall(text)) / max(1, len(text))


LIGATURES = {"\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff", "\ufb03": "ffi",
             "\ufb04": "ffl"}
DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"


def loose(s: str) -> str:
    """Normalisation used for *matching* only: the PDF's typography must not decide
    whether a term is present.

    `ﬁ` for `fi`, an en-dash for a hyphen, a ligature, a stray U+FFFD -- none of that
    changes the word, and a glossary lookup should not fail because of it.
    """
    t = s or ""
    for lig, rep in LIGATURES.items():
        t = t.replace(lig, rep)
    for d in DASHES:
        t = t.replace(d, "-")
    t = t.replace("\ufffd", "")          # replacement char: glyph could not be mapped
    t = t.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", t).strip().lower()


def term_pattern(term: str):
    """Match the term, tolerating a plural or possessive ending.

    A strict word boundary misses "branes" for the term "brane", which is the most
    common form in a paper -- the glossary then silently stops applying.
    """
    base = re.escape(loose(term).strip())
    if not base:
        return re.compile(r"(?!x)x")
    return re.compile(r"(?<![A-Za-z0-9])" + base + r"(?:s|es|'s)?(?![A-Za-z0-9])", re.I)


def audit(blocks, glossary, translations, *, min_cjk=0.10):
    by_id = {b["block_id"]: b for b in blocks.get("blocks", [])}
    rows = {}
    duplicates = []
    for r in translations:
        bid = r.get("block_id")
        if bid in rows:
            duplicates.append(bid)
        rows[bid] = r

    missing = [bid for bid in by_id if bid not in rows]
    unknown = [bid for bid in rows if bid not in by_id]

    issues = []
    hard = []

    if duplicates:
        hard.append({"kind": "duplicate_block", "blocks": duplicates})
    if unknown:
        issues.append({"kind": "unknown_block_id", "blocks": unknown})

    terms = {t.get("src", ""): t for t in glossary.get("terms", []) if t.get("src")}
    term_violations = []
    number_gaps = []
    cite_gaps = []
    untranslated = []
    low_cjk = []
    empty = []
    used_terms = Counter()

    for bid, b in by_id.items():
        r = rows.get(bid)
        src = b.get("text", "")
        if not r:
            continue
        zh = norm(r.get("zh", ""))

        if not zh:
            empty.append(bid)
            continue

        if b.get("kind") != "reference":
            if zh.lower() == norm(src).lower():
                untranslated.append(bid)
            elif cjk_ratio(zh) < min_cjk and re.search(r"[A-Za-z]{3,}", src or ""):
                low_cjk.append(bid)

        src_nums = Counter(numbers(src))
        zh_nums = Counter(numbers(zh))
        lack = {k: v - zh_nums.get(k, 0) for k, v in src_nums.items() if v > zh_nums.get(k, 0)}
        if lack:
            number_gaps.append({"block_id": bid, "missing": dict(list(lack.items())[:8])})

        src_cites = Counter(citations(src))
        zh_cites = Counter(citations(zh))
        lack_c = {k: v - zh_cites.get(k, 0) for k, v in src_cites.items() if v > zh_cites.get(k, 0)}
        if lack_c:
            cite_gaps.append({"block_id": bid, "missing": dict(list(lack_c.items())[:6])})

        for src_term, entry in terms.items():
            if entry.get("scope") == "ignore":
                continue
            if not term_pattern(src_term).search(loose(src) if src else ""):
                continue
            used_terms[src_term] += 1
            target = entry.get("zh") or ""
            if target and target not in zh:
                term_violations.append({
                    "block_id": bid, "term": src_term, "expected": target,
                })

    if missing:
        hard.append({"kind": "untranslated_blocks", "count": len(missing),
                     "blocks": missing[:40]})
    if term_violations:
        hard.append({"kind": "glossary_violation", "count": len(term_violations),
                     "items": term_violations[:20]})

    for name, items in (("number_gap", number_gaps), ("citation_gap", cite_gaps)):
        if items:
            issues.append({"kind": name, "count": len(items), "items": items[:12]})
    for name, items in (("empty_translation", empty), ("untranslated_text", untranslated),
                        ("no_chinese", low_cjk)):
        if items:
            issues.append({"kind": name, "count": len(items), "blocks": items[:20]})

    unused = [t for t in terms if t not in used_terms]
    if unused:
        issues.append({"kind": "glossary_terms_unused", "count": len(unused),
                       "terms": unused[:15]})

    total = len(by_id)
    done = total - len(missing) - len(empty)
    status = "success"
    if hard:
        status = "partial"
    if hard and (missing or empty) and done == 0:
        status = "failed"
    if issues and status == "success":
        status = "partial"

    return {
        "status": status,
        "coverage": {
            "blocks": total,
            "translated": done,
            "missing": len(missing),
            "ratio": round(done / total, 4) if total else 0.0,
        },
        "checks": {
            "numbers": {"blocks_with_gaps": len(number_gaps)},
            "citations": {"blocks_with_gaps": len(cite_gaps)},
            "glossary": {"terms": len(terms), "violations": len(term_violations),
                         "unused": len(unused)},
            "untranslated": len(untranslated) + len(low_cjk) + len(empty),
        },
        "hard_failures": hard,
        "issues": issues,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--blocks", required=True)
    ap.add_argument("--glossary", required=True)
    ap.add_argument("--translations", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--strict", action="store_true", help="numbers/citation gaps become hard failures")
    args = ap.parse_args()

    load = lambda p: json.load(open(p, encoding="utf-8"))
    blocks = load(args.blocks)
    glossary = load(args.glossary)
    tr = load(args.translations)
    translations = tr if isinstance(tr, list) else tr.get("translations", [])

    rep = audit(blocks, glossary, translations)

    if args.strict:
        for kind in ("number_gap", "citation_gap"):
            for issue in rep["issues"]:
                if issue["kind"] == kind:
                    rep["hard_failures"].append(issue)
                    rep["status"] = "partial"

    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=2)

    print(json.dumps(rep, ensure_ascii=False, indent=2))
    sys.exit(0 if rep["status"] == "success" else 1)


if __name__ == "__main__":
    main()
