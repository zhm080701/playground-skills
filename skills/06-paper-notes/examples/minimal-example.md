# 最小调用示例

> **这是示例（example），不是正式案例结果。** 用的是一篇理论论文的 5 页摘录（带 `[[p.N]]` 标记），
> 卡片为演示而写。平台固定案例的结果由平台自己运行产生。

## 输入

`source.txt`（带页码标记，节选）：

```
[[p.2]] In this paper we consider theories that are obtained by decoupling theories on branes from gravity. ...
[[p.5]] We are led to the conjecture that Type IIB string theory on (AdS5 x S5) ... is dual to N = 4 d = 3+1 U(N) super-Yang-Mills.
[[p.16]] This section is more sketchy and contains an unresolved puzzle, so the reader will not miss much if he skips it.
```

`cards.json`：7 张卡，覆盖 question / method / findings / limitations。

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/verify_notes.py" --cards cards.json --text source.txt \
        --fields question,method,findings,limitations --out work/report.json
python3 "$SKILL_DIR/scripts/emit.py" --report work/report.json --out output --case input/case.json
```

## 示意输出

```
output/
  notes.md      按字段分组的笔记，每张卡下方带页码与原文摘句
  cards.csv     卡片表（可跨论文并排比较）
  coverage.md   字段覆盖与锚点问题
  result.json   status=success，cards=7，anchored=7，anchored_ratio=1.0
```

`cards.csv` 一行：

```
N04  findings  5  ok  提出 IIB 弦论在 AdS5 x S5 上对偶于 4 维 N=4 U(N) 超杨–米尔斯。  We are led to the conjecture that ...
```

## 一次真实失败的样子（负对照）

把一张卡片的页码写成 3（原文在第 2 页）、复制一张重复卡、给 findings 卡加一个摘句里没有的"10 维"、再交一张无锚点的卡并删掉 limitations 字段：

```
B01 quote_not_found     摘句不在第 3 页；实际在第 [2] 页
B03 duplicate_card      与 B02 内容重复
B04 unsupported_number  卡片文本含摘句中没有的数值：['10']
B05 missing_anchor      缺少页码或原文摘句
-   field_gap           缺少字段卡片：['limitations']
```

五类问题同时报出，退出码 1。其中 `quote_not_found` 会直接告诉你"实际在第 2 页"——错一位页码是最常见的错误，指出来比只说"找不到"有用。

## 第二轮：修掉"格式敏感"

原先摘句必须逐字一致，于是这类**正确**的摘句会被误杀：

| 卡片 | 原文里的样子 | 摘句里的样子 | 旧结果 |
|-|-|-|-|
| F01 | `super-` ⏎ `conformal`、`ﬁrst-order` | `superconformal`、`first-order` | 找不到 |
| F03 | `en–dash`、不换行空格 | `en-dash`、普通空格 | 找不到 |

现在按三级匹配：F01/F03 走 `loose` 通过，F02 仍 `exact`，而**真正不存在的 F04 仍然失败**（`quote_not_found`）。4 张里从 1 张通过变成 3 张通过，该失败的还是失败。

`cards.csv` 多了一列 `match`，`result.json.uncertainty` 会写明"几张卡是格式归一后匹配"——接受归一化，但不把它藏起来。
