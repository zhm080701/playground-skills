# Playground 产品赛 · Skill 作品集

每个目录是一个可被 Agent 调用的 Skill：`SKILL.md` 是入口，`scripts/` 是可执行的检查/生成脚本，
`docs/` 记录方法与已知限制，`examples/` 是最小调用示例。

| 目录 | Skill 名 | 赛题 | 说明 |
|-|-|-|-|
| `skills/paper-to-academic-deck` | `paper-to-academic-deck` | 论文转学术 PPT（ppt-c7b80f0d） | 把一篇论文重写成能被讲、能被核查、能被编辑的学术汇报 PPT。当任务要求从论文/研究材料生成学术汇报、组会或答辩幻灯片，并且需要保留图表编号与页码级证据、讲稿备注、以及真实渲染预览时使用。产出可编辑 .pptx、页级证据映射、与页面不重复的讲稿、PDF/PNG 渲染预览和 result.json。 |
| `skills/01-paper-translate` | `paper-translate-bilingual` | 文献翻译（product-arena-01） | 把一篇英文科研论文译成可核验的中英双语对照稿。当任务要求翻译论文/文献、生成双语对照、统一术语或在长文翻译后核对数字与引用时使用。产出段落级对齐的双语文件、锁定的术语表、译注、质量审计报告和 result.json，每段都能回指原文页码。 |
| `skills/02-academic-polish` | `academic-polish-guard` | 学术语言润色（product-arena-02） | 学术语言润色，且保证润色没有改动事实。当任务要求修改论文/摘要/基金申请书的语法、用词、语气或中译英表达，同时必须守住数字、单位、引用编号、限定强度与否定范围时使用。逐句给出改前/改后/改动类型/理由，并用守卫脚本检查"结论是否被偷偷加强或削弱"，产出 polished.md、diff.md、cha |
| `skills/03-reference-audit` | `reference-audit` | 参考文献与引用管理（product-arena-03） | 审计 LaTeX 工程的参考文献与正文引用是否一致，并导出可用的清洗后文献库。当任务涉及参考文献管理、\cite 与 .bib 对不上、条目重复、格式统一或参考文献排序时使用。产出 clean.bib、references.md（按首次引用排序）、audit.md、issues.csv 与 resu |
| `skills/04-intro-grounding` | `intro-grounding` | 引言与相关工作（product-arena-04） | 写引言与相关工作，并保证每句断言要么有出处、要么明确标注为作者判断。当任务要求撰写 Introduction / Related Work、梳理研究空白、组织相关工作或核对贡献表述与引用时使用。逐句核验引用键是否存在、强断言是否有可查证据，产出 intro.md、claims.csv（断言账本）与  |
| `skills/05-methods-numbers` | `methods-number-trace` | 方法与实验章节（product-arena-05） | 写方法与实验章节，并保证正文里每个数值都能追溯到配置、日志或材料。当任务要求撰写 Methods/Experiments、整理实验设置、核对参数取值或检查可复现性时使用。产出 methods.md、numbers.csv（每个数值的来源文件与行号）、checklist.md（应报项）与 result |
| `skills/06-paper-notes` | `paper-note-cards` | 文献总结与结构化笔记（product-arena-06） | 把论文整理成带页级锚点的结构化笔记卡。当任务要求做论文卡片、章节摘要、知识点清单或可检索笔记，并且每条结论都要能回到原文页码时使用。产出 notes.md、cards.csv（可跨论文并排比较）、coverage.md 与 result.json，锚点或字段缺失会被判错。 |
| `skills/07-latex-doctor` | `latex-build-doctor` | LaTeX 写作与编译（product-arena-07） | 诊断并修复 LaTeX 工程的编译问题。当任务要求编译论文/模板、定位编译错误、检查引用与标签、适配期刊模板或让构建可复现时使用。先做不依赖 TeX 的静态检查（未定义引用、重复标签、丢 cite、环境不配对、导言区错放），再按轮次编译并把日志解析成带文件名+行号+根因类别的条目，产出 report |
| `skills/08-pdf-parser` | `pdf-structure-parser` | 文献文档解析（product-arena-08） | 把科研 PDF 解析成带页码锚点的结构化元素（标题/章节/正文/公式/图表题注/脚注/参考文献），并给出正确阅读顺序。当任务要求解析论文、提取章节结构、修正双栏串栏、把 PDF 变成可定位的结构化数据时使用。产出 document.md、elements.csv、章节树、质检报告与 result.j |
| `skills/09-nanopub` | `nanopub-assertions` | Nanopublication（product-arena-09） | 把论文结论拆成可判断真假的原子断言，并为每条绑定最小证据与来源元数据。当任务要求生成 Nanopublication、拆解断言、做断言校验或结构化知识导出时使用。产出 nanopubs.jsonld（带 @context）、assertions.csv、report.md 与 result.json |
| `skills/10-knowledge-graph` | `kg-evidence-graph` | 文献知识图谱（product-arena-10） | 从论文构建带证据的知识图谱：实体、关系、每条边的页码与原文摘句，并支持基本查询。当任务要求实体关系抽取、文献知识图谱、图谱导出或关系查询时使用。产出 graph.jsonld、nodes.csv、edges.csv、graph.dot、queries.md 与 result.json；悬空边、无证据 |

## 怎么用

1. 读某个目录下的 `SKILL.md`（含 YAML frontmatter：`name` 与 `description`）。
2. 按其中的「调用」小节跑脚本；脚本只依赖 Python 3.10+ 标准库，少数需要 `pypdfium2` / `python-pptx` / LibreOffice。
3. 每个 Skill 的 `docs/methods.md` 末尾有「已知弱点（0.2 更新）」，写明已修与未修的部分。

## 不包含的内容

- 不含任何令牌、凭据或会话日志。
- 不含竞赛方提供的案例数据；示例均标注为构造样例。
