---
name: paper-to-academic-deck
description: 把一篇论文重写成能被讲、能被核查、能被编辑的学术汇报 PPT。当任务要求从论文/研究材料生成学术汇报、组会或答辩幻灯片，并且需要保留图表编号与页码级证据、讲稿备注、以及真实渲染预览时使用。产出可编辑 .pptx、页级证据映射、与页面不重复的讲稿、PDF/PNG 渲染预览和 result.json。
---

# 论文转学术 PPT

论文是连续叙述，PPT 是页级离散表达。本 Skill 负责的正是这一次**结构重写**：抽出论文自己的主线（问题 → 做法 → 证据 → 结论 → 限制），把每个论点压到一页一个主张，并让每页都能回指论文里的某张图、某张表、某个章节或某段结论。

它**不**负责论文精读结论的生成、不负责科研绘图的美化、不负责写作润色。相邻环节的产出可以作为输入。

## 何时使用

- 给了论文 PDF / 正文，要求产出学术汇报幻灯片。
- 要求"可编辑"（拿回去还能改），而不只是一张张图片。
- 要求图表、页码可追溯，或要求讲稿/备注。
- 要求交付能在指定模板里打开、播放、复核。

不适用：纯排版美化（已有 deck，只想换皮）、单图重绘、论文翻译。

## 输入

约定路径（评测环境）：

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与输入约束，含 `case_id`、论文路径、模板与页数上限（字段以实际文件为准，先读它，不要假设） |
| `task.md` | 任务说明与交付要求 |
| 论文文件 | PDF，路径以 `case.json` 为准 |

**先读实际文件，再动手。** 不要根据文件名或域名标签推断论文内容。

## 输出契约

全部写到 `/app/output`（本地调试用 `--out`）：

| 文件 | 必要性 | 说明 |
|-|-|-|
| `result.json` | 必需 | 见下表 |
| `deck.pptx` | 必需 | 可编辑演示文件，逐页可改 |
| `deck.pdf` | 有渲染器时必需 | 导出版，用于复核版式 |
| `preview/slide-XX.png` | 有渲染器时必需 | 每页真实渲染预览 |
| `evidence_map.csv` / `.json` | 必需 | 页级证据映射（页码、图表号、原文摘句、核验结果） |
| `notes.md` | 必需 | 讲稿全文，与 pptx 备注一致 |
| `paper_blocks.json` | 必需 | 抽取的中间件，供复核引用是否真实存在 |
| `change_log.md` | 必需 | 做了什么改写、谁改的、为什么 |

`result.json` 至少包含：`case_id`、`status`（`success` / `partial` / `failed`）、`artifacts`、`evidence`、`uncertainty`、`change_log`、`environment`。`status` 必须如实：缺渲染器就写 `partial` 并在 `uncertainty` 里说明，**不要伪造预览文件**。

## 四步调用

在本文件所在目录下执行（`SKILL_DIR` = 本文件目录）：

### 1. 抽取论文

```bash
python3 "$SKILL_DIR/scripts/extract_paper.py" --pdf /input/paper.pdf --out /app/work/paper_blocks.json
```

输出带 `page`、`block_id`、`kind`（`body` / `caption` / `heading` / `reference`）、`text` 的块列表，以及可用抽取器与页数。

### 1b. 抽图（有图论文必做）

```bash
python3 "$SKILL_DIR/scripts/extract_figures.py" --pdf /input/paper.pdf --out /app/work/figs
```

按题注定位图区并裁出 PNG，产出 `figs/figures.json`（含 `path`、`page`、`caption`、`width/height`、`confidence`）。

原理：同一栏里题注上方的最近一段**正文**，其下边界就是图的上边界；裁完再做一次去白边。短行（坐标轴标签、图内注记）不算正文，否则会把图从中间切断——这个 bug 真出现过。

**`confidence: low` 的图表示裁切可能不完整**（例如图跨栏、题注在图内），用之前要人眼看一下；宁可退回题注占位，也不要放一张切坏的图。

### 2. 规划页结构（这一步由模型做）

读 `paper_blocks.json`（必要时 `--emit-brief` 生成紧凑提要），写出 `/app/work/deck_spec.json`。结构见 `templates/deck_spec.example.json` 与 `docs/deck-spec.md`。

规划要点：

- 一页一个 `claim`，用论文自己的结论口吻，不写成"本章介绍"。
- 每页至少挂 1 条 `evidence`，`page` 与 `quote` 都要能从 `paper_blocks.json` 里逐字找到。
- 页数不超过 `case.json` 给的上限；超了先砍支撑性细节，不砍主结论。
- `notes` 与页面文字**分离**：`say` 讲过渡与强调，`backup` 备被追问时的补充证据，不重复 `bullets`。

### 3. 生成 deck 与全部产物

