### 学术汇报内容组织：学术汇报：组织页面，也保留证据映射

#### 1. 题目介绍

你需要围绕“学术汇报内容组织”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
把固定论文或研究材料组织成结构清楚、证据可追溯、可编辑并符合模板要求的学术汇报产物。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 提取研究问题、方法、结果和限制形成主线。
2. 设计页级主张、图表引用和讲解顺序。
3. 按模板生成可编辑演示文件及必要讲稿/备注。
4. 为每页内容保留论文或材料定位并检查导出渲染。

学术汇报不是把论文压缩一遍。同一份研究，组会要讲清方法与进度，答辩要讲清创新点与边界，评审要讲清结论与证据强度；听众、时长、页数、模板、图表和问答压力共同约束着"哪些内容上页、按什么顺序讲、每页留一句什么话"。现有 Agent 在这个环节的典型表现是：把摘要和 Results 逐段搬成页面，页数与讲述时长脱节，图表与页内结论不对应，公式和引用编号错位，讲解备注缺失或与页面重复，导出后字体、配色、母版不合规，被追问时没有任何准备。

本课题聚焦报告目标、听众、叙事顺序、重点信息和问答准备，要求把一个真实、高频、可检查的任务做成可复跑的 Benchmark，或做成可运行的 Skill、插件或轻量工作流。成果必须明确输入、输出、完成标准、适用边界和不适用情况；不要求覆盖整个"学术 PPT"领域，但必须在本课题场景中形成独立、可核验的新增价值。

本课题不负责论文精读、学术写作成稿与科研绘图本身的素材生产；这三类工作分别由相邻课题承担，本课题只计从已有内容材料到可讲页面的组织与交付。

判断本课题是否做对，不看生成了多少页、套了多少模板，而看三件事：页面上的每一个论断是否能在源材料里找到对应位置、叙事顺序是否服务于指定听众与时长、以及从源材料到成稿的取舍过程能否被他人复核。

可选择的突破方向：  
优先考虑以下五个方向，也允许提出其他具有明确学术汇报价值的内容组织问题。

1. 报告目标： 把"这次汇报要达成什么"转成可检查的目标（例如让评委认可方法新颖性、让合作者理解进度风险），并据此确定页数、时长与结论强度。
2. 听众： 识别听众的先验知识、关注点与可能的质疑，决定背景铺垫的比例、术语解释的范围与证据展示的深度。
3. 叙事顺序： 在"问题—方法—结果—结论"主骨架上安排取舍与铺垫，形成有起承转合的讲述路径，而不是按论文目录逐节搬运。
4. 重点信息： 确定每页唯一主张、支撑证据与图形表达，把一段文字压缩成一句可讲的结论，并标注该结论的证据强度。
5. 问答准备： 预判针对机制、数据、对照与局限的追问，准备可引用的页面、备用页与口径一致的回答要点。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | \*\* 评价是否真正交付一份可直接上台的汇报材料：报告目标、听众定位、叙事顺序、逐页重点信息与问答准备是否形成闭环。**；** 评价页面上的科学内容、数字与图表引用是否与源材料一致，讲解备注是否与页面结论对应，结论强度是否与证据匹配。**；** 评价是否覆盖论文主线、页结构、图表引用、讲解逻辑、模板约束、导出渲染六个方面。**；** 评价从源材料到成稿的取舍、页级映射、导出链路能否被独立复核。\*\* |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | \*\* 评价相同输入、相同听众与时长设定下，加载作品后相比基础 Agent 是否提升汇报内容组织质量。**；** 评价是否减少从论文到可讲稿的人工修改量、返工页数与导出修正次数。**；** 评价是否通过公平对照证明质量或效率改善。\*\* |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | \*\* 评价是否形成基础 Agent 或现有方案不具备、或难以稳定实现的听众适配、页级规划与问答预演能力。**；** 评价叙事模板、内容取舍规则、图表引用绑定、模板约束与导出处理等方法是否带来实质改进。**；** 评价是否证明创新点相对已有方案的边界和价值。\*\* |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | \*\* 评价 Agent 是否能在合适时机触发，用户能否按说明完成一次从源材料到导出文件的完整生成。**；** 评价在不同汇报类型、不同源材料长度与重复运行下能否持续产出可用页面。**；** 评价对论文缺图、图表分辨率不足、公式或符号丢失、模板与内容冲突、字体缺失、导出失败、超时等情况的识别与处置能力。\*\* |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | \*\* 评价使用说明、依赖、模板、导出设置、示例、适用范围与维护信息是否齐全。**；** 评价题集、页级金标准、叙事模板、模板文件、导出脚本等资源能否被他人复用。**；** 评价是否沉淀可分享的汇报案例、页级组织方法、问答准备经验与真实应用价值。\*\* |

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
