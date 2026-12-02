# v14：从"合规台账"回到"出图质量"

日期：2026-12-02。**状态：候选版本，未提交，没有官方分数。** 本文件只记录已完成的修改和本地可验证的证据，不预测分数。

## 1. 诊断：分数掉在哪里

九题历史最佳与"是否带确定性渲染引擎"高度相关：

| 题目 | 分数 | 是否自带生成器 |
|---|---:|---|
| 02 数据图表 | 80.33 | 有（chart_tool.py，1825 行，含 design_audit） |
| 05 图形摘要 | 78.00 | 有（render_scene.py，361 行） |
| 08 汇报内容 | 77.00 | 有（build_talk.py，975 行） |
| 04 装置路线 | 76.67 | **原无**（v14 补齐 `render_route.py`） |
| 01 示意图 | 76.00 | 有（schematic_tool.py，1557 行） |
| 03 生物机制图 | 66.33 | **原无**（v14 补齐 `engine.py`） |

03 的三次尝试构成一条更直接的证据：v11（65.67）、v12（63.00）都是在**增加**机制台账、合同初始化、交付审计，分数却连续低于 v10 的 66.33。同期 SKILL.md 从 13 KB 涨到 17.9 KB，脚本从 1 个校验器涨到 4 个校验/审计器，但**没有一行代码负责把 IR 画成一张好看的图**。

由此得出 v14 的工作假设：

> 在 64 次模型请求、16384 token/次、900 秒的预算里，SKILL.md 越长、合规步骤越多，模型用于"把图/页面做好"的预算越少；而 40 分实际效果 + 25 分使用增益 + 15 分创新增益，全部由最终产物决定。评分项里没有任何一项奖励"台账齐全"。

所以 v14 的做法是：**把几何计算交给确定性引擎，把科学判断留给模型，把文档从流程手册改成操作规程。**

## 2. 三个共同改动

1. **SKILL.md 瘦身**：九题里改了八题，正文从 19–21 KB 压到 5.9–11.1 KB（02 未动）。删掉的是重复的合同声明、逐条复述评分维度的段落、以及"必须如何写报告"的元指令；补上的是可直接执行的命令、具体数值规则（字号下限、间距、网格、密度）和每页/每图的自检清单。
2. **产物优先的顺序**：先写 IR/计划，再渲染，再**打开看**，再修 IR/计划。所有题目都明确写出"校验通过不等于画对了"，并把"打开实际导出物"列为独立步骤。
3. **可测的判定**：把主观的"好不好看"尽量转成可测量的量——重叠、溢出、对比度、最小字号、图例覆盖、连线穿框、页边距、纵横比、时间总和。这类检查在 03 里全部实现并测试。

## 3. 逐题修改

### 03 生物机制图与通路图（66.33 → 候选）

**整题重建。** 旧版没有任何生成器，`examples/synthetic_minimal.svg` 是手写的：默认 16px 字体、无字体族、标签压在图形上、受体画成圆角矩形、膜只是一条灰带、连线斜穿区室。这类产物拿不到"实际效果"分。

新版把工作拆成两半：

- **`scripts/engine.py`（新增，约 1800 行）**：文本度量（Helvetica 宽度表 + CJK 全宽规则，无需字体文件）、区室带（按 extracellular→membrane→cytosol→organelle→nucleus 的深度推断，可被 `layout.bands` 覆盖）、列秩（DFS 断环 + 最长路径，`main_path` 优先）、节点形状（基因/蛋白/复合物/受体/小分子各一套）、正交路由（圆角、端口锚点、绕行避障）、终端语义（激活实心箭头、抑制 T 形横杠、修饰空心菱形、结合无终端）、图例自动打包、几何自审计。
- **`scripts/pathway.py`（新增）**：`init / render / check / export / all` 五个子命令，串起合同初始化、渲染、校验、真实导出与合并审计。
- **`scripts/layout_proof.py`（新增）**：无渲染器时的诊断光栅器。文字按**实测宽度**画成块，因此它证明的是**版式**，不证明字体；输出必须命名为 `*.layout-proof.png`，不得冒充正式导出。
- **保留** `validate_ir.py`（IR 语义校验，设计良好）与 `validate_svg.py`（图层/ID/标记/合同校验），新增的 SVG 能通过二者。
- **示例重做**：12 个实体、9 条边、4 个区室、1 个分支、1 个负反馈环、4 类语义图例，全部为合成数据并明确标注。

本地证据（可复跑）：

