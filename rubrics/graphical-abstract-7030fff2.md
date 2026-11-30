### Graphical Abstract（图形摘要）：科研绘图：生成图稿，也保留可编辑来源

#### 1. 题目介绍

你需要围绕“Graphical Abstract（图形摘要）”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
依据固定科研材料生成或编辑可复用的科研图稿，保证实体关系、数据映射、可编辑源文件和导出规范。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 从材料中提取实体、关系、数据和图面约束。
2. 完成指定示意图、机制图、流程图或图表编辑。
3. 同时交付可编辑源文件和目标导出件。
4. 标注每个关键元素的来源、版本和导出检查结果。

Graphical Abstract（图形摘要）是论文、基金申请和成果汇报里最容易被快速浏览、也最容易被误读的一页。它要在单页之内把研究问题、方法路线、核心结果和结论压缩成一套自洽的视觉语言：哪些是研究对象（分子、细胞、材料、器件、样本），它们之间处于什么空间或因果位置关系，哪条通路用箭头表示，哪组数值用颜色、长度或面积编码，图例、比例尺、单位和条件标签放在哪里。这张图既要让同行一眼读懂主线，又要能回到原始数据、机制描述和实验记录上逐项核对。

现有 AI Agent 或工具在这个场景中的常见问题，通常不是“画不出来”，而是画出来的东西进不了真实科研流程。任务边界不清，用户给的是实验记录或一段研究描述，Agent 直接产出一张看起来热闹的信息图，但实体张冠李戴、通路方向与因果相反、图例颜色与数据编码不对应；输入输出不固定，同一份材料两次运行得到两套完全不同的版式，无法判断哪一版可用；过程不可复核，只留下最终 PNG 截图，说不清某个箭头、某个分组色、某个数值标签从何而来；关键证据缺失，图中出现的数字在来源材料里找不到对应记录；失败后无法定位或恢复，画布溢出、字号过小、导出时字体被替换之后只能整张重画。

本课题聚焦 研究问题、方法、核心结果和结论的单页视觉摘要，要求把一个真实、高频、可检查的任务做成可复跑的 Benchmark，或做成可运行的 Skill、插件或轻量工作流。Benchmark 原则上覆盖“Graphical Abstract（图形摘要）”中的不同输入类型、任务难度和典型失败；题集至少覆盖科学实体、空间关系、数据编码、图例标注、可编辑源文件、导出格式六个方面。涉及主观判断时，须写明参考答案、来源定位、可接受范围和不确定性；涉及数值、结构或操作结果时，须保留可复核的金标准、日志或版本记录。

本课题不负责论文正文写作、统计分析和实验方案设计，只对图形中的科学内容表达、版式、可编辑性和导出质量负责。判断本课题是否做对，不看图有多精美，而看三件事：图中的每个实体、关系与数值能否追到来源材料；同样输入能否稳定复现出结构一致的图稿；交付的是不是可继续编辑的源文件，而不是一张无法修改的位图。

可选择的突破方向：  
优先考虑以下五个方向，也允许提出其他具有明确科研价值的图形摘要问题。

1. 研究问题与机制的图形化抽取： 从研究描述或实验记录中识别要表达的问题、方法路线和结论，形成“面板—要点”映射，明确哪些信息必须上图、哪些只能进图注。
2. 科学实体与空间关系： 处理分子、细胞、组织、材料、器件、样本等实体的层级、位置、相互作用方向和尺度关系，避免实体混淆与层级错位。
3. 数据编码与图例标注： 把核心结果映射为颜色、长度、面积、亮度等视觉通道，保证图例、色阶、单位与原始数据一一对应，并照顾色觉差异与灰度打印。
4. 版式与视觉层级： 在单页内安排多面板的阅读顺序、留白、字号层级和视觉焦点，使读者按“问题→方法→结果→结论”的顺序阅读而不迷路。
5. 可编辑源文件与导出规范： 输出分层、命名清楚、文字可编辑的源文件，并按规定格式与分辨率导出，处理字体嵌入、画布尺寸与印刷要求。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | \*\* 评价是否真正产出“研究问题—方法—核心结果—结论”的单页图形摘要，并交付可继续编辑的源文件。**；** 评价图中科学实体、实体间关系、数据编码与图例是否与来源材料一致。**；** 评价四要素与图例、单位、比例尺等辅助信息的覆盖程度。**；** 评价图稿、来源映射、版本与导出记录能否支持独立复核。\*\* |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | \*\* 评价相同输入下加载 Skill、插件或工作流后，相比不加载的基础 Agent 是否提升图稿质量。**；** 评价是否减少重绘、重排版、跨软件搬运和人工返工。**；** 评价是否通过公平对照证明质量或效率改善。\*\* |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | \*\* 评价是否形成基础 Agent 或现有方案不具备、或难以稳定实现的图谱式表达能力。**；** 评价实体抽取规则、视觉通道映射、版面约束和导出检查等方法是否带来实质改进。**；** 评价是否证明创新点相对已有绘图方案的边界和价值。\*\* |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | \*\* 评价 Agent 是否能正确触发，用户是否能按说明完成从材料到成图并导出。**；** 评价在不同图型、不同材料和重复运行下能否持续产出结构一致、可编辑的图稿。**；** 评价对材料缺关键数值、实体歧义、文字溢出、字体缺失、画布超限和导出失败等情况的识别与处置能力。\*\* |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | \*\* 评价使用说明、模板、依赖、导出参数、示例、限制和维护信息是否齐全。**；** 评价图稿模板、图层结构与命名、图例样式、导出配置和题集能否被他人直接复用。**；** 评价是否沉淀可分享的图稿案例、版式经验、Benchmark 和真实应用价值。\*\* |

