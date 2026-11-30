# 最小调用示例

> **这是示例（example），不是正式案例结果。** 用的是一篇理论论文的 5 页摘录与一个 4 节点 3 边的小图谱，
> 为演示校验与查询流程而构造。平台固定案例的结果由平台自己运行产生。

## 输入

`source.txt`（带 `[[p.N]]` 标记），`graph.json`：

```json
{"nodes": [
   {"id": "n1", "label": "Type IIB string theory on AdS5 x S5", "type": "Theory"},
   {"id": "n2", "label": "N=4 U(N) super-Yang-Mills", "type": "Theory"}],
 "edges": [
   {"id": "e1", "source": "n1", "relation": "consistent_with", "target": "n2",
    "evidence": {"page": 5, "quote": "We are led to the conjecture that Type IIB string theory on (AdS5 x S5) ..."}}]}
```

`queries.json`：邻接、按关系过滤、两点直连，共 3 条。

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/verify_kg.py" --graph graph.json --text source.txt --out work/report.json
python3 "$SKILL_DIR/scripts/emit.py" --report work/report.json --graph graph.json \
        --queries queries.json --out output --case input/case.json
```

## 示意输出

```
output/
  graph.jsonld   实体 + 关系，带 @context
  nodes.csv      4 行
  edges.csv      3 行（含 page / quote）
  graph.dot      Graphviz 可视化
  queries.md     3 条查询的答案 + 用到的边 + 证据原文
  result.json    status=success，nodes=4，edges=3，queries=3
```

`queries.md` 里 Q2 的一段：

```
## Q2 · by_relation consistent_with

答案：Type IIB string theory on AdS5 x S5 -consistent_with-> N=4 U(N) super-Yang-Mills

| 边 | 关系 | 证据 |
| n1 → n2 | consistent_with | p.5 "We are led to the conjecture that Type IIB string theory on (AdS5 x S5) ..." |
```

## 一次真实失败的样子（负对照）

注入：边指向不存在的节点、一条无证据的边、一条重复三元组、一个自环、非法节点类型 `Material`、非法关系 `made_up_relation`、两个同名不同 id 的节点、两个孤立节点：

```
error   invalid_node_type    n5  类型 'Material' 不在词表中
warning possible_alias_split -   标签归一后相同但节点不同：n3, n4
error   dangling_edge        x1  终点 n9 不存在
error   edge_without_evidence x2 边缺少页码或原文摘句
error   duplicate_edge       x3  同一三元组重复出现
error   self_loop            x4  自环边
error   invalid_relation     x5  关系类型 'made_up_relation' 不在词表中
warning orphan_node          n4  节点未连接任何边
```

八类同时报出，退出码 1；换回合规图谱则 `ok=true`。

注意 `possible_alias_split` 只报 warning、**不自动合并**：同名既可能是别名，也可能是两个不同对象，合并的决定必须留给人——这正是"把不同对象错误合并"的来源。

## 第二轮：缩写与查询

上一版把 `SYM` 和 `super-Yang-Mills` 当成两个节点，正是"同一对象重复建节"的典型。现在按"实词首字母"生成缩写（跳过单字母，`N=4 U(N) super-Yang-Mills` → `SYM` 而不是 `NUSYM`），命中报 `possible_acronym_match`；类型写错也会给建议（`Theoryy` → "可能是 Theory"）。

查询新增 `path`（无向 BFS，默认 3 跳）。实测一条：

```
Q2 · path
答案：Type IIB string theory on AdS5 x S5 → super-Yang-Mills → large N limit
| n1 → n2 | consistent_with | p.5 “We are led to the conjecture that …” |
| n2 → n4 | part_of         | p.17 “By deriving various field theories …” |
```

路径上的每条边都带页码与原文，**可以逐跳核对**——否则一个三跳结论没人能验。
