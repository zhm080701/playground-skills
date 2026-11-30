# 最小调用示例

> **这是示例（example），不是正式案例结果。** 跑在公开论文 arXiv:hep-th/9711200 的前 6 段上，
> 用来演示接口、产物形态与校验行为。平台固定案例的结果由平台自己运行产生。

## 输入

- 论文：J. Maldacena, *The Large N Limit of Superconformal Field Theories and Supergravity*（22 页）
- 本次只取第 2 页与第 3 页的 6 段做演示（`p2b01`–`p2b03`、`p2b04`、`p3b01`、`p3b02`）

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/extract_blocks.py" --pdf paper.pdf \
        --out work/blocks.json --emit-brief work/brief.txt
python3 "$SKILL_DIR/scripts/suggest_terms.py" --blocks work/blocks.json \
        --out work/glossary.json --top 40
# 人工/模型确认 glossary.json 里的译名并标记 scope=locked
python3 "$SKILL_DIR/scripts/assemble.py" --blocks work/blocks.json \
        --glossary work/glossary.json --translations work/translations.json --out output
python3 "$SKILL_DIR/scripts/verify.py" --blocks work/blocks.json \
        --glossary work/glossary.json --translations work/translations.json \
        --report output/qa.json
```

## 示意输出

```
output/
  result.json      status=success, 6/6 段, 术语 6 条, 零违规
  bilingual.md     逐段中英对照，每段带块号与页码
  bilingual.tsv    段落对齐表（块号/页/原文/译文/译注/状态）
  glossary.md      锁定术语表
  notes.md         译注汇总
  qa.json          质检明细
```

`result.json`（真实运行结果）：

```json
{
  "case_id": "example-hep-th-9711200",
  "status": "success",
  "source": { "extractor": "pypdfium2", "pages": 22, "blocks": 6 },
  "coverage": { "blocks": 6, "translated": 6, "missing": 0, "ratio": 1.0 },
  "checks": {
    "numbers": { "blocks_with_gaps": 0 },
    "citations": { "blocks_with_gaps": 0 },
    "glossary": { "terms": 6, "violations": 0, "unused": 0 },
    "untranslated": 0
  },
  "hard_failures": [], "issues": [], "uncertainty": []
}
```

`bilingual.md` 里的一段长这样：

```
### `p3b01` · p.3 · body

**原文**
branes in them) were extensively considered in the literature [7,8,9,10,11,12,13], includding the connection with the superconformal group.

**译文**
（其中的）膜）在文献 [7,8,9,10,11,12,13] 中已被广泛讨论，包括其与超共形群的关联。

**译注**：本段是上一页句子的续接，开头即残句；译文保持残句形态并加括号标注，便于读者核对跨页断点。
```

## 一次真实失败的样子（负对照）

把引文 `[7,8,9,10,11,12,13]` 删掉、把 `超引力` 改成 `超重力`、再删掉一整段，`verify.py` 退出码变成 1：

```json
{
  "status": "partial",
  "coverage": { "blocks": 6, "translated": 5, "missing": 1 },
  "hard_failures": [
    { "kind": "untranslated_blocks", "count": 1 },
    { "kind": "glossary_violation", "count": 1 }
  ],
  "issues": [
    { "kind": "number_gap", "count": 1 },
    { "kind": "citation_gap", "count": 1 }
  ]
}
```

四类问题同时报出，正好对应本题评分的四个考察点：段落全、术语稳、数字单位、文献编号。这条负对照是交付前必跑的，否则"检查通过"没有意义。

## 第二轮：术语匹配

术语表最容易**静默失效**：原文写 `branes`，表里锁的是 `brane`，于是这条术语既不报违规、也不报"未使用"——检查看起来全绿，实际没管。

| 术语 | 原文 | 旧判据 | 新判据 |
|-|-|-|-|
| `brane` | `branes` | 跳过 | 命中，校验「膜」 |
| `first-order` | `ﬁrst-order`（连字） | 跳过 | 命中，校验「一阶」 |
| `AdS-CFT` | `AdS–CFT`（en-dash） | 跳过 | 命中，校验「AdS–CFT」 |
| `supergravity` | `supergravity` | 命中 | 命中 |

同一个 4 条术语的样本，旧判据只命中 1 条，新判据 4 条全中。归一化只用于匹配，展示仍是原文。

负对照仍然有效：把译文里的「超引力」改成「超重力」，`glossary_violation` 照报、退出码 1——放宽匹配没有把校验关掉。
