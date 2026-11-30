---
name: kg-evidence-graph
description: 从论文构建带证据的知识图谱：实体、关系、每条边的页码与原文摘句，并支持基本查询。当任务要求实体关系抽取、文献知识图谱、图谱导出或关系查询时使用。产出 graph.jsonld、nodes.csv、edges.csv、graph.dot、queries.md 与 result.json；悬空边、无证据边、自环、非法关系类型都会被判错。
---

# 带证据的文献知识图谱

知识图谱的失败方式和文档不同：**一条编造的边会把两个真实实体连起来**，之后所有查询都会给出错误答案，而且看起来完全正常。

所以本 Skill 对边的要求比对节点严得多：类型要在词表内、端点要存在、每条边必须带页码和逐字摘句，摘句要真能在该页找到。

## 何时使用

- 从论文抽实体与关系，做可查询的小图谱。
- 校验已有图谱的边是否有据、方向是否正确。
- 需要导出 JSON-LD / CSV / Graphviz 三种形态。

不适用：大规模跨库图谱（需要实体对齐与去重策略）、纯文本摘要。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束（含 `case_id`） |
| 论文正文 | 二选一：`structure.json` 或带 `[[p.N]]` 标记的纯文本 |
| `graph.json` | 节点与边（模型写） |
| `queries.json` | 要回答的查询（建议 ≥3 条） |

## 输出契约（`/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`stats`、`counts`、`uncertainty` |
| `graph.jsonld` | 实体 + 关系，带 `@context` |
| `nodes.csv` / `edges.csv` | 扁平表，便于比对与复核 |
| `graph.dot` | Graphviz 可视化 |
| `queries.md` | 查询结果 + 支撑边与证据 |

## 三步调用

`SKILL_DIR` = 本文件所在目录。

```bash
python3 "$SKILL_DIR/scripts/verify_kg.py" --graph /app/work/graph.json \
        --text /app/work/source.txt --out /app/work/report.json
python3 "$SKILL_DIR/scripts/emit.py" --report /app/work/report.json \
        --graph /app/work/graph.json --queries /app/work/queries.json \
        --out /app/output --case /input/case.json
```

`verify_kg.py` 非零退出即为不可交付。

## 图格式

```json
{
  "meta": {"paper": "arXiv:...", "authors": "...", "year": 1998},
  "nodes": [{"id": "n1", "label": "...", "type": "Theory", "aliases": ["..."]}],
  "edges": [{"id": "e1", "source": "n1", "relation": "consistent_with", "target": "n2",
             "evidence": {"page": 5, "quote": "……（逐字）"}}]
}
```

`queries.json`：

```json
[{"id": "Q1", "kind": "neighbors", "node": "n1"},
 {"id": "Q2", "kind": "by_relation", "relation": "consistent_with"},
 {"id": "Q3", "kind": "between", "source": "n1", "target": "n2"},
 {"id": "Q4", "kind": "path", "source": "n1", "target": "n4", "depth": 3}]
```

`path` 是无向 BFS（默认最多 3 跳），答案给出完整节点链，并逐边列出证据。

## 查什么

| code | 含义 | 严重度 |
|-|-|-|
| `dangling_edge` | 边的端点不存在 | error |
| `edge_without_evidence` | 边缺少页码或摘句 | error |
| `evidence_not_on_page` | 摘句不在该页（提示实际页） | error |
| `invalid_relation` | 关系类型不在词表 | error |
| `invalid_node_type` | 实体类型不在词表 | error |
| `self_loop` | 自环边 | error |
| `duplicate_edge` | 同一三元组重复 | error |
| `duplicate_node_id` | 节点 id 重复 | error |
| `possible_alias_split` | 标签归一后相同但节点不同（可能是别名，也可能是不同对象） | warning |
| `possible_acronym_match` | 一个短全大写标签疑似另一节点的缩写（如 `SYM` 与 `super-Yang-Mills`） | warning |
| `orphan_node` | 节点未连任何边 | warning |

`invalid_node_type` 会给出最接近的合法类型建议（`Theoryy` → "可能是 Theory"），省去翻词表。

**`possible_alias_split` 与 `possible_acronym_match` 都只报告不合并。** 判断"两个 `large N limit` 是同一概念还是不同语境下的两个对象"、"`SYM` 是不是那个节点的缩写"需要人；工具擅自合并正是"把不同对象错误合并"的来源。

## 硬规则

1. **无证据不建边。** 共现、综述转述、推测都不能当直接证据。
2. **关系方向要对。** `A uses B` 与 `B uses A` 是两条不同的边。
3. **别名只提议不合并。** 合并要留下依据。
4. **类型走词表。** 自定义类型要先改 `--vocab`，而不是随手写。
5. **查询要能用。** 至少给出 3 条真实查询及其结果与证据。

## 异常处理

| 情况 | 处置 |
|-|-|
| 没有页码信息 | 拒绝：无法绑定证据 |
| 一条边涉及多处原文 | 取最直接的一处，另一处在 `uncertainty` 注明 |
| 关系是"可能相关" | 不建 `causes` 类边；用 `consistent_with` 或在 uncertainty 说明 |
| 实体跨论文同名 | 加 `aliases` 并注明来源论文，不静默合并 |
| 论文相互矛盾 | 两条边都保留，`relation` 分别为 `supports` / `contradicts`，并在报告标注冲突 |
| 图规模大（>500 节点） | 仍可校验；`graph.dot` 建议改用子图导出 |

## 自查清单

- [ ] `verify_kg.py` 退出码 0。
- [ ] 每条边都有 page 与 quote，且能在该页找到。
- [ ] 节点类型、关系类型都在词表内。
- [ ] `queries.md` 里至少 3 条查询有非空结果或有明确的"无此关系"说明。
- [ ] `possible_alias_split` 已人工确认（合并或保留并说明）。
- [ ] `result.json.status` 与校验结论一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 可选：Graphviz（把 `graph.dot` 渲染成图片；不装也能交付）。
