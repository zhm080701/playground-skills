---
name: intro-grounding
description: 写引言与相关工作，并保证每句断言要么有出处、要么明确标注为作者判断。当任务要求撰写 Introduction / Related Work、梳理研究空白、组织相关工作或核对贡献表述与引用时使用。逐句核验引用键是否存在、强断言是否有可查证据，产出 intro.md、claims.csv（断言账本）与 result.json。
---

# 引言与相关工作的"可核验"写法

引言最常见的失败不是写得不漂亮，而是**写得很像那么回事**：`近年来受到广泛关注`式的铺垫、`我们是首个……`式的强断言、引用了一篇根本不存在的文献。这些在成品里都读得通顺。

本 Skill 的做法：每句都要在"断言账本"里登记，强断言必须给出能在事实底稿里逐字找到的证据，否则就标成作者判断。

## 何时使用

- 写 Introduction / Related Work / 研究空白段。
- 核对贡献表述是否与正文证据对应。
- 投稿前检查"有没有说过头"。

不适用：纯语言润色（用 `academic-polish-guard`）、参考文献格式整理（用 `reference-audit`）。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束（含 `case_id`） |
| `facts.md` | **事实底稿**：摘要、方法与结果要点、已有结论。所有证据摘句必须来自这里 |
| `refs.bib` | 文献库（引用键的唯一来源） |
| `draft.md` | 待核验的引言草稿 |
| `claims.json` | 断言账本（模型写） |

## 输出契约（`/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`stats`、`counts`、`uncertainty` |
| `intro.md` | 定稿引言 |
| `claims.csv` | 每句一行：引用键 / 是否强断言 / 证据 / 是否核验通过 |
| `coverage.md` | 问题表 + 文献覆盖情况 |

## 四步调用

`SKILL_DIR` = 本文件所在目录。

### 1. 读事实底稿

先把 `facts.md` 读成"可用证据池"。**不要**根据自己的常识补事实——底稿没有的，就是没有。

### 2. 写草稿

`draft.md`。三件事必须做到：

- 引用只用 `refs.bib` 里存在的键；
- 强断言（`first` / `novel` / `significantly` / 带数字的比较）必须能指到某句事实；
- 作者自己的判断（本文工作的定位、适用范围的推断）**显式标注** `(author-judgment)`。

### 3. 登记断言账本

`claims.json`：

```json
{"claims": [
  {"id": "C001", "source": "facts", "evidence_quote": "……（逐字摘句）"},
  {"id": "C002", "source": "author-judgment", "evidence_quote": ""}
]}
```

`id` 按句序 `C001`、`C002`……，与 `draft.md` 的句子一一对应（空行分段，句号/问号/感叹号断句）。

### 4. 核验并出交付物

```bash
python3 "$SKILL_DIR/scripts/ground.py" --draft /app/work/draft.md --facts /app/work/facts.md \
        --bib /app/work/refs.bib --claims /app/work/claims.json --out /app/work/ground.json
python3 "$SKILL_DIR/scripts/emit.py" --draft /app/work/draft.md --report /app/work/ground.json \
        --bib /app/work/refs.bib --out /app/output --case /input/case.json
```

`ground.py` 非零退出即为不可交付。

## 查什么

| code | 含义 | 严重度 |
|-|-|-|
| `unknown_citation` | `\cite{k}` 的键在文献库中不存在 | error |
| `unsupported_claim` | 强断言/含数字句既无证据也未标为判断 | error |
| `evidence_not_found` | 声明的证据摘句在事实底稿中找不到 | error |
| `unmapped_sentence` | 该句未在账本登记 | error |
| `filler_background` | 空转铺垫：套话，或"只断言重要、无可核内容" | warning |
| `uncited_reference` | 文献库里有条目未被引用 | warning |

### 空转铺垫的两条判据

1. **套话词表**：`in recent years` / `has attracted` / `research hotspot` / `growing interest` / `近年来` / `研究热点` 等。
2. **结构性判定**：一句话里**没有引用、没有数字、没有专名**，却出现了 `important` / `significant` / `key` / `重要` 这类重要性词 —— 这就是改写过的空话，词表抓不到，但它同样无可核验内容。

第二条是 0.2 加的：只靠词表，只要换个说法（"该领域长期是研究热点"）就能绕过。

### 强断言词表

`first` / `novel` / `unprecedented` / `outperform` / `state-of-the-art` / `significantly` / `proves` / `beyond the state of the art` / `unmatched` / `to our knowledge` / `首次` / `国际领先` / `突破了` 等。命中即要求证据或 `(author-judgment)` 标注。

## 硬规则

1. **引用键必须真实存在。** 不许凭记忆写 `\cite{}`。
2. **强断言必须有据或标注。** 两者都没有就是 error。
3. **证据摘句逐字来自底稿。** 改写过的"意思差不多"不算。
4. **不替作者扩大结论。** 适用范围、条件、限制照原文写。
5. **不补造文献。** 缺哪篇就在报告里说，不要编一个键。

## 异常处理

| 情况 | 处置 |
|-|-|
| 没有 `facts.md` | 拒绝写作，先要求提供事实底稿（否则必然编造） |
| 没有 `.bib` | 所有 `\cite` 都会报 `unknown_citation`，先补文献库 |
| 底稿是 PDF | 先用 `pdf-structure-parser` 取文 |
| 句子被断错 | 账本按句号断句；含 `et al.`、`Fig.` 的句子需人工核对编号 |
| 强断言确实是作者判断 | 加 `(author-judgment)` 标注，而不是删证据要求 |
| 相关工作需要分组对比 | 分组逻辑写在正文里；本 Skill 只查"有没有据"，不查"分得好不好" |

## 自查清单

- [ ] `ground.py` 退出码 0。
- [ ] `claims.csv` 中每个 `strong_claim=true` 的行，`evidence_verified` 为 true。
- [ ] 被引用的键都能在 `refs.bib` 里查到。
- [ ] `filler_background` 为 0（或已改写）。
- [ ] `result.json.status` 与核验结论一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 无第三方依赖。