```
python scripts/validate_ir.py examples/synthetic_minimal.json --strict      -> OK (12 entities, 9 edges)
python scripts/pathway.py render --ir ... --strict                          -> no geometry violations
python scripts/validate_svg.py ... --expect-width 1200 --expect-height 820  -> OK
python -m unittest discover -s tests                                        -> 37 tests OK
```

渲染后的几何审计结果：`node_overlap=0, label_overflow=0, edge_through_node=0, edge_label_overlap=0, contrast 全部 ≥ 4.5`。这些只证明"图面没有机械缺陷"，不证明生物学正确。

### 09 学术 PPT 模板与格式适配（73.67 → 候选）

原文档 18.8 KB，主体是"不要伪造继承关系"的反复声明，缺的是**怎么把一页做对**。新版改为一条流水线：

`模板指纹 → design_tokens.json → 逐页计划 → 通过真实版式应用 → 逐页渲染 → 逐页 QA`

新增 `references/slide-design-system.md`：16:9/4:3 的边距与网格、七级字号表（正文 ≥16pt、任何位置 ≥11pt）、颜色与对比度、图形 contain-fit 与裁切红线、表格上限、每类页面的密度目标、十项逐页 QA 门。同时明确"模板优先"——设计令牌来自模板的 master/layout/theme，而不是个人偏好。

新增 **`scripts/theme_tokens.py`**：只用标准库读 PPTX 包，产出 `design_tokens.json`——幻灯片尺寸（EMU 与英寸）、主题字体（major/minor × latin/ea/cs）、完整配色方案、每个版式及其占位符几何，并附包哈希与三条"本文件不能证明什么"的限制（主题里写的字体不等于机器装了该字体；继承字号未解析；SmartArt/图表/OLE 只计数不解析）。`--require-aspect 1.7778` 可在开工前拦下尺寸不符的模板。

这是本轮唯一在 PPT 三题里**能本机跑通**的代码：用 `zipfile` 手工拼一个最小 PPTX 包（presentation + master + layout + theme + slide），10 项测试全部通过，证明"模板指纹"这一步不是文档里的口号。

### 06 论文转学术 PPT（76.00 → 候选）

新增同款设计系统引用，并把 `evidence_map.json` 的**被强制校验的字段**逐条写进文档（`constraints.slide_count` 必须等于页数、`time_seconds` 必须精确求和到 `duration_minutes×60`、每页必须有 `pdf_page` + `verbatim` + `support` + `limitations`、`notes` 三段齐全、`sources` 的 sha256/bytes 必须与真实文件一致）。这些是 `build_deck.py` 实际会拒绝的条件，写清楚能直接减少失败轮次——这是"效率增益"的来源。

### 07 学术 PPT 生成与编辑（76.00 → 候选）

重写为"两种模式、一条铁律：最小改动 + 可证明的 diff"。把 `scoped_edit.py` 的操作类型（`replace_text / edit_notes / move_shape / replace_sourced_image`）和**受保护令牌**规则写明：改数字/单位/结论/图身份必须 `authorized_scientific_change: true` 加页码与原文引用；并要求 `pptx_diff.py --enforce-scope` 证明未越界。同时补上"改完要看相邻页"——文本框变大会压到页脚，移动图形会撞图注。

### 01 科研示意图（76.00 → 候选）

该题工具链本来就好（render + design audit + verify-rerender + local-edit + audit-edit）。改的是文档：从 20.9 KB 压到 7.9 KB，把"IR→渲染→打开看→审计→修 IR"写成主循环，并列出审计看不到、必须用眼睛判断的六类问题。

### 04 实验装置与技术路线（76.67 → 候选）

**该题原来没有生成器**：`validate_ir.py` / `validate_svg.py` / `audit_layout.py` 能判错，但 SVG 只能由模型手写——和 03 是同一个结构性缺陷。

v14 新增 **`scripts/render_route.py`（约 1100 行）**，把 IR 的语义直接变成几何：

- **列秩**由 connection 图的最长路径决定，DFS 断环，回程边不参与排序；
- **组件尺寸**由标签与 `object_role` 决定，并随可用带宽自适应（一行链条在大画布上不再是六个小方块浮在空白里）；
- **端口侧向**由对端方向投票决定，锚点严格落在组件边界上；若 IR 给了 `port.position`，引擎反推组件框使锚点既在指定坐标又在该边上；
- **正交路由**：先按端口法线出线，回程路径（目标在上游）绕到设备带外侧，避免穿过无关组件；
- **介质双编码**：`medium` 决定颜色，`channel`/`role` 决定线型（recycle 虚线、waste 点线）；
- **步骤轨道**：`steps` 按 `number` 排成一行，阶段间画实线箭头，`on_failure` 画上方虚线分支并显示目标 ID；
- **图例**从实际画出的编码生成，不再照抄 `visual_mappings` 的说明文字；
- **整体居中**：画完后把设备行与步骤行作为一个块垂直居中，消除上下两段空白。

