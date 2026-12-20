# STM32F407 摄像头驱动（OV7670）30 FPS 成功版

## 当前摄像头真正稳定版（2026-09-24）

本版替代 `464f28f`“摄像头稳定版”：30 FPS、COM2 1×、DCMI 下降沿，调整启动时序并在异常时最多重新初始化 3 次。用户已确认可用；串口实测采集约 30.01 FPS，8 张图像未见原有花纹。

当前交付固件：`Project/Objects/STM32F407_camera_30fps_boot_recovery.hex`。详见 [发布说明](docs/records/摄像头真正稳定版_20260924.md)。本工作区采用 `Lib/` 布局，Gitee 摄像头专用发布沿用 `Drive/` 布局；以下内容保留历史参考。


**标记：摄像头驱动 30 帧成功** —— 本仓库首个提交即对应已通过实板验收的 OV7670 驱动版本：
传感器 / 采集 / 显示三处帧率均为 **30 FPS**，跳帧与取图错误计数均为 0。

## 验收结论（实板反馈，2026-09-15）

```
S30  C30  D30   wait 18.1ms   lcd 4.6ms   skip0  err0
```

| 字段 | 含义 | 本次读数 |
|---|---|---|
| S | 传感器 VSYNC 帧率 | 30 FPS |
| C | DCMI+DMA 收到的完整帧率 | 30 FPS |
| D | 实际送完 LCD 的新帧率 | 30 FPS |
| wait | 等待下一张完成帧 + 灰度转换耗时 | 18.1 ms |
| lcd | 单帧 SPI 发送耗时 | 4.6 ms |
| skip / err | 跳帧数 / 取图错误数 | 0 / 0 |

约束说明：反馈未包含长时间运行时长，此结论限于本次实测；`lcd 4.6ms` 按原始读数记录，未另行核实 SPI 时序。

## 版本内容

- 分辨率 / 格式：**160×120 全视野 Gray8**，默认连续采集。
- 时钟：PA8 MCO1 持续输出 16 MHz，OV7670 使用 `DBLV8A / CLKRC01`，
  按原厂公式内部时钟 `16 × 6 / (2 × (1+1)) = 24 MHz`，对应标称 30 FPS。
- 采集：DCMI 连续模式 + DMA 硬件双缓冲，采下一帧的同时 CPU 处理上一帧。
- 缓冲：2 × 38400 B raw + 2 × 19200 B 灰度缓冲，出错后有界停止并清 FIFO。
- 显示：LCD 单窗口发送 Gray8，查表转 RGB565，去掉逐行窗口设置。
- 统计：真实 S/C/D 帧率与 DWT 差值统计；屏上显示 `wait` / `lcd` / `skip` / `err` / `R01 / 8A`（CLKRC / DBLV 回读）。

## 固件

| 文件 | 说明 |
|---|---|
| `Project/Objects/STM32F407_gray8_30fps.hex` | **本版已验收固件**（30 FPS） |
| `Project/Objects/STM32F407_fullview_gray8.hex` | 上一版全视野单帧固件，保持不变便于回退 |

烧录后标题应显示 **GRAY8 LIVE**。

## 构建与验证

真实 Keil 工程全量构建（实测命令）：

```
D:\UV4\UV4.exe -r "<仓库路径>\Project\STM32F407.uvprojx" -j0 -t STM32F407 -o <日志路径>
```

结果：**0 Error(s), 0 Warning(s)**，`RAM (RW+ZI) = 118480 / 131072 B`（剩余 12592 B），
两块 DMA 缓冲位于普通 SRAM。

无 Keil 环境时的替代校验：

```
python scripts\verify_camera.py
python scripts\armcc_check.py
```

本轮完成的主机侧回归：时钟 43 项、DCMI 真实源码 mock 78 项、LCD 真实函数 16 组、
摄像头三模式 62 组、FPS 统计 7 组，另有 RGB/Gray 单帧 ARMCC 编译与 XML 结构校验。

## 目录结构

| 路径 | 说明 |
|---|---|
| `Project/STM32F407.uvprojx` | Keil MDK 工程定义（权威工程配置） |
| `MY/` | `main.c`、中断向量与工程配置头 —— 入口和胶水 |
| `Lib/` | 外设驱动，按外设分层（system/cam/lcd/motor/imu/radio），每层 Include + Source |
| `Code/` | 巡线与控制代码（应用层），与 `MY/` 平级；见 `docs/records/旧工程蒸馏_20261020.md` |
| `STM32/` | 厂商标准外设库 + CMSIS，**不修改** |
| `docs/` | 文档区，总入口 `docs/README.md`；`INDEX.md` 索引、`knowledge/` 知识、`decisions/` 决策、`archive/tasks/` 已完成任务、`records/` 按日期留痕的过程记录 |
| `tasks/` | 进行中任务 |
| `scripts/` | 编译校验、GBK 转码、工程文件维护脚本 |
| `agent/` | **agent 过程产物**：源码快照、主机回归可执行文件与日志、一次性试验。整目录默认不入库，规则见 `agent/README.md` |
| `PROJECT.md` / `AGENTS.md` | 项目稳定事实与协作入口 |

编译中间产物（`*.o` / `*.crf` / `*.axf` / `*.map` / Listings 等）已被 `.gitignore` 排除，可用 Keil 重建。

## 回退方式

切回上一版全视野单帧固件：烧写 `Project/Objects/STM32F407_fullview_gray8.hex`，
对应源码快照见 `agent/camera_fullview_20260915/original/`。
