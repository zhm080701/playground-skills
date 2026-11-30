---
name: nanopub-assertions
description: 把论文结论拆成可判断真假的原子断言，并为每条绑定最小证据与来源元数据。当任务要求生成 Nanopublication、拆解断言、做断言校验或结构化知识导出时使用。产出 nanopubs.jsonld（带 @context）、assertions.csv、report.md 与 result.json；断言强度超过证据（限定词被删、量词被放大、数字无据）会被判错。
---

# Nanopublication：可判断真假的断言单元

一段结论不像一条事实。"这些困难可能与基态熵过大有关" 里至少有：困难存在、与熵有关、这是可能而非确定。把它整段塞进一个字段，下游无法判断哪部分可真可假。

本 Skill 把结论拆成若干条原子断言，每条绑定最小证据，并检查**断言的强度不超过证据的强度**。

## 何时使用

- 要把论文结论转成机器可读的断言库。
- 要校验已有断言是否被证据支持、是否被夸大。
- 要给断言补来源链路（论文、作者、年份、版本、标识符）。

不适用：写综述、做笔记卡（用 `paper-note-cards`）、精确数值提取。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束（含 `case_id`） |
| 论文正文 | 二选一：`structure.json`（解析器输出）或带 `[[p.N]]` 标记的纯文本 |
| `nanopubs.json` | 断言集（模型写） |

## 输出契约（`/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`stats`、`counts`、`uncertainty` |
| `nanopubs.jsonld` | 带 `@context` 的断言图，下游可直接解析 |
| `assertions.csv` | 扁平表：主谓宾 / 页码 / 证据类型 / 校验状态 |
| `report.md` | 质量报告 |

## 三步调用

`SKILL_DIR` = 本文件所在目录。

```bash
python3 "$SKILL_DIR/scripts/verify_nanopub.py" --nanopubs /app/work/nanopubs.json \
        --text /app/work/source.txt --out /app/work/report.json
python3 "$SKILL_DIR/scripts/emit.py" --report /app/work/report.json \
        --nanopubs /app/work/nanopubs.json --out /app/output --case /input/case.json
```

`verify_nanopub.py` 非零退出即为不可交付。

## 断言格式

```json
{
  "id": "NP02",
  "assertion": {"subject": "...", "predicate": "is conjectured to be dual to", "object": "...", "text": "..."},
  "evidence": {"page": 5, "quote": "……（逐字）", "kind": "direct"},
  "provenance": {"section": "2. D3 branes"},
  "pubinfo": {"paper_title": "...", "authors": "...", "year": 1998, "source_id": "arXiv:...", "version": "v3"}
}
```

`kind` 取 `direct`（原文直接支持）或 `inferred`（由原文推出，需人确认）。

## 查什么

| code | 含义 | 严重度 |
|-|-|-|
| `schema_incomplete` | 缺必需字段（含 pubinfo 的作者/年份/标识） | error |
| `evidence_not_on_page` | 证据摘句不在该页（提示实际页） | error |
| `number_not_in_evidence` | 断言里有证据中没有的数值 | error |
| `hedge_escalation` | 证据含限定词（may/might/could/can/conjecture），断言写成确定 | error |
| `overgeneralized` | 断言用全称词（all/every/所有），证据没有 | error |
| `quantifier_strengthened` | 证据是"某些"，断言写成"全部" | error |
| `not_atomic` | 断言含并列多子句、或 `which/while/but/whereas` 等从句，应拆分 | warning |
| `duplicate_assertion` | 两条断言内容重复 | warning |

### 强度守卫覆盖什么

**限定词**按短语匹配，不只看情态动词。覆盖 `may/might/could/can/would/should`、`suggest/indicate/appear/seem`、`likely/probably/possibly/plausible/arguably`、`approximately/about/roughly`、`conjecture/speculate`、`in our view / it is plausible / it seems / we argue`、`remains open / remains unclear`。

**原子性**除了标点（`, and`、`；`），还查从句：`which / while / whereas / although / but / thereby / so that / and thus / and therefore`。一句话里出现这些，往往藏着第二条断言。

## 硬规则

1. **一断言一真假。** 含"并且""同时"的句子要拆。
2. **强度不超过证据。** 证据说"可能"，断言就不能说"是"。这条是本 Skill 的核心。
3. **证据逐字。** 概括不是证据。
4. **数字必须在证据里。** 包括一位数（"3 倍"也是编造）。
5. **来源链完整。** 断言 → 证据 → 论文 → 作者/年份/版本，四段都要有。

## 异常处理

| 情况 | 处置 |
|-|-|
| 没有页码信息 | 拒绝：无法绑定证据位置 |
| 结论本身是复合句 | 拆成多条，每条单独锚定 |
| 证据跨页 | 取包含该句的一页；跨页句子拆开 |
| 公式/图表结论 | 锚到题注所在页，`kind=inferred` 并在 uncertainty 说明 |
| 论文自相矛盾 | 两条断言都保留，各带各的证据，并在 `uncertainty` 标注冲突 |
| 扫描件 | 先 OCR |

## 自查清单

- [ ] `verify_nanopub.py` 退出码 0。
- [ ] 每条断言都有 page + quote + pubinfo。
- [ ] `hedge_escalation`、`overgeneralized` 为 0。
- [ ] `nanopubs.jsonld` 能被 JSON 解析且 `@graph` 数量与断言数一致。
- [ ] `result.json.status` 与校验结论一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 无第三方依赖；不联网。