同时新增两个示例与 70 项测试：

- `examples/synthetic_minimal.json`（两组件最小接口，保留）
- `examples/synthetic_perfusion.json`（六组件灌注台：储液罐→泵→腔室→传感器→废液，含回流、信号线、四步流程、失败分支），其 `synthetic_perfusion.svg` 由引擎生成。

本地三重校验（可复跑）：

```
validate_ir.py examples/synthetic_perfusion.json --strict                  -> PASS, 0 warnings
render_route.py render ... --strict                                        -> 0 geometry violations
validate_svg.py ... --ir ... --expect-width 1200 --expect-height 800       -> PASS
audit_layout.py --kind apparatus --strict                                  -> pass, 0 errors 0 warnings
python -m unittest discover -s tests                                       -> 70 tests OK
```

`audit_layout.py` 的三类硬约束——端口锚点在边界、连接端点与命名端口重合、路由不穿无关组件——现在由引擎保证，而不是靠模型自觉。

### 05 图形摘要（78.00 → 候选）

该题已有 `render_scene.py`，但场景坐标与字号全靠手写。v14 没有重写渲染器，而是补上**缺失的度量环节**：

**`scripts/thumbnail_check.py`（新增）** 把评分细则里两条最主观的要求变成数字：

- **可读性**：页面上最小字号在**印刷宽度**下相当于多少 pt（整页图 170 mm / 单栏 85 mm），以及缩到三分之一时的值。低于 5.5 pt 直接 fail——印不出来的图形摘要没有读者。
- **层级**：最大单一元素的面积占比（目标 ≥25%）、面板数（≤5）、词数（预算 60，超出只记 review 不判 fail）。

用它一跑，原示例立刻暴露两个真实缺陷：**82 词**（预算 60）和**最小 16 u 文字在 85 mm 下只有 3.2 pt**。这不是我编的指标，是细则里"缩略图可读""文字极简"两条的直接量化。

据此重做了示例：字号整体放大约 1.34 倍（正文 21–34 u），文案压到 **60 词**，条形量程从 `[0,240]` 改为 `[0,150]` 并把数值标签移回面板内（原来 `2 synthetic-unit` 溢出到结论面板）。现在：

```
thumbnail_check.py examples/synthetic_minimal.svg --strict
  -> PASS (60 words, smallest 21.0u = 8.43 pt at 170 mm, dominant 36.3%)
```

并新增 41 项测试（含 6 项针对该门禁）。SKILL.md 也把"先定一句结论、四条脊柱、主视觉 35–45%、三分之一可读"写成可执行步骤，并明确"改场景，不要改阈值"。

### 01 科研示意图（76.00 → 候选）

该题工具链本来就好（render + design audit + verify-rerender + local-edit + audit-edit）。改的是文档：从 20.9 KB 压到 7.9 KB，把"IR→渲染→打开看→审计→修 IR"写成主循环，并列出审计看不到、必须用眼睛判断的六类问题。

### 04 实验装置与技术路线（76.67 → 候选）

该题没有生成器，SVG 靠手写。v14 补上 **`references/apparatus-drawing-contract.md`**：画布分区、6 列网格、组件尺寸表、端口几何（8×8、每边≤3、间距≥16）、流向路由规则（只走正交、交叉要跳线、介质用颜色+线型双编码）、流向标签位置与单位、图例规格、字号下限，以及 `audit_layout.py --kind apparatus` 实际会判失败的 9 条。这是在缺少引擎时最接近"确定性"的做法：把自由绘制约束成契约绘制。

### 05 图形摘要（78.00 → 候选）

重写为"先定一句结论，再画四条脊柱"：`claim.json` 的角色固定为 problem/approach/result/conclusion，总词数 ≤40，结果块带数字与单位；主视觉占 35–45% 面积；三分之一缩放下仍可读决定字号下限；颜色不得单独承载语义。

### 08 汇报内容（77.00 → 候选）

