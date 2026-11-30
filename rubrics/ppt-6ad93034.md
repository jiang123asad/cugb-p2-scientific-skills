### 学术 PPT 生成与编辑：学术汇报：组织页面，也保留证据映射

#### 1. 题目介绍

你需要围绕“学术 PPT 生成与编辑”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
把固定论文或研究材料组织成结构清楚、证据可追溯、可编辑并符合模板要求的学术汇报产物。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 提取研究问题、方法、结果和限制形成主线。
2. 设计页级主张、图表引用和讲解顺序。
3. 按模板生成可编辑演示文件及必要讲稿/备注。
4. 为每页内容保留论文或材料定位并检查导出渲染。

科研人员几乎每隔一段时间就要把同一份研究材料“翻译”成幻灯片：组会汇报、开题与中期、答辩、项目评审、基金申请。这一步的难点不在于把论文段落复制进页面，而在于取舍与重排——哪些结果值得单独占一页，方法要压到几条，图 3 和图 4 谁先出现，一页里放几个要点听众才跟得上。

现有 AI Agent 或工具在这个场景里的失败相当集中：把论文摘要或段落整段塞进文本框，页面被压满；关键数字从正文抄错或按印象取整，图注和图上标注对不上；图表位置放一张占位图或凭空生成的曲线；模板的字体、配色、页脚风格被覆盖；改一页时顺手改坏母版和后面所有页；导出 PDF 后字体被替换、文字溢出边界、图片被裁掉；多轮迭代之后无法回到上一版，也说不清哪一版是交付版。

本课题聚焦学术页面生成、内容编辑、图表插入和演示稿迭代，要求把一个真实、高频、可检查的任务做成可复跑的 Benchmark，或做成可运行的 Skill、插件或轻量工作流。成果必须明确输入、输出、完成标准、适用边界和不适用情况；不要求覆盖整个领域，但必须在本课题场景中形成独立、可核验的新增价值。

本课题不负责论文精读与文献综述、不负责科研绘图的数据可视化算法本身、不负责学术写作的文字润色，也不负责 PPT 软件本身的开发。

可选择的突破方向：  
优先考虑以下五个方向，也允许提出其他具有明确科研演示价值的编辑问题。

1. 学术页面生成： 从论文正文、结果段落或提纲出发，完成内容取舍与页序规划，生成单页或整稿骨架，明确每页承担的叙事角色。
2. 内容编辑： 支持按指令压缩、扩写、换受众（导师、评审、同行）、换语言地改写页面内容，并保持术语、符号与论文一致。
3. 图表插入： 从论文图表或数据表还原图表，处理图注、编号、单位与引用，明确哪些图可以重绘、哪些只能引用原图。
4. 演示稿迭代： 在多轮修改中保持版本可比对，记录每轮改了什么、为什么改、改坏后如何回退。
5. 模板约束与导出渲染： 在既定母版、字号层级、配色和页脚规范下成稿，并保证导出后版式不塌、字体不丢、图片不裁。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | \*\* 评价是否按任务要求交付一版可打开的学术演示稿，包括页数、页序、每页承担的叙事角色、演讲备注和导出件是否齐备。**；** 评价页面上的数字、图表、图注、引用编号与论文原文、数据表是否一致，有无编造或按印象取整。**；** 评价是否覆盖论文主线、页结构、图表引用、讲解逻辑、模板约束、导出渲染六类要素。**；** 评价源文件、页级金标准、导出件、逐页 diff、运行日志和版本记录能否支撑他人独立复核并复跑。\*\* |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | \*\* 评价在相同论文输入、相同模板和相同运行条件下，加载成果后页面质量相比基础 Agent 是否提升。**；** 评价是否减少返工页数、重排次数、导出复查轮次或整体人工修改量。**；** 评价是否通过公平对照证明页面质量或制作效率的改善。\*\* |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | \*\* 评价是否形成基础 Agent 或现有方案不具备、或难以稳定实现的页序规划、模板槽位填充、图表数据绑定与局部编辑能力。**；** 评价内容取舍、页序组织、槽位约束、图表重绘、编辑定位、导出校验等方法是否带来实质改进。**；** 评价是否证明创新点相对科学空间现有能力、开源方案或商用插件的边界和价值。\*\* |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | \*\* 评价 Agent 是否能正确触发和调用，用户是否能按说明用一篇论文生成一版可用稿。**；** 评价在不同论文类型（综述、实验、理论）、不同模板和重复运行下能否持续产出不塌版的成稿。**；** 评价对论文缺图、图片为位图无法取数、模板槽位不足、字体缺失、页数超限、导出失败等情况的识别与处置能力。\*\* |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | \*\* 评价使用说明、模板与依赖、参数、示例、页数限制、导出要求和已知问题是否齐全。**；** 评价作品本体、模板、页面骨架、图表重绘脚本、题集与页级金标准能否被他人直接复用。**；** 评价是否沉淀可分享的案例、题集、页面骨架方法与真实应用价值。\*\* |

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
