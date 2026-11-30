---
name: methods-number-trace
description: 写方法与实验章节，并保证正文里每个数值都能追溯到配置、日志或材料。当任务要求撰写 Methods/Experiments、整理实验设置、核对参数取值或检查可复现性时使用。产出 methods.md、numbers.csv（每个数值的来源文件与行号）、checklist.md（应报项）与 result.json，未溯源的数值一律报错。
---

# 方法与实验章节：每个数字都要有出处

方法章节最典型的失败不是写得含糊，而是**写得很清楚但数字是编的**。配置里 `epochs: 10`，正文写"训练 12 轮"——读者看不出来，复现的人两天后发现。

本 Skill 把"写得准"变成可执行的检查：正文里每一个数值，都要在材料里找到出处（文件 + 行号），找不到就报错。

## 何时使用

- 用配置文件、运行日志、实验记录写 Methods / Experiments。
- 核对正文数值与配置表是否一致。
- 检查应报项（种子、批量、轮数、硬件、划分）是否齐全。

不适用：引言与相关工作（用 `intro-grounding`）、语言润色（用 `academic-polish-guard`）。

## 输入

| 路径 | 内容 |
|-|-|
| `/input/case.json` | 案例标识与约束（含 `case_id`） |
| `sources/` | 材料：`config.yaml`、`run.log`、`notes.md` 等纯文本 |
| `checklist.json` | 应报项清单（可选） |
| `draft.md` | 待核验的章节草稿 |

## 输出契约（`/app/output`）

| 文件 | 说明 |
|-|-|
| `result.json` | `case_id`、`status`、`stats`、`counts`、`uncertainty` |
| `methods.md` | 定稿章节 |
| `numbers.csv` | 每个数值：取值 / 单位 / 状态 / 来源 / 上下文 |
| `checklist.md` | 应报项缺失与问题表 |

## 三步调用

`SKILL_DIR` = 本文件所在目录。

```bash
python3 "$SKILL_DIR/scripts/trace_numbers.py" --draft /app/work/draft.md \
        --sources /app/work/sources --checklist /app/work/checklist.json \
        --out /app/work/report.json
python3 "$SKILL_DIR/scripts/emit.py" --draft /app/work/draft.md \
        --report /app/work/report.json --out /app/output --case /input/case.json
```

`trace_numbers.py` 非零退出即为不可交付。

## 查什么

| code | 含义 | 严重度 |
|-|-|-|
| `untraced_number` | 正文数值在材料中找不到 | error |
| `unit_mismatch` | 数值存在但单位与材料不符（已知单位） | error |
| `unverified_unit` | 单位不在已知表中，未能核对 | warning |
| `range_unverified` | 区间在材料中没作为区间出现（端点可能来自不同参数） | warning |
| `ambiguous_quantity` | `several` / `若干` / `大约` 未给具体值 | warning |
| `checklist_missing` | 应报项缺失（种子、批量、硬件等） | warning |

## 单位识别的三个方向

材料里单位可能在数字**后面**（`3.5 h`）、在**前面作为键**（`epochs: 10`、`gpu_memory: 40 GB`），也可能分成两行。

同时要避免把普通词当单位：`64 and learning rate` 里的 `and` 不是单位（有停用词表挡住）。

第三类最容易被忽略：**认识的单位表之外的词**。`1200 mAh` 早先会被记成"1200，无单位"——单位根本没被核对，报告却显示"已溯源"。现在短小的未知词会被当作待核单位，匹配不上就报 `unverified_unit`（warning），**宁可说没核过，也不假装核过**。

### 区间必须作为区间出现

`10–12` 会被拆成 10 和 12 两个端点分别核对。如果 10 来自 `epochs`、12 来自 `layers`，两端都能"溯源成功"——一个编造的区间就这样通过了。所以额外检查：材料里必须有一处**同时**出现这两个数且本身是个区间，否则报 `range_unverified`。

## 单位识别的两个方向

材料里单位可能在数字**后面**（`3.5 h`），也可能在**前面作为键**（`epochs: 10`、`gpu_memory: 40 GB`）。两种都算溯源，否则 `epochs: 10` 会被判成"10 无单位"。

同时，紧跟数字的普通词**不算单位**：`64 and learning rate` 里的 `and` 不是单位。所以只接受白名单里的单位词（`gb`/`h`/`epoch`/`samples`/`%` 等）。

这两个方向都是在真实运行中被误报逼出来的，不是预先设计的。

## 硬规则

1. **不补数值。** 材料里没有的，一律不写；确实需要就标 `[需作者确认]`。
2. **不改材料。** 检查的是草稿与材料的一致性，不是让材料迁就草稿。
3. **单位要写。** 同一数值在不同单位下含义不同（16 GB vs 16 GB/卡）。
4. **应报项缺失要写进 uncertainty。** 不能静默略过。

## 异常处理

| 情况 | 处置 |
|-|-|
| `sources/` 为空 | 拒绝出稿：没有材料就没有可溯源的数值 |
| 材料是二进制（`.pdf`/`.docx`） | 先转文本；本 Skill 只读纯文本 |
| 数值是区间（`10–12`） | 两个端点分别溯源 |
| 数值是公式的一部分 | 用 `[公式]` 标注并说明不参与溯源 |
| 材料本身矛盾（两处值不同） | 报 `untraced_number` 并在 `uncertainty` 里指出冲突位置 |
| 图表里的数值 | 本 Skill 不解析图片；在报告里标注"图内数值未核验" |

## 自查清单

- [ ] `trace_numbers.py` 退出码 0。
- [ ] `numbers.csv` 中 `status=traced` 的比例与 `result.json.stats.traced_ratio` 一致。
- [ ] 所有 error 已处理：要么改正文，要么标 `[需作者确认]`。
- [ ] `checklist.md` 的缺失项已在 `uncertainty` 说明。
- [ ] `result.json.status` 与核验结论一致。

## 依赖

- 必需：`python3` ≥ 3.10（仅标准库）。
- 无第三方依赖；不需要 TeX、不联网。
