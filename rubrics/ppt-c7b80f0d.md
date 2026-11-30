### 论文转学术 PPT：学术汇报：组织页面，也保留证据映射

#### 1. 题目介绍

你需要围绕“论文转学术 PPT”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
把固定论文或研究材料组织成结构清楚、证据可追溯、可编辑并符合模板要求的学术汇报产物。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 提取研究问题、方法、结果和限制形成主线。
2. 设计页级主张、图表引用和讲解顺序。
3. 按模板生成可编辑演示文件及必要讲稿/备注。
4. 为每页内容保留论文或材料定位并检查导出渲染。

论文是连续的叙述：一个问题、一套方法、若干组证据、一段讨论，读者可以来回翻页。学术 PPT 是页级的离散表达：一页一个主张，主张背后要挂着论文里的某张图、某张表或某一段结论，还要在给定模板里排得下、讲得通、打开就能放映。这两者之间的转换不是"把段落切成行"，而是一次结构重写。

现有 Agent 或工具在这个转换上最常见的失败不是"生成不出幻灯片"，而是生成了一份看起来像 PPT、却进不了真实科研流程的产物：把论文摘要和正文段落按顺序贴进页面，主线丢失；图表的编号与正文引用错位，讲到第三页时引用的其实是不存在的图；示意图被当成实验数据展示，数值与单位在搬运中被改写；长句塞进窄文本框后溢出页面，或被自动缩放成看不清的字号；模板的标题、页脚、配色被覆盖，交付时无法套用单位或会议的统一版式；讲解备注要么缺失，要么把页面文字重复一遍，起不到提示作用；导出为 PDF 或换一台机器打开后字体被替换，版面整体崩坏。

本课题聚焦从论文提取主线、组织页结构、保留证据并形成可讲解演示这条链路，不负责论文精读结论的生成、不负责科研绘图本身的图形设计与美化、也不负责学术写作润色。相邻课题产出的内容可以作为输入，但本课题只对"论文内容如何变成可讲、可核验、可编辑的学术 PPT"负责。

判断本课题是否做对，不看生成了多少页、用了多少模板，而看三件事：主线是否与论文自身的贡献一致，而不是按段落顺序搬运；每一页的内容能否回溯到论文中的图、表、章节或数据；成品能否在指定的模板与软件版本中正常打开、播放、编辑，并由他人按记录复跑出同一版式。

可选择的突破方向：  
优先考虑以下六个方向，也允许提出其他具有明确科研价值的转换问题。

1. 论文主线提取： 识别论文要解决的问题、核心做法、关键证据和结论，形成页序可讲的叙事骨架，区分主结论与支撑性细节。
2. 页结构与信息分层： 决定每页承载的主张、要点数量与层级，把长段落改写为可讲述的短语，控制单页信息密度。
3. 图表引用与证据保留： 为每页定位论文中的图、表、公式或数据来源，保留编号、单位、图注和必要条件说明，防止张冠李戴。
4. 讲解逻辑与备注： 生成与页面对应但不重复页面文字的讲解备注，说明过渡、强调点与被问到时的补充证据。
5. 模板约束与版面适配： 在给定模板的占位符、字号层级、配色和页脚规则内排布内容，处理长标题、多图并列和大表格。
6. 导出渲染与可编辑性： 保证导出为 PDF 或换机打开后字体、图形、项目符号不崩坏，源文件仍可逐页编辑。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | \*\* 评价是否真正把一篇论文变成主线成立、页序可讲、可在目标模板中交付的学术 PPT，而不是把段落切块贴进页面。**；** 评价页面上的数字、单位、方法名称、结论表述与论文是否一致，图表编号与正文引用是否对得上，是否存在把示意图当实验数据、把他人结果当本文结果的情况。**；** 评价论文主线必需页是否齐全，以及论文主线、页结构、图表引用、讲解逻辑、模板约束、导出渲染六类要素的覆盖程度。**；** 评价每页内容能否回溯到论文的具体图、表、章节或页码，是否提供页级金标准、源文件与导出文件。\*\* |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | \*\* 评价在相同论文、相同模板、相同软件版本与页数上限下，加载成果后页级正确性、主线清晰度与版面合规是否稳定优于不加载的基础 Agent。**；** 评价从拿到论文到形成可讲 PPT 的端到端耗时，以及人工修改页数是否下降。**；** 评价是否通过同输入、同模板、同版本的公平对照证明质量或效率改善。\*\* |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | \*\* 评价是否形成基础 Agent 或现有方案不具备、或难以稳定实现的能力，例如论文图表定位与页级引用、按模板占位符约束排版、讲解备注与页面内容分离生成。**；** 评价主线抽取、页结构映射、图表对齐、备注生成等方法是否带来实质改进，而非包装。**；** 评价是否证明创新点相对已有方案（通用 PPT 生成工具、手工排版流程、其他课题产出）的边界与价值。\*\* |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | \*\* 评价 Agent 是否能被正确触发，用户是否能按说明用一篇论文跑出可打开、可编辑的 PPT。**；** 评价在不同论文类型、不同模板和重复运行下，能否持续产出可打开、不崩版、可编辑的成果。**；** 评价对图表无法提取、公式为图片、PDF 加密、模板占位符不足、字体缺失、页数超限等情况的识别与处置能力。\*\* |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | \*\* 评价使用说明、依赖、模板要求、示例、适用范围、限制和维护信息是否齐全。**；** 评价 Skill 本体、模板、页级大纲模板、证据映射表、题集与金标准等资源能否被他人复用。**；** 评价是否沉淀可分享的论文转 PPT 案例、模板方法、实践经验和真实汇报价值。\*\* |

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
| 可编辑演示文件 | 页级结构、主张、图表、讲稿/备注和模板结果；完成标准：能围绕论文主线讲清楚 |
| 页级证据映射 | 每页内容对应论文图、表、章节或数据；完成标准：引用准确，未改写事实 |
| 渲染与版本记录 | 源文件、导出件、字体/模板和修改记录；完成标准：可打开、播放、编辑并复核 |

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


## Concrete editable presentation task
Concrete organizer-frozen slide task: actual master/layout-based editable template, actual starting deck where edit/adapt requires one, fixed audience/time/slide count and full-source/uncertainty rules. Original16rubric/scientific material unchanged. Technical file checks do not certify presentation science or quality.
