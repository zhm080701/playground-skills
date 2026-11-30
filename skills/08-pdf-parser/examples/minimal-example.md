# 最小调用示例

> **这是示例（example），不是正式案例结果。** 跑在两篇公开论文上（一篇单栏、一篇双栏），
> 用来演示接口、产物形态与校验行为。平台固定案例的结果由平台自己运行产生。

## 输入

| 用例 | 论文 | 版式 |
|-|-|-|
| A | arXiv:hep-th/9711200（Maldacena, 22 页） | 单栏 |
| B | arXiv:1709.07424（40 页） | 双栏（APS/PRD 风格，罗马数字章节） |

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/parse.py" --pdf paper.pdf --out work/structure.json
python3 "$SKILL_DIR/scripts/qa.py" --structure work/structure.json --report work/qa.json
python3 "$SKILL_DIR/scripts/emit.py" --structure work/structure.json \
        --out output --case input/case.json
```

## 示意输出

```
output/
  result.json      status=success
  document.md      逐页逐元素，带 id 与 bbox
  elements.csv     id/页码/类型/层级/字符数/bbox/原文
  sections.md      章节树
  qa.json          质检明细
  change_log.md    已知问题
```

`result.json`（真实运行结果，用例 B）：

```json
{
  "status": "success",
  "stats": {
    "pages": 40, "elements": 883,
    "kinds": { "body": 714, "heading": 9, "caption": 21, "formula": 54,
               "footnote": 7, "reference": 22, "toc_entry": 25, "artifact": 31 },
    "sections": 9
  },
  "two_column_pages": [3, 4, 5, "…", 38],
  "qa": { "ok": true, "errors": [], "warnings": ["[info] 38 upward jumps …"] }
}
```

章节树是 `I. INTRODUCTION → II. HOLOGRAPHIC PROPOSAL → … → VI. CONCLUSION`，**不含**第 1 页目录里的同名条目（那 25 条被归为 `toc_entry`，31 条旋转戳记碎片归为 `artifact`）。

用例 A（单栏）：22 页 / 275 元素 / 10 章节 / `two_column_pages` 为空 / `status=success`。

`document.md` 里的一段长这样：

```
**`p3e02`** · heading L1 · bbox=[72.2, 571.4, 297.6, 583.9]

2. D3 branes or N= 4 U( N) super-Yang-Mills in d=3+1
```

## 双栏这条路径为什么值得单独说

用例 B 的第 10 页，修复前左右两栏同高的字被粘成一行（`x0=72 x1=539`），整页顺序错乱；加上横向切段后，同一页变成 37 个正确分栏的段，`two_column_pages` 识别出 36/40 页。这就是基础 Agent 用 `extract_text()` 时最容易踩、也最难自查的坑。

## 第二次迭代修掉的两个假信息

1. **目录页伪章节**：第 1 页的 `I. Introduction`、`II. Holographic proposal` 等 5 条被当成真章节，排在正文之前——`sections` 从 16 条变成 9 条，多出来的 7 条全是目录和一处重复。修法是从 `CONTENTS` 起按区域判定、状态跨页延续，并用"目录首字母大写 / 正文章节全大写"区分边界。
2. **旋转戳记碎片**：arXiv 首页侧向戳记留下 `th i d it`、`1 0` 这类单字块，原先计入正文。现在按"短块 + 单字符占比 ≥80%"归为 `artifact`，共 31 条。

两条都不影响"能不能跑通"，只影响**结果是不是真的**——所以它们比崩溃更难发现。

## 一次真实失败的样子

把 `pypdfium2` 卸掉、只留 `pdftotext`，`parse.py` 会降级并明确标注：

```json
"engine": "pdftotext-layout",
"degraded": true,
"warnings": ["degraded_engine: pdftotext -layout has no coordinates; column order is heuristic and marked low-confidence"]
```

`result.json.status` 随之变 `partial`。降级可以接受，**假装没降级不行**。

扫描件（无文字层）则直接退出 3，报 `scanned_no_text_layer`，不产出空壳结果。
