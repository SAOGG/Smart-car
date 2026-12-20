# agent/ —— 过程产物统一入口

这个目录只放 **AI/agent 干活过程中产生的中间东西**，不是交付物，也不参与编译。
整目录默认不入库（`.gitignore` 里 `agent/*`，只有本说明例外），想清仓直接删掉整个 `agent/`。

> **2026-10-20 归档**：历史过程产物（2026-09-29 前的 49 个实验目录 + 2 个散件，约 980 MB）已整体移到
> 工程外 `E:\22th\考核\培训_agent归档_20261020\agent\`；其中 24 个 `.md` 记录文档已按要求删除。
> 有效记录与测试信息、全部文档与证据索引见
> `E:\22th\考核\培训_agent归档_20261020\培训工程_agent归档汇总_20261020.md`。
> 本目录现在为空，新产物继续按下面规则放。注意：
> - `docs/records/` 历史记录里提到的 `agent/<目录>` 到上述归档路径下找；
> - `scripts/test_camera_fps50.py` 的 fixture `camera_fps_20260915/test_camera_fps.py` 也在归档里，
>   要再跑那条回归需先把它复制回 `agent/camera_fps_20260915/`。

## 什么该放这里

| 类型 | 例子 |
|---|---|
| 某一轮任务的源码快照 / 改前改后对照 | `camera_review_20260915/`、`removed_20260914/` |
| 主机侧回归的生成物与可执行文件 | `camera_fps_20260915/*.exe`、`*_host.c` |
| 核对日志、sha256 清单、板测记录 JSON | `applied_sha256.json`、`board_acceptance.json` |
| 一次性演示或临时试验文件 | `misc/pelican_bicycle.html` |

## 什么不该放这里（先看这张表）

| 内容 | 正确位置 |
|---|---|
| 参与编译的源码 | `Lib/<层>/`（驱动）、`Code/`（巡线与控制）、`MY/`（入口与中断） |
| 长期结论与稳定事实 | `PROJECT.md` |
| 未完成任务的过程记录 | `tasks/<任务名>.md` |
| 已完成任务、决策、可复用知识 | `docs/archive/tasks/`、`docs/decisions/`、`docs/knowledge/` |
| 按日期留痕的修改说明 / 核对记录 | `docs/records/` |
| 交付固件 | `Project/Objects/`，并在 `.gitignore` 白名单里点名 |
| 可复用的工具脚本 | `scripts/` |

**判断顺序**：先问"这东西换个人接手还要不要看"——要，进 `docs/` 或 `tasks/`；
只是我这一轮的过程痕迹，进 `agent/`；会参与编译的，绝不进 `agent/`。

## 命名约定

`<主题>_<YYYYMMDD>/`，一轮一个目录，例如 `camera_fps_20260915/`、`motor_20260916/`。
不要往根目录再丢 `.codex_xxx/`、`xxx说明_日期.md` 这类散件——2026-09-18 已经清过一次，
根目录只允许 `Lib/ Code/ MY/ Project/ STM32/ docs/ tasks/ scripts/ agent/`
加 `AGENTS.md PROJECT.md README.md .gitignore keilkilll.bat` 这几项。

## 有脚本依赖的子目录（删之前先看）

- `camera_fps_20260915/test_camera_fps.py` 是 `scripts/test_camera_fps50.py` 的 host fixture，
  删了它那条 802 项回归就跑不了。
- `camera_fps50_20260915/rows_config/` 是那条回归的输出目录。
