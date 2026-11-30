---
name: pdf-structure-parser
description: 把科研 PDF 解析成带页码锚点的结构化元素（标题/章节/正文/公式/图表题注/脚注/参考文献），并给出正确阅读顺序。当任务要求解析论文、提取章节结构、修正双栏串栏、把 PDF 变成可定位的结构化数据时使用。产出 document.md、elements.csv、章节树、质检报告与 result.json，每个元素都能回查原文页码与位置。
---

# 科研 PDF 结构化解析

PDF 里的文字不是按阅读顺序存的。直接 `extract_text()` 拿到的顺序，在双栏论文里会让左右栏交错，读出来的句子是拼错的——后续翻译、问答、知识提取全部建立在错的文本上。

本 Skill 用**字符级坐标**还原版面：先把字形聚成行，再按"页带"决定阅读顺序（整宽元素截断页带，带内先左栏后右栏），最后合并成段落并对每段做结构分类与页码锚定。

## 何时使用

- 给了论文 PDF，要结构化结果（章节、正文、题注、公式位置、参考文献）。
- 双栏/多栏版面出现串栏、错行、段落被拼成一句。
- 需要"这句话在第几页哪个位置"的可核验定位。

不适用：纯文本抽取（不需要结构时直接用 `pdftotext`）、扫描件（需先 OCR）、表格数值精确还原（本 Skill 只定位表格题注，不做单元格级重建）。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束（含 `case_id`） |
| `task.md` | 任务说明 |
| 论文 PDF | 路径以 `case.json` 为准 |

## 输出契约（`/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`stats`、`two_column_pages`、`qa`、`uncertainty` |
| `document.md` | 逐页、逐元素的解析结果，每个元素带 `id` 与 `bbox` |
| `elements.csv` | 机器可读的元素表（id/页码/类型/层级/字符数/bbox/原文） |
| `sections.md` | 章节树 |
| `qa.json` | 质检明细 |
| `change_log.md` | 已知问题 |

元素 `kind` 取值：`heading` / `body` / `caption` / `formula` / `footnote` / `reference` / `header_footer` / `toc_entry` / `artifact`。

后两类是**排除项**，不是内容：`toc_entry` 是目录页条目（长得和章节标题一模一样，曾经制造出 5 个假章节），`artifact` 是旋转戳记或规则线留下的单字碎片（如 `th i d it`）。二者不计入章节树。

## 三步调用

`SKILL_DIR` = 本文件所在目录。

### 1. 解析

```bash
python3 "$SKILL_DIR/scripts/parse.py" --pdf /input/paper.pdf --out /app/work/structure.json
```

输出汇总里有 `pages` / `elements` / `kinds` / `sections` / `warnings`。先看这四个数：`elements` 明显偏少（比如每页只有 2 条）说明段落被过度合并；偏多（每页几十条）说明被拆碎了。

### 2. 质检

```bash
python3 "$SKILL_DIR/scripts/qa.py" --structure /app/work/structure.json --report /app/work/qa.json
```

非零退出即不可交付。`[info]` 开头的警告是版面边界造成的正常跳跃，不算缺陷。

### 3. 出交付物

```bash
python3 "$SKILL_DIR/scripts/emit.py" --structure /app/work/structure.json \
        --out /app/output --case /input/case.json
```

## 判读规则（出问题时按这个查）

**阅读顺序**：整宽元素（标题、摘要、跨栏图注）把页面切成"带"；带内按栏从左到右，栏内自上而下。检测到双栏的页会记在 `two_column_pages` 里。

**元素分类**：

| kind | 判据 |
|-|-|
| `heading` | 带编号（`3.` / `2.1`）且编号后有句点，或命中已知章节名；排除机构地址这类以数字开头的脚注 |
| `footnote` | 字号小于正文且位于页面底部 |
| `formula` | 数学符号与数字占比高、不以句末标点结尾 |
| `caption` | 以 `Fig.` / `Figure` / `Table` / `图` / `表` + 编号开头 |
| `reference` | 出现在 References/参考文献 之后 |
| `header_footer` | 页边区域内且跨页重复，或位于页眉页脚带 |

**段落合并**：同一栏内，遇到"上一行以句末标点结束且下一行以大写/CJK 开头"，或首行缩进变化，即断段。

## 硬规则

1. **每个元素必须有 `page` 与 `bbox`。** 没有锚点的解析结果无法核验，等于没解析。
2. **不补全。** 原文残缺（替换符 `��`）、跨页断句、公式图片，如实标注，不要猜测补齐。
3. **页眉页脚不混入正文。** 它们进 `header_footer` 类，不算正文。
4. **不改写文字。** 解析只做顺序与结构，不做纠错、不做翻译、不做规范化。
5. **`status` 如实。** 有质检警告就是 `partial`，并在 `uncertainty` 里写清楚。

## 异常处理

| 情况 | 处置 |
|-|-|
| 无文字层（扫描件） | `parse.py` 退出码 3，报 `scanned_no_text_layer`；先 OCR 再重跑 |
| PDF 加密 | 明确报错，`status=failed` |
| 无 `pypdfium2` 且有 `pdftotext` | 自动降级为 layout 模式，`degraded=true`，顺序改为启发式，结果标 `partial` |
| 替换符 `��` | 记录数量进 `uncertainty`，不静默替换 |
| 公式被拆成多行碎片 | 归为 `formula`，不尝试重排公式 |
| 双栏检测失败 | `two_column_pages` 为空但某页出现异常跳跃时，读 `qa.json` 的 `order_jumps`，按页人工核对 |
| 引用/参考文献极长 | 保留 `reference` 分类，逐条不合并 |
| 首页有旋转水印（arXiv 戳） | 会产生乱码元素，读 `elements.csv` 的 `page=1` 段核对，必要时在交付说明里声明该页不可用 |

## 自查清单

- [ ] `qa.py` 退出码 0。
- [ ] 每页至少 1 个元素，`stats.empty_pages == 0`。
- [ ] `sections` 数量与论文实际章节数接近（不是 0，也不是几十）。
- [ ] 随机抽 3 个 `body` 元素，其文本在原文对应页能找到。
- [ ] `two_column_pages` 与实际版面一致（双栏论文不应为空）。
- [ ] `result.json.status` 与质检结论一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 推荐：`pypdfium2`（字符级坐标，双栏顺序的依据）。
- 可选：`pdftotext`（poppler）作为降级引擎。
- 无其他第三方依赖。
