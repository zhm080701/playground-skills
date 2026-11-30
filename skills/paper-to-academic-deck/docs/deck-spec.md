# deck_spec.json 参考

`deck_spec.json` 是**唯一的创作接口**：模型只写它，排版、渲染、证据核验都由脚本完成。
完整可运行样例见 `templates/deck_spec.example.json`。

## 顶层

| 字段 | 类型 | 必需 | 说明 |
|-|-|-|-|
| `deck` | object | 是 | 全局设定 |
| `slides` | array | 是 | 页列表，顺序即放映顺序 |

### `deck`

| 字段 | 类型 | 说明 |
|-|-|-|
| `case_id` | string | 会被写进 `result.json`；缺省会写 `unknown` 并给出警告 |
| `title` | string | 标题页主标题的兜底来源 |
| `subtitle` | string | 标题页副标题，通常放作者与单位 |
| `venue` | string | 会议/期刊/编号 |
| `language` | string | `zh` / `en`，仅作记录 |
| `slide_limit` | int | 页数上限。超出记入 `violations`，`validate_deck.py` 会拦下 |
| `theme` | object | `accent` / `ink` / `muted` / `bg`，6 位十六进制，不带 `#` |

## slides[]

| 字段 | 类型 | 必需 | 说明 |
|-|-|-|-|
| `slide_id` | string | 建议 | 证据映射的主键，如 `S03` |
| `layout` | enum | 是 | `title` / `section` / `claim_text` / `claim_figure` / `table` |
| `claim` | string | 是 | 这一页的主张。整句、可陈述，不要写成"背景介绍" |
| `bullets` | string[] | 否 | 3–5 条为宜；建议单条 ≤ 40 字 |
| `figure` | object | 否 | `{path, caption, kind}`，`layout=claim_figure` 时用 |
| `figures` | object[] | 否 | 2–3 张并排，`layout=claim_figures` 时用；与 `figure` 二选一 |
| `table` | object | 否 | `{columns: string[], rows: string[][]}`，`layout=table` 时用 |
| `evidence` | object[] | **是** | 至少 1 条；为空会在 `warnings` 里点名 |
| `notes` | object | 建议 | `{say, transition, backup}` |

### `figure`

| 字段 | 说明 |
|-|-|
| `path` | 图片绝对路径。不存在或不是有效图片时自动降级为占位框 |
| `caption` | 题注，原样显示在图片下方，通常就是论文的 `Fig. N` 文字 |
| `kind` | `data` / `schematic` / `caption_only` / `formula_image`。`caption_only` 会明确标注"原图未随材料提供" |
| `confidence` | `high` / `low`。`extract_figures.py` 自动裁切时给出；`low` 会写进 `change_log` 提示人工过目 |

`layout=claim_figures` 时把 2–3 个 figure 对象放进 `figures` 数组，等宽并排、各自带题注。超过 3 张只取前 3 张并记入 `change_log`。

### `evidence[]`

| 字段 | 说明 |
|-|-|
| `kind` | `figure` / `table` / `section` / `formula` / `formula_image` / `page` / `caption_only` |
| `ref` | 人类可读引用，如 `Fig. 3` `§2.1` `式 (2.4)` |
| `page` | 论文页码（int）。给了就会校验引文是否真在该页 |
| `quote` | **原文逐字摘句**。会被归一化后与 `paper_blocks.json` 比对 |
| `locator` | 可选，比 `page` 更细的位置描述，写进页脚 |

`quote` 校验规则：去空白、转小写后必须是某个块的子串；同时给了 `page` 时，命中块必须在该页。
不通过时该行 `verified=false`，页面照常生成，但 `result.json` 会降级为 `partial`。

### `notes`

| 字段 | 说明 |
|-|-|
| `say` | 讲这一页时说什么。**不要复述 bullets**，复述会被记进 `change_log` |
| `transition` | 过渡到下一页的一句话 |
| `backup` | 被追问时的补充证据，可写没有空间放进页面的细节 |

## 版式行为

- 16:9（13.333 × 7.5 英寸）。
- 标题自动降号：30pt → 19pt；正文 21pt → 12pt；表格 12pt → 8pt。降号与截断都写入 `change_log.md`。
- 内容页正文少于 5 条时垂直居中，避免上半页堆叠、下半页空白。
- 页脚自动拼 `源：<ref>（p.<page>）`，右下角页码。
- 中文字体按 `Noto Sans CJK SC → Source Han Sans → Microsoft YaHei → PingFang → DejaVu` 顺序探测，命中结果写进 `result.json.deck.font_family`。
