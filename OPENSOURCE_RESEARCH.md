# 面向九项科研 Skill 的开源借鉴：确定性源文件与分层验证优先于一体化自动生成

## Abstract

本调查面向九项科研绘图与学术汇报 Skill 的历史最高分版本，检索可用于提高实际效果、使用增益、创新增益、可靠体验与生态贡献的开源项目和官方规范。检索按科研图形语义、声明式图表、PresentationML 工程、汇报内容与质量验证四个视角展开，仅采用能够由项目仓库或官方文档核验的功能。结果表明，可借鉴项目的共同价值不在于端到端替代研究者，而在于把科学语义、可编辑源、局部修改、真实导出和最终视觉检查拆成可独立复核的层次。因此，v9 候选只吸收窄范围机制，不引入曾造成正式分数退化的一体化自动布局；本地合成回归可证明软件机制，不能保证固定案例或人工评审必然提分。

## 1. Introduction

既有版本已经具备来源约束、可编辑文件和基本审计，但公开评分细则要求的不只是“生成了一张图或一份 PPT”，而是结果正确、完整、可复核，并且在编辑、重跑和模板变化时保持稳定。本调查回答三个问题：RQ1，哪些项目为科研示意图、通路、装置、数据图和图形摘要提供来源绑定、可编辑性与真实导出机制；RQ2，哪些项目为学术 PPT 提供真实模板继承、局部编辑、汇报组织和可验证导出；RQ3，哪些机制适合以最小改动进入最高分版本，并有可执行的回归验证。

## 2. Methodology

检索采用“核心机制×目标任务”和“项目名称×官方文档”两类关键词，分别覆盖 SBGN/GPML、SVG/PNG/PDF、Vega-Lite/Matplotlib、PresentationML/Open XML、Assertion–Evidence 及文件验证。纳入标准为官方仓库、官方文档或原始机构指南能够直接支持所述功能；排除只有二手宣传、无法核验功能或需要整套替换现有运行时的方案。软件功能核验不等同于本地集成验证，因此落地项还需通过候选目录中的合成测试。

## 3. Taxonomy

| 层次 | 代表项目或规范 | 可核验贡献 | 不能替代的检查 |
|---|---|---|---|
| 科学语义与来源 | SBGN/LibSBGN、Newt、PathVisio/GPML | 实体与关系类型、逐元素证据、语义定位 | 最终图像可读性与导出质量 |
| 可编辑权威源 | diagrams.net、Fireworks、Vega-Lite、Matplotlib | 结构化源、稳定 ID、确定性重建 | 科学关系是否真实 |
| 局部编辑与包完整性 | Open XML、python-pptx、Inkscape | 定向修改、关系与几何检查 | PowerPoint 实际渲染 |
| 真实导出 | VlConvert、LibreOffice、PowerPoint、CairoSVG | SVG/PNG/PDF 或逐页预览 | 导出内容的科学与视觉正确性 |
| 交付 QA | Pillow、qpdf、pdffonts、Pixelmatch | 解码、结构、字体字段、像素差异 | 主张、证据和听众适配 |
| 汇报组织 | Assertion–Evidence、UNH 指南 | 结论句标题、视觉证据、1–3 个要点、问答准备 | 领域专家对内容的判断 |

## 4. 科研图形的共同主线是“语义与版式分离”

