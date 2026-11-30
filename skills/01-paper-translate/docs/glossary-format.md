# 术语表格式与约定

术语表是这道题的核心约束：**先锁定，再翻译，翻译时逐字执行**。

## 文件结构

```json
{
  "case_id": "example-xxx",
  "terms": [
    {
      "src": "supergravity",
      "zh": "超引力",
      "note": "不写“超重力”",
      "scope": "locked",
      "first_page": 2
    }
  ]
}
```

| 字段 | 必需 | 说明 |
|-|-|-|
| `src` | 是 | 原文写法。匹配时忽略大小写，但要求词边界（`brane` 不会命中 `branes`，见下） |
| `zh` | 是 | 锁定译名。译文必须包含这个字符串 |
| `note` | 否 | 给译者的说明，不参与校验 |
| `scope` | 否 | `locked`（参与强制校验）/ `ignore`（跳过）。缺省按 `locked` 处理 |
| `first_page` | 否 | 首次出现页，便于回查 |

## 匹配规则（务必知道）

`verify.py` 先用 `loose()` 归一（连字 `ﬁ`→`fi`、短横线→`-`、删掉替换符 `�`），再按
`(?<![A-Za-z0-9])术语(?:s|es|'s)?(?![A-Za-z0-9])` 匹配，忽略大小写。

| 术语 | 命中 | 不命中 |
|-|-|-|
| `brane` | `brane`、`branes`、`Brane`、`Branes` | `fivebrane` |
| `AdS` | `AdS `、`AdS。` | `AdS5`、`AdSp+2` |
| `M-theory` | `M-theory`、`M–theory` | `M theory`（空格写法） |
| `first-order` | `first-order`、`ﬁrst-order` | `first order` |

因此：

- 复数与所有格**不用各写一条**（`brane` 已覆盖 `branes`）。
- 带数字后缀的记号（`AdS5`）不会命中裸 `AdS`，这是有意的——避免把 `AdS5` 和 `AdS` 混为一谈。
- 同义写法（`M-theory` / `M theory`）要写两条。
- 原文里的排版差异（连字、en-dash、替换符）不会导致漏检，但**展示仍是原文**。

## 锁定多少条

建议 10–30。判断标准只有一条：**它是否贯穿全文、且换了说法读者会误以为是两个东西。**

该锁：领域核心术语、方法名、缩写展开、自造名词。
不该锁：普通动词、只出现一两次的词、可以有多种合理译法的修饰语。

锁得过多会让 `verify.py` 频繁误报，最后大家都学会忽略报警——那比不锁更糟。

## 变更流程

译名要改，就改 `glossary.json` 并**全量重跑** `assemble.py` 与 `verify.py`。不要在 `translations.json` 里就地变通，也不要为了让校验通过而把 `scope` 改成 `ignore`——那等于把这类检查关掉，且不会留下记录。
