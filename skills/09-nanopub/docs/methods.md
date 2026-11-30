# 方法、边界与维护

## 1. 问题：把"一段结论"当成"一条事实"

论文里的结论句通常是复合的："这些困难可能与基态熵过大有关"——包含"困难存在""与熵有关""这是可能而非确定"三层。整句塞进一个字段，下游无法判断哪部分可被证伪。

拆成原子断言只是第一步。真正的风险在第二步：**拆的过程中强度被放大**。"可能有关"变成"有关"，"某些理论"变成"所有理论"，"can be trusted when N is large"变成"is always trustworthy"。这些断言单独看都很干净，也都能被引用——但它们不是论文说的。

## 2. 三个机制

### 2.1 原子性

断言含并列多子句（`, and`、`；`、`;`）且长度超过阈值时提示拆分。这是启发式，只报 warning——是否该拆仍需人判断。

### 2.2 证据绑定

每条断言带 `page` + 逐字 `quote`。摘句必须在该页找到；找不到时报告"实际在第 N 页"。

### 2.3 强度守卫（核心）

两个方向：

- **限定词**：证据含 `may/might/could/can/conjecture/suggest/...`，断言一个都不含 → `hedge_escalation`。
- **量词**：断言含全称词（`all/every/所有/总是`），证据没有 → `overgeneralized`；证据是存在量词（`some/某些`）而断言全称 → `quantifier_strengthened`。

另外：断言里的数字必须出现在证据里，**包括一位数**——"3 倍"这种最容易被顺手补上。

开发时 `can` 一开始不在限定词表里，导致 `can be trusted` → `is always trustworthy` 只报了 `overgeneralized` 没报 `hedge_escalation`；一位数又被数字过滤器排除，导致"3 倍"漏检。两处都补上了。

## 3. 与基础 Agent 的差别

| 环节 | 基础 Agent | 本 Skill |
|-|-|-|
| 粒度 | 一段一条 | 一断言一真假 |
| 强度 | 常在改写中放大 | 与证据逐词对照 |
| 证据 | 笼统引用 | 页码 + 逐字摘句 |
| 导出 | 散文 | 带 `@context` 的 JSON-LD |

## 4. 边界

- **不判断断言是否为真。** 只判断"是否被这段证据支持、强度是否超过证据"。
- **不做实体消歧。** 同一实体在不同论文里的别名不合并。
- **不做跨论文推理。** 断言之间不建立蕴含关系。
- **不生成正式 nanopub 标识符。** 导出的是本地结构，未发布到公共 nanopub 服务器。

## 5. 已知弱点（0.2 更新）

**已经修掉的**（0.1 → 0.2）：

- **限定词表不全**：0.1 只有情态动词与少数动词，`in our view`、`it is plausible`、`we speculate`、`arguably`、`would/should`、`remains open` 全部漏检——于是"作者自己都说这是猜测"的句子可以写成确定断言而不报错。现在按短语覆盖，实测三条漏检样本全部命中。
- **原子性只靠标点**：`The surface is minimal, which implies that the entropy is bounded.` 只有一个逗号，`clauses` 判据看不见第二个主张。现在加从句标记（`which/while/whereas/although/but/thereby/so that/and thus/and therefore`），并把长度阈值从 60 降到 40。

**仍然存在的**：

1. **量词判断是词表级的**，`the` 的泛指用法可能误判。
2. **`would/should` 会带来误报**：它们是极常见的情态词，摘要里正常的"would allow"也会触发；这类报警需要人看一眼。
3. **`inferred` 类型不做额外校验**——由原文"推出"的断言，机器无法验证推理是否成立。
4. **从句判据只认固定标记**，`given that`、`provided` 之类尚未覆盖。


## 6. 维护

- 版本 0.1。
- 只依赖标准库。
- 扩 `HEDGES` / `UNIVERSAL` 词表是主要维护方式；改完必须重跑负对照，确认 `hedge_escalation` 与 `overgeneralized` 仍能报出，且好集仍为 0 问题。
- 回归：好集（4 条，全部带锚点、强度与证据一致）必须 `ok=true`；坏集（删限定词、加全称词、缺 authors、编数字、复合句）必须报出五类。
