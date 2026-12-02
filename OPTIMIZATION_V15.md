# v15：修正 v14 的可执行性错误

状态：已提交并取得官方最终分。v15 修正了 v14 的可执行性错误，但官方分为 62.6667，低于历史最佳 66.3333；因此保留 attempt 125635，不把 v15 作为提分版本。

## 1. 修正范围

v14 的 03 引擎方向保留，但修复了会直接影响正式运行的错误：

| 问题 | 实际后果 | v15 修正 |
|---|---|---|
| `SKILL.md` 用相对路径 `python scripts/...` | Agent 从 `/app/work` 执行时找不到脚本，可能直接无法产出 | 所有运行命令改为 `/skills/weekly-skill/scripts/...`；示例也使用绝对路径 |
| `pathway.py all` 在 PNG/PDF 导出失败时仍可能返回 0 | 缺失必需导出却报告成功，结果合同和实际产物不一致 | 任一导出非零即返回非零，SVG 可保留但结果必须标为 partial |
| `check` 将部分实测几何缺陷降级为 warning | 对比度、标签碰撞等问题可能通过检查 | 所有 geometry violation 均作为错误；`check` 与 `render --strict` 口径一致 |
| 校验器导入失败时静默跳过 | IR/SVG 校验缺失但 `check` 仍可能通过 | 任一 bundled validator 缺失即失败 |
| `check` 默认写死 1200×820 | 其他案例尺寸会被错误拒绝或漏检 | 默认从 IR 的 `canvas.width/height` 读取；仅显式需要时覆盖 |
| `--png-size` 非法值会抛 traceback | 运行时异常而非可读诊断 | 解析失败转为明确错误 |
| PDF 页数只做两个字符串计数 | 压缩页对象或空格变体可能误报“无页面” | 支持正则空白变体和 Flate 解压后的页对象，保留 `/Count` 兜底 |
| `export` 未给任何输出目标时仍尝试渲染 | 无意义调用可能产生不确定状态 | 要求至少 `--png` 或 `--pdf` |
| `_svg_window` 回退为 1200×800 | 与默认画布 1200×820 不一致 | 回退改为 1200×820 |

没有放宽 IR 或 SVG 语义合同，也没有重新引入“自动布局替代科学判断”。

## 2. 本地验证

- 03 单题：41 项测试通过（原 37 项 + 4 项运行时回归测试）；
- 新增测试覆盖：无渲染器时 `all` 必须非零、IR 画布自动用于 `check`、validator 缺失时失败、`export` 无目标时失败；
- 示例 `synthetic_minimal.json`：12 个实体、9 条边，strict IR、严格渲染和 SVG 文档验证通过；
- 全包：`preflight.py` 0 failure/0 warning；`audit_skills.py` 9 Skill/134 文件/0 error；`run_synthetic_tests.py` 9/9 PASS；
- 03 目录 13 个文件、约 273 KB，符合 50 文件、500 KB/文件、2 MB 总量限制；
- 本机没有 SVG 渲染器，因此没有声称真实 PNG/PDF 视觉质量；真实导出仍由运行环境发现渲染器后执行。

## 3. 发布与提交状态

- 历史最佳：attempt 125635，66.3333；
- v14 的空 attempt 135935 已确认无 fork、无 bundle，并已删除，避免产生 0 分记录；
- 一次误用官方 `/score` 产生的 attempt 136049 已确认无 fork 并删除；
- v15 官方 attempt 136053：**62.6667**，`scoreIsFinal=true`，Harbor 错误 0，执行完成；
- 结论：v15 比历史最佳低 3.6666，**保留 attempt 125635，判定为回归**；运行修正本身有效，但没有转化为更高的官方案例得分；
- GitHub 内容提交：`a0527c4`；公开链接提交：`a19e924`。官方最终分只有 `scoreIsFinal=true` 才算数，不能把本地测试通过当作提分。
