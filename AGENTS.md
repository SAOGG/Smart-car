# 项目协作入口

`AGENTS.md` 是唯一必须读取的启动入口。不要在启动时预加载 `PROJECT.md` 或整个 `docs/`。

## 任务路由

<!-- project-context:active-tasks:start -->
- [LADRC 速度闭环与参数整定](tasks/LADRC速度闭环.md) — 匹配范围：LADRC、ADRC、速度闭环、speed_ctrl、ladrc、b0、观测器带宽、参数整定、串口电压、run指令、阶跃响应、阶跃数据
- [OV5640 驱动移植与花屏修复](tasks/OV5640驱动移植.md) — 匹配范围：OV5640、ov5640.c/ov5640.h、OV5640 花屏、DVP 分频、传感器彩条、cam_select
- [AT8236 电机驱动与 20% 开环测试](tasks/AT8236电机驱动.md) — 匹配范围：AT8236、电机驱动、motor.c/motor.h、N20 减速电机、1:10、循迹小车、行进轮、占空比、20%、开环测试、PWM 慢衰减/快衰减、TIM3_CH3/CH4、TIM9_CH1/CH2、PB0/PB1、PA2/PA3
- [启用 V3 工作流 + 两处待确认问题](tasks/enable-v3-workflow.md) — 匹配范围：V3 工作流、AGENTS.md 与项目上下文、ST7789 屏驱动移植、Keil 工程配置
- [OV7670 50FPS 实验](tasks/OV7670-50FPS实验.md) — 匹配范围：OV7670、50FPS、高帧率、50帧、摄像头超频、曝光宏、曝光行数、帧率宏、YUV/RGB格式、逐飞TC264摄像头接口
- [SWD 连不上排查与防锁死加固](tasks/SWD连不上排查与防锁死加固.md) — 匹配范围：SWD / ST-Link 连不上、No target connected、烧写与解锁手段、Keil 调试口与 Flash 下载配置、防锁死加固
- [摄像头例程整理与显示旋转](tasks/摄像头例程整理与显示旋转.md) — 匹配范围：摄像头例程、main.c 整理、例程精简、显示旋转、画面翻转、图像方向、90度、竖屏、LCD 旋转显示、OV7670 显示方向、HUD 排版
- [驱动层分层整理（Lib/）+ 新增 BMI160 / HC-15 驱动 + 新建 Code/](tasks/驱动分层与新增外设.md) — 匹配范围：目录结构、驱动分层、Lib、Code、MY 平级、巡线代码、控制代码、应用层、编译路径、IncludePath、Keil 分组、sync_lib_groups、HC-15、HC15、LoRa、无线串口透传、USART3、PC10/PC11、H3 排针、BMI160、BMI270（旧驱动）、IMU、六轴、陀螺仪、加速度计、SPI2、PB12/PB13/PB14/PB15、H2 排母
- [摄像头整图去畸变](tasks/摄像头整图去畸变.md) — 匹配范围：畸变、矫正、校正、标定、棋盘格、鱼眼、整图去畸变、camera_undistort
- [赛道中线与屏幕误差](tasks/赛道中线与屏幕误差.md) — 匹配范围：中线、期望中线、偏差、误差、TrackCenter、MID、ERR、EST
- [巡线PD差速控制](tasks/巡线PD差速控制.md) — 匹配范围：PD、巡线控制、基础速度、差速、line_follow、follow
- [大津法与图像DMA优化](tasks/大津法与图像DMA优化.md) — 匹配范围：大津法、Otsu、二值化、图像滤波、图像处理帧率、LCD DMA、SPI DMA
- [二值显示与五向按键曝光调节](tasks/二值显示与五向按键曝光调节.md) — 匹配范围：五向按键、方向键、button.c、曝光调节、上下调曝光、二值图显示、摄像头裁剪、OV5640 ROI
- [PB10按键启停与运行停刷](tasks/PB10按键启停与运行停刷.md) — 匹配范围：PB10、按键启停、启动关闭、运行停刷、屏幕刷新
<!-- project-context:active-tasks:end -->

已完成参考：
- [摄像头灰排线花屏排查与真正稳定版](docs/archive/tasks/摄像头灰排线花屏排查.md) — 30 FPS、启动异常恢复、用户验收，Gitee `cac7107`。
- [OV7670驱动与30FPS板测结果](docs/archive/tasks/OV7670摄像头驱动.md) — OV7670、SCCB、DCMI/DMA、XCLK及图像显示的已验证基线。

1. 根据用户请求选择上方匹配的 `tasks/*.md`；只有匹配不明确时才询问。
2. 清晰、单步且可在当前会话完成的工作直接执行，不创建任务文件。
3. 多步骤或可能跨会话的工作创建一个扁平任务文件，不创建子任务目录。

## 按需读取

读取顺序为：`AGENTS.md` → 匹配任务 → 任务引用 → `docs/INDEX.md` → 少量相关知识 → 源码和当前运行结果。

- `PROJECT.md` 保存跨任务共享的稳定事实，但不是启动必读。
- 当前源码、测试和运行结果高于任务快照与知识文档。

## 文件放哪

根目录只允许 `Lib/ Code/ MY/ Project/ STM32/ docs/ tasks/ scripts/ agent/` 与
`AGENTS.md PROJECT.md README.md .gitignore keilkilll.bat`。**不要在根目录丢散文件。**

| 你要放的东西 | 去处 |
|---|---|
| 参与编译的驱动 | `Lib/<层>/{Include,Source}`（system/cam/lcd/motor/imu/radio） |
| 巡线、控制、调参代码 | `Code/`（与 `MY/` 平级，见 `docs/records/旧工程蒸馏_20261020.md`） |
| 入口与中断向量 | `MY/` |
| 本轮改了什么、怎么核对的、板测字段解释 | `docs/records/<主题>_<YYYYMMDD>.md` |
| 快照、日志、主机回归可执行文件、一次性试验 | `agent/<主题>_<YYYYMMDD>/`（默认不入库） |
| 可复用工具脚本 | `scripts/` |

细则见 `docs/README.md`（文档区总入口）与 `agent/README.md`（过程产物区）。
改目录结构后跑 `python scripts\sync_lib_groups.py` 同步 Keil 工程。

## 回写与验证

- 任务进度写入当前任务；完成后移入 `docs/archive/tasks/`。
- 稳定事实写入 `PROJECT.md`；可复用知识和长期决策分别写入 `docs/knowledge/` 与 `docs/decisions/`。
- 修改前确认影响范围，修改后运行相称验证；不编造事实，不写入全局 memory。