```bash
python3 "$SKILL_DIR/scripts/build_deck.py" \
  --spec /app/work/deck_spec.json \
  --blocks /app/work/paper_blocks.json \
  --out /app/output \
  --case /input/case.json
```

脚本负责排版、溢出处理、写备注、写证据映射与 `result.json`。**不要手写 pptx 代替这一步**——手写的产物没有证据映射和溢出记录。

### 4. 渲染 + 自检

```bash
python3 "$SKILL_DIR/scripts/render_preview.py" --pptx /app/output/deck.pptx --out /app/output
python3 "$SKILL_DIR/scripts/validate_deck.py" --out /app/output
```

`validate_deck.py` 非零退出即为不可提交状态，按其输出修正后重跑 3、4 步。

## 硬规则

这些是评分直接看的东西，违反了宁可标 `partial`：

1. **数字与单位逐字来自原文。** 页面上的数值、量纲、方法名、图号，必须能在 `paper_blocks.json` 里找到出处；`build_deck.py` 会做引用核验，核验不过的条目在证据映射里标 `verified=false`。
2. **图号不能张冠李戴。** 引用 `Fig. 3` 就必须真有 `Fig. 3`，并且页码与题注对得上。
3. **示意图不得当实验数据。** 原理图、流程图标成 `schematic`，不放进 `results` 类页面。
4. **讲稿不复述页面。** 同一个句子同时出现在 `bullets` 和 `notes.say` 里算失败。
5. **模板约束优先。** 标题层级、页脚、配色按给定模板走，不覆盖母版。给了模板就用模板的画布与母版，画布尺寸会被规范化到 16:9 并记入 `change_log`。
6. **图必须来自原文。** 图只能来自 `extract_figures.py` 的产出或用户提供的文件；低置信裁切要标出。没有图就退到题注占位，**不画示意图充数**。
7. **不编造。** 没有的图不画、没有的数不写、没有的测试结果不填。

## 异常处理

| 情况 | 处置 |
|-|-|
| PDF 加密 / 无法打开 | `status=failed`，写明加密或损坏，不猜内容 |
| 无文字层（扫描件） | 先用 OCR（若环境有）；仍失败则 `partial`，只做结构级大纲并标注"正文不可机读" |
| 公式是图片 | 保留图号与页码，`evidence.kind=formula_image`，正文不转写公式 |
| 图表抽不出来 | 用原文题注 + 页码占位，标 `evidence.kind=caption_only`，不画假图 |
| 模板占位符不足 | 退化到通用版式，`change_log` 记录退化原因 |
| 字体缺失 | 用 `font-discovery` 结果回退到安全字体，记录实际字体，预览必须用同一字体渲染 |
| 页数超限 | 按"主结论 > 证据 > 细节"的优先级裁剪，记录被裁掉的页 |
| 渲染器缺失 | `status=partial`，保留 pptx 与 pdf（若可），`preview/` 留空并说明；**不生成假 PNG** |
| 抽不出图（无坐标/无题注） | 退到题注占位，`change_log` 记录；`confidence: low` 的图要人工过目 |
| 图跨栏或跨页 | 抽到的往往是半张图；标 `low`，必要时只用题注占位 |
| 表格超过 12 列 × 14 行 | 截断并记入 `change_log`；正确做法是拆成多页 `table` 布局 |
| 内容在最小字号下仍溢出 | 记入 `result.json.overflows`，`status=partial`；应减少要点或拆页 |
| 模板画布非 16:9 | 规范化到 16:9 并记入 `change_log`；母版装饰可能对不齐，需人工确认 |

## 依赖

- 必需：`python3` ≥ 3.10、`python-pptx` ≥ 1.0、`Pillow`。
- 可选（按环境自动探测，缺失时降级）：`pdftotext`（poppler）或 `pypdfium2`（PDF 取文）、`soffice` / `libreoffice`（pptx → pdf）、`pdftoppm` 或 `pypdfium2`（pdf → png）。
- 环境里预装的工具清单以 `environment/resources.yaml` 为准，运行前先看它。

## 自查清单（提交前）

- [ ] `result.json` 的 `case_id` 与输入一致，`status` 与实际产物匹配。
- [ ] 每页都有 `claim` 与非空 `evidence`；证据映射行数 = 页数。
- [ ] 所有 `quote` 在 `paper_blocks.json` 中能检索到（`verified=true` 的比例写进 `result.json`）。
- [ ] 每页 `notes` 非空，且与 `bullets` 无重复句。
- [ ] `deck.pptx` 能被 `python-pptx` 重新打开，页数 = 规划页数。
- [ ] 有渲染器时 `preview/` 页数与 deck 页数一致。
- [ ] `change_log.md` 记录了裁剪、退化、回退字体等所有偏离。
