---
name: academic-polish-guard
description: 学术语言润色，且保证润色没有改动事实。当任务要求修改论文/摘要/基金申请书的语法、用词、语气或中译英表达，同时必须守住数字、单位、引用编号、限定强度与否定范围时使用。逐句给出改前/改后/改动类型/理由，并用守卫脚本检查"结论是否被偷偷加强或削弱"，产出 polished.md、diff.md、changes.csv、result.json。
---

# 学术润色：改得对，也守得住

润色最危险的失败不是错别字，是**意思被悄悄改了**：`suggests` 变 `shows`、`associated with` 变 `causes`、`approximately 3.2` 丢掉 `approximately`、`could be` 变 `is`。这些改动读起来都更"利落"，但每一处都在加强结论。

所以本 Skill 的核心不是改写，而是：**改写之后，用脚本把"没改坏"这件事证明出来。**

## 何时使用

- 论文摘要、正文、审稿回复、基金申请书需要语言润色。
- 中译英稿件需要消除直译腔，但必须保留原意与限定。
- 需要交付"每处改动为什么改"的可审记录。

不适用：内容重写（增加论点）、结构重排（那是另一类任务）、纯语法检查（不需要改动记录）。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束（含 `case_id`、目标文体） |
| `task.md` | 任务说明与文体要求 |
| 待润色文本 | `.md` / `.tex` / `.txt`，路径以 `case.json` 为准 |

## 输出契约（`/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`stats`、`guard`、`uncertainty` |
| `polished.md` | 润色后的全文 |
| `diff.md` | 逐句改前/改后 + 改动条目 |
| `changes.csv` | 改动表：unit / type / reason / before / after |

## 四步调用

`SKILL_DIR` = 本文件所在目录。

### 1. 切句

```bash
python3 "$SKILL_DIR/scripts/segment.py" --source /input/paper.md --out /app/work/units.json
```

每句一个 `S001` 式编号，保留段落归属。`Fig.` / `et al.` / `[12]` 这类不会被误切。

### 2. 逐句改写（这一步由模型做）

读 `units.json`，为**每个**单元写一条记录，包括不改的（`after` 与原文相同、`changes` 为空）：

```json
{"id": "S001", "after": "……", "changes": [{"type": "grammar", "reason": "主谓一致"}]}
```

改动类型建议只用这几个：`grammar` / `word_choice` / `sentence_structure` / `connective` / `voice` / `terminology` / `concise`。理由要写"为什么这处该改"，不写"更通顺"。

### 3. 守卫检查

```bash
python3 "$SKILL_DIR/scripts/guard.py" --units /app/work/units.json \
        --edits /app/work/edits.json --out /app/work/guard.json
```

非零退出**不要靠改 `edits.json` 迁就**：先确认是真错，还是守卫误报。真错就改回原意；误报就按第 5 步在 `result.json` 里注明。

### 4. 出交付物

```bash
python3 "$SKILL_DIR/scripts/emit.py" --units /app/work/units.json \
        --edits /app/work/edits.json --report /app/work/guard.json \
        --out /app/output --case /input/case.json
```

## 守卫查什么

| code | 含义 | 严重度 |
|-|-|-|
| `number_lost` | 原文数字/百分比在改文中消失 | error |
| `number_added` | 改文出现原文没有的数字 | error |
| `citation_lost` | `[12]`、`\cite{}`、`Fig. 3` 丢失或改号 | error |
| `certainty_escalation` | 限定词全部消失（`suggests` 整句变断言） | error |
| `certainty_weakened_hedge` | 限定词数量下降 | warning |
| `causal_overreach` | 增加因果/证明类表述（`causes`、`proves`） | error |
| `negation_lost` | 否定词减少（`not` 被删） | error |
| `possible_content_loss` | 改文长度不足原文 55% | warning |
| `undocumented_change` | 文本改了但没有 `changes[]` 记录 | error |
| `no_change_despite_record` | 记了改动但文本没变 | warning |
| `possible_misalignment` | 改文更像下一句——编号可能整体错位 | warning |

### 限定强度看的不只是情态动词

`in principle`、`in theory`、`under certain conditions`、`to first order`、`for simplicity`、`typically/generally/often/mostly/usually` 都算限定。删掉其中任何一个，都是把有条件的结论说成普遍结论——这类词不在情态动词表里，但作用相同。

### 编号错位要先判

如果模型把两句合并、或整体错开一位，后面每一句的比对都是"拿 A 的改文比 B 的原文"，数字会莫名其妙"消失"。所以先比一次相似度：改文若明显更像下一句，报 `possible_misalignment`，提醒先修编号再谈改动质量。

误报是有的：同义替换（`approximately` → `about`）会让限定词计数下降但仍保留 hedging。这类按 warning 处理，在 `uncertainty` 里说明即可。

## 硬规则

1. **每个单元都要有记录**，不改也要写 `after` 等于原文。
2. **不加信息。** 不补文献、不补数据、不补限定条件。
3. **不加强结论。** 原文 hedging 在哪，改文就得在哪。
4. **不改术语。** 同一概念全篇一个说法；要改就全篇改并记录。
5. **改动必须可解释。** 每条 `changes` 都要能回答"为什么这处该改"。

## 异常处理

| 情况 | 处置 |
|-|-|
| 输入是 PDF | 先用 `pdf-structure-parser` 或 OCR 取文，再润色；不要把 PDF 二进制当文本 |
| 输入是 LaTeX | `segment.py` 会保留 `\cite{}`/`\ref{}` 原文；改文里不得删命令 |
| 中英混排 | 按段落统一语种，混排句子拆开处理 |
| 公式行 | 整行不动，`after` 与原文一致 |
| 守卫误报 | 在 `uncertainty` 写清哪条、为什么是误报，不要静默放过 |
| 文本过长 | 分批处理，但 `units.json` 必须一次切完，保证编号稳定 |

## 自查清单

- [ ] `guard.py` 退出码 0，或所有 error 已修。
- [ ] `changes.csv` 行数 ≥ 实际改动处数。
- [ ] `polished.md` 段落数与原文一致。
- [ ] 抽查 3 处改动，改文确实比原文好，且没丢限定。
- [ ] `result.json.status` 与守卫结论一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 无第三方依赖。