SBGN/LibSBGN 与 Newt 都围绕标准化通路语义和验证展开，而 PathVisio/GPML 更明确地把 CitationRef、EvidenceRef 关联到具体 DataNode 或 Interaction。三者提示 Skill 03 应优先维护实体、关系、方向和证据的稳定标识，不应让自动坐标布局反向决定生物语义；Newt 的验证向导与 PathVisio 的元素级引文可以结合为“规则—元素 ID—来源定位”的诊断结构。 [SBGN Specifications](https://sbgn.org/specifications) [LibSBGN](https://github.com/sbgn/sbgn/wiki/LibSBGN) [Newt](https://github.com/iVis-at-Bilkent/newt) [PathVisio Citations](https://pathvisio.org/pathvisio-book/citations.html)

diagrams.net 可把源图副本嵌入 SVG/PNG，research-drawio-skill 与 Fireworks 则把源文件检查、真实导出和 PNG 回读串成流程；svg-diagram 进一步说明，手工放置的 SVG 也可以通过最终文件检查获得裁切、文字溢出、marker 和 CJK 字宽诊断。与强制自动布局相比，这些项目更适合当前最高分版本：保留已审阅坐标，只对最终源文件和导出件做可解释检查。 [diagrams.net 文档](https://www.diagrams.net/docs/integrations/github/diagrams-in-github-markdown) [research-drawio-skill](https://github.com/QIANJINYDX/research-drawio-skill) [Fireworks](https://github.com/yizhiyanhua-ai/fireworks-tech-graph) [svg-diagram](https://github.com/bybit-exchange/svg-diagram)

Vega-Lite/Altair 与 Matplotlib 都支持声明式或对象化数据映射，但导出治理的层次不同：VlConvert 可固定 Vega-Lite 编译器版本并检查实际字体，Matplotlib 则提供 `svg.hashsalt`、PDF 时间元数据控制、稳定 `gid` 和实际字体解析。Inkscape 适合按稳定 ID 查询或局部调整，CairoSVG 只宜作为受限 SVG 1.1 的备用转换器，因为其文字、字体和滤镜支持存在明确边界。 [Vega-Lite Encoding](https://vega.github.io/vega-lite/docs/encoding) [Altair Saving Charts](https://altair-viz.github.io/user_guide/saving_charts.html) [VlConvert Fonts](https://vega.github.io/vl-convert/2.0.0-rc7/python/guides/fonts.html) [Matplotlib Reproducible Output](https://matplotlib.org/stable/users/prev_whats_new/whats_new_2.1.0.html#reproducible-ps-pdf-and-svg-output) [Inkscape MAN PAGE](https://inkscape.org/doc/inkscape-man.html) [CairoSVG Documentation](https://cairosvg.org/documentation)

## 5. PPTX 需要把生成、局部编辑和渲染分开

python-pptx 与 PresentationML 文档共同表明，真实模板继承是 slide、layout、master、theme 及关系的组合，而不是复制颜色和 Logo；`prs.slide_layouts` 只覆盖第一个 master，placeholder 的 `idx` 与语义类型需要共同核对。Open XML SDK 的页面删除示例和 OpenXmlValidator 进一步说明，局部操作必须处理关系目标及其他引用，结构验证也不能代替 PowerPoint 打开与渲染。 [python-pptx Concepts](https://python-pptx.readthedocs.io/en/latest/user/concepts.html) [PresentationML Structure](https://learn.microsoft.com/en-us/office/open-xml/presentation/structure-of-a-presentationml-document) [Open XML Slide Deletion](https://learn.microsoft.com/en-us/office/open-xml/presentation/how-to-delete-a-slide-from-a-presentation) [OpenXmlValidator](https://learn.microsoft.com/zh-cn/dotnet/api/documentformat.openxml.validation.openxmlvalidator)

LibreOffice 的 headless 导出和 PowerPoint 的 `ExportAsFixedFormat`/`Slide.Export` 都能形成 PDF 或逐页预览，但两者的渲染结果不能相互冒充。PPTAgent 与 Paper PPT Agent 可借鉴参考页分析、编辑动作、版本快照和视觉复核流程，却不宜把其实验性视觉评分或 HTML/SVG 中间层当成真实母版继承的证明。 [LibreOffice Parameters](https://help.libreoffice.org/latest/en-US/text/shared/guide/start_parameters.html) [PowerPoint ExportAsFixedFormat](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.presentation.exportasfixedformat) [PowerPoint Slide.Export](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.slide.export) [PPTAgent](https://github.com/icip-cas/PPTAgent) [Paper PPT Agent](https://github.com/CRui5in/paper-ppt-agent)

## 6. 汇报内容启发式与机械 QA 必须区分

Assertion–Evidence 要求以完整结论句和直接视觉证据替代主题式标题与项目符号堆叠，UNH 指南则强调听众适配、1–3 个要点、时间优先级和约 10 个高概率问答。这些规则可转化为编辑提示和警告，但“标题是否构成有效主张”“证据是否足以支持结论”仍属科学判断，不能由字符串检查自动证明。 [Assertion–Evidence](https://www.assertion-evidence.com/) [UNH Oral Presentation Guide](https://www.unh.edu/undergrad-research/sites/default/files/media/2022-07/oral-presentation-guide.pdf)

Pillow 的 `verify()` 之后仍需重新打开并 `load()` 才能强制完整解码；qpdf 与 pdffonts 分别提供 PDF 结构及字体字段检查；Pixelmatch 则要求同尺寸基准图并输出差异像素。四者可以提高交付可核验性，但均不能判断科研内容或视觉设计是否正确，基准图更新也必须由人审批。 [Pillow Image API](https://pillow.readthedocs.io/en/stable/reference/Image.html) [qpdf CLI](https://qpdf.readthedocs.io/en/stable/cli.html) [pdffonts](https://manpages.debian.org/testing/poppler-utils/pdffonts.1.en.html) [Pixelmatch](https://github.com/mapbox/pixelmatch)

## 7. Synthesis discussion

跨项目的稳定结论是**关注点分离**：SBGN/GPML 负责语义，结构化源负责可编辑性，Open XML 负责包级修改，渲染器负责实际导出，Pillow/qpdf/Pixelmatch 负责交付检查，Assertion–Evidence 负责内容组织。相反，把任何单一框架当成全链路证明都会遗漏关键故障。v8 的实际分数退化还说明，更严格的机械门禁不必然提高人工评分；因此 v9 对 01 撤回了与退化版本相近的路径和状态门禁，只保留非侵入的 PNG 完整解码。

## 8. Open problems

公开评分细则没有提供固定案例内容或逐项评审反馈，因此无法从总分确定某次退化的唯一原因。当前检索也未发现能够同时证明科学语义、PowerPoint 原生继承、跨平台字体一致性和最终视觉质量的单一开源工具。候选版本仍需在真实固定案例上比较，尤其要观察新增加的几何警告是否被正确使用，而不是被当作自动改图指令。

## 9. Conclusion

RQ1 的回答是采用 SBGN/GPML 的语义与证据标识、结构化源文件和最终导出回读，而非一体化自动构图。RQ2 的回答是采用 PresentationML/Open XML 的真实继承和定向编辑、实际渲染预览，以及 Assertion–Evidence 的内容组织。RQ3 的回答是仅落地能由合成正负例验证的窄改动，并保留每题历史最高分支的默认行为。该策略能够提高实现的完整性和可核验性，但在正式评审完成前不构成提分保证。

## References

[1] SBGN Specifications and LibSBGN documentation.
[2] Newt Editor official repository and documentation.
[3] PathVisio GPML2021 and Citations documentation.
[4] diagrams.net editable diagram-export documentation.
[5] research-drawio-skill official repository.
[6] Fireworks Tech Graph official repository.
[7] bybit-exchange/svg-diagram official repository.
[8] Vega-Lite, Altair, and VlConvert official documentation.
[9] Matplotlib reproducible-output and font documentation.
[10] Inkscape official command-line manual.
[11] CairoSVG official documentation.
[12] python-pptx official concepts and placeholder documentation.
[13] Microsoft PresentationML and Open XML SDK documentation.
[14] LibreOffice and PowerPoint official export documentation.
[15] PPTAgent official repository.
[16] Paper PPT Agent official repository.
[17] Assertion–Evidence Approach official guidance.
[18] University of New Hampshire oral-presentation guide.
[19] Pillow, qpdf, and Poppler pdffonts official documentation.
[20] Mapbox Pixelmatch official repository.