补上"时间算术"（`usable_seconds = 时长×60 − 60`，再除以页数）和动作式标题（禁止 `Methods/Results/Background` 作标题）、正向/反向覆盖（每条 ledger 断言被某页使用、每页至少引用一条）、Q&A 必须包含两个敌对问题（混杂因素与泛化）。

### 02 数据图表（80.33，未改）

该题已是九题最高，且距全榜最高仅 1.0 分；其 `chart_tool.py` 已包含源值映射校验、确定性重绘、`design_audit`（重叠/对比度/字号/描边）与渲染器发现。v14 不动它，避免用未经验证的改动替换一个已验证的高分实现。

## 4. 本地验证

| 检查 | 结果 |
|---|---|
| `python tools/audit_skills.py` | pass，9 个 Skill、134 个文件、0 错误（单 Skill ≤50 文件 / 500KB / 2MB 限制均满足） |
| `python tools/run_synthetic_tests.py` | 9/9 PASS（08 的 18 项、09 的 13 项 python-pptx/Pillow 用例在本机跳过） |
| 03 单题测试 | 37/37 PASS |
| 04 单题测试 | 70/70 PASS（含 3 重校验与 6 项引擎测试） |
| 05 单题测试 | 41/41 PASS（含 6 项可读性门禁测试） |
| 09 单题测试 | 10/10 PASS（手工构造最小 PPTX 包，验证令牌提取） |
| 08、09 测试 | 本机无 `python-pptx` / `Pillow`。v14 把两题的依赖导入改为 `skipUnless`：缺库时**跳过**而不是 import 崩溃，因此仓库级测试从 7/9 变为 9/9。08 跳过 18 项、09 跳过 13 项；有依赖的环境会全部执行（v13 记录中即为 9/9 无跳过） |
| 03/04 渲染器 | 本机无 cairosvg/rsvg/inkscape/soffice，两题的 `export` 均按设计返回 2 并如实报告阻塞；SVG 仍可交付，PNG/PDF 需在有渲染器的环境生成 |

## 5. 没有验证的部分

- **官方分数**：v14 未提交，任何"预计提分"的说法都不成立。
- **渲染器兼容性**：本机没有 SVG 渲染器，`pathway.svg` 的最终字形、箭头、字距只在布局证明图里核对过版式，未在真实渲染器下核对字体。
- **06/07 的 python-pptx 路径**：文档改动的命令与参数已逐一对照脚本的 `argparse` 定义，但构建/渲染未在本机执行。09 的 `theme_tokens.py` 与 `audit_deck.py` 是纯标准库，已用构造包验证；`apply_template.py` 仍需 python-pptx。
- **04 引擎在真实案例上的表现**：示例是合成的六组件灌注台；真实案例可能包含更多组件、更复杂的端口拓扑，届时 `audit_layout.py` 若报错，应按提示调整 IR 而不是改引擎。
- **05 的印刷宽度假设**：门禁默认按整页图 170 mm 评估；若案例要求单栏 85 mm，需显式传 `--print-width-mm 85`，结论会不同。
- **09 的模板指纹流程**：`inspect-pptx` 未在本机跑通（缺依赖），`design_tokens.json` 的字段名以现有 `audit_deck.py` 的输出为准。

## 6. 建议的提交顺序

每轮只改一题、只提交一题，用官方最终分决定保留或回退：

1. **03**：本地证据最强（引擎 + 37 项测试 + 三重校验），先验证"引擎化"假设是否成立。
2. **04**：同一假设的第二落点，同样有引擎与三重校验（70 项测试），可交叉验证。
3. **05**：可读性门禁是独立假设（"把主观标准量化"），改的是示例与流程而非渲染器。
4. **09**：验证"设计系统 + 模板指纹"在 PPT 题上的效果。
5. **06 / 07**：同一假设的另外两个落点。
6. **01 / 08**：文档瘦身，改动温和。
7. **02**：不建议动。

回退方式：`baselines/NN-attempt-ID/` 保留了九题各自的历史最佳源码，任何一题低于历史最佳时，直接用对应目录恢复并重新提交。

## 7. 与旧版的关系

- 旧版 03 的 v13 候选（attempt 135521）在本包中**不再作为根目录版本**；根目录 03 现为 v14 重建版。历史最佳仍是 `baselines/03-attempt-125635/`（66.3333）。
- 旧版 09 根目录的 v11（69.6667）同样被 v14 覆盖；历史最佳仍是 `baselines/09-attempt-128384/`（73.6667）。
- 其余七题的根目录版本与历史最佳一致，v14 只改文档（02 完全未改）。
