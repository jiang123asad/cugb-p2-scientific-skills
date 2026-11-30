### 学术 PPT 模板与格式适配：学术汇报：组织页面，也保留证据映射

#### 1. 题目介绍

你需要围绕“学术 PPT 模板与格式适配”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
把固定论文或研究材料组织成结构清楚、证据可追溯、可编辑并符合模板要求的学术汇报产物。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 提取研究问题、方法、结果和限制形成主线。
2. 设计页级主张、图表引用和讲解顺序。
3. 按模板生成可编辑演示文件及必要讲稿/备注。
4. 为每页内容保留论文或材料定位并检查导出渲染。

科研人员在“学术 PPT 模板与格式适配”场景中，需要稳定完成模板套用、版式约束、字体颜色、图表适配和批量一致性。现有 AI Agent 或工具常见的问题是任务边界不清、输入输出不固定、过程不可复核、关键证据缺失、失败后无法定位或恢复：论文原文被整段粘进默认模板，母版与版式并没有真正继承；文本框溢出页面后靠把字号压到不可读来硬塞；图表图片被拉伸变形，图号与正文引用错位；只把封面和前三页修好，其余页面仍是旧模板；导出 PDF 后字体被替换、图片丢失。结果看起来“像一份 PPT”，却难以进入真实科研流程。

题集至少覆盖六类要素：论文主线、页结构、图表引用、讲解逻辑、模板约束、导出渲染。涉及主观判断时，须写明参考答案、来源定位、可接受范围和不确定性；涉及数值、结构或操作结果时，须保留可复核的金标准、日志或版本记录。

判断本课题是否做对，不看生成了多少页、用了多少模板变量，而看三件事：指定模板是否被真实套用（母版、版式、占位符继承关系可查）、页内内容与源论文和图表是否对得上、以及整册的版式与导出结果能否被他人按记录复跑并逐页核对。

可选择的突破方向：  
优先考虑以下五个方向，也允许提出其他具有明确学术价值的排版问题。

1. 模板套用： 识别模板的母版、版式与占位符结构，把论文内容写入正确的版式，保留主题字体与主题色，处理占位符缺失时的替代方案。
2. 版式约束： 在固定版心内完成元素定位与对齐，处理文本框溢出、标题过长、多图并排、跨页一致等问题，形成可解释的字号与间距阶梯。
3. 字体颜色： 处理中英文字体搭配、字号层级、主题色与强调色、对比度与印刷可读性，避免字体缺失后回退导致版式错乱。
4. 图表适配： 按容器等比缩放或裁切图表，保留坐标轴与图例可读性，统一图表编号与正文引用，处理矢量图与位图混排。
5. 批量一致性： 对整册多页统一应用规则，保证页脚、页码、标题位置、留白和字号层级一致，并在批量处理后校验文件完整性与导出结果。

建议同时把“导出渲染”作为横切关注点：pptx 与导出 PDF/PNG 必须一致，导出环节的字体替换、图片丢失、备注错位都应被记录。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | \*\* 评价是否把源论文与图表真正套进指定模板，交付可打开、可继续编辑的 pptx 及导出件。**；** 评价页内文字、数字、图号与源材料是否一致，图表是否与数据对应，母版与版式的继承关系是否真实发生，导出件是否与 pptx 渲染一致。**；** 评价是否覆盖从封面到结论的主要页类型，以及论文主线、页结构、图表引用、讲解逻辑、模板约束、导出渲染六类要素。**；** 评价源文件、模板、导出件与逐页偏差记录能否支撑他人独立复跑。\*\* |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | \*\* 评价在相同输入材料、相同模板和相同导出环境下，加载作品后相比基础 Agent 的交付质量是否提升。**；** 评价是否减少单册排版耗时、批量返工页数和人工核对工作量。**；** 评价是否通过公平对照证明质量或效率改善。\*\* |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | \*\* 评价是否形成基础 Agent 或现成模板工具不具备、或难以稳定实现的能力。**；** 评价内容与版式的映射、字号与间距规则、图表缩放策略、批量一致性校验等方法是否带来实质改进。**；** 评价是否证明创新点相对已有方案的边界与价值。\*\* |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | \*\* 评价 Agent 能否正确触发，用户能否按说明完成一次“论文+模板→pptx+PDF”的完整流程。**；** 评价在不同模板、不同页数、不同字体环境和重复运行下能否持续产出可用结果。**；** 评价对模板缺版式、占位符缺失、文本框溢出、字体缺失、图表源文件失效、导出失败等情况的识别与处置。\*\* |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | \*\* 评价模板准备规范、参数含义、导出设置、字体要求、限制与维护信息是否齐全。**；** 评价作品本体、模板适配层、页级金标准、检查脚本等资源能否被他人直接复用。**；** 评价是否沉淀可分享的案例、题集、规则与实践经验。\*\* |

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
