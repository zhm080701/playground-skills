# 最小调用示例

> **这是示例（example），不是正式案例结果。** 用的是三句构造的示例文本（含一个百分比与一个图表引用，
> 用来覆盖守卫分支），不是任何真实稿件。平台固定案例的结果由平台自己运行产生。

## 输入

`source.md`：

```
In the last few years it has been extremely fruitful to derive quantum field theories by taking various limits of string or M-theory.

In some cases this is done by considering the theory at geometric singularities and in others by considering a configuration containing branes and then taking a limit where the dynamics on the brane decouples from the bulk.

We focus on conformal invariant field theories but a similar analysis could be done for non-conformal field theories, with an accuracy of approximately 5% for the regime considered in Fig. 3.
```

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/segment.py" --source source.md --out work/units.json
# 模型逐句写 work/edits.json
python3 "$SKILL_DIR/scripts/guard.py" --units work/units.json --edits work/edits.json --out work/guard.json
python3 "$SKILL_DIR/scripts/emit.py" --units work/units.json --edits work/edits.json \
        --report work/guard.json --out output --case input/case.json
```

## 示意输出

```
output/
  polished.md    润色后全文
  diff.md        逐句对照
  changes.csv    改动表（unit/type/reason/before/after）
  result.json    status=success，units=3，changed=3，edits=5
```

`result.json`（真实运行结果）：

```json
{
  "status": "success",
  "stats": { "units": 3, "changed": 3, "unchanged": 0, "edits": 5,
             "change_types": ["connective", "sentence_structure", "voice", "word_form"] },
  "guard": { "ok": true, "counts": {}, "issues": [] },
  "uncertainty": []
}
```

一条改动记录长这样：

```
S003 | word_form | conformal invariant → conformally invariant（副词修饰形容词，语法修正）
```

## 一次真实失败的样子（负对照）

把 `fruitful` 改成 `proves`、删掉 `approximately`、把 `5%` 改成 `6%`、`Fig. 3` 改成 `Fig. 4`，守卫立刻失败：

```json
{
  "ok": false,
  "counts": {
    "causal_overreach": 1,
    "number_lost": 1,
    "number_added": 1,
    "citation_lost": 1,
    "certainty_weakened_hedge": 1
  }
}
```

五类问题同时报出，正好对应"没改坏"的五个面：因果、数字（增/删）、引文、限定强度。退出码 1。

开发过程中这条负对照还暴露了一个真 bug：切句时 `Fig.` 被整个吞掉，`Fig. 3` 变成 `in . 3`，于是引文校验对象消失、`citation_lost` 报不出来。修掉之后才五类齐全。

## 第二轮：条件词与错位

| 改动 | 修前 | 修后 |
|-|-|-|
| `In principle the effect is present…` → `The effect is present…` | 通过（`in principle` 不在词表） | `certainty_escalation` |
| 改文整体错开一位（A 的改文其实是 B 的原文） | 只报零散的数字缺失 | `possible_misalignment`，提示先修编号 |

第一类是"限定词表只认情态动词"的后果：`in principle`、`under certain conditions`、`to first order`、`for simplicity`、`typically` 都不在表里，删掉它们等于把有条件的结论说成普遍结论，而报告是绿的。

第二类是更隐蔽的：编号一错，后面每句都在拿 A 的改文比 B 的原文，数字会"莫名消失"——看起来像内容丢失，实际是比对错位。所以先把错位判出来，再谈改动质量。
