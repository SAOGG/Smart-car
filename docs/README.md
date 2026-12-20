# docs/ —— 文档区总入口

写文档之前先看这页，避免把东西丢到根目录。2026-09-18 起根目录已经清过一次，别再弄乱。

## 各区放什么

| 位置 | 放什么 | 生命周期 |
|---|---|---|
| `PROJECT.md`（仓库根） | 跨任务共享的**稳定事实**：引脚与硬件约束、构建基线、编码约定、验证入口 | 长期，只增不删，改前确认 |
| `tasks/*.md`（仓库根） | **未完成**任务的目标、验收清单、快照与工作记录 | 任务期间；完成后移到 `docs/archive/tasks/` |
| `docs/knowledge/` | 可复用的领域知识与参考资料（带 frontmatter 的 sources/状态） | 长期，会被 `INDEX.md` 索引 |
| `docs/decisions/` | 长期技术决策（为什么选 A 不选 B） | 长期，被 `INDEX.md` 索引 |
| `docs/archive/tasks/` | 已完成任务，**扁平存放**，不许再开子目录 | 归档，只读 |
| `docs/records/` | 按日期留痕的**过程记录**：某一轮的修改说明、核对与修复记录、板测字段解释 | 归档，只读 |
| `docs/teaching/` | 课堂材料：讲稿、单文件交互网页、讲课顺序说明 | 长期，按课程更新 |
| `docs/superpowers/plans/` | 早期会话留下的实施计划原文 | 历史，只读 |
| `docs/INDEX.md` | 由 `scripts/context.py sync` 生成的索引 | **不要手改** |

## 三条硬规则

1. **根目录不放散文件。** 根只允许：`Lib/ Code/ MY/ Project/ STM32/ docs/ tasks/ scripts/ agent/`
   和 `AGENTS.md PROJECT.md README.md .gitignore keilkilll.bat`。
   新写的说明一律进 `docs/records/`，新产生的中间产物一律进 `agent/`。
2. **参与编译的东西不在 docs 里。** 源码进 `Lib/`（驱动）或 `Code/`（巡线与控制），
   交付固件进 `Project/Objects/` 并在 `.gitignore` 白名单点名。
3. **写文档要写清"结论 + 证据"。** 数字要能指到实测、构建日志或官方资料；
   没验证过的写明"未验证"，不要写成既成事实（这条是全项目约定，见 `AGENTS.md`）。

## 该写哪一份？快速判断

- 一句话事实，以后还会用到 → `PROJECT.md`
- 这轮做完的说明、核对过程 → `docs/records/<主题>_<日期>.md`
- 还没做完、要跨会话接着干 → `tasks/<任务名>.md`
- 踩过的坑、可复用的原理性知识 → `docs/knowledge/`
- AI 跑出来的快照、日志、可执行文件 → `agent/`（见 `agent/README.md`）
