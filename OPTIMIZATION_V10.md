# CUGB P2 九题 v10：高分开源调查与逐题优化报告

## 1. 调查口径

公开接口按分数返回每题前 100 条提交记录。调查提取提交说明中的 GitHub/Gitee 链接，并对可访问的外部项目按提交时间定位目录历史 commit。未提供外链不等于该作品一定没有开源，只表示在这些高分提交说明中没有发现可复核链接。

外部公开项目主要来自 `wxrunofficial-bit/bohrium-bio-diagram`。检查时仓库元数据为 `license: null`，因此本轮只借鉴功能划分和验证思想，未复制其代码、案例或图稿。

## 2. 按本作品历史最高分从低到高的处理顺序

| 顺序 | 题目 | 本作品历史最高分 | 外部高分开源提交 | 外部得分 | 采用方式 |
|---:|---|---:|---|---:|---|
| 1 | 03 生物机制图与通路图 | 66.3333 | [114131](https://play.bohrium.com/station/cugb/p2/challenges/challenge-83d4f050/attempts/114131)，[固定源码](https://github.com/wxrunofficial-bit/bohrium-bio-diagram/tree/14b53977415244c39a6a03d0cbe7e256cfe60237) | 76.6667 | 参考图表、定量映射、局部编辑、独立审计；独立实现 |
| 2 | 09 学术 PPT 模板与格式适配 | 73.6667 | [114179](https://play.bohrium.com/station/cugb/p2/challenges/ppt-710fbc72/attempts/114179)，[固定源码](https://github.com/wxrunofficial-bit/bohrium-bio-diagram/tree/2412b0def369c25b9830f465df6e3a8f1865491a/academic-ppt-template) | 68.6667 | 分数低于本作品，仅参考母版、占位符和真实渲染检查 |
| 3 | 06 论文转学术 PPT | 74.0000 | 高分提交说明中未发现第三方源码链接 | — | 以自身最高分版本为主，新增证据矩阵 |
| 4 | 01 科研示意图生成与编辑 | 76.0000 | [114211](https://play.bohrium.com/station/cugb/p2/challenges/challenge-98e5a474/attempts/114211)，[固定源码](https://github.com/wxrunofficial-bit/bohrium-bio-diagram/tree/26c6a1e71498a55f4b5f96902d211f34bf5e5fc2/scientific-schematic-v2) | 74.0000 | 分数低于本作品，仅参考几何/拓扑分流和局部编辑 |
| 5 | 07 学术 PPT 生成与编辑 | 76.0000 | 高分提交说明中未发现第三方源码链接 | — | 以 v9 最高分版本为主，修复源保留编辑缺陷 |
| 6 | 04 实验装置与技术路线图 | 76.6667 | [114161](https://play.bohrium.com/station/cugb/p2/challenges/challenge-9034312d/attempts/114161)，[固定源码](https://github.com/wxrunofficial-bit/bohrium-bio-diagram/tree/00eed4e786cae5933bd0bd7bf6f0bdf982347627/apparatus-workflow) | 73.0000 | 分数低于本作品，仅参考端口、通道和双向读回 |
| 7 | 08 学术汇报内容组织 | 77.0000 | 高分提交说明中未发现第三方源码链接 | — | 以 v8 最高分版本为主，强化叙事和来源覆盖 |
| 8 | 05 Graphical Abstract | 78.0000 | [114175](https://play.bohrium.com/station/cugb/p2/challenges/graphical-abstract-7030fff2/attempts/114175)，[固定源码](https://github.com/wxrunofficial-bit/bohrium-bio-diagram/tree/2412b0def369c25b9830f465df6e3a8f1865491a/graphical-abstract) | 73.6667 | 分数低于本作品，仅参考单一信息和同尺寸对照 |
| 9 | 02 科研数据图表生成与编辑 | 80.3333 | [114210](https://play.bohrium.com/station/cugb/p2/challenges/challenge-1bd90d8a/attempts/114210)，[固定源码](https://github.com/wxrunofficial-bit/bohrium-bio-diagram/tree/26c6a1e71498a55f4b5f96902d211f34bf5e5fc2/scientific-data-charts-v2) | 75.0000 | 分数低于本作品，仅做可复现缺陷修复 |

## 3. 逐题实质改进

### 03：66.3333 基线

新增源数据图表、受控 SVG 编辑、统一真实导出和布局参考；保留手工布局与逐元素证据。真实 CairoSVG 回读发现并修复了示例中的文字遮挡和连接线穿字。37 项测试通过。

### 09：73.6667 基线

修复复制对象与模板占位符的形状 ID 冲突、额外占位符几何继承、重名布局选择、真实页码字段、包关系和导出回滚。新增测试在旧版复现 10 个确定性问题；最终 22 项通过。

### 06：74.0000 基线

新增逐页证据矩阵，记录论文页码、图表面板、表格单元、正文段落、数字单位、图像哈希、裁剪和时长。修复 OOXML 关系、图像来源、构建回滚、未知页数和合同恢复问题。35 项中 34 通过，真实 Office 测试跳过 1 项。

### 01：76.0000 基线

修复 ID/marker、斜向连接端口、布局 rank、导出内容缺失、fallback 字体符号、来源页面区域和原生局部编辑。新增测试在旧版出现 5 个断言失败和 3 个错误；最终 15 项通过，并完成合成 PDF 栅格化回读。

### 07：76.0000 基线

修复占位符字号继承、同名媒体误复用、旧图片裁剪残留、连接线/图表工作簿完整性和陈旧导出误通过。25 项中 24 通过，真实 Office 测试跳过 1 项。

### 04：76.6667 基线

补齐物理装置与操作流程分流、端口锚点、通道类型、跨子系统声明、正反向读回、交叉非连接、原生局部编辑和导出哈希绑定。47 项通过。

### 08：77.0000 基线

新增页面到来源、来源到页面/Q&A/backup 的双向覆盖，关键数字、叙事角色和分角色时间审计；修复非有限时间、错误定位、行政页标题和渲染覆盖旧有效产物。18 项通过。

### 05：78.0000 基线

强化单一科学 takeaway、五类视觉语法、三个缩略构想、逐点数值编码、原图同尺寸对照、alt 描述和导出哈希绑定。35 项通过；真实 PyMuPDF 导出和 PNG/PDF 回读通过。

### 02：80.3333 基线

修复源单元格重读与数值边界、柱顶/柱高/基线反查、零误差线、log 刻度、局部更新浮点伪差异、尺寸漏检、陈旧导出和局部编辑越权。19 项通过。

## 4. 统一验收

| 题目 | 测试运行 | 通过 | 跳过 | 文件数 | 总字节 |
|---|---:|---:|---:|---:|---:|
| 03 | 37 | 37 | 0 | 16 | 217218 |
| 09 | 22 | 22 | 0 | 11 | 199185 |
| 06 | 35 | 34 | 1 | 14 | 261653 |
| 01 | 15 | 15 | 0 | 10 | 169327 |
| 07 | 25 | 24 | 1 | 16 | 301399 |
| 04 | 47 | 47 | 0 | 20 | 194540 |
| 08 | 18 | 18 | 0 | 10 | 207409 |
| 05 | 35 | 35 | 0 | 12 | 148981 |
| 02 | 19 | 19 | 0 | 12 | 269414 |
| **合计** | **253** | **251** | **2** | — | — |

统一审计确认：每题不超过 50 个 UTF-8 文件、单文件不超过 500 KB、每题不超过 2 MB；frontmatter 仅含 `name` 和 `description`；Python AST、JSON、SVG XML、本地 Markdown 链接均通过；无缓存、个人路径或访问令牌。

九题总包 SHA-256：`895228e9f5bd957c3cad398249cb62a74100c51a2e61a6a0eacf3098677ea312`。

## 5. 验证边界和后续提交条件

- 两项跳过均为真实 PowerPoint/LibreOffice 全链路导出，本机没有这些应用；有限 Python 渲染或 mock renderer 未冒充 Office 保真验证。
- 01、03、05 已进行相应真实合成导出和视觉回读；其他题目的具体渲染验证范围以本报告和各 Skill 说明为准。
- 技能内容已发布为 commit `f93115126c0b1a65789e42e68c1d3e0f3dd9a507`；九题目录及对应 raw `SKILL.md` 均通过匿名 HTTP 200 验证。固定案例评分由平台执行，本文件不预先记录新分数。
- 九题 `GITHUB_URL.txt` 均指向上述已匿名验证的 commit；ARM 包由该公开版本生成。
