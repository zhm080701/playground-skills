# 最小调用示例

> **这是示例（example），不是正式案例结果。** 事实底稿取自公开论文的句子，草稿是为演示核验流程而写的。
> 平台固定案例的结果由平台自己运行产生。

## 输入

`facts.md`（事实底稿，节选三句）：

```
In this paper we consider theories that are obtained by decoupling theories on branes from gravity. ...
The curvature of the sphere and the AdS space in Planck units is a (positive) power of 1/N. ...
The supersymmetries of both theories agree, both are given by the superconformal group.
```

`refs.bib`：两条真实条目（Maldacena 1998、Nahm 1978）。
`draft.md`：5 句引言，引用 2 个键。
`claims.json`：5 条账本记录。

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/ground.py" --draft draft.md --facts facts.md \
        --bib refs.bib --claims claims.json --out work/ground.json
python3 "$SKILL_DIR/scripts/emit.py" --draft draft.md --report work/ground.json \
        --bib refs.bib --out output --case input/case.json
```

## 示意输出

```
output/
  intro.md       定稿引言
  claims.csv     每句一行：引用键/强断言/证据/是否核验
  coverage.md    问题表与文献覆盖
  result.json    status=success，sentences=5，citations=2，strong_claims_unbacked=0
```

## 一次真实失败的样子（负对照）

同一套底稿，把草稿改成"编造引用 + 无据强断言 + 空转铺垫"，`ground.py` 退出码 1：

```
C001 filler_background | 空转铺垫：['has attracted', 'in recent years']
C001 unmapped_sentence | 该句未在 claims 账本中登记
C002 unknown_citation  | \cite{ghost2021} 不在文献库中
C003 unsupported_claim | 强断言/含数字但无可核验出处：first,significantly
C003 unmapped_sentence | 该句未在 claims 账本中登记
```

四类问题同时报出，正对应"说得实、对得上"两个考察点：引言不能靠印象写，引用不能靠记忆写。

`claims.csv` 里无据强断言一眼可见：

```
C003 |  | true | false |  | Our approach is the first to prove ...
```

`strong_claim=true` 而 `evidence_verified=false`，就是需要作者补证据或改成判断的地方。

## 第二轮：空转与断句

再补两类：

| 句子 | 修前 | 修后 |
|-|-|-|
| `Deep learning is important for this field.` | 通过（词表里没有这句） | `filler_background`：只有重要性断言，没有引用/数据/专名 |
| `This direction remains a research hotspot with growing interest.` | 通过 | `filler_background`：命中套话词表 |
| `J. Maldacena proposed the duality.` | 被切成 `J.` + `Maldacena …`，`J.` 因过短被**丢弃** | 完整保留为一句 |

中间那条最隐蔽：它没有引用、没有数字、没有专名，只有"重要"——词表永远列不全这种改写，所以改用结构判据。

断句的 bug 更严重：姓名缩写被吃掉后，引文核对的句子编号会整体错位，而报告不会报错。
