#!/usr/bin/env python3
"""Step 1: static checks on a LaTeX project -- no TeX installation required.

Compiling is the authoritative check, but it is slow, needs a TeX distribution, and
its first error often hides the next ten.  These checks run in milliseconds and catch
the classes of mistake that account for most broken builds:

  undefined \\ref / \\cite      duplicated labels       unbalanced braces
  environments that never close   \\usepackage after \\begin{document}
  duplicate package loads         \\cite without a bibliography

Every finding carries a file and a line so it can be opened directly.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

TEX_EXT = (".tex", ".ltx", ".cls", ".sty")
LABEL_RE = re.compile(r"\\label\{([^}]*)\}")
REF_RE = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref|pageref)\{([^}]*)\}")
CITE_RE = re.compile(r"\\[cC]ite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}")
USEPKG_RE = re.compile(r"\\usepackage(?:\[[^\]]*\])?\{([^}]*)\}")
BIBLIO_RE = re.compile(r"\\(bibliography|addbibresource)\s*(?:\[[^\]]*\])?\{([^}]*)\}")
BEGIN_DOC_RE = re.compile(r"\\begin\{document\}")
BEGIN_ENV_RE = re.compile(r"\\begin\{([^}]*)\}")
END_ENV_RE = re.compile(r"\\end\{([^}]*)\}")
INCLUDE_RE = re.compile(r"\\(?:input|include|subfile)\{([^}]*)\}")
BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}")
BIBKEY_RE = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,")


def strip_comments(line: str) -> str:
    out, i = [], 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            out.append(line[i:i + 2])
            i += 2
            continue
        if ch == "%":
            break
        out.append(ch)
        i += 1
    return "".join(out)


def read_tex_files(root: str):
    base = os.path.dirname(os.path.abspath(root)) or "."
    files = {}
    for name in sorted(os.listdir(base)):
        if name.endswith(TEX_EXT):
            p = os.path.join(base, name)
            try:
                files[name] = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                pass
    bibs = {}
    for name in sorted(os.listdir(base)):
        if name.endswith(".bib"):
            p = os.path.join(base, name)
            try:
                bibs[name] = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                pass
    return base, files, bibs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True, help="main .tex file")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isfile(root):
        raise SystemExit(f"main tex not found: {root}")

    base, files, bibs = read_tex_files(root)
    issues = []

    def add(sev, code, msg, file=None, line=None):
        issues.append({"severity": sev, "code": code, "message": msg,
                       "file": file, "line": line})

    labels: dict[str, list] = defaultdict(list)
    refs: list[tuple[str, str, int]] = []
    cites: list[tuple[str, str, int]] = []
    packages: dict[str, list] = defaultdict(list)
    env_stack = []
    doc_started = False
    bib_items = set()
    for name, text in bibs.items():
        for m in BIBKEY_RE.finditer(text):
            bib_items.add(m.group(1))
    for name, text in files.items():
        for m in BIBITEM_RE.finditer(text):
            bib_items.add(m.group(1))

    for name, text in files.items():
        depth = 0
        for lineno, raw in enumerate(text.splitlines(), start=1):
            line = strip_comments(raw)
            depth += line.count("{") - line.count("}")
            for m in LABEL_RE.finditer(line):
                labels[m.group(1)].append((name, lineno))
            for m in REF_RE.finditer(line):
                for key in m.group(1).split(","):
                    refs.append((name, key.strip(), lineno))
            for m in CITE_RE.finditer(line):
                for key in m.group(1).split(","):
                    cites.append((name, key.strip(), lineno))
            for m in USEPKG_RE.finditer(line):
                for pkg in m.group(1).split(","):
                    packages[pkg.strip()].append((name, lineno))
                if doc_started:
                    add("error", "package_after_document",
                        f"\\usepackage{{{m.group(1)}}} after \\begin{{document}}", name, lineno)
            if BEGIN_DOC_RE.search(line):
                doc_started = True
            for m in BEGIN_ENV_RE.finditer(line):
                env_stack.append((m.group(1), name, lineno))
            for m in END_ENV_RE.finditer(line):
                env = m.group(1)
                if env_stack and env_stack[-1][0] == env:
                    env_stack.pop()
                elif any(e[0] == env for e in env_stack):
                    while env_stack and env_stack[-1][0] != env:
                        e, f, ln = env_stack.pop()
                        add("error", "unclosed_env", f"\\begin{{{e}}} never closed", f, ln)
                    env_stack.pop()
                else:
                    add("error", "stray_end", f"\\end{{{env}}} without matching begin", name, lineno)
        if depth != 0:
            add("error", "brace_balance", f"brace balance {depth:+d} at end of file", name, None)

    for env, f, ln in env_stack:
        add("error", "unclosed_env", f"\\begin{{{env}}} never closed", f, ln)

    for key, where in labels.items():
        if len(where) > 1:
            f, ln = where[0]
            add("error", "duplicate_label", f"label '{key}' defined {len(where)} times", f, ln)

    known = set(labels)
    for f, key, ln in refs:
        if key and key not in known and not key.startswith("#"):
            add("warning", "undefined_ref", f"\\ref{{{key}}} has no matching \\label", f, ln)

    has_bib = any(BIBLIO_RE.search(strip_comments(t)) for t in files.values())
    for f, key, ln in cites:
        if key and bib_items and key not in bib_items:
            add("error", "missing_cite", f"\\cite{{{key}}} not found in any .bib", f, ln)
        if key and not bib_items and not has_bib:
            add("warning", "no_bibliography", "\\cite used but no bibliography configured", f, ln)

    for pkg, where in packages.items():
        if len(where) > 1:
            f, ln = where[0]
            add("warning", "duplicate_package", f"package '{pkg}' loaded {len(where)} times", f, ln)

    sev = Counter(i["severity"] for i in issues)
    result = {
        "root": root,
        "files": sorted(files),
        "bib_files": sorted(bibs),
        "stats": {
            "files": len(files),
            "labels": len(labels),
            "refs": len(refs),
            "cites": len(cites),
            "bib_items": len(bib_items),
            "packages": len(packages),
        },
        "issues": issues,
        "counts": dict(sev),
        "ok": sev.get("error", 0) == 0,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    print(json.dumps({k: result[k] for k in ("stats", "counts", "ok")}, ensure_ascii=False, indent=2))
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