质量与增益以平台固定案例、基础 Agent/Skill Agent 对照结果和可核验记录为依据；文字自述不能替代实际运行证据。

**GitHub 公开作品链接（5 分）**　提交本题作品的 GitHub 公开链接。评审无需登录即可打开链接并找到本次提交的作品，得 5 分。缺交或经核实链接无效，本项得 0 分，其他评分项按原规则计分。

#### 3. 交付要求

**提交材料**

参赛者只提交 Skill 及其必要资源；平台统一使用本题固定的 3 个案例运行 Skill。

| 材料 | 必需内容 | 交付标准 |
|-|-|-|
| Skill 本体 | `SKILL.md`，以及实际使用的提示、规则或处理流程；写清用途、适用条件、调用方式、输入输出和异常处理。 | 平台能据此加载并执行给定案例，不能用预制答案代替实际运行。 |
| 运行必需的脚本与资源 | 实际依赖的脚本、配置、模板、词表或其他资源；写清版本、安装方式、路径、来源和使用条件。 | 文件齐备、路径有效，不依赖作者未说明的个人文件或手工操作。 |
| 使用与方法说明 | 完整调用步骤、输入输出解释、关键方法、适用场景、限制、失败处理和自查方法。 | 其他人或 Agent 可按说明独立使用，说明与提交版本一致。 |
| 最小调用示例 | 至少一组输入、调用方式和示意输出；示意输出须标明为示例。 | 足以说明接口和完整使用流程，不冒充正式案例结果。 |

**Skill 运行后的输出要求**

每个案例返回一份结构化结果，保留输入标识、主结果、证据/来源定位、运行状态和不确定性。

| 内容 | 字段与要求 |
|-|-|
| 可编辑源文件 | 示意图、机制图、流程图或图表的分层源文件；完成标准：实体、关系、图例和数据映射正确 |
| 导出件 | 目标格式、尺寸、分辨率、字体和色彩检查；完成标准：可在目标场景打开和使用 |
| 来源与修改记录 | 元素来源、版本、数据映射和人工确认；完成标准：关键图面可核验，异常有说明 |

正式测试案例、白板和测评结果由平台提供或生成，参赛者无须另交三个测试案例、白板或预先生成的正式答案。材料缺失、无法判断和运行失败要分别说明。

**本题作品的 GitHub 公开链接**　请在提交材料中填写作品所在的 GitHub 仓库、目录或文件链接。如一个仓库包含多个作品，请直接链接到本题作品所在位置，或在链接旁注明目录或文件名。提交前请用未登录 GitHub 的浏览器窗口打开一次，确认能看到作品。

请在提交目录根路径放置 `GITHUB_URL.txt`，第一行写 GitHub 链接。如需指定作品文件，可在第二行写本次提交目录中的相对文件路径。

## Harbor技术提交约定

# Runtime contract
This is a Skill authoring task. Create /app/submission/SKILL.md and any required text resources. Use valid name/description YAML frontmatter. Do not submit prepared answers or formal test outputs. The evaluator installs the actual Skill under /skills/weekly-skill, then runs official DeepSeek Harness on each fixed original case.

At execution time original input is /input/case.json and task.md. Material and artifacts are provided according to the topic; PDF parsing receives the actual PDF without a pre-extracted answer layer. Read actual files instead of assuming source content from labels. Work under /app/work; final actual results and editable artifacts belong under /app/output, including result.json with all original output_contract fields and case_id. Include honest status, sources, uncertainty and change records. Editable Office/slide/diagram outputs should also have real rendered PDF/PNG previews for inspection. A partial result must identify its limits. Do not fabricate missing software state or scientific data.

Model, source/case versions, runtime, budgets and actual native traces are recorded by the platform; do not invent benchmark scores. Execution budget: 64 model requests, 900 seconds, 16384 tokens per response including reasoning. Save honest partial deliverables early and improve incrementally. Three cases, three repetitions per condition; actual service failures are paused separately. The platform provides/generates any required comparison; participants do not provide hidden tests or whiteboards. Skill resources: at most 50 UTF-8 text files, 500KB each and 2MB total, no symlinks. Runtime artifacts may be binary and are retained independently of final JSON validity.

实际输入文件和原论文是事实依据；不依据错误的领域标签补造数据。


Provided resources and preinstalled tools are listed in `environment/resources.yaml`.


## 组织方具体输入修订
Concrete source-bound drawing workorder: graphical_abstract. Primary biological sources for figure03; actual source data for charts. Original own16rubric unchanged. Real editable SVG/PNG/PDF and source-preserving edit required; scientific judgement remains native/LLM Judge, not a literal quote or export pass.
