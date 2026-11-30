# 最小调用示例

> **这是示例（example），不是正式案例结果。** 用的是一篇理论论文的 5 页摘录（带 `[[p.N]]` 标记），
> 断言为演示而写。平台固定案例的结果由平台自己运行产生。

## 输入

`source.txt`（带页码标记），`nanopubs.json`：4 条断言。

其中一条长这样：

```json
{
  "id": "NP02",
  "assertion": {
    "subject": "Type IIB string theory on AdS5 x S5",
    "predicate": "is conjectured to be dual to",
    "object": "N = 4 d = 3+1 U(N) super-Yang-Mills",
    "text": "Type IIB string theory on AdS5 x S5 is conjectured to be dual to ..."
  },
  "evidence": {"page": 5, "quote": "We are led to the conjecture that Type IIB string theory on (AdS5 x S5) ...", "kind": "direct"},
  "provenance": {"section": "2. D3 branes"},
  "pubinfo": {"paper_title": "...", "authors": "Juan Maldacena", "year": 1998, "source_id": "arXiv:hep-th/9711200", "version": "v3"}
}
```

注意 `predicate` 写的是 `is conjectured to be dual to`——证据里说的是 conjecture，断言就带 conjecture。

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/verify_nanopub.py" --nanopubs nanopubs.json --text source.txt --out work/report.json
python3 "$SKILL_DIR/scripts/emit.py" --report work/report.json --nanopubs nanopubs.json \
        --out output --case input/case.json
```

## 示意输出

```
output/
  nanopubs.jsonld   4 个 @graph 节点，17 个 @context 键
  assertions.csv    主谓宾 / 页码 / 证据类型 / 校验状态
  report.md         质量报告
  result.json       status=success，nanopubs=4，flagged=0
```

## 一次真实失败的样子（负对照）

把 `can be trusted when N is large` 改写成 `is always trustworthy`、删掉 authors、把"可能有关"写成"熵大 3 倍"、再把一条断言写成三句并列：

```
B01 hedge_escalation        证据含限定词 ['can']，断言写成确定表述
B01 overgeneralized         断言用了全称词 ['always']，证据中没有
B02 schema_incomplete       缺少字段：pubinfo.authors
B03 number_not_in_evidence  断言含证据中没有的数值：['3']
B04 not_atomic              断言含并列/多子句，建议拆成多条
```

五类问题同时报出，退出码 1；换成合规的 4 条断言则 `ok=true`。

开发中这两处曾经漏检：`can` 不在限定词表里（只报了 `overgeneralized`），"3 倍"的一位数被数字过滤器排除。补上后才五类齐全——**漏检比误报更难发现**，因为报告仍然是"通过"的样子。

## 第二轮：又抓出两处漏检

上一轮只修了 `can` 和一位数，但限定词表仍然只有情态动词与少数动词。补测三条"作者自己都说是猜测"的句子，修前**全部静默通过**：

| 断言 | 证据里的限定 | 修前 | 修后 |
|-|-|-|-|
| `The correspondence holds for all N.` | `In our view … it is plausible` | 通过 | `hedge_escalation` |
| `The surface is minimal, which implies …` | 同一句（两条主张） | 通过 | `not_atomic` |
| `The result extends to finite temperature.` | `We speculate … remains open` | 通过 | `hedge_escalation` |

原子性判据原来只看逗号与分号，一个 `which` 从句藏着第二条断言就看不见；现在把 `which/while/whereas/although/but/thereby/so that/and thus/and therefore` 都算进来，长度阈值也从 60 降到 40。

代价是 `would/should` 这类高频情态词会带来误报——摘要里正常的 "would allow" 也会触发。这条写进了 `docs/methods.md` 的已知弱点，没有藏。
