# 最小调用示例

> **这是示例（example），不是正式案例结果。** 跑在一个 30 行的小 LaTeX 工程上，
> 用来演示接口与诊断行为。平台固定案例的结果由平台自己运行产生。

## 输入

一个最小 `article` 工程：`main.tex`（3 个 `\section`、1 个公式、1 个 `itemize`、1 条 `\cite`）+ `refs.bib`（1 条真实条目）。

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/texcheck.py" --root main.tex --out work/check.json
python3 "$SKILL_DIR/scripts/texbuild.py" --root main.tex --out work/build.json
python3 "$SKILL_DIR/scripts/emit.py" --check work/check.json \
        --build work/build.json --out output --case input/case.json
```

## 示意输出

```
output/
  result.json     status=partial（本机无 TeX，只跑了静态检查）
  report.md       诊断表
  issues.csv      问题清单
  change_log.md   未验证项
```

`result.json`（真实运行结果）：

```json
{
  "status": "partial",
  "build": { "engine": null, "status": "no_tex", "passes": 0, "pdf": null, "ok": false },
  "findings": { "total": 0, "errors": 0, "warnings": 0, "by_root_cause": {} },
  "uncertainty": ["no TeX distribution available: compile could not be verified, only static checks were run"]
}
```

## 一次真实失败的样子（负对照）

同一份工程里注入五处缺陷，`texcheck.py` 退出码 1，逐条给出位置：

```
error   stray_end        main.tex:36  \end{enumerate} without matching begin
error   unclosed_env     main.tex:33  \begin{itemize} never closed
error   duplicate_label  main.tex:21  label 'sec:method' defined 2 times
warning undefined_ref    main.tex:18  \ref{sec:missing} has no matching \label
error   missing_cite     main.tex:23  \cite{key-that-is-missing} not found in any .bib
```

`emit.py` 随即给出 `status=failed`（有 error 且没有 PDF）。修掉后同一工程静态检查退出码 0。

这条负对照是交付前必跑的：一个只会输出"通过"的检查器，和没有检查器是一回事。

## 没有 TeX 时的行为

`texbuild.py` 找不到 `latexmk`/`pdflatex`/`xelatex`/`lualatex` 时，不抛异常、不出假 PDF，而是：

```json
{ "engine": null, "status": "no_tex", "ok": false,
  "message": "no TeX distribution found (...); static checks in texcheck.py still apply" }
```

退出码 4，`emit.py` 据此把整体标成 `partial` 并写明未验证项。**降级可以，冒充不行。**

## 第二轮：第一次真跑编译

上一版的编译段从没在本机跑过（没有 TeX），只是"写好放在那里"。装了 MiKTeX 25.12 之后第一次真编译，立刻暴露出四个问题：

| 现象 | 原因 | 处理 |
|-|-|-|
| `latexmk` 立即失败、无日志、无诊断 | MiKTeX 的 `latexmk.exe` 依赖 Perl，本机没有 | 失败且无 PDF 时回退 `pdflatex`，并记录 `engine_notes` |
| 带 `.bib` 的工程引用永远 undefined | pdflatex 路线从不跑 `bibtex` | 第一轮后自动跑一次 bibtex |
| `sections/methods.tex:3` 变成 `methods.tex` | 路径被 `basename` 掉了 | 保留相对路径 |
| `eq:energy` 被报"未定义" | 编译中断，交叉引用根本没机会解析 | 这类警告加"编译中断"说明 |

修完后的真实结果：

```json
{ "engine": "latexmk", "engines_tried": ["latexmk", "pdflatex"], "passes": 3,
  "bibtex": "bibtex rc=0", "ok": true,
  "engine_notes": ["latexmk: no PDF produced (latexmk needs perl)"] }
```

故意写错的多文件工程则给出：

```
error   env_mismatch  main.tex:36  LaTeX Error: \begin{itemize} ... ended by \end{enumerate}
warning undefined_ref main.tex     undefined reference/citation: sec:missing（编译中断…）
```

一条真错误 + 带说明的引用警告，不再有"fatal"这种回声。
