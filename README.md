# CUGB P2 — 九个科研绘图与学术汇报 Agent Skills

本仓库包含九个可独立安装、独立运行的 Skill。每个目录均直接包含 `SKILL.md`、必要脚本与明确标注的合成测试；不包含正式测试答案或预制案例输出。

当前 03 主分支为已恢复的历史最佳基线（attempt 125635，66.3333；6 个基线文件逐字节一致，另含 1 个只读兼容性测试）；06、09 为 v11，其余六题为 v10。v12 曾对 03 加入确定性 IR→SVG 编译器、早期结果初始化、视觉语法与合成测试，平台实际最终分为 63.0000，低于原最佳，因此主分支恢复 125635 的基线文件，v12 的 14 文件实现保留在标签 `v12-attempt-134913`。逐题来源见 [baseline.json](baseline.json)，v12 调查、验证、回退与真实评分见 [OPTIMIZATION_V12.md](OPTIMIZATION_V12.md)，结构化结果见 [RESULTS_V12.json](RESULTS_V12.json)，v11 记录见 [OPTIMIZATION_V11.md](OPTIMIZATION_V11.md)、[RESULTS_V11.json](RESULTS_V11.json)，公开高分作品调查与 v10 修改见 [OPTIMIZATION_V10.md](OPTIMIZATION_V10.md)，通用开源项目调查见 [OPENSOURCE_RESEARCH.md](OPENSOURCE_RESEARCH.md)，完整公开评分细则位于 [rubrics/](rubrics/)。

## 作品导航

| 目录 | 用途 |
|---|---|
| [01-source-bound-schematics](01-source-bound-schematics/) | 来源约束的科研关系示意图与局部编辑 |
| [02-source-value-charts](02-source-value-charts/) | 源数值驱动的数据图表、映射与确定性重绘 |
| [03-biological-pathway-diagrams](03-biological-pathway-diagrams/) | 生物机制、通路、区室、分支与反馈图 |
| [04-apparatus-technical-routes](04-apparatus-technical-routes/) | 实验装置、端口连接、流程与技术路线图 |
| [05-graphical-abstracts](05-graphical-abstracts/) | 问题—方法—核心结果—结论单页图形摘要 |
| [06-paper-to-academic-slides](06-paper-to-academic-slides/) | 论文到固定页数、模板绑定的学术 PPT |
| [07-academic-slide-editor](07-academic-slide-editor/) | 学术 PPT 生成与范围受控的局部编辑 |
| [08-research-talk-content](08-research-talk-content/) | 听众与时长驱动的汇报内容、备注和问答 |
| [09-slide-template-adapter](09-slide-template-adapter/) | 真实 PPT 模板继承、格式适配与批量一致性 |

## 使用

将所需目录复制到 Agent 的 Skill 安装位置，并按该目录的 `SKILL.md` 调用。Harbor 案例中，输入位于 `/input`，工作文件位于 `/app/work`，最终产物位于 `/app/output`。各 Skill 会先创建保持原始 `output_contract` 的诚实 `result.json`，再生成可编辑源文件、真实导出件和核验记录。

## 评分细则对应

公开评分维度为实际效果 40、使用增益 25、创新增益 15、可靠体验 10、生态贡献 10，GitHub 公开作品链接另加 5 分。各 Skill 按自身最高分基线保留来源证据、可编辑源、局部编辑、导出与异常记录；具体覆盖范围以各自 `SKILL.md` 和测试为准。

## 验证

```bash
python tools/audit_skills.py
python tools/run_synthetic_tests.py
```

测试仅使用临时目录和合成材料，验证软件机制、确定性重建和失败处理；不构成正式科学结论、官方案例结果或平台分数。

## 方法参考

实现参考了公开项目的可编辑主源、确定性重建、语义配色、真实模板继承与逐页 QA 思路，包括 [Scientific Figure Design](https://github.com/qhy991/Scientific-Figure-Design)、[FigureCraft](https://github.com/zlsjtj/FigureCraft)、[LibSBGN](https://github.com/sbgn/libsbgn)、[VlConvert](https://github.com/vega/vl-convert)、[scholar-ppt-cn](https://github.com/deathcats4/scholar-ppt-cn) 和 [academic-pptx-skill](https://github.com/Gabberflast/academic-pptx-skill)。代码为本任务实现，未复制不明许可源码。

## 边界

缺少来源、证据冲突、字体缺失、渲染器不可用或导出失败时，各 Skill 保留诚实部分结果与诊断，不编造科学数据、软件状态、人工确认或运行指标。
