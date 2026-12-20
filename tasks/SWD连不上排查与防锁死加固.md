# SWD 连不上排查与防锁死加固

## 当前快照

- **状态**：进行中
- **匹配范围**：SWD / ST-Link 连不上、No target connected、烧写与解锁手段、Keil 调试口与 Flash 下载配置、防锁死加固
- **最新结果**：Keil 报 `Debugger - Cortex-M Error: No target connected`。逐个核对源码后确认 `MY/`、`Drive/` 无任何 PA13/PA14 操作，也无 SWJ 关断、低功耗、IWDG，**固件不是原因**。改用 BOOT0=1 + 串口下载后连接成功，读回 `Device ID: 0x413`，全片擦除执行成功，证明芯片、供电、复位均正常；同一次 Log 反复出现 `GETID command not acknowledged`，指向接触或供电不稳。已修 `clock.c` 的 `RCC_CFGR` bit31 误写（实为 `MCO2_1`）并把 `clock_xclk_stop()` 改为摘除 PA8；已把 `<OutputName>` 由 `STM32F429` 改为 `STM32F407`，重建通过 0 Error 0 Warning。
- **下一步**：实板验证——BOOT0 保持高位时用 Keil 连一次 SWD。能连上说明是板内程序状态问题（擦除已解决）；仍报 No target connected 即为 SWD 硬件链路问题，转查线序、焊点与 PA13/PA14 对 GND 电阻。
- **更新时间**：2026-09-15T15:44:37+08:00

## 目标与验收

**目标**

定位本板 ST-Link 无法下载（No target connected）的原因，恢复可用的烧写通道，
并把排查结论与防锁死做法固化成可复用文档与工程配置。

**验收标准**

- [x] 确认固件中不存在会关闭或占用 SWD 的代码
- [x] 打通一条不依赖 SWD 的烧写通道（BOOT0 + 串口下载）
- [x] 修复 `clock.c` 中误写 `RCC_CFGR` 的 MCO1EN 定义，重建 0 Error 0 Warning
- [x] 消除产物名与芯片型号不符的隐患（`STM32F429` 改为 `STM32F407`）
- [x] 排查与恢复流程写入知识模块
- [ ] 实板确认根因属于「程序状态」还是「SWD 硬件链路」
- [ ] SWD 恢复后，把 Keil 的 Port/Reset/Max Clock 固化为 SW + Connect under Reset + 1MHz

## 完整计划与阶段清单

- [x] 阶段 1：核对源码，排除固件关闭 SWD 的可能
- [x] 阶段 2：用 BOOT0 + 串口下载恢复烧写通道并验证芯片存活
- [x] 阶段 3：修复 `clock.c` 的 MCO1EN 误写，重建验证
- [x] 阶段 4：把 `<OutputName>` 改为与实际芯片一致，重建并清理旧产物
- [x] 阶段 5：沉淀知识模块与任务记录
- [ ] 阶段 6：实板复测 SWD，确定根因并固化 Keil 调试配置

## 按需资料

- `docs/knowledge/domain/stm32f407-swd-recovery.md` — 判定顺序、三种恢复手段与防锁死清单
- `PROJECT.md` — 引脚、内存与构建基线等共享约束
- `Project/STM32F407.uvoptx` — ST-Link 调试参数（SWD、SWD 时钟、Flash 算法）的存放处

## 工作记录

- 2026-09-15T15:44:37+08:00：创建任务。核对 `MY/`、`Drive/` 全部源码与 `Project/STM32F407.uvoptx`，
  确认调试口为 SWD、无任何关闭 SWD 的代码，判定故障在硬件链路或芯片状态侧。
- 2026-09-15T15:44:37+08:00：串口下载验证通过（Device ID 0x413、全片擦除成功）。
- 2026-09-15T15:44:37+08:00：修复 `clock.c`；`Project/STM32F407.uvprojx` 的 `<OutputName>`
  改为 `STM32F407`，`UV4 -r` 重建通过；`Program Size: Code=11860 RO-data=5144 RW-data=80 ZI-data=48208`；
  已删除 `Project/Objects/` 下遗留的 `STM32F429.*` 产物。
