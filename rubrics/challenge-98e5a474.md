### 科研示意图生成与编辑：科研绘图：生成图稿，也保留可编辑来源

#### 1. 题目介绍

你需要围绕“科研示意图生成与编辑”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
依据固定科研材料生成或编辑可复用的科研图稿，保证实体关系、数据映射、可编辑源文件和导出规范。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 从材料中提取实体、关系、数据和图面约束。
2. 完成指定示意图、机制图、流程图或图表编辑。
3. 同时交付可编辑源文件和目标导出件。
4. 标注每个关键元素的来源、版本和导出检查结果。

科研人员需要能直接进论文、答辩稿和基金本子的示意图：把实验流程、结构关系、机制链条画成读者一眼能读懂、审稿人挑不出错误的图。现有 Agent 的失败形态高度集中：把「机制图」当「配图」生成，实体画错（抑制画成激活、上下游颠倒、包含关系画成并列），图里出现来源材料中并不存在的基因名、浓度、时间点或单位；图例与所依据的数据表对不上，颜色映射与分类数目不一致；输出只有位图，文字不可选、图层不可拆，改一个标签就要整张重画；导出件在分辨率、字体嵌入、线宽、色彩空间上不满足期刊要求。

本课题负责科研流程、结构关系和概念示意图的生成、修改与编辑，即从来源材料到可编辑图稿、再到合规导出件的链路，包括实体与关系抽取、布局与层次安排、图例与数据映射、源文件组织、导出适配。本课题不负责统计图表的数值计算与统计方法选择，不负责海报封面等版式设计、艺术插画与图像美化，也不负责论文正文写作与文献综述。

判断本课题是否做对，不看图画得多漂亮，而看三个可检验的点：图中的每个科学实体、实体间关系、数值与单位能否追溯到来源材料或金标准；图例、颜色映射与坐标是否与所依据的数据逐项一致，改动数据后图能否同步更新；交付物是否同时包含可继续编辑的源文件与符合目标期刊或模板要求的导出件。

可选择的突破方向：  
优先考虑以下五个方向，也允许提出其他具有明确科研价值的绘图问题。

1. 科学实体与关系抽取： 从文字描述、数据表或草图中识别实体、属性、相互作用类型与方向，形成可核对的实体—关系清单。这一步决定图是否正确，也是布局与校验的依据。
2. 结构关系与层级表达： 处理包含、并列、上下游、因果、时序等关系的图形语法，保证层级深度、箭头方向与分组边界正确。结构画错比画得难看更致命，直接影响读者对机制的理解。
3. 空间布局与图面规范： 安排分区、留白、对齐、字号层级与元素避让，避免重叠、文字溢出和引导线交叉。布局决定图在小尺寸印刷下是否可读。
4. 图例与数据映射一致： 让图例项、配色、标记形状与数据表的分类和数值严格对应，并支持数据更新后的重绘。图例与数据不一致是审稿中最常见的硬伤。
5. 可编辑源文件与导出适配： 输出分层源文件、可编辑文字与可替换字体，覆盖 PDF/EPS/SVG/TIFF/PNG 导出与期刊参数检查。可编辑性决定图能否被继续维护，导出合规决定图能否投出去。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | \*\* 评价是否从来源材料走通「材料→图稿→导出」，产出科学上成立、可继续编辑的示意图，而非套模板的插画。**；** 评价实体、关系、方向、层级、相对比例与数值单位是否与来源或金标准一致。**；** 评价是否覆盖三类示意图要素与图例、标注、单位、子图编号等必要图面元素。**；** 评价图稿与来源材料、金标准的对应关系能否被独立复核。\*\* |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | \*\* 评价相同输入、画布与导出参数下，加载成果后图稿的科学正确性、图面规范与可编辑性是否稳定提升。**；** 评价是否减少从材料到可投稿图稿的人工修改量、返工轮次与重复绘图动作。**；** 评价是否通过公平对照证明质量或效率改善。\*\* |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | \*\* 评价是否形成基础 Agent 或现成绘图工具不具备的能力，如从文字描述解析实体关系、数据表驱动图例重绘、导出前合规检查。**；** 评价实体抽取、关系建模、布局约束、图例映射与导出检查等方法是否有实质改进。**；** 评价创新点相对已有方案与绘图工具的边界和价值是否被证明。\*\* |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | \*\* 评价 Agent 能否正确触发，用户能否按说明完成一次从材料到源文件与导出件的出图。**；** 评价不同图型、不同来源材料与重复运行下能否持续产出可用图稿。**；** 评价来源缺失、描述矛盾、数据与图例不符、字体缺失、导出失败时能否识别并合理处置。\*\* |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | \*\* 评价说明、依赖与字体安装、导出参数、示例、边界和维护信息是否齐全。**；** 评价题集、金标准图稿、模板、配色与图例规范、导出预设能否被直接复用。**；** 评价是否沉淀可分享的案例、题集、图例规范与实践经验。\*\* |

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
Concrete source-bound drawing workorder: editable_relationship_schematic. Primary biological sources for figure03; actual source data for charts. Original own16rubric unchanged. Real editable SVG/PNG/PDF and source-preserving edit required; scientific judgement remains native/LLM Judge, not a literal quote or export pass.
