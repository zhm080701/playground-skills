#!/usr/bin/env python3
"""Step 2: build the document and turn the log into located, classified findings.

A TeX log is not a list of errors -- it is a trace.  The first `!` line is often a
symptom ("Undefined control sequence") of a cause ten lines earlier (a package loaded
after \\begin{document}).  So the log is parsed into structured items with file, line
and a root-cause class, and multi-pass convergence is checked instead of trusting a
single run.

No TeX installed is a normal outcome, not a crash: it reports `no_tex` and says so.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

MAX_PASSES = 4

ROOT_CAUSE = [
    (re.compile(r"ended by \\end|environment .* ended by", re.I), "env_mismatch"),
    (re.compile(r"File `([^']+)' not found|package .* not found", re.I), "missing_package"),
    (re.compile(r"Undefined control sequence", re.I), "undefined_control"),
    (re.compile(r"Missing \$ inserted|Extra \}|Missing \}", re.I), "math_mode"),
    (re.compile(r"Reference .* undefined|Citation .* undefined", re.I), "undefined_ref"),
    (re.compile(r"Unicode character|inputenc|Invalid UTF-8", re.I), "encoding"),
    (re.compile(r"Fatal error occurred", re.I), "fatal"),
    (re.compile(r"TeX capacity exceeded|Emergency stop", re.I), "runaway"),
    (re.compile(r"Environment .* undefined", re.I), "undefined_env"),
    (re.compile(r"Missing \\begin\{document\}", re.I), "structure"),
]

LOG_ERR_RE = re.compile(r"^(?P<file>[^:\n]*?\.(?:tex|sty|cls|ltx|bib)):(?P<line>\d+):\s*(?P<msg>.+)$")
BANG_RE = re.compile(r"^!\s*(?P<msg>.+)$")
LNN_RE = re.compile(r"^l\.(?P<line>\d+)\s*(?P<ctx>.*)$")
UNDEF_REF_RE = re.compile(r"LaTeX Warning: (?:Reference|Citation) `(?P<key>[^']+)'.*undefined")
OVERFULL_RE = re.compile(r"Overfull \\hbox \((?P<pt>[\d.]+)pt too wide\).*lines? (?P<a>\d+)(?:--(?P<b>\d+))?")
RERUN_RE = re.compile(r"Rerun to get|There were undefined references|Label\(s\) may have changed")


def classify(msg: str) -> str:
    for pat, name in ROOT_CAUSE:
        if pat.search(msg):
            return name
    return "other"


def find_engine():
    for exe in ("latexmk", "pdflatex", "xelatex", "lualatex"):
        p = shutil.which(exe)
        if p:
            return exe, p
    return None, None


def run(cmd, cwd, timeout=240):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as exc:
        return 1, str(exc)


def parse_log(log_text: str, main_tex: str):
    issues = []
    lines = log_text.splitlines()
    for i, line in enumerate(lines):
        m = LOG_ERR_RE.match(line.strip())
        if m:
            issues.append({"severity": "error", "file": m.group("file"),
                           "line": int(m.group("line")), "message": m.group("msg").strip(),
                           "root_cause": classify(m.group("msg"))})
            continue
        b = BANG_RE.match(line.strip())
        if b:
            cause = classify(b.group("msg"))
            if cause == "fatal":
                # "==> Fatal error occurred, no output PDF file produced!" is the
                # consequence of an error already listed; reporting it again only
                # buries the real one
                continue
            ctx_line = None
            for j in range(i + 1, min(i + 6, len(lines))):
                ln = LNN_RE.match(lines[j].strip())
                if ln:
                    ctx_line = int(ln.group("line"))
                    break
            issues.append({"severity": "error", "file": main_tex,
                           "line": ctx_line, "message": b.group("msg").strip(),
                           "root_cause": cause})
            continue
        u = UNDEF_REF_RE.search(line)
        if u:
            issues.append({"severity": "warning", "file": main_tex, "line": None,
                           "message": f"undefined reference/citation: {u.group('key')}",
                           "root_cause": "undefined_ref"})
        o = OVERFULL_RE.search(line)
        if o:
            issues.append({"severity": "warning", "file": main_tex, "line": int(o.group("a")),
                           "message": f"overfull hbox: {o.group('pt')}pt too wide",
                           "root_cause": "layout"})
    # de-duplicate identical findings, and drop "fatal" lines: they are always the
    # consequence of an error already listed above them
    issues = [i for i in issues if i.get("root_cause") != "fatal"]
    seen, uniq = set(), []
    for it in issues:
        key = (it["severity"], it["file"], it["line"], it["message"])
        if key not in seen:
            seen.add(key)
            uniq.append(it)
    return uniq


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-aux", action="store_true")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isfile(root):
        raise SystemExit(f"main tex not found: {root}")
    base = os.path.dirname(root)
    main_tex = os.path.basename(root)
    job = os.path.splitext(main_tex)[0]

    engine, exe = find_engine()
    result = {"root": root, "engine": engine, "passes": 0, "pdf": None,
              "ok": False, "status": "unknown", "issues": [], "log": None}

    if not engine:
        result.update({"status": "no_tex", "ok": False,
                       "message": "no TeX distribution found (latexmk/pdflatex/xelatex/lualatex); "
                                  "static checks in texcheck.py still apply"})
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(4)

    log_path = os.path.join(base, job + ".log")
    pdf_path = os.path.join(base, job + ".pdf")
    log_text = ""
    tried = []
    bib_note = ""

    def fresh_log():
        return (open(log_path, encoding="utf-8", errors="replace").read()
                if os.path.isfile(log_path) else "")

    def pdflatex_loop(binary):
        nonlocal log_text, bib_note
        for n in range(1, MAX_PASSES + 1):
            _rc, out = run([binary, "-interaction=nonstopmode", "-file-line-error",
                            "-halt-on-error=0", main_tex], base)
            result["passes"] = n
            log_text = fresh_log() or out
            # citations never resolve without bibtex; a pdflatex-only loop reports
            # "Citation undefined" forever and blames the wrong thing
            if n == 1 and not bib_note:
                has_bib = any(f.endswith(".bib") for f in os.listdir(base))
                if has_bib and not os.path.isfile(os.path.join(base, job + ".bbl")):
                    bibtex = shutil.which("bibtex")
                    if bibtex:
                        brc, _bout = run([bibtex, job], base, timeout=180)
                        bib_note = "bibtex rc=%d" % brc
                    else:
                        bib_note = "bibtex not found"
                result["bibtex"] = bib_note
            if not RERUN_RE.search(log_text):
                break

    # An engine being installed is not the same as it working: MiKTeX ships
    # latexmk.exe but it needs perl, and fails instantly without it. So try the
    # preferred engine, and fall back when it produces nothing.
    for candidate in [engine] + (["pdflatex"] if engine != "pdflatex" else []):
        binary = shutil.which(candidate) if candidate != "latexmk" or exe else None
        if candidate == "latexmk":
            binary = exe
        if not binary:
            continue
        tried.append(candidate)
        if candidate == "latexmk":
            _rc, out = run([binary, "-pdf", "-interaction=nonstopmode",
                            "-file-line-error", main_tex], base, timeout=600)
            result["passes"] = 1
            log_text = fresh_log() or out
            if os.path.isfile(pdf_path):
                break
            reason = "no PDF produced"
            if "perl" in (out or "").lower():
                reason += " (latexmk needs perl)"
            result.setdefault("engine_notes", []).append("latexmk: " + reason)
            continue
        pdflatex_loop(binary)
        if os.path.isfile(pdf_path):
            break

    if len(tried) > 1:
        result["engines_tried"] = tried

    issues = parse_log(log_text, main_tex)
    if not os.path.isfile(pdf_path):
        # an aborted run never gets to resolve references; calling them "undefined"
        # as if the source were wrong sends the reader after the wrong problem
        for it in issues:
            if it["root_cause"] == "undefined_ref":
                it["message"] += "（编译中断，交叉引用可能因此未解析，先修前面的错误）"
    result["issues"] = issues
    result["pdf"] = pdf_path if os.path.isfile(pdf_path) else None
    if not result["pdf"] and not result["issues"]:
        tail = [ln for ln in (log_text or "").splitlines() if ln.strip()][-3:]
        result["message"] = ("no PDF and no parseable error; last log lines: " +
                             " / ".join(tail))[:400]
    result["ok"] = bool(result["pdf"]) and not any(i["severity"] == "error" for i in result["issues"])
    result["status"] = "success" if result["ok"] else "failed"
    result["log"] = os.path.basename(log_path) if os.path.isfile(log_path) else None

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: result[k] for k in ("engine", "passes", "ok", "status", "pdf")},
                     ensure_ascii=False, indent=2))
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
