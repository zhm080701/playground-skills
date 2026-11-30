---
name: paper-translate-bilingual
description: 把一篇英文科研论文译成可核验的中英双语对照稿。当任务要求翻译论文/文献、生成双语对照、统一术语或在长文翻译后核对数字与引用时使用。产出段落级对齐的双语文件、锁定的术语表、译注、质量审计报告和 result.json，每段都能回指原文页码。
---

# 文献翻译（双语对照）

翻译一篇论文最难的不是把一句英文写成通顺的中文，而是**在六十个段落里保持同一个说法**，并且让读者能回到原文核对。本 Skill 因此做了三件事：

1. 把 PDF 切成有稳定编号的段落（`p3b02` 这种），翻译、输出、质检都按这个编号对齐；
2. 先锁定术语表，再逐段翻译，术语漂移由脚本查出来而不是靠肉眼；
3. 数字、单位、图表编号、文献引用标记在译文中必须原样保留，缺失即报错。

它**不**负责润色、不负责重写、不负责补出原文没有的内容。原文残缺就译成残缺。

## 何时使用

- 给了英文论文 PDF，要求中文译文或中英对照。
- 要求术语统一、段落可定位、译后可核验。
- 长文（跨页、双栏）需要不丢段、不重译。

不适用：单句翻译、图片为主的扫描件（需先 OCR）、已有译文的润色。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束，含 `case_id`，可能有目标语言、术语表路径 |
| `task.md` | 任务说明与交付要求 |
| 论文 PDF | 路径以 `case.json` 为准 |

**先读实际文件**，不要按文件名猜内容。

## 输出契约（写到 `/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`coverage`、`checks`、`hard_failures`、`issues`、`uncertainty` |
| `bilingual.md` | 逐段中英对照，每段带块号与页码 |
| `bilingual.tsv` | 机器可读的段落对齐表（块号/页/原文/译文/译注/状态） |
| `glossary.md` | 锁定术语表 |
| `notes.md` | 译注汇总 |
| `qa.json` | 最近一次质检的完整结果 |
| `blocks.json` | 抽取的源段落，供复核引用 |

`status` 只能是 `success` / `partial` / `failed`。有缺段或术语违规就是 `partial`，全部译完且零违规才是 `success`。

## 五步调用

`SKILL_DIR` = 本文件所在目录。

### 1. 切段

```bash
python3 "$SKILL_DIR/scripts/extract_blocks.py" --pdf /input/paper.pdf \
        --out /app/work/blocks.json --emit-brief /app/work/brief.txt
```

`brief.txt` 是给规划用的紧凑提要（每段前 200 字符）。**不要**把整份 `blocks.json` 读进上下文，240 段会吃掉预算。

### 2. 术语表（先锁定，再翻译）

```bash
python3 "$SKILL_DIR/scripts/suggest_terms.py" --blocks /app/work/blocks.json \
        --out /app/work/glossary.json --top 40
```

脚本只给候选。你逐个确认并填 `zh`，把确定要强制统一的标 `"scope": "locked"`，拿不准的删掉。格式见 `templates/glossary.example.json`。

这一步的取舍：**宁可少锁几条**。锁得越多，`verify.py` 越容易因为合理变通而误报；本项目建议 10–30 条，只锁真正贯穿全文的领域术语。

### 3. 分批翻译

按页或按节分批，**每批 6–10 段**（评测预算 64 次请求，逐段翻一定超）。每批给模型：

- 本批的 `block_id` 列表与原文；
- 完整的锁定术语表；
- 上一批最后一段的译文（衔接用，避免指代错位）；
- 输出要求：JSON，只含 `block_id` / `zh` / `notes`。

汇总写成 `/app/work/translations.json`：

```json
{"translations": [{"block_id": "p2b03", "zh": "……", "notes": "……", "status": "ok"}]}
```

**可以分多轮写同一个文件**：先译摘要与结论（最可能被评分），保住部分成果，再回头补中间章节。

### 4. 生成双语稿

```bash
python3 "$SKILL_DIR/scripts/assemble.py" --blocks /app/work/blocks.json \
        --glossary /app/work/glossary.json --translations /app/work/translations.json \
        --out /app/output --case /input/case.json
```

### 5. 独立复核

```bash
python3 "$SKILL_DIR/scripts/verify.py" --blocks /app/work/blocks.json \
        --glossary /app/work/glossary.json --translations /app/work/translations.json \
        --report /app/output/qa.json
```

非零退出就按 `hard_failures` 修，别改 `glossary.json` 来迁就译文——那等于把校验关掉。

## 硬规则

1. **段落一一对应。** 每个 `block_id` 恰好一条译文，不改号、不合并、不拆分。
2. **术语表是契约。** `locked` 条目在原文出现时，译文必须含锁定译名；确有更合适的译法，改术语表并重跑，不要就地变通。
3. **数字、单位、图表号、文献标记原样保留。** `[7,8]`、`Fig. 3`、`gN ≫ 1`、`AdS5` 不改写成中文数字或"图三"。
4. **残句保持残句。** 跨页断开的半句不要替作者补全，用括号注明续接关系。
5. **不增译。** 原文没有的限定、因果、结论一律不加。
6. **译注写"为什么"，不写"这里翻译得不好"。** 术语取舍、歧义消解、原文疑误，写清依据。

## 异常处理

| 情况 | 处置 |
|-|-|
| 无文字层（扫描件） | `extract_blocks.py` 退出码 3 并报 `scanned_no_text_layer`；先 OCR，再重跑第 1 步 |
| PDF 加密 | 明确报错，`status=failed`，不猜内容 |
| 特殊字符丢失（`×`→`��`、`–`→`-`） | 抽取器常见问题：在译注里记录原文应有的字符，**不要静默改写公式**；影响公式时标 `partial` |
| 公式是图片 | 保留公式编号与位置，译文写"（公式见原文 (2.4)）"，不转写公式 |
| 双栏串行 | 检查 `brief.txt` 的段落顺序；明显串栏时按页手工重排并在 `change_log` 说明 |
| 参考文献段过长 | `reference` 类段落可只译标题与关键条目，并在 `result.json.uncertainty` 注明未逐条译 |
| 原文语言混杂 | 保留原文引文，只在译注标注语言；不硬译术语原名 |
| 预算不足 | 先译标题/摘要/结论，`status=partial`，`uncertainty` 写清剩余段数 |

## 自查清单

- [ ] `verify.py` 退出码为 0，或 `hard_failures` 已逐条处理并在 `uncertainty` 说明。
- [ ] `bilingual.tsv` 行数 = `blocks.json` 段数。
- [ ] 每个 `locked` 术语在译文中都用了锁定译名。
- [ ] 所有 `[n]` / `Fig. n` / 数字在多轮翻译后没丢。
- [ ] 残句、跨页断点有标注，没有替作者补写。
- [ ] `result.json.status` 与实际覆盖率一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 可选：`pdftotext`（poppler）或 `pypdfium2`（PDF 取文）；缺失时自动降级到 `pypdf`。
- 无第三方 Python 包依赖，评测镜像里不装也能跑。
