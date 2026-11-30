### 实验装置与技术路线图：科研绘图：生成图稿，也保留可编辑来源

#### 1. 题目介绍

你需要围绕“实验装置与技术路线图”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
依据固定科研材料生成或编辑可复用的科研图稿，保证实体关系、数据映射、可编辑源文件和导出规范。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 从材料中提取实体、关系、数据和图面约束。
2. 完成指定示意图、机制图、流程图或图表编辑。
3. 同时交付可编辑源文件和目标导出件。
4. 标注每个关键元素的来源、版本和导出检查结果。

科研人员在写实验方案、组会汇报、基金申请和论文方法部分时，需要把“装置怎么搭、步骤怎么走、物料从哪来到哪去、技术路线分几个阶段”画成一张别人能看懂的图。这类图不是装饰：装置图的每个部件、每条管路、每个箭头都对应真实的实验条件，错一个连接方向、漏一个关键单元，读者对整套方案的理解就会偏。

现有 AI Agent 与绘图工具的常见问题不是画不出来，而是画得“像”却不对：部件名称与输入材料对不上，管路连接被凭空补齐，材料流向箭头反向，步骤编号与正文顺序错位，图例颜色与图形不一致；交付物往往只有一张栅格截图，没有可编辑源文件，字体未嵌入导致导出后中文变成方框，评审想改一个标注都得重画。

本课题聚焦实验装置、步骤顺序、材料流向和技术路线的清晰表达；不负责数据分析与数值拟合，不判断实验方案本身的科学合理性，也不负责论文排版和期刊投稿格式适配。

判断本课题是否做对，不看图画得多漂亮，而看三件事：图上的每个实体能否追溯到输入材料，实体之间的连接与先后顺序是否成立，交付物能否被别人打开、修改并复跑出同一张图。

可选择的突破方向：  
优先考虑以下五个方向，也允许提出其他具有明确科研价值的绘图问题。

1. 装置结构表达： 从装置清单、装配说明或论文方法段落中抽取部件与接口，画出单元装置的结构与装配关系，处理同类部件区分、接口对齐和局部放大。
2. 步骤顺序表达： 把工艺描述转成带编号的流程图，明确主序列、并行支路、循环回流与终止条件，保证编号与正文可逐条对照。
3. 材料流向表达： 用箭头、线型和颜色表达物料、能量与信息的流向，处理分流合流、回流与废料出口，避免方向相反或断头箭头。
4. 技术路线表达： 把研究内容划分为阶段与里程碑，画出阶段目标、方法手段、输入输出与相互依赖，使读者能看出推进顺序而非并列罗列。
5. 可编辑性与导出规范： 保证图层、文字、图例、配色可修改，字体嵌入、矢量导出、分辨率与画布尺寸符合常见投稿与汇报要求。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | \*\* 评价是否真的把输入材料变成一张可直接使用的装置图、流程图或技术路线图，而不是给一段文字描述或一张示意图截图。**；** 评价图中科学实体与连接关系是否正确，包括部件名称与数量、接口对应、上下游顺序、箭头方向、标注数值与来源是否一致。**；** 评价是否覆盖题面要求的六类要素：科学实体、空间关系、数据编码、图例标注、可编辑源文件、导出格式。**；** 评价图稿、源文件、金标准与渲染记录能否支撑他人独立复核与重绘。\*\* |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | \*\* 评价相同输入下加载成果后，图稿的科学准确性、结构清晰度和可读性相比基础 Agent 是否提升。**；** 评价从输入材料到可交付图稿的耗时、返工轮次和人工修改量是否下降。**；** 评价是否通过公平对照证明质量或效率改善。\*\* |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | \*\* 评价是否形成基础 Agent 或现有绘图方案不具备、或难以稳定实现的能力，例如从装置清单与工艺描述中解析出“实体—连接—步骤—流向”的结构化中间表示，再据此布图与自检。**；** 评价布局策略、编号规则、图例映射、导出校验等方法是否带来实质改进。**；** 评价是否证明创新点相对已有方案的边界与价值。\*\* |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | \*\* 评价 Agent 是否能正确触发和调用，用户是否能按说明从输入材料走到导出成图。**；** 评价在不同装置复杂度、不同路线结构和重复运行下能否持续产出可用图稿。**；** 评价对部件参数缺失、工艺描述歧义、接口信息冲突、字体缺失、导出失败、画布溢出等情况的识别与处置能力。\*\* |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | \*\* 评价使用说明、输入约定、图元规范、导出参数、示例、限制和维护信息是否齐全。**；** 评价 Skill 本体、图元库、布局模板、题集、金标准与导出脚本能否被他人直接复用。**；** 评价是否沉淀可分享的图例规范、布局经验、失败清单和真实应用价值。\*\* |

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
Concrete source-bound drawing workorder: apparatus_and_technical_route. Primary biological sources for figure03; actual source data for charts. Original own16rubric unchanged. Real editable SVG/PNG/PDF and source-preserving edit required; scientific judgement remains native/LLM Judge, not a literal quote or export pass.
