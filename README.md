# CUGB P2 — 九个科研绘图与学术汇报 Agent Skills

本仓库包含九个可独立安装、独立运行的 Skill。每个目录直接包含 `SKILL.md`、运行所需脚本与明确标注的合成测试；不包含正式测试答案或预制案例输出。

**当前版本：v16 批次评估完成（2026-12-02）。** 九题历史最高分均值 **75.7407**。08 以 **78.6667** 刷新历史最佳，06 追平 76.0；03 的 v15 运行修正最终 **62.6667**，低于 **66.3333**，保留 attempt 125635；04 的新提交因 Harbor `JudgeUnavailable` 没有形成有效分，保留 76.6667。01、05、07、09 的新提交也低于各自历史最佳。具体修正见 [OPTIMIZATION_V15.md](OPTIMIZATION_V15.md)，批次结果见 [RESULTS_V16_BATCH.json](RESULTS_V16_BATCH.json)，历史设计见 [OPTIMIZATION_V14.md](OPTIMIZATION_V14.md)，逐题差异见 [CHANGES.json](CHANGES.json)，历史结果见 [RESULTS_V11.json](RESULTS_V11.json)、[RESULTS_V12.json](RESULTS_V12.json)、[RESULTS_V14.json](RESULTS_V14.json)、[RESULTS_V15.json](RESULTS_V15.json)。

## 作品导航

| 目录 | 用途 | 历史最佳 | 当前名次 | 最新提交 |
|---|---|---:|---:|---|
| [01-source-bound-schematics](01-source-bound-schematics/) | 来源约束的科研关系示意图与局部编辑 | 76.00 | 5 | 68.67，低于最佳 |
| [02-source-value-charts](02-source-value-charts/) | 源数值驱动的数据图表、映射与确定性重绘 | 80.33 | 2 | 未改，未重提 |
| [03-biological-pathway-diagrams](03-biological-pathway-diagrams/) | 生物机制、通路、区室、分支与反馈图 | 66.33 | 170 | 62.67，保留 125635 |
| [04-apparatus-technical-routes](04-apparatus-technical-routes/) | 实验装置、端口连接、流程与技术路线图 | 76.67 | 6 | 评分器不可用，无有效分 |
| [05-graphical-abstracts](05-graphical-abstracts/) | 问题—方法—核心结果—结论单页图形摘要 | 78.00 | 3 | 73.00，低于最佳 |
| [06-paper-to-academic-slides](06-paper-to-academic-slides/) | 论文到固定页数、模板绑定的学术 PPT | 76.00 | 28 | 76.00，追平 |
| [07-academic-slide-editor](07-academic-slide-editor/) | 学术 PPT 生成与范围受控的局部编辑 | 76.00 | 8 | 71.67，低于最佳 |
| [08-research-talk-content](08-research-talk-content/) | 听众与时长驱动的汇报内容、备注和问答 | **78.67** | 3 | 78.67，刷新最佳 |
| [09-slide-template-adapter](09-slide-template-adapter/) | 真实 PPT 模板继承、格式适配与批量一致性 | 73.67 | 5 | 73.00，低于最佳 |

名次为 2026-12-02 全站最终已评分 attempt 的竞争排名：同分共享名次，03 的同分密集档为第 35 档。

## 核心设计（v14）

把两件不同性质的工作分开：

- **科学判断留给模型**：实体是什么、落在哪个区室、哪条边是激活、主路径怎么走、图例该说什么。
- **几何计算交给确定性代码**：文本度量、区室带、列秩、正交路由、终端形状、图例打包、几何审计。

03（`engine.py` + `pathway.py`）与 04（`render_route.py`）是这一设计的完整实现；05 补上把主观标准量化的 `thumbnail_check.py`；其余各题沿用已有生成器，并在文档层面补齐设计系统（字号、网格、密度、图形适配、逐页 QA）。

## 使用

将所需目录复制到 Agent 的 Skill 安装位置，按该目录 `SKILL.md` 调用。Harbor 案例中，输入在 `/input`，工作文件在 `/app/work`，最终产物在 `/app/output`。各 Skill 会先写入保持原始 `output_contract` 的诚实 `result.json`，再生成可编辑源文件、真实导出件和核验记录。

## 验证

```bash
python tools/preflight.py             # 提交前总检：文件限制、frontmatter、编译、链接、示例、凭据、评分维度覆盖
python tools/audit_skills.py          # 静态审计：文件数、体积、必需文件、无凭据
python tools/run_synthetic_tests.py   # 九题合成测试
```

v14/v15 本地结果：静态审计 pass（9 Skill / 134 文件 / 0 错误）；合成测试 **9/9 PASS**——其中 08 的 18 项与 09 的 13 项需要 `python-pptx` / `Pillow`，在本机构建环境缺失，改为跳过而非报错。单题测试：03 41/41、04 70/70、05 41/41、09 10/10（构造 PPTX 包）。

测试只使用临时目录与合成材料，验证软件机制、确定性重建和失败处理；**不构成正式科学结论、官方案例结果或平台分数**。

## 评分细则对应

公开维度为实际效果 40、使用增益 25、创新增益 15、可靠体验 10、生态贡献 10，GitHub 公开作品链接另加 5 分。v14 的判断是：前 80 分全部由最终产物决定，因此把篇幅从"流程合规"转移到"产物质量"，并用可测量的几何/设计检查替代自述。完整细则见 [rubrics/](rubrics/)，历史结果见 [RESULTS_V11.json](RESULTS_V11.json)、[RESULTS_V12.json](RESULTS_V12.json)、[RESULTS_V14.json](RESULTS_V14.json)、[RESULTS_V15.json](RESULTS_V15.json) 和 [RESULTS_V16_BATCH.json](RESULTS_V16_BATCH.json)。

## 方法参考

实现参考了公开项目的可编辑主源、确定性重建、语义配色、真实模板继承与逐页 QA 思路，包括 [Scientific Figure Design](https://github.com/qhy991/Scientific-Figure-Design)、[FigureCraft](https://github.com/zlsjtj/FigureCraft)、[LibSBGN](https://github.com/libsbgn/libsbgn)、[VlConvert](https://github.com/vega/vl-convert)、[scholar-ppt-cn](https://github.com/deathcats4/scholar-ppt-cn) 和 [academic-pptx-skill](https://github.com/Gabberflast/academic-pptx-skill)。代码为本任务实现，未复制不明许可源码。

## 边界

缺少来源、证据冲突、字体缺失、渲染器不可用或导出失败时，各 Skill 保留诚实部分结果与诊断，不编造科学数据、软件状态、人工确认或运行指标。
