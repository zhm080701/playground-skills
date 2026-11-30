#!/usr/bin/env python3
"""Step 1: trace every number in a Methods section back to a source file.

The characteristic failure of a methods section is not vagueness -- it is a number
that reads perfectly and exists nowhere.  "We train for 12 epochs" when the config
says 10 is invisible to a reader and fatal to reproducibility.

So each numeric token in the draft is looked up in the source material (config, logs,
notes).  A value that is absent, or present with a different unit, is an error.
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

NUM_UNIT_RE = re.compile(
    # allow a trailing period after the unit ("5 ppm.") but not another decimal ("1.2.3")
    r"(?<![\w.])(\d+(?:\.\d+)?)\s*(%|[a-zA-Zµμ°]{1,6}/?[a-zA-Z]{0,4})?(?![\w])(?!\.\d)"
)
AMBIGUOUS = ["several", "some", "a few", "many", "various", "numerous",
             "approximately", "about", "roughly", "若干", "多个", "大约", "左右"]

UNIT_ALIASES = {
    "sec": "s", "secs": "s", "second": "s", "seconds": "s",
    "gb": "gb", "gib": "gb", "mb": "mb", "tb": "tb",
    "epoch": "epoch", "epochs": "epoch", "step": "step", "steps": "step",
    "hour": "h", "hours": "h", "hr": "h", "h": "h",
    "minute": "min", "minutes": "min", "min": "min",
}

UNIT_WORDS = {
    "%", "s", "ms", "us", "ns", "h", "min", "hr", "hour", "hours", "minute",
    "minutes", "second", "seconds", "day", "days", "week", "weeks",
    "gb", "mb", "tb", "kb", "gib", "mib", "tib", "b", "bit", "bits", "byte", "bytes",
    "epoch", "epochs", "step", "steps", "iter", "iters", "iteration", "iterations",
    "batch", "batches", "layer", "layers", "head", "heads", "dim", "dims",
    "image", "images", "sample", "samples", "token", "tokens", "param", "params",
    "gpu", "gpus", "node", "nodes", "core", "cores", "thread", "threads",
    "fps", "hz", "khz", "mhz", "ghz", "x", "k", "m",
    # electrical / chemical / optical units that used to be silently ignored
    "mah", "ah", "wh", "kwh", "mv", "kv", "ma", "ka", "ohm", "deg", "degc",
    "ppm", "ppb", "rpm", "db", "dba", "lux", "lumen", "candela",
    "mol", "mm", "cm", "km", "nm", "um", "ml", "ul", "mg", "ug", "ng", "kg",
    "pa", "kpa", "mpa", "gpa", "bar", "atm", "mmhg", "psi",
}

# Words that commonly follow a number and are not units.  Without this list,
# "64 and learning rate" records "and" as a unit and every sentence mismatches.
STOPWORDS = {
    "and", "with", "the", "into", "for", "per", "of", "on", "in", "at", "to",
    "by", "is", "are", "was", "were", "that", "this", "which", "than", "from",
    "over", "under", "each", "all", "any", "most", "out", "up", "as", "or",
    "but", "we", "it", "its", "their", "our", "can", "may", "then", "when",
    "where", "while", "after", "before", "between", "across", "about", "via",
}

RANGE_RE = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)\s*(?:-|–|—|~|to)\s*(\d+(?:\.\d+)?)(?![\w.])"
)


def norm_unit(u: str) -> str:
    if not u:
        return ""
    u = u.strip().lower()
    return UNIT_ALIASES.get(u, u)


def unit_of(cand: str) -> str:
    """A following word counts as a unit only if it looks like one.

    Three cases:
      * explicit unit symbols (%, µ, °) -- always a unit
      * a known unit word (gb, epoch, mah, ppm ...)
      * a short unknown alpha token that is not an ordinary English word -- kept as a
        unit so it is *checked* instead of silently dropped.  Before this, "1200 mAh"
        was recorded as "1200" with no unit, so the unit was never verified at all.
    """
    if not cand:
        return ""
    c = cand.strip()
    if any(sym in c for sym in ("%", "µ", "μ", "°")):
        return norm_unit(c)
    n = norm_unit(c)
    if n in UNIT_WORDS:
        return n
    if n.isalpha() and len(n) <= 5 and n not in STOPWORDS:
        return n
    return ""


def read_lines(path):
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh, start=1):
                out.append((os.path.basename(path), i, line.rstrip("\n")))
    except OSError:
        pass
    return out


def load_sources(paths):
    """-> (lines, index of value -> [(file, line, units, text)])."""
    lines = []
    for p in paths:
        if os.path.isdir(p):
            for name in sorted(os.listdir(p)):
                fp = os.path.join(p, name)
                if os.path.isfile(fp) and os.path.getsize(fp) < 5_000_000:
                    lines.extend(read_lines(fp))
        elif os.path.isfile(p):
            lines.extend(read_lines(p))
    index = {}
    for f, ln, text in lines:
        # a unit can follow the number ("3.5 h") or sit in front of it as a key
        # ("epochs: 10", "gpu_memory: 40 GB") -- both are provenance
        label = re.match(r"\s*([A-Za-z_][\w-]*)\s*[:=]", text)
        label_unit = norm_unit(label.group(1)) if label else ""
        for m in NUM_UNIT_RE.finditer(text):
            val, unit = m.group(1), unit_of(m.group(2) or "")
            units = {u for u in (unit, label_unit) if u}
            index.setdefault(val, []).append((f, ln, units, text.strip()[:120]))
    return lines, index


def split_sentences(text):
    out = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para or para.startswith("#"):
            continue
        for s in re.split(r"(?<=[.!?。！？])\s+", para):
            if len(s.strip()) > 3:
                out.append(s.strip())
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--draft", required=True)
    ap.add_argument("--sources", nargs="+", required=True)
    ap.add_argument("--checklist", default=None, help="JSON list of required items")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    draft = open(args.draft, encoding="utf-8", errors="replace").read()
    _lines, index = load_sources(args.sources)

    checklist = []
    if args.checklist and os.path.isfile(args.checklist):
        checklist = json.load(open(args.checklist, encoding="utf-8")).get("items", [])

    issues, rows = [], []
    for sent in split_sentences(draft):
        for m in NUM_UNIT_RE.finditer(sent):
            val, unit = m.group(1), unit_of(m.group(2) or "")
            ctx = sent[max(0, m.start() - 45):m.end() + 45].strip()
            hits = index.get(val, [])
            if not hits:
                shown = (val + " " + unit).strip()
                issues.append({"code": "untraced_number", "value": val, "unit": unit,
                               "detail": "数值 " + shown + " 在材料中找不到出处"})
                rows.append({"value": val, "unit": unit, "status": "untraced",
                             "source": "", "context": ctx})
                continue
            same_unit = [h for h in hits if not unit or unit in h[2]]
            if unit and not same_unit:
                got = sorted({u for h in hits for u in h[2]})
                if unit in UNIT_WORDS:
                    detail = (val + " 在材料中的单位是 " + str(got or ["(无)"]) +
                              "，草稿写成 " + unit)
                    issues.append({"code": "unit_mismatch", "value": val, "unit": unit,
                                   "detail": detail})
                    rows.append({"value": val, "unit": unit, "status": "unit_mismatch",
                                 "source": hits[0][0] + ":" + str(hits[0][1]),
                                 "context": ctx})
                else:
                    # unknown unit word: cannot call it wrong, but must not pretend
                    # it was verified either
                    issues.append({"code": "unverified_unit", "value": val, "unit": unit,
                                   "detail": val + " 的单位 '" + unit +
                                             "' 不在已知单位表中，未能核对"})
                    rows.append({"value": val, "unit": unit, "status": "unverified_unit",
                                 "source": hits[0][0] + ":" + str(hits[0][1]),
                                 "context": ctx})
            else:
                src = (same_unit or hits)[0]
                rows.append({"value": val, "unit": unit, "status": "traced",
                             "source": src[0] + ":" + str(src[1]), "context": ctx})

    # A range must appear *as a range* in the material.  Checking endpoints only
    # passes when "10" and "12" come from two unrelated settings -- which is exactly
    # how a fabricated interval slips through.
    for m in RANGE_RE.finditer(draft):
        a, b = m.group(1), m.group(2)
        found = False
        for _f, _ln, text in _lines:
            if a in text and b in text and RANGE_RE.search(text):
                found = True
                break
        if not found:
            issues.append({"code": "range_unverified", "value": a + "-" + b, "unit": "",
                           "detail": "区间 " + a + "–" + b + " 在材料中没有作为区间出现，"
                                     "端点可能来自不同参数"})

    for word in AMBIGUOUS:
        for _m in re.finditer(r"\b" + re.escape(word) + r"\b", draft, re.I):
            issues.append({"code": "ambiguous_quantity", "value": word, "unit": "",
                           "detail": "含糊量词 '" + word + "' 未给出具体取值"})

    low = draft.lower()
    missing = []
    for item in checklist:
        name = item.get("name", "")
        keys = item.get("keywords", [name])
        if not any(k.lower() in low for k in keys if k):
            missing.append(name)
    if missing:
        issues.append({"code": "checklist_missing", "value": "", "unit": "",
                       "detail": "缺少应报项：" + str(missing)})

    errors = [i for i in issues if i["code"] in ("untraced_number", "unit_mismatch")]
    report = {
        "ok": not errors,
        "numbers": len(rows),
        "traced": sum(1 for r in rows if r["status"] == "traced"),
        "counts": dict(Counter(i["code"] for i in issues)),
        "issues": issues,
        "rows": rows,
        "checklist": {"items": len(checklist), "missing": missing},
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(json.dumps({k: report[k] for k in ("ok", "numbers", "traced", "counts")},
                     ensure_ascii=False, indent=2))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
