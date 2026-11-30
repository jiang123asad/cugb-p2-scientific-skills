### 科研数据图表生成与编辑：科研绘图：生成图稿，也保留可编辑来源

#### 1. 题目介绍

你需要围绕“科研数据图表生成与编辑”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
依据固定科研材料生成或编辑可复用的科研图稿，保证实体关系、数据映射、可编辑源文件和导出规范。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 从材料中提取实体、关系、数据和图面约束。
2. 完成指定示意图、机制图、流程图或图表编辑。
3. 同时交付可编辑源文件和目标导出件。
4. 标注每个关键元素的来源、版本和导出检查结果。

科研人员最终要交付的不是一段分析结论，而是一张能进论文、报告或汇报材料的图。这一步看起来是“画图”，实际要同时处理四件事：把源数据映射成正确的图元（柱高、点位置、色阶、扇区角度、误差线长度），按目标期刊或模板调整样式（字号、线宽、配色、面板布局、留白），校验标注（轴标签、单位与量级、图例、误差线含义、显著性标记、样本量），并保留图与源数据的对应关系以及可继续编辑的源文件。任何一环出错，图就不敢用。

现有 Agent 和通用绘图工具的典型失败不是“画不出来”，而是“画得像但不准”：数值与源数据表对不上、图例与系列错配、坐标轴量级或单位写错、基因/蛋白/物种/化合物等科学实体名称拼错、中文标注乱码或被替换成方框、多面板对齐错位、导出的是位图或文字被转曲因而无法再改、分辨率与色彩空间不满足投稿要求。更麻烦的是这类失败往往不可见：图面很漂亮，却没人能说清每根柱子的数字来自源数据的哪一列、哪一行。

本课题聚焦 数据图表生成、样式调整、标注校验和源数据关联；不负责统计方法本身的选择与显著性计算是否成立（由数据分析方向负责），也不负责实验方案与实验路线的设计。判断本课题是否做对，不看图好不好看，而看三件事：图上的每个图元能否回到源数据字段、标注与图例是否与数据一致、交付物是否可编辑、可复核、可直接投稿。

可选择的突破方向：  
优先考虑以下五个方向，也允许提出其他具有明确科研价值的图表问题。

1. 数据图表生成： 从表格、统计结果或实验记录出发，按图型要求生成柱状图、折线图、散点图、箱线图、热图或多面板组合图，保证数据到图元的映射可解释。
2. 样式调整： 按目标期刊、模板或团队规范调整字号、线宽、配色、图例位置、面板布局与留白，形成可复用的样式配置而非一次性手工调整。
3. 标注校验： 检查轴标签与单位、刻度范围、图例与系列对应、误差线与显著性标注含义、样本量与图注一致性，识别缺失、错配与遮挡。
4. 源数据关联： 建立图元与源数据字段、行号的对应关系，支持从图回溯到数据、从数据定位到图元，便于复核与返修。
5. 可编辑源文件与导出： 输出符合投稿要求的可编辑矢量文件或演示文稿，控制分辨率、色彩空间、字体嵌入与透明背景等导出参数。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | \*\* 评价是否真正走通“读源数据—出图—按规范调样式—校验标注—交付可编辑文件”的链路，而不是只产出代码片段或示意图。**；** 评价图中呈现的科学内容是否与源数据一致，包括数值与图元高度、坐标轴刻度与单位量级、误差线含义、显著性标记、图例与系列对应，以及基因、蛋白、物种、化合物等科学实体的命名。**；** 评价任务要求的图表要素与六类检查点是否齐备：科学实体、空间关系、数据编码、图例标注、可编辑源文件、导出格式。**；** 评价源数据版本、字段映射、绘图脚本或操作步骤、导出参数、人工修改是否能让他人独立重跑并得到同一张图。\*\* |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | \*\* 评价相同输入下加载作品后，相比不加载的基础 Agent，图的科学正确性、标注完整性与可编辑性是否提升。**；** 评价从输入数据到可交付图表的耗时、人工改图条目与重绘轮次是否下降。**；** 评价是否通过同输入、同数据版本与导出参数的公平对照证明改善。\*\* |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | \*\* 评价是否形成基础 Agent 或现有方案不具备、或难以稳定实现的能力，例如图元到源数据的双向映射校验、图例与系列自动对齐、中文标注与字体回退、可编辑矢量或演示文稿导出、期刊模板适配。**；** 评价数据到图元的映射建模、样式规则化、标注校验策略是否带来实质改进。**；** 评价是否证明新增能力相对已有方案（科学空间现有能力、通用绘图库、现成模板）的边界与价值。\*\* |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | \*\* 评价 Agent 是否能正确触发，用户是否能按说明从数据走到成图。**；** 评价在不同数据规模、不同图型和不同字体环境下重复运行能否持续产出可用图。**；** 评价对数据缺列、空值、量级异常、标签过长、字体缺失、导出失败、标注遮挡等情况的识别与处置能力。\*\* |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | \*\* 评价使用说明、依赖、字体与模板来源、配置、示例、适用范围与限制是否齐全。**；** 评价题集、金标准图、绘图脚本、样式模板、校验清单与导出预设能否被他人直接复用。**；** 评价是否沉淀可分享的图型案例、样式规范、校验经验与真实应用价值。\*\* |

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
Concrete source-bound drawing workorder: source_value_chart. Primary biological sources for figure03; actual source data for charts. Original own16rubric unchanged. Real editable SVG/PNG/PDF and source-preserving edit required; scientific judgement remains native/LLM Judge, not a literal quote or export pass.
