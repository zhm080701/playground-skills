---
name: paper-note-cards
description: 把论文整理成带页级锚点的结构化笔记卡。当任务要求做论文卡片、章节摘要、知识点清单或可检索笔记，并且每条结论都要能回到原文页码时使用。产出 notes.md、cards.csv（可跨论文并排比较）、coverage.md 与 result.json，锚点或字段缺失会被判错。
---

# 论文笔记卡：每条结论都能回到原文

读完一篇论文写下的笔记，最大的问题是**用不上**：三个月后看到"该工作提出了一个有效的方法"，却不知道这句话从哪来、是不是自己当时的误读。

本 Skill 把笔记做成"卡片 + 锚点"：每张卡必须带页码和一句原文摘句，摘句要能在该页找到；卡片里出现的数字，必须出现在那句摘句里。

## 何时使用

- 读论文做结构化笔记（研究问题 / 数据 / 方法 / 发现 / 局限）。
- 需要多篇论文并排比较（统一字段的卡片表）。
- 需要"这句话原文在哪一页"的可核验笔记。

不适用：写综述（用 `intro-grounding`）、做精确数值提取（用 `methods-number-trace`）。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束（含 `case_id`） |
| 论文正文 | 二选一：`structure.json`（解析器输出，带 page 字段）或带 `[[p.N]]` 标记的纯文本 |
| `cards.json` | 笔记卡（模型写） |

## 输出契约（`/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`stats`、`counts`、`uncertainty` |
| `notes.md` | 按字段分组的可读笔记 |
| `cards.csv` | 卡片表：id/field/page/status/text/quote |
| `coverage.md` | 字段覆盖与锚点问题 |

## 三步调用

`SKILL_DIR` = 本文件所在目录。

```bash
python3 "$SKILL_DIR/scripts/verify_notes.py" --cards /app/work/cards.json \
        --structure /app/work/structure.json \
        --fields question,method,findings,limitations --out /app/work/report.json
python3 "$SKILL_DIR/scripts/emit.py" --report /app/work/report.json \
        --out /app/output --case /input/case.json
```

`verify_notes.py` 非零退出即为不可交付。

## 卡片格式

```json
{
  "paper": {"title": "…", "authors": "…", "year": 1998, "venue": "…", "kind": "theory"},
  "cards": [
    {
      "id": "N01",
      "field": "question",
      "text": "能否用超引力描述大 N 规范场论的低能行为。",
      "anchor": {"page": 2, "quote": "In this paper we consider theories that are obtained by decoupling theories on branes from gravity."}
    }
  ]
}
```

`field` 常用值：`question` / `data` / `method` / `findings` / `limitations` / `concept`。
理论类论文没有实验数据时，用 `--fields question,method,findings,limitations` 明确声明需要的字段，而不是硬塞一个 `data` 卡。

## 查什么

| code | 含义 | 严重度 |
|-|-|-|
| `missing_anchor` | 卡片没有页码或摘句 | error |
| `quote_not_found` | 摘句在该页找不到（会提示实际在第几页） | error |
| `unsupported_number` | 卡片文本里的数字不在摘句中 | error |
| `field_gap` | 缺少必需字段的卡片 | error |
| `duplicate_card` | 两张卡片内容重复 | warning |
| `fuzzy_match` | 摘句是近似匹配（≥0.90 相似度），已接受但标 `partial` | warning |

### 摘句匹配分三级

PDF 里的原文很少能逐字照抄：`super-` / `conformal` 会被断行拆开，`fi` 会被排成连字 `ﬁ`，作者打的连字符可能出现成短横线。这些都不改变句子，所以匹配不该因此失败：

| 级别 | 含义 | 处理 |
|-|-|-|
| `exact` | 归一空白与大小写后完全一致 | 通过 |
| `loose` | 只在连字符断行/连字/破折号/弯引号上有差异 | 通过，记入 `uncertainty` |
| `fuzzy` | 相似度 ≥0.90，可能有个别字符不同 | 通过但 `status=partial` |
| `none` | 找不到 | `quote_not_found`，报错 |

**归一化只用于匹配，不用于展示**：`notes.md` 与 `cards.csv` 里存的仍是原文摘句。

## 硬规则

1. **一卡一证据。** 没有锚点的卡片不写，或明确标 `[待补]`。
2. **摘句逐字。** 概括不是摘句；改写过的不算。
3. **卡片不引入数字。** 要写数值，必须在摘句里出现。
4. **字段按论文类型定。** 理论论文可以没有 `data`，但要在调用时声明。
5. **不评价。** 笔记记录论文说了什么，不写"这篇很好/很差"。

## 异常处理

| 情况 | 处置 |
|-|-|
| 没有结构文件也没有页码标记 | 拒绝：无法锚定，先跑解析（`pdf-structure-parser`）或加页码标记 |
| 摘句跨页 | 拆成两张卡，各锚一页 |
| 公式页 | 摘句取公式附近的文字描述，不硬转写公式 |
| 图表内容 | 锚到图注所在页，`field` 用 `concept` 或注明"图 N 题注" |
| 论文是扫描件 | 先 OCR；无文字层直接退出 |
| 同一段落在不同页重复 | 取首次出现的页 |

## 自查清单

- [ ] `verify_notes.py` 退出码 0。
- [ ] `cards.csv` 里每行都有 page 与 quote。
- [ ] 每张卡的 `status` 为 `ok`。
- [ ] 五个（或声明的）字段都有卡片。
- [ ] `result.json.status` 与核验结论一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 无第三方依赖；不联网。
