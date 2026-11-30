# v9 候选优化记录

## 状态与边界

本版本从每题最新历史最高分版本出发，已完成本地审查、合成验证、GitHub 发布与评分网站提交。公开固定案例与人工评审不可预知，因此不保证正式提分。开源项目功能与采用依据见 `OPENSOURCE_RESEARCH.md`。

## 防退化取舍

- 01/02/06/07/09 使用此前最终版最高分基线；03/05 使用首轮最高分基线；04/08 使用 v8 最高分基线。
- 01 曾尝试加入与 v8 类似的路径及 `complete` 门禁；考虑到 v8 实际从 76.0000 降至 70.3333，已撤回这些行为变化，只保留非侵入 PNG 完整解码记录。
- 03/05 未移植 v7/v8 的符号库、通用合同检查或自动布局。
- 06/07 保留“PDF 页数无法机械识别为 warning”的最高分策略，未采用 v8 的硬失败。
- 07 未改变既有 verification 记录结构；08/09 未引入无关初始化策略。

## 分题改动

| 题目 | 窄范围优化 |
|---|---|
| 01 科研示意图 | 保留原递归路径和状态判定；Pillow 可用时对最终 PNG 执行 verify、重新 open/load 和尺寸核对，结果写入 export audit。不可用或失败只记录 warning/limitation。 |
| 02 数据图表 | PNG 增加完整解码与尺寸核对；PDF 在已有 pypdf/pdfinfo 时核对单页和 MediaBox/页面尺寸，解析不可用或页数不明保留 warning，不直接误判。 |
| 03 生物通路 | 有向 activation/inhibition 等边只在正确方向端使用语义 marker，拒绝另一端反向 marker；PNG 增加可选完整解码。 |
| 04 装置与技术路线 | 连接/流向支持声明 port 的可见几何审计；有向 flow 检查正确 marker-end 并禁止意外 marker-start；步骤编号精确匹配，避免步骤 1 被文本 10 满足。 |
| 05 Graphical Abstract | quantitative visual 的 data-mapping-ids 与声明 mapping、channel、图例和可见单位对照；schematic 不得携带伪定量 mapping/value/unit/scale/domain/range 元数据。 |
| 06 论文转 PPT | 布局枚举覆盖全部 master，同名布局要求 partname 消歧；merge 拒绝不同 case_id；预览 canonical 文件集合与固定页数完全一致并记录尺寸一致性。 |
| 07 学术 PPT 编辑 | 同 06 的多母版与 merge 防串案；scoped edit 的 parent 必须属于冻结 baseline 或当前 case 索引，且在创建版本目录前完成核验。 |
| 08 学术汇报 | 增加 talk brief、1–3 个 key messages、Assertion–Evidence 标题与视觉证据、关键页三段备注和最多 10 个高概率问答的编辑指引；审计只增加非致命 guidance warnings。 |
| 09 模板适配 | 全 master 布局枚举；复制 shape 时消除重复 cNvPr ID 并记录页级动画限制；placeholder 同时核对 idx 和语义 type。 |

## 验证

- 静态审计：9 个 Skill、102 个文件（含九个公开 GitHub 链接文件）、0 错误。
- 九题统一合成测试全部 PASS。
- 测试计数：01=8、02=8、03=4、04=36、05=4、06=13、07=18、08=10、09=9，共 110 项。
- 其中 108 项通过、2 项跳过；跳过项为 06/07 的真实 Office/LibreOffice 与 PDF renderer 联合导出，未声称通过。
- 所有新增测试均为合成 fixtures；未运行官方固定案例，未生成正式成绩。

## 发布与评分网站提交

GitHub 公开仓库为 <https://github.com/jiang123asad/cugb-p2-scientific-skills>，Skill 内容提交为 `2ece004ae5734a66ecee4d21543e0d5fa9ff519b`。九个目录均包含 `GITHUB_URL.txt`，无认证访问目录页面和 raw `SKILL.md` 均返回 HTTP 200。

| 题目 | v9 Attempt ID | 提交后状态 |
|---|---:|---|
| 科研示意图生成与编辑 | 129978 | evaluating |
| 科研数据图表生成与编辑 | 129979 | evaluating |
| 生物机制图与通路图 | 129980 | queued |
| 实验装置与技术路线图 | 129981 | queued |
| Graphical Abstract | 129982 | queued |
| 论文转学术 PPT | 129983 | queued |
| 学术 PPT 生成与编辑 | 129984 | queued |
| 学术汇报内容组织 | 129985 | queued |
| 学术 PPT 模板与格式适配 | 129986 | queued |

全部 attempt 均可在线读取，Worker 已接收提交包。当前尚无 v9 最终分数，排队阶段的零值不是成绩。
