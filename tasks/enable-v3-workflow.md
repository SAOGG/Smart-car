# 启用 V3 工作流 + 两处待确认问题

## 当前快照

- **状态**：进行中
- **匹配范围**：V3 工作流、AGENTS.md 与项目上下文、ST7789 屏驱动移植、Keil 工程配置
- **最新结果**：V3 结构已装入本工程（`AGENTS.md` / `PROJECT.md` / `tasks` / `docs` / `scripts`），`PROJECT.md` 已按本工程实际情况填写（F407VET6 目标、ST7789 引脚与 21MHz 参数、编译产物清单、考核工程备份要求）；`check` 通过
- **下一步**：确认两处问题——① 工程 `<OutputName>` 是 `STM32F429` 但芯片是 F407，产物名误导；② `UV4 -b` 命令行批处理返回 15，只有 GUI 编译可用
- **更新时间**：2026-09-14T23:02:44+08:00

## 目标与验收

**目标**

让本考核工程成为受 V3 管理的项目：新会话自动读到芯片型号、接线参数、构建方式与"不许乱改"的边界，不必重新交代背景；同时把两处已发现的隐患记录清楚。

**验收标准**

- [x] V3 核心结构就位，`check` 通过
- [x] `PROJECT.md` 反映工程真实情况
- [ ] `<OutputName>` 是否要改成与 F407 一致（或确认保留原样）
- [ ] 命令行构建失败原因查清，或明确只用 GUI 编译
- [ ] LCD 驱动显示效果经实机验证（需接线，未接线不得声称通过）

## 完整计划与阶段清单

- [x] 阶段 1：确认工程性质（STM32F407VET6 + StdPeriph + Keil MDK，考核用，无 `.git`）
- [x] 阶段 2：安装 V3 结构
- [x] 阶段 3：读移植说明与构建日志，填写 `PROJECT.md`
- [x] 阶段 4：实测命令行构建（结果：失败，退出码 15）
- [ ] 阶段 5：确认 `<OutputName>` 与构建方式两处问题
- [ ] 阶段 6：实机验证 LCD 显示，然后归档本任务

## 按需资料

- `Lib/lcd/LCD驱动移植说明.md` — 移植说明：新增文件清单、接线表、SPI3 分频、SWD 注意事项（**权威**）
- `PROJECT.md` — 工程定位、编译产物清单、上次构建基线
- `Project/STM32F407.uvprojx` — 工程定义（Device / OutputName / 分组）
- `Project/Objects/STM32F429.build_log.htm` — 2026-09-08 成功构建的日志（含工具链版本与体积）
- `Lib/Source`、`MY` — 驱动与测试源码

## 关键结论（避免重复踩坑）

- **产物名误导**：`<OutputName>STM32F429</OutputName>`，但 `<Device>STM32F407VETx</Device>`。故产物为 `Objects\STM32F429.hex` / `.axf` / `.map`。**烧写时别被文件名带偏**
- **`UV4 -b` 批处理不可用**（退出码 15、无日志）。已排除：中文路径（ASCII 路径同样失败）、`-j0` 参数（去掉同样失败）。工具链正常：`D:\ARM\ARMCC\bin\armcc.exe` 存在。**目前只有 Keil GUI 编译验证过**
- 上次成功构建（2026-09-08 18:50）体积基线：`Code=2816 RO-data=11064 RW-data=60 ZI-data=3092`
- 工具链：MDK-ARM Plus，Armcc V5.06 update 5 (build 528)，µVision V5.24.2，Toolchain Path `D:\ARM\ARMCC\Bin`
- 接线（来自移植说明，未改动引脚）：SCK=PB3、SDA=PB5（SPI3 AF6）、CS=PA15、DC=PD13、BLK=PD12 高电平点亮、RES 由模块自带复位电路控制
- SPI3 挂 APB1 42MHz，2 分频 = **21MHz**
- PB3/PA15 复位后是 JTAG 引脚，被驱动占用后**只能用 SWD** 调试
- 本工程**没有 `.git`**，没有第二份副本 ⇒ 改动前先备份。`Project/STM32F407.uvoptx.bak_20260908_184831` 说明已有备份习惯，可沿用
- `Project/` 下还有 `STM32F429.sct`、`STM32F429_sct.Bak` 等 F429 遗留物；`<<ScatterFile>>` 为空，工程未引用自定义散列文件

## 工作记录

- 2026-09-14T23:02:44+08:00：装入 V3 结构并填写 `PROJECT.md`；实测 `UV4 -b` 失败（退出码 15）；发现 `<OutputName>` 与实际芯片不符；`check` 通过。
