---
name: reference-audit
description: 审计 LaTeX 工程的参考文献与正文引用是否一致，并导出可用的清洗后文献库。当任务涉及参考文献管理、\cite 与 .bib 对不上、条目重复、格式统一或参考文献排序时使用。产出 clean.bib、references.md（按首次引用排序）、audit.md、issues.csv 与 result.json，每条问题定位到具体的引用键。
---

# 参考文献与引用管理

参考文献出错的典型形态不是"编译失败"，而是**编译通过、PDF 也好看，但文献是错的**：一个键被两条不同条目抢用、一条条目没有任何正文引用、年份写成 `82` 于是原样渲染成 (82)、同一篇论文以两个键各出现一次。

这些错都不会让 TeX 报错。本 Skill 用文件之间的事实比对把它们找出来。

## 何时使用

- 投稿前检查参考文献是否干净。
- `\cite` 与 `.bib` 对不上（缺条目、多条目、重复键）。
- 要把散乱的 `.bib` 统一格式、按引用顺序重排。
- 要确认"正文引用的每一篇都在库里，库里的每一篇都被引用"。

不适用：从 PDF 逆向生成 `.bib`、跨库去重（需要联网查 DOI）、期刊格式排版。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束（含 `case_id`） |
| `task.md` | 任务说明 |
| LaTeX 工程 | 主 `.tex` + 同目录 `.bib` |

扫描范围是主文件同目录的所有 `.tex` 与 `.bib`。

## 输出契约（`/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`stats`、`counts`、`uncertainty` |
| `clean.bib` | 重新生成：一键一条、字段顺序固定、去重 |
| `references.md` | 按首次引用排序的成文参考文献表 |
| `audit.md` | 问题表（级别/类别/键/说明） |
| `issues.csv` | 机器可读的问题清单 |

## 三步调用

`SKILL_DIR` = 本文件所在目录。

```bash
python3 "$SKILL_DIR/scripts/bibaudit.py" --root /app/work/main.tex --out /app/work/graph.json
python3 "$SKILL_DIR/scripts/emit.py" --graph /app/work/graph.json --out /app/output --case /input/case.json
```

`bibaudit.py` 非零退出表示有 `error` 级问题；`emit.py` 据此给 `status=partial`。

## 查什么

| code | 含义 | 严重度 |
|-|-|-|
| `missing_entry` | 正文 `\cite{k}` 但 `.bib` 无此键 | error |
| `duplicate_key` | 同一个键定义了两次 | error |
| `duplicate_entry` | 同一 DOI，或同一标题且**同一第一作者** | error |
| `possible_duplicate_title` | 同一标题但第一作者不同（可能是不同论文，也可能是挂错键） | warning |
| `missing_field` | 按条目类型缺必填字段（article 需 author/title/journal/year） | error |
| `bad_year` | 年份不是四位（`82` 会原样渲染） | error |
| `bad_doi` | DOI 不匹配 `10.xxxx/...` | error |
| `pages_reversed` | 页码范围倒置（`252--231`） | error |
| `bad_arxiv` | arXiv 号格式可疑 | warning |
| `uncited_entry` | 条目存在但正文从未引用 | warning |

## 硬规则

1. **不补造元数据。** 缺字段就报缺字段，绝不联网"补一个看起来对的 DOI"。
2. **不动正文。** 只报告引用问题，不擅自删改用户正文里的 `\cite`。
3. **`clean.bib` 必须可复现。** 同一输入两次生成内容一致（字段顺序固定、按引用顺序排列）。
4. **`status` 如实。** 有 error 就是 `partial`，并在 `uncertainty` 里列出缺条目与未引用条目。

## `@string` 宏

`@string{prl = "Phys. Rev. Lett."}` 会被解析成宏，字段里写 `journal = prl` 渲染时展开；`#` 拼接（`prl # " 71"`）也支持。不展开的话，参考文献会直接印成 "prl, 71, (2020)"。

宏不区分大小写；找不到的宏原样保留，并在该字段上体现出来（便于人工发现）。

## 异常处理

| 情况 | 处置 |
|-|-|
| 无 `.bib` 但正文有 `\cite` | 全部报 `missing_entry`，并提示检查 `\bibliography{}` 是否指对文件 |
| `\cite` 用了 `\citep`/`\citet` | 已在匹配列表内；自定义引用命令需在报告里说明未识别 |
| 条目用 `@string` 宏 | 目前不做宏展开，字段值可能保留宏名，报告里标注 |
| 同一 `.bib` 被多个工程共用 | 只按当前目录审计，跨工程重复需人工合并 |
| 含 `\nocite{*}` | 会把全部条目视为已引用，报告里提示该情况 |
| 编码非 UTF-8 | 以 replace 读入，报告中标注可能有个别字符损坏 |
| 条目数极大（>2000） | 仍可运行；`references.md` 会很长，建议只要 `clean.bib` |

## 自查清单

- [ ] `bibaudit.py` 退出码 0，或所有 error 已处理并在 `uncertainty` 说明。
- [ ] `missing_entry` 为 0（这是最硬的一条）。
- [ ] `clean.bib` 条目数 = 原 `.bib` 去重后的条目数。
- [ ] `references.md` 顺序与正文首次引用顺序一致。
- [ ] `result.json.status` 与审计结论一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 无第三方依赖；不需要 TeX、不联网。
