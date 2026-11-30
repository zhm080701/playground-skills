# 最小调用示例

> **这是示例（example），不是正式案例结果。** 它跑在一篇公开论文上，用来演示接口和完整流程；
> 平台固定案例的结果由平台自己运行产生。文中的输出是本地真实运行结果，仅作示意。

## 输入

论文：arXiv:hep-th/9711200（J. Maldacena, *The Large N Limit of Superconformal Field Theories and Supergravity*，22 页，无插图）。

页级规划节选（完整文件见 `templates/deck_spec.example.json`）：

```json
{
  "deck": { "case_id": "example-hep-th-9711200", "slide_limit": 10, "theme": { "accent": "1F4E79" } },
  "slides": [
    {
      "slide_id": "S04",
      "layout": "claim_text",
      "claim": "超引力解可信的区间是 gN ≫ 1",
      "bullets": [
        "5-形式场强在 5-球上的通量量子化，因此半径量子化",
        "大 N 时近似为十维平坦空间",
        "条件要求大 N，而不是大 g"
      ],
      "evidence": [{
        "kind": "formula", "ref": "式 (2.4) 附近", "page": 4,
        "quote": "We can trust the supergravity solution when gN ≫ 1"
      }],
      "notes": {
        "say": "这一条是全文的地基：可信区间和耦合常数的强弱正好错开。",
        "transition": "于是两侧各自在自己擅长的区间里算，再对起来。",
        "backup": "若 g>1，条件写成 N/g ≫ 1，仍然是大 N。"
      }
    }
  ]
}
```

## 调用

```bash
SKILL_DIR=.

python3 "$SKILL_DIR/scripts/extract_paper.py" --pdf paper.pdf --out work/paper_blocks.json
python3 "$SKILL_DIR/scripts/extract_figures.py" --pdf paper.pdf --out work/figs
python3 "$SKILL_DIR/scripts/build_deck.py" --spec templates/deck_spec.example.json \
        --blocks work/paper_blocks.json --out output
python3 "$SKILL_DIR/scripts/render_preview.py" --pptx output/deck.pptx --out output
python3 "$SKILL_DIR/scripts/validate_deck.py" --out output --require-preview
```

## 示意输出

```
output/
  result.json          status=success, 7 slides, evidence 7/7 verified
  deck.pptx            7 页，可逐页编辑，备注在 notes pane 里
  deck.pdf             由 LibreOffice 导出
  preview/slide-01.png … slide-07.png   每页真实渲染
  evidence_map.csv     页级证据：slide_id, page_in_deck, ref, source_page, quote, verified
  notes.md             讲稿正文
  paper_blocks.json    抽取中间件，用来复核引文
  change_log.md        偏离与处理记录
```

`result.json` 节选（真实运行结果）：

```json
{
  "case_id": "example-hep-th-9711200",
  "status": "success",
  "deck": { "slides": 7, "slide_limit": 10, "font_family": "Noto Sans SC" },
  "evidence": { "rows": 7, "verified": 7, "verified_ratio": 1.0, "slides_without_evidence": [] },
  "rendering": { "pdf": "deck.pdf", "preview_pages": 7, "renderer": "soffice.exe" },
  "violations": [], "warnings": [], "uncertainty": []
}
```

第 3 页渲染出来是这样（文字描述，图片未随本示例提交）：顶部是主张"D3 膜的低能极限给出 N=4 U(N) 超杨–米尔斯"，下面四条短语，左下角页脚 `源：§2 D3 branes（p.3）`，右下角 `3/7`。

## 一次真实失败的样子

把标题页的引文写成 `The Large N Limit of Superconformal Field Theories and Supergravity`，而 PDF 里标题被硬换行拆成两块时，核验会报：

```
"warnings": ["unverified evidence on slide S01: quote_not_in_source"],
"status": "partial",
"uncertainty": ["1 of 7 evidence rows could not be matched verbatim ..."]
```

这是设计内的行为：宁可标成未核验，也不假装引用成立。修法是改抽取规则（续行合并）或改用跨行后仍能匹配的片段，而不是把引文改得更"宽松"。
