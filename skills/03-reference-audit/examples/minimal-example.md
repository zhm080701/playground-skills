# 最小调用示例

> **这是示例（example），不是正式案例结果。** 用的是构造的测试工程：两条真实条目（Maldacena 1998、Nahm 1978，
> 字段取自公开文献）加三条为覆盖缺陷分支而写的合成条目。平台固定案例的结果由平台自己运行产生。

## 输入

`main.tex` 引用 5 个键，`refs.bib` 有 6 条条目（其中 `doe2020` 缺 `year`、`smith2019b` 与 `smith2019` 是同一篇的重复、`ghost2021` 根本不存在）。

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/bibaudit.py" --root main.tex --out work/graph.json
python3 "$SKILL_DIR/scripts/emit.py" --graph work/graph.json --out output --case input/case.json
```

## 示意输出

```
output/
  clean.bib        重新生成（一键一条、字段定序、按引用顺序）
  references.md    按首次引用排序的成文文献表
  audit.md         问题表
  issues.csv       机器可读
  result.json      status=partial，计数与未处理项
```

## 一次真实失败的样子（负对照）

同一份工程，`bibaudit.py` 退出码 1：

```
error   duplicate_entry  smith2019b  DOI 10.1234/example.2019.001 与 'smith2019' 重复
error   missing_field    doe2020     article 缺少必填字段 'year'
error   missing_entry    ghost2021   正文引用 'ghost2021' 但 .bib 中不存在
warning uncited_entry    uncited2018 条目 'uncited2018' 未被正文引用
```

四类问题，覆盖"缺、重、残、闲"。修掉后同一工程：

```json
{ "entries": 5, "cited": 5, "counts": {}, "codes": {}, "ok": true }
```

`emit.py` 给出 `status=success`，`references.md` 按引用顺序列出 5 条，`clean.bib` 每条一键。

## 开发中暴露的一个真 bug

第一版把条目体从"键后的逗号"开始配平花括号，于是第一个字段的右括号就把条目截断了——结果是每条条目都报"缺 author/title/journal/year"，18 条 error，看起来很严格，其实全是误报。改成从条目开括号配平后，只剩真正的 3 条 error。

这类"检查器自己在说谎"的错误最危险：它会让使用者学会忽略报告。所以负对照必须同时验证**该报的报、不该报的不报**。

## 第二轮：宏与判重

两个都影响成品质量：

| 情况 | 修前 | 修后 |
|-|-|-|
| `@string{prl = "Phys. Rev. Lett."}` + `journal = prl` | 参考文献印成 `prl, 71, (2020)` | 展开为 `Phys. Rev. Lett., 71, (2020)` |
| 标题相同、第一作者不同（Alpha vs Beta） | `duplicate_entry`（error，误伤） | `possible_duplicate_title`（warning） |
| 标题相同、第一作者相同 | `duplicate_entry` | 仍是 `duplicate_entry`（error） |

判重的分歧点在于"同名"到底意味着什么：两篇真正不同的论文可以撞标题，但极少同时撞第一作者。所以把作者纳入判据，把确定性与可能性分成 error / warning 两档。
