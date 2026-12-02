# v12：03 生物机制图与通路图定向优化记录

## 范围与结论

本轮仅修改第 03 题，其余八题目录保持 v10/v11 原状。v12 从第 03 题历史最高分 attempt 125635（66.3333）恢复后，加入确定性 IR→可编辑 SVG 编译器、结果合同初始化器、视觉语法文档和合成测试；Playground 实际评分为 **63.0000**，低于 66.3333，未刷新最佳。因此主分支已恢复 125635 的 6 个基线文件（逐字节一致）并保留只读兼容性测试，v12 源码保留在标签 `v12-attempt-134913`，不把本轮较低分表述为优化成功。

## 公开开源作品调查

公开挑战记录显示，第 03 题曾有一次 76.6667 分的公开作品，提交者给出了 `wxrunofficial-bit/bohrium-bio-diagram` 仓库的固定提交链接（attempt 114131）。复查时该仓库的 GitHub API、网页和所有者仓库列表均不可访问，返回 404；因此无法审查其实现、许可或复用其代码。本轮没有复制该仓库或其他不明许可来源的代码，只参考公开评分维度与本项目已有的来源约束方法。

## 基线保持

v12 的起点为 66.3333 包。以下文件在 v12 包中与基线逐字节一致：

- `scripts/validate_ir.py`
- `scripts/validate_svg.py`
- `examples/synthetic_minimal.json`
- `examples/synthetic_minimal.svg`

`SKILL.md` 与 `references/method.md` 仅增加新工具的使用边界；原有严格 IR/SVG 合同、证据 locator、异常与部分结果规则未放宽。

## v12 改动

### 1. 确定性 IR→可编辑 SVG 编译器

新增 `scripts/build_svg.py`。输入必须通过原有 strict IR 验证；编译器据此生成：

- 具有稳定 ID 的 `layer-compartments`、`layer-membranes`、`layer-edges`、`layer-entities`、`layer-labels`、`layer-legend`；
- 依据 `locations` 的区室面板、膜边界和膜受体位置，未声明定位的实体进入明确标注的 “Location not asserted in IR” 区域；
- activation/inhibition/binding/modification/transport 等机制语义的独立端子与线型；
- 分支与反馈边的独立路径；反馈符号只读取 IR，不由图形推断；
- 实体/边 mapping 驱动的颜色、虚线、宽度、形状、节点大小、透明度与图例；
- 可编辑 `<text>`/`<tspan>` 标签、原生 marker 引用、原子写入和生成后自校验；
- 可选布局报告，记录 SHA-256、画布、图层、警告和自校验状态。

编译器只排列已断言的实体与边，不补造缺失实体、方向、定位、修饰、数值或来源。自动布局被明确标为起点，仍需真实渲染检查和人工修改。

### 2. 早期结果合同初始化

新增 `scripts/result_bootstrap.py`。在读取详细来源前，从实际 `case.json` 的 `output_contract` 初始化 `/app/output/result.json`，保留字段名和 JSON 类型，选择 `partial`/`in_progress` 等诚实状态，原子写入；严格合同缺少运行字段或状态枚举无诚实值时拒绝伪造。`--merge` 只填补缺失字段，不覆盖已有真实工作。

### 3. 文档与合成测试

新增 `README.md`、`references/visual-grammar.md` 和生成式合成示例 `examples/synthetic_generated.svg`。新增测试覆盖线性通路、分支/反馈、膜定位、marker 语义、类别/数值 mapping、确定性字节、精确画布字面量、原子失败、`--force` 和合同类型初始化。

## 本地验证

- 11 项标准库合成测试全部通过；
- 仓库级 `tools/run_synthetic_tests.py` 对 9 个 Skill 全部返回 PASS；
- 原 `validate_ir.py --strict` 通过；
- 原 `validate_svg.py` 对生成 SVG 与 IR 的绑定通过；
- 仓库级 `tools/audit_skills.py` 返回 `pass`（9 个 Skill、121 个文件、0 错误）；
- 第 03 题 v12 目录 14 个 UTF-8 文件，共 187410 字节，单文件均小于 500 KB，总计小于 2 MB；
- Python AST、JSON、SVG XML、缓存与凭据模式静态审计通过；
- Skill 的验证器、生成器和结果初始化器均只依赖 Python 3 标准库，不要求安装额外 Python 包。

这些验证只证明软件合同和合成夹具行为，不构成正式案例结果、生物学结论或平台分数。

## Playground 实际结果

v12 提交 attempt 134913，父尝试 125635，基线 66.3333。平台返回 `scoreIsFinal=true`、`harbor_status=scored`、`harbor_errors=0`：

| 尝试 | 原历史最佳 | v12 最终分 | 变化 | 是否刷新最佳 |
|---|---:|---:|---:|---|
| 134913 | 66.3333（125635） | 63.0000 | -3.3333 | 否 |

平台只返回总分与 harbor reward，未提供维度级扣分依据。因此不能仅凭总分断定某一项具体改动造成了分数变化；可确认的是，v12 的编译器/文档组合没有在固定案例上带来正向增益。主分支因此恢复 125635 的 6 个基线文件（逐字节一致），另保留 1 个只读兼容性测试，v12 的 14 文件版本保留在标签 `v12-attempt-134913`，以便复查而不继续作为默认实现。

## 保留与后续

- 当前主分支第 03 题：attempt 125635 的 6 个基线文件逐字节一致，另含 1 个只读兼容性测试；历史最佳仍为 66.3333。
- v12 源码：`https://github.com/jiang123asad/cugb-p2-scientific-skills/tree/v12-attempt-134913/03-biological-pathway-diagrams`
- 未修改 01、02、04、05、06、07、08、09；九题 best-of-all 平均分保持 75.5556。
- 若继续尝试第 03 题，优先从 125635 的手工分层流程出发，先解决实际案例中的文本适配、反馈/分支路径和导出核验，而不是把自动排版作为默认入口。
