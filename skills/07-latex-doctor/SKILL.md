---
name: latex-build-doctor
description: 诊断并修复 LaTeX 工程的编译问题。当任务要求编译论文/模板、定位编译错误、检查引用与标签、适配期刊模板或让构建可复现时使用。先做不依赖 TeX 的静态检查（未定义引用、重复标签、丢 cite、环境不配对、导言区错放），再按轮次编译并把日志解析成带文件名+行号+根因类别的条目，产出 report.md、issues.csv 与 result.json。
---

# LaTeX 编译诊断

编译失败时，TeX 给出的第一条 `!` 往往不是原因：一个在 `\begin{document}` 之后加载的宏包，会让后面十几行都报 `Undefined control sequence`。只盯着第一条错误修，会陷入"改一处、坏一处"。

本 Skill 把工作分成两段：**静态检查**（毫秒级、不需要 TeX）先扫掉结构性错误；**编译诊断**（需要 TeX 发行版）再处理真正的编译期问题，并把日志变成"文件:行号 + 根因类别"的清单。

## 何时使用

- 论文/学位论文模板编译不过，或报错看不懂。
- 要检查 `\ref`/`\cite` 是否都能对上、标签是否重复。
- 要把稿件迁进期刊模板并确认版式与必填项。
- 要让别人按说明复现同一份 PDF。

不适用：排版美学评审、内容写作润色、把 PDF 逆向成源码。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束（含 `case_id`、主文件路径） |
| `task.md` | 任务说明 |
| LaTeX 工程 | 主 `.tex` + 同目录的子文件、`.bib`、模板文件 |

**跑之前先看清工程边界**：`texcheck.py` 会扫描主文件同目录下所有 `.tex`，如果该目录同时放着互不相干的样例文件，它们会被算进同一工程。

## 输出契约（`/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`build`、`findings`、`uncertainty` |
| `report.md` | 按严重度排序的诊断表（级别/位置/问题/根因） |
| `issues.csv` | 机器可读的问题清单 |
| `change_log.md` | 未验证项与说明 |

## 三步调用

`SKILL_DIR` = 本文件所在目录。

### 1. 静态检查（不需要 TeX）

```bash
python3 "$SKILL_DIR/scripts/texcheck.py" --root /app/work/main.tex --out /app/work/check.json
```

非零退出说明有 `error` 级问题。这一步能抓：

| code | 含义 |
|-|-|
| `duplicate_label` | 同一 `\label` 定义多次（`\ref` 会跳到错误位置） |
| `undefined_ref` | `\ref` 找不到对应标签 |
| `missing_cite` | `\cite` 的键在 `.bib` 里不存在 |
| `unclosed_env` / `stray_end` | 环境没闭合 / 多出 `\end` |
| `brace_balance` | 文件末尾花括号不平衡 |
| `package_after_document` | `\usepackage` 出现在 `\begin{document}` 之后 |
| `duplicate_package` | 宏包重复加载 |

### 2. 编译诊断

```bash
python3 "$SKILL_DIR/scripts/texbuild.py" --root /app/work/main.tex --out /app/work/build.json
```

引擎按 `latexmk` → `pdflatex`/`xelatex`/`lualatex` 探测，**但"装着"不等于"能用"**：MiKTeX 自带 `latexmk.exe` 却依赖 Perl，没有 Perl 时它会立刻失败且不产出日志。所以首选引擎失败且没有 PDF 时自动回退到 `pdflatex`，并把 `engine_notes` 写进结果。`pdflatex` 路线最多 4 轮；工程里有 `.bib` 且没有 `.bbl` 时会先跑一次 `bibtex`——不跑的话引用永远是 undefined，报错会指错方向。

退出码 4 表示**本机没有 TeX**（这不是崩溃，会写成 `status=no_tex`）。

### 3. 出交付物

```bash
python3 "$SKILL_DIR/scripts/emit.py" --check /app/work/check.json \
        --build /app/work/build.json --out /app/output --case /input/case.json
```

## 硬规则

1. **每条问题必须有位置。** 没有文件与行号的报错不可执行，`texbuild.py` 会尽量从 `l.NN` 上下文里补；多文件工程保留相对路径（`sections/methods.tex:3`），不压成 basename。
2. **先修根因再修症状。** `undefined_control` 优先看是不是宏包缺失或加载顺序错，而不是给命令加保护。
3. **多轮编译要说明轮次。** 交叉引用与参考文献需要 2–3 轮收敛，只跑一轮就当通过是错的。
4. **没有 TeX 就说没有。** `status=partial` + `uncertainty` 写明"仅静态检查"，不许把静态通过冒充编译通过。
5. **不改内容。** 本 Skill 报告问题与位置，不替用户改写论文事实。
6. **编译中断时不当"源码有错"。** 编译一旦失败，交叉引用没机会解析；这类 `undefined_ref` 会带上"编译中断"的说明，免得读者去追一个不存在的问题。

## 异常处理

| 情况 | 处置 |
|-|-|
| 本机无 TeX | `texbuild.py` 退出码 4，`status=no_tex`；交付物标 `partial` |
| 主文件找不到 | 直接报错退出，不猜文件名 |
| 编译超时（>10 分钟） | 记录超时，`status=failed`，保留日志片段 |
| 日志里出现 `Emergency stop` | 归为 `runaway`，提示检查循环/缺 `\end` |
| 缺字体/宏包（网络装不了） | 归为 `missing_package`，在报告里写出缺的包名，不静默跳过 |
| 模板要求 XeLaTeX 而只有 pdfLaTeX | 报告引擎不匹配，不强行用错引擎出 PDF |
| 目录里混放不相关 `.tex` | 先隔离工程目录再跑，或在报告里声明扫描范围 |

## 自查清单

- [ ] `texcheck.py` 退出码 0，或所有 `error` 已修并复跑。
- [ ] `texbuild.py` 状态为 `success`，或 `no_tex` 已在 `uncertainty` 说明。
- [ ] `report.md` 每行都有 `文件:行号`。
- [ ] 引用/标签数量与正文一致（`stats.refs` 与 `stats.labels` 量级相符）。
- [ ] `result.json.status` 与（是否产出 PDF、是否有 error）一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 编译段可选：`latexmk` 或 `pdflatex`/`xelatex`/`lualatex` + 对应宏包。
- 无 Python 第三方依赖。
