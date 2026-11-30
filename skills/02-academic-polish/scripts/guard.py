#!/usr/bin/env python3
"""Step 2: the guard that stops polishing from quietly changing the science.

The dangerous edit is not a typo -- it is "suggests" becoming "shows", "associated
with" becoming "causes", or "approximately 3.2" losing its "approximately".  Those
read as improvements and change the claim.

So each unit is compared on four axes: numbers, citations, hedging strength and
negation.  A drop on any of them is an error, not a style note.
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
CITE_RES = [
    re.compile(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]"),
    re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{[^}]*\}"),
    re.compile(r"\\ref\{[^}]*\}|\\eqref\{[^}]*\}|\\autoref\{[^}]*\}"),
    re.compile(r"\b(?:Fig(?:ure)?|Table|Eq(?:uation)?|Section|Sec)\.?\s*\d+[a-z]?"),
]

HEDGES = [
    "may", "might", "could", "suggest", "suggests", "suggested", "indicate",
    "indicates", "indicated", "appear", "appears", "appeared", "seem", "seems",
    "seemed", "likely", "probably", "possibly", "potential", "potentially",
    "tend", "tends", "approximately", "roughly", "about", "consistent with",
    "associated with", "correlat", "is thought", "we believe", "presumably",
    "largely", "partly", "in part", "somewhat", "up to", "at most", "at least",
    # hedges of scope / conditions / frequency -- removing one of these quietly
    # turns a conditional claim into a general one
    "in principle", "in theory", "under certain conditions", "under some conditions",
    "to first order", "to leading order", "for simplicity", "we assume",
    "typically", "generally", "often", "mostly", "usually", "tends to",
    "on average", "in most cases", "subject to",
]
CAUSAL = ["causes", "caused", "cause", "leads to", "led to", "results in",
          "resulted in", "due to", "because of", "drives", "driven by", "proves",
          "prove", "demonstrates that", "shows that", "confirms that"]
NEGATIONS = ["not", "no", "never", "none", "neither", "nor", "cannot", "can't",
             "without", "fail", "fails", "failed", "absence", "lack", "lacks",
             "lack of", "does not", "do not", "did not", "is not", "are not",
             "was not", "were not", "unable"]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def similarity(a: str, b: str) -> float:
    from difflib import SequenceMatcher
    return SequenceMatcher(None, a or "", b or "").ratio()


def numbers(text: str):
    return Counter(t for t in NUM_RE.findall(text) if len(t) >= 2 or "." in t)


def citations(text: str):
    out = []
    for rex in CITE_RES:
        out.extend(norm(m) for m in rex.findall(text))
    return Counter(out)


def hits(text: str, lexicon):
    low = " " + text.lower() + " "
    return [w for w in lexicon if re.search(r"\b" + re.escape(w) + r"\b", low)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--units", required=True)
    ap.add_argument("--edits", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-ratio", type=float, default=0.55)
    args = ap.parse_args()

    units = json.load(open(args.units, encoding="utf-8"))["data"]
    ed = json.load(open(args.edits, encoding="utf-8"))
    edits = {e["id"]: e for e in (ed if isinstance(ed, list) else ed.get("edits", []))}

    issues = []
    checked = 0
    changed = 0

    for idx, u in enumerate(units):
        uid = u["id"]
        before = norm(u["text"])
        e = edits.get(uid)
        if not e:
            issues.append({"unit": uid, "code": "missing_edit_record",
                           "detail": "unit has no entry in edits.json"})
            continue
        after = norm(e.get("after", ""))
        if not after:
            issues.append({"unit": uid, "code": "empty_output",
                           "detail": "after is empty"})
            continue
        checked += 1
        if after != before:
            changed += 1

        # 0. alignment first: if this edit looks more like the *next* source
        # sentence, the id mapping has slipped and every later comparison is
        # between the wrong pair -- the numbers would "vanish" for no real reason
        if idx + 1 < len(units):
            nxt = norm(units[idx + 1]["text"])
            own_sim = similarity(before, after)
            cross_sim = similarity(nxt, after)
            if own_sim < 0.6 and cross_sim > own_sim + 0.15:
                issues.append({"unit": uid, "code": "possible_misalignment",
                               "detail": "改文更像下一句，编号可能错位"})

        # 1. numbers
        nb, na = numbers(before), numbers(after)
        lack = {k: nb[k] - na.get(k, 0) for k in nb if nb[k] > na.get(k, 0)}
        if lack:
            issues.append({"unit": uid, "code": "number_lost",
                           "detail": f"missing {lack}"})
        extra = {k: na[k] - nb.get(k, 0) for k in na if na[k] > nb.get(k, 0)}
        if extra:
            issues.append({"unit": uid, "code": "number_added",
                           "detail": f"new {extra}"})

        # 2. citations
        cb, ca = citations(before), citations(after)
        clack = {k: cb[k] - ca.get(k, 0) for k in cb if cb[k] > ca.get(k, 0)}
        if clack:
            issues.append({"unit": uid, "code": "citation_lost",
                           "detail": f"missing {list(clack)[:5]}"})

        # 3. hedging
        hb, ha = hits(before, HEDGES), hits(after, HEDGES)
        if hb and not ha:
            issues.append({"unit": uid, "code": "certainty_escalation",
                           "detail": f"hedge removed: {hb[:5]}"})
        elif len(ha) < len(hb):
            issues.append({"unit": uid, "code": "certainty_weakened_hedge",
                           "detail": f"hedges {hb} -> {ha}"})

        # 4. causal overreach
        kb, ka = hits(before, CAUSAL), hits(after, CAUSAL)
        if len(ka) > len(kb):
            issues.append({"unit": uid, "code": "causal_overreach",
                           "detail": f"causal language added: {ka}"})

        # 5. negation
        ob, oa = hits(before, NEGATIONS), hits(after, NEGATIONS)
        if len(oa) < len(ob):
            issues.append({"unit": uid, "code": "negation_lost",
                           "detail": f"negation {ob} -> {oa}"})

        # 6. content loss
        if before and len(after) / max(1, len(before)) < args.min_ratio:
            issues.append({"unit": uid, "code": "possible_content_loss",
                           "detail": f"length {len(before)} -> {len(after)}"})

        # 7. declared but not performed
        declares = bool((e.get("changes") or []))
        if declares and after == before:
            issues.append({"unit": uid, "code": "no_change_despite_record",
                           "detail": "changes[] declared but text identical"})
        if after != before and not declares:
            issues.append({"unit": uid, "code": "undocumented_change",
                           "detail": "text changed but no changes[] entry"})

    errors = [i for i in issues if i["code"] in
              ("number_lost", "number_added", "citation_lost", "certainty_escalation",
               "causal_overreach", "negation_lost", "empty_output",
               "missing_edit_record", "undocumented_change")]
    report = {
        "ok": not errors,
        "checked": checked,
        "changed": changed,
        "unchanged": checked - changed,
        "counts": dict(Counter(i["code"] for i in issues)),
        "issues": issues,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(json.dumps({k: report[k] for k in ("ok", "checked", "changed", "counts")},
                     ensure_ascii=False, indent=2))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
