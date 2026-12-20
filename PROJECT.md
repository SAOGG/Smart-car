# 项目稳定事实

本文件只保存跨任务共享、低频变化且已有证据支持的项目事实。当前目标和任务进度写入 `tasks/*.md`。

## 项目概览

- **项目名称**：STM32F407 培训 / 考核工程（1.54 寸 ST7789 SPI 屏驱动移植）
- **项目定位**：STM32F407VET6 + 标准外设库（StdPeriph）+ Keil MDK 的教学/考核工程；当前主题是把 1.54 寸 240×240 ST7789 SPI 液晶驱动移植进来
- **权威事实源**：`Project/STM32F407.uvprojx`（工程配置）、`Lib/lcd/LCD驱动移植说明.md`（移植说明，含接线与参数）、`Lib/<层次>/Source` 与 `MY` 下的实际源码；**实测与编译结果高于说明文档**

## 边界与权限

- 项目特定禁区：
  - **这是考核/教学工程**。2026-09-15 起已初始化 git 并有远端私有仓库（见文末「版本控制」），改动前确认工作区干净；仍不要删除或覆盖 `MY/`、`Lib/`、`Project/` 下的既有源码
  - **烧写 / 连 ST-Link / 操作实板属于高风险动作**，必须明确授权（全片擦除会丢失现有程序）
  - `STM32/` 是厂商标准外设库与 CMSIS，**不要编辑**
  - `Project/Objects`、`Project/Listings`、`*.o`、`*.d`、`*.crf`、`*.htm`、`*.map`、`*.lnp` 都是编译产物，可重建，不手工编辑
  - `.uvoptx` 是个人调试器/断点设置，改动它不算功能变更；`.uvprojx` 才是工程定义
- **署名约定（2026-09-15）**：本项目作者为 **沧海一粟**，单位为 **中国海洋大学**。MY/ 与 Lib/
  下自研源码头部写「@author 沧海一粟」/「公司名称 中国海洋大学（培训工程）」；从卖家模板移植的
  lcd_spi_154/lcd_fonts/lcd_image 只改署名，不改其代码结构与水印。卖家客服微信与板卡型号一律删除。
  审计脚本：python scripts/check_author_signature.py（会列出仍带模板署名的文件，.codex_* 快照与
  docs/knowledge/reference/seekfree_tc264 除外）。
  **字模限制**：lcd_fonts.c 的 Chinese_1212/1616/2020/2424/3232 每个只有 5 个预置汉字
  （鹿小班科技），想在屏上显示别的汉字必须先补字模，否则显示空白。
- **已消除的不一致（2026-09-15）**：`<OutputName>` 原为 `STM32F429`，与 Device `STM32F407VETx` 不符，**烧写时容易搞错**；现已改为 `STM32F407`，产物为 `Objects\STM32F407.hex` / `.axf`，旧的 `STM32F429.*` 产物已删除。`STM32/` 下仍有**未参与编译**的 `startup_stm32f429_439xx.s` 遗留物（工程实际使用 `startup_stm32f40_41xxx.s`），属厂商库目录，不必处理
- `keilkilll.bat` 会清理编译中间文件，属维护脚本，运行前确认清楚它删什么

## Lib/ 与 Code/ 目录结构（2026-09-18）

顶层三个源码目录各司其职：**`Lib/` 装外设驱动，`Code/` 装巡线与控制算法，`MY/` 装入口与中断向量。**

```
Lib/                 外设驱动，按外设分层，每层固定 Include/ + Source/，层名即 Keil 分组名
├── system/          clock（XCLK/MCO1）、delay（SysTick）、common_typedef（类型与 status_enum）
├── cam/             ov7670 / ov5640（器件层，cam_select.h 编译期二选一）、sccb、dcmi（DCMI+DMA2 采集）、camera_undistort（整图去畸变引擎）
├── lcd/             lcd_spi_154（SPI3/ST7789）、lcd_fonts（ASCII/汉字字库）、lcd_image（取模图像）
├── motor/           motor（AT8236，TIM3+TIM9）、encoder（正交解码，TIM5+TIM1）
├── imu/             bmi160（SPI2 六轴；BMI160 不需要配置文件，2026-09-19 替换自 BMI270）
└── radio/           hc15（HC-15 LoRa 无线串口，USART3）

Code/                本车应用与板级胶水，与 MY 平级
├── camera_app.*     摄像头应用启动、采集发布、前台帧消费与曝光按键
├── button.*         本板五向按键 GPIO 配置、读取与消抖事件
├── image.*          图像：Otsu、边线/中线/直角识别与显示预处理
└── motor_ctrl.*     保留的旧工程控制实现；当前主循环和 SysTick 不调度它

MY/                  main.c、stm32f4xx_it.c、stm32f4xx_conf.h —— 入口与中断向量
```

分工判据：换一块别的小板也能直接搬走的放 `Lib/`；只对本车成立的放 `Code/`。
控制代码里不要直接写 `TIM_SetCompare3(TIM3, ...)`，驱动里也不要出现"左轮比右轮快"这类判断。

- **改完目录只跑一条命令同步工程**：`python scripts\sync_lib_groups.py`
  它按磁盘实际内容重建 `Code` 分组与 `Lib` 各层分组、重写 C/C++ 的 `IncludePath`，
  写回前自带「`<File>` 必须在 `<Files>` 内」和「引用文件/目录必须存在」两项自检。
  `--check` 只报差异不写盘。**不要手改 XML 路径**，也不要再往脚本里写死文件清单。
  `MY`、`STM32` 两个分组的内容以工程里现有的为准，脚本原样搬回，不按磁盘重建。
- 新增一层：建好 `Lib/<层>/Include|Source` 放 .c/.h，再跑一次同步脚本即可，
  脚本会自动多出一个分组和一条搜索路径（`LAYER_ORDER` 只控制显示顺序）。
  往 `Code/` 里加 .c/.h 同理，`..\Code` 已在搜索路径里。
- 历史沿革：`Lib/` 是 2026-09-18 由 `Lib/Include` + `Lib/Source` 扁平结构改出来的中间名，
  当天即改名为 `Lib/`；`scripts/` 下若干一次性脚本（`rebuild_project_groups.py`、
  `add_project_files.py`、`insert_project_files.py`、`add_encoder_files.py`、`remove_project_files.py`）
  里写死的是 `..\Drive\...` 旧路径，**已在文件头标注失效**，一律用 `sync_lib_groups.py` 代替。
  `scripts/test_camera_fps50.py` 里老 fixture 仍写 `Lib/Source|Include/...`，
  由 `remap_drive_paths()` 按文件名自动映射到 `Lib/`，不需要改 fixture 本身。

## 根目录与放置规则（2026-09-18）

2026-09-18 清过一次根目录：原先散在根上的 8 个过程目录与 3 份记录文档全部归位，**根目录不要再放散文件**。

```
Code/  Lib/  MY/  Project/  STM32/  agent/  docs/  scripts/  tasks/
AGENTS.md  PROJECT.md  README.md  .gitignore  keilkilll.bat
```

- `agent/` —— **agent 过程产物统一入口**：每轮任务的源码快照、主机回归可执行文件与生成物、
  sha256/板测记录、一次性试验。`.gitignore` 里 `agent/*` + `!agent/README.md`，
  即整目录默认不入库、只有规则说明入库，要清仓直接删目录。
  命名 `agent/<主题>_<YYYYMMDD>/`（原 `.codex_camera_fps_20260915/` → `agent/camera_fps_20260915/`，
  `.removed_20260914/` → `agent/removed_20260914/`）。
  ⚠️ `agent/camera_fps_20260915/test_camera_fps.py` 是 `scripts/test_camera_fps50.py` 的 host fixture，
  删 `agent/` 前先看 `agent/README.md` 的"有脚本依赖"一节，否则那条 802 项回归跑不了。
- `docs/records/` —— 按日期留痕的过程记录（本轮改了什么、怎么核对、板测字段解释），写完视作只读历史。
  已收：`摄像头30FPS优化说明_20260915.md`、`摄像头50FPS实验说明_20260915.md`、
  `摄像头ERR4核对与修复_20260915.md`（原先都在根目录）。
- `docs/README.md` 是文档区总入口，写清了各文档区的分工与三条硬规则；`AGENTS.md` 里有同一张
  放置表的简版，保证新会话一读就知道东西该往哪放。
- `scripts/check_author_signature.py` 的跳过清单已把 `agent/` 整棵排除（里面是带旧水印的历史快照）。

## 验证入口

- **构建命令（已实测可用）**：
  ```
  D:\UV4\UV4.exe -r "<工程路径>\Project\STM32F407.uvprojx" -j0 -t STM32F407 -o <日志路径>
  ```
  2026-09-15 实测：25 个源文件全部编译，`0 Error(s), 0 Warning(s)`，
  `Program Size: Code=15022 RO-data=8338 RW-data=176 ZI-data=118304`，
  产物 `Project/Objects/STM32F407.axf` 与 `.hex` 正常生成。
  ⚠️ `-t` 后接 **Target 名**（`STM32F407`）。2026-09-15 起 OutputName 也是 `STM32F407`，
  两者同名，不再有 F429 的名称混淆。
  ⚠️ 早期用 `-b` 测试失败（退出码 15、不产日志），**`-b` 不可用，要用 `-r`**。
  ⚠️ `UV4.exe` 是 GUI 程序，PowerShell 用 `&` 调用**不会等待**（`$LASTEXITCODE` 为空）。
  需要等待结果时用 `Start-Process -Wait`，或直接读 `-o` 指定的日志文件。
- **替代校验手段**：`python scripts\verify_camera.py`
  按工程清单把**全部 .c + 启动汇编编译后真实链接一遍**，并校验工程 XML 层次结构。
  实测：24 个 .c 通过、链接成功、`RAM(RW+ZI)=48960`、`ROM=34164`、0 warning。
  另 `python scripts\armcc_check.py` 做单文件快检。
  注意 armcc 在中文 Windows 下按 **GBK** 输出诊断信息，退出码也不总是可靠，
  脚本按 GBK 解码并解析 `N warnings, N errors`。
- 测试命令：**无自动化测试**。这是 Keil 工程，无测试框架。功能验证靠编译通过 + 实机现象（LCD 点亮、显示字模/图片）。**未接线时不得声称显示功能已验证**
- 上次成功构建基线：`Code=15022  RO-data=8338  RW-data=176  ZI-data=118304`（2026-09-15，
  含 OV7670 全视野160×120 Gray8连续双缓冲、单窗口LCD显示与真实S/C/D帧率统计）
  2026-09-16 的 `MY/main.c` 当时是**电机例程（历史状态，当前已改为摄像头应用入口）**，全量重建基线为
  `Code=9740 RO-data=6504 RW-data=152 ZI-data=3104`，0 错 0 警（摄像头代码仍在工程里，
  只是没被 main 调用，链接器裁掉了未引用段）。
  2026-09-16 代码整理（移除呼吸灯演示模块与 LCD_Test、清理弃用宏）后基线为
  `Code=9624 RO-data=6504 RW-data=148 ZI-data=3108`，仍 0 错 0 警，详见 `docs/archive/tasks/代码整理.md`
  2026-09-18 驱动分层 + 新增 IMU/HC-15 驱动后：`Code=9764 RO-data=6504 RW-data=152 ZI-data=3360`，
  0 错 0 警。⚠️ **这个数字不能证明新驱动接好了**：`MY/main.c` 没调用它们，armlink 会把整个
  驱动当未用段裁掉（RO-data 没变就是这个原因）。真正证明驱动可用的是下面这条链接自检。
- **2026-10-20 旧工程蒸馏基线**：`Code=31960 RO-data=8744 RW-data=1480 ZI-data=168296`，
  0 错 0 警；普通 SRAM 112176/131072、CCM 57600/65536（口径见"内存约束"）。
  `python scripts\verify_camera.py` 修复 Code 头文件路径与 CCM 记账后全部通过
  （31 个 .c + 启动汇编真实链接，0 warning，ROM 63704）。注意：`scripts/verify_camera.py` 的
  「内存预算」项已改为把 CCM 绝对段从 RW+ZI 中扣除后再和 IRAM 比较。
- **驱动链接自检**：`python scripts\link_probe_drivers.py`
  生成一个把每个驱动公开接口全部点一遍的探针 `main`，**替掉** `MY/main.c` 去编译链接。
  这一步才会暴露「.c 漏加进工程」（L6218E 未定义符号）这类问题。
  2026-09-19 替换为 BMI160 后实测：26 个目标文件，0 错 0 警，ROM(Code+RO)=46320、
  RAM(RW+ZI)=100216（比 BMI270 版少约 8KB ROM，差的就是那份配置文件）。
  它仍然不代替实板验证。
- 上下文自检：`python scripts\context.py check`

### ⚠️ 改 `.uvprojx` 的致命细节：`<Files>` 包裹层不能漏

Keil 工程的分组是**三层**结构，`<Group>` 和 `<File>` 之间还有一个 `<Files>` 节点：

```xml
<Group>
  <GroupName>cam</GroupName>
  <Files>                        <!-- ★ 必须有这一层 -->
    <File>
      <FileName>ov7670.c</FileName>
      <FileType>1</FileType>
      <FilePath>..\Lib\cam\Source\ov7670.c</FilePath>
    </File>
  </Files>
</Group>
```

**2026-09-14 实际踩坑**：用正则把 `<File>` 直接插到 `<Group>` 下面（漏了 `<Files>`），
结果——

- XML **仍然合法**，`ElementTree` 能正常解析，文本看着完全正常
- 但 Keil 严格按树结构读，这些 `<File>` 成了 `Group` 的孙子节点，**被静默忽略**
- 现象：编译日志里看不到新加的文件，链接报
  `Error: L6218E: Undefined symbol CAM_Init (referred from main.o)` 等
- 排查中用 `ElementTree` 对比才能发现：组 `cam` 的**直接子 `File` = 0**（正确应为 0，
  因为都在 `<Files>` 里）；写坏时是 `File` 直接挂在 `Group` 下

**教训**：改工程文件不要用正则拼接 XML，要用 DOM（`ET.SubElement`）。
文本层面看不出问题，必须用树结构校验。

**工具**：

- `python scripts\sync_lib_groups.py` — **现在统一用这个**：按 `Lib/` 分层目录和 `Code/` 的实际
  内容重建分组与 `IncludePath`，写回前自带下面这条层次自检；`--check` 只看差异不写盘。
- `scripts\verify_camera.py` 的「Keil 工程与文件引用」一项会校验这个层次结构
- `rebuild_project_groups.py` / `add_project_files.py` / `insert_project_files.py` /
  `add_encoder_files.py` / `remove_project_files.py` 是 2026-09-14~16 的一次性脚本，
  里面写死的 `..\Drive\...` 路径已不存在，文件头已标注失效，不要再用

### 命令行构建（可用！）

`UV4.exe` 的 **`-r`（Rebuild）配合 `-t <TargetName>` 是可用的**，
只有之前试的 `-b` 不行。vscode 的 Keil Assistant 扩展就是这么调的：

```
D:\UV4\UV4.exe -r "Project\STM32F407.uvprojx" -j0 -t STM32F407 -o build.log
```

实测产物正常。`-t` 后面必须是 **Target 名**（本工程是 `STM32F407`）；
2026-09-15 起 OutputName 也是 `STM32F407`，两者同名。

### ⚠️ 改工程文件后需让 Keil 重新载入

若 Keil GUI 正开着，它不会自动重读外部改动的 `.uvprojx`，需关闭重开。
（用 `-r` 命令行构建则不受影响，每次都会重新读盘。）
- 测试命令：**无自动化测试**。这是 Keil 工程，无测试框架。功能验证靠编译通过 + 实机现象（LCD 点亮、显示字模/图片）。**未接线时不得声称显示功能已验证**
- 上下文自检：`python scripts\context.py check`

## 源码编码约定（重要）

- `Lib/`、`MY/` 下的源码全部是 **GBK(936) + CRLF**（Keil MDK 中文环境默认）。
  **新建源文件必须同样编码**，否则 Keil 里中文注释乱码。
- 工具：`python scripts\to_gbk.py <utf8源> <目标路径>` 负责 UTF-8 → GBK+CRLF 写盘。
- 判断某个文件是否为 GBK：用严格 UTF-8 解码会抛异常。读取时需按 936 代码页解码。

## 内存约束（实测自工程配置）

- `Project/STM32F407.uvprojx` 只声明了 **IRAM1 = 0x20000000，长度 0x20000（128KB）**。
- STM32F407VET6 实际有 192KB SRAM（主 SRAM 128KB + CCM 64KB）；CCM(0x10000000) 不在 Keil IRAM1 里，
  目前通过 `__attribute__((at(0x10000000)))` 绝对定位使用（运行时 `RCC_AHB1Periph_CCMDATARAMEN` 使能，
  见 `camera_undistort.c`），且 **CCM 不能被 DMA 访问** → 摄像头/串口等 DMA 缓冲区不能用 CCM。
- 结论：**任何单块 DMA 缓冲区必须 < 128KB，且要留出既有 RW+ZI 与栈的开销**。
  参考：整帧 QVGA RGB565 需 153600 字节，**装不下**，应在传感器端缩小分辨率，或改用行缓冲方案。
- 2026-10-20 旧工程蒸馏后 Keil 全量构建：`Code=31960 RO-data=8744 RW-data=1480 ZI-data=168296`。
  其中 CCM 绝对段 57600 字节（`camera_undistort.c` 的校正帧 19200 @0x10000000 + 手动映射表
  38400 @0x10004B00，见 `Project/Listings/STM32F407.map`），**普通 SRAM = 169776 − 57600 =
  112176 / 131072，余约 18.9KB**；CCM 57600 / 65536。去畸变校正图/映射表只能 CPU 访问，不能给 DMA。

## 巡线与控制结构（2026-10-20 旧工程蒸馏）

- 用户要求把 20th 旧工程（`E:\20th\UTIMATE2\20th_shengsai`，CYT2BL3 + MT9V03X 188×120）的
  巡线和控制蒸馏到本工程，只保留普通循迹、直角、虚线；不要环岛、惯性导航、菜单、旧图传。
- `Code/` 从此只保留两对文件（不再有独立 params 头）：
  - `image.c/.h`：Otsu(+`IMAGE_OTSU_OFFSET`，旧为 +30) → 引导线搜索（左右+上侧，删除环岛用的
    down 引导线）→ 左右边线继承跟踪 → 直角判定强制中线 → 加权中线误差（中心 x=80）；
    虚线靠"丢线继承上一行中线 + 直角判定守卫"处理；不建二值图缓冲（`ImgWhite()` 现场比较），
    LCD 显示交给 `LCD_DisplayBinary8Lines`。参数宏在 `image.h`，188→160 坐标已等比换算。
  - `motor_ctrl.c/.h`：用户选定的"完全旧控制"（方案 B）。5ms 节拍内先采样编码器（`Encoder_GetCount`
    + `Encoder_Reset`，乘安装符号后过一阶卡尔曼），follow 模式方向环 `real=error*0.42`，
    `steer=scale*(1.4*real+0.04*real*|real|+0.85*Δreal)`（`scale=base_cnt/42`，陀螺项默认关），
    限幅 `±70*scale` 后左右目标 = base ± steer，再经目标速度卡尔曼进左右独立**增量式 PID**
    （`kp=14*(350/3500)*(42/base_cnt)`、`ki=1.5*同系数`，输出夹 ±350 千分比）。
    另有 PB10 20ms 消抖启停和最小串口命令 `run/stop/follow[=base]/speed=/status/help`；
    旧 motor_test 的电压/阶跃/CSV 遥测不移植。参数宏在 `motor_ctrl.h`（base 默认 400rpm，
    base 上限与单轮限幅同为 500rpm）。
- 去畸变从 `Code/` 移到驱动层：`Lib/cam/{Include,Source}/camera_undistort.*`（通用径向重映射引擎，
  校正帧+手动 LUT 仍在 CCM）、`camera_undistort_params.h`（**每只 OV5640 镜头单独标定/试调的
  参数，不能当通用驱动默认值**）、`camera_calibration_map.*`（模式 2 真实标定表接口，当前表为空）。
  `camera_app.h` 当时同步移到 `Lib/cam/Include/`；2026-10-29 按当前应用职责移回 `Code/`，与 `camera_app.c` 配对。
- 重要事实：旧工程源码里 `control()` 只有声明/调用没有定义，本实现按
  `encoder_get()+direction_loop()+speed_loop()` 恢复；旧 `find_error` 行范围（116..11）与边线提取
  范围（100..5）不一致的固定偏置已修正为同一区间。
- 旧参数是另一台车/另一只镜头/另一套编码器单位下的值，**只能作为初值，必须实车重调**；本轮只做
  了编译/链接与主机逻辑验证，没有上板。
- **2026-10-26 主循环纯显示版（用户要求：只显示、控制内容保留）**：当时 `MY/main.c` 主循环只做
  "取帧 → 识别 → 上屏"，屏幕是二值赛道图 + 左红/右绿/中黄三条线，没有 `ERR/RT` 文字、
  没有串口命令行、没有 PB10 与帧率遥测；`MY/stm32f4xx_it.c` 的 SysTick 只保留 `TimingDelay_Decrement()`。
  `Code/motor_ctrl.*` 仍在工程里参与编译、`image.c` 仍每帧发布 `MotorCtrl_UpdateVision`，只是不被调度，
  电机不会动；恢复控制只需在 main.c / SysTick 补回调用（步骤见 `docs/records/纯显示循迹效果_20261026.md`）。
  Keil 全量构建 0 错 0 警：`Code=20440 RO-data=7792 RW-data=1380 ZI-data=165484`，
  普通 SRAM 109264/131072、CCM 57600/65536；固件 `Project/Objects/STM32F407_track_display.hex`，未上板。


## 电机（AT8236）与编码器事实（2026-09-16）

- **接线（依据《考核原理图2026室内 V1.0》+《网表1.tel》，驱动内已固定）**：
  - 电机1 = U4 AT8236：`IN1/IN2 = PB0/PB1`（TIM3_CH3/CH4，网表 P1.71/P1.70、U6-29/28），
    `OUT1/OUT2 = MOTOR1_A/MOTOR1_B = U4.6/U4.8` → 电机接口1 **U6** 的 1/6 脚
  - 电机2 = U5 AT8236：`IN1/IN2 = PA2/PA3`（TIM9_CH1/CH2，网表 P1.79/P1.78、U6-37/36），
    `OUT1/OUT2 = MOTOR2_A/MOTOR2_B = U5.6/U5.8` → 电机接口2 **U7** 的 1/6 脚
  - 两片 AT8236：`VM = VCC12V`、`VREF = VCC3V3`、`ISEN = GND`（ISEN 直接接地 = 不做电流斩波限流）
  - U6/U7 是 6P ZH1.5 线：`1 电机+ / 2 编码电源+ / 3 A相 / 4 B相 / 5 GND / 6 电机−`
    （与《电机引脚.png》一致）。**电机和编码器走同一根线**，所以编码器 A/B 与
    `P1.81/P1.80 = PA0/PA1`、`P1.66/P1.64 = PE9/PE11` 是同一路
  - 编码器（`Lib/motor/Include/encoder.h`）：ENC_1 A/B = PA0/PA1（TIM5_CH1/CH2，32 位计数器），
    ENC_2 A/B = PE9/PE11（TIM1_CH1/CH2）；TI12 四倍频，N20 电机轴 7 脉冲/圈 → 28 计数/圈（电机轴），
    1:10 减速后输出轴 280 计数/圈
- **驱动模式：慢衰减（slow decay），固定写死在 `Lib/motor/Source/motor.c`**。AT8236 的四种输入组合
  （0/0 滑行+1ms 后休眠、1/0 正向、0/1 反向、1/1 刹车）+ 两种 PWM 衰减模式；
  「IN1=1、IN2=PWM」时 **PWM 脚的高电平对应刹车段**，平均端电压 = (1−PWM脚高电平占比)×VM。
  选它的理由：N20 1:10 电感小（τ=L/R≈0.1ms）、减速比低、12V 下循迹必然跑在低占空比区，
  慢衰减电流连续、平均端电压 = D×VM 近似线性、纹波小、不回灌 12V 母线；
  快衰减关断期把电机端电压钳到约 −VM，低占空比下电流断续、转矩脉动大、母线纹波大。
- **PWM 20kHz**：TIM3（APB1 84MHz，PSC=0）与 TIM9（APB2 168MHz，PSC=1）ARR 同为 4199 → 周期 4200，
  占空比换算两路共享一条公式。对外接口 `Motor_SetDuty(id, ±千分比)`（+ 正转 / − 反转 / 0 刹车），
  反相细节封在驱动内。**停止用刹车，不要用 IN1=IN2=0 滑行**（1ms 后进休眠，再驱动要等约 1ms）。
- **硬约束**：`Motor_Init()` 独占 TIM3 时基（只用 CH3/CH4 引脚）。早期培训的呼吸灯演示
  （PWM/LED/TIM.c，TIM3_CH1@PC6）与 LCD_Test 已在 2026-09-16 代码整理中移除（git 历史可恢复）；
  TIM3 时基与 PC6/PC7 不要再另作他用。
- 例程：`MY/main.c`（20% 占空比开环测试，编码器只显示不控），固件
  `Project/Objects/STM32F407_motor_20duty.hex`。**实板未验证**。

## BMI160 与 HC-15 外设事实（2026-09-18 建立，2026-09-19 修正为 BMI160）

- **引脚以《考核原理图2026室内 V1.0》+《网表1.tel》为准**，`文档/引脚分配方案.md` 是设计阶段的
  草案，两处不一致时以网表/原理图为权威。
- **BMI160（`Lib/imu/`）**：SPI2 全双工，SCK=PB13、MISO=PB14、MOSI=PB15、CS=PB12（软件片选），
  接 H2 7P 排母。SPI 取 **Mode 0 + 5.25MHz**（分频 /8；手册上限 10MHz，`/4` = 10.5MHz 已超限）。
  - 2026-09-19 确认**实配模块就是 BMI160**（原理图接口框名本来就是"惯性测量BMI160"），
    驱动按 BMI160 写；原 BMI270 驱动整套移出工程（旧文件归档在
    `agent/bmi160_20260919/removed_bmi270/`，不入库）。两芯片四线通用但软件不通用，
    插错模块 `BMI160_Init()` 会因 CHIP_ID 不符报错：BMI160 官方 CHIP_ID = **0xD8**
    （部分兼容模块回 0x12，驱动两个都认），BMI270 = 0x24（不认）。
  - **BMI160 不需要配置文件**：上电软复位后写 ACC_CONF/ACC_RANGE/GYR_CONF/GYR_RANGE，
    再向 CMD(0x7E) 写 0x12(acc)/0x15(gyr) 切 normal 模式即可出数（acc 起振约 4ms、gyr 约 80ms，
    Init 里轮询 STATUS 两位 drdy 兜底）。这与 BMI270 的本质区别——BMI270 内部跑固件，
    必须先灌 8KB 配置文件才出数；BMI160 完全没有这一步，"不灌配置文件读不到数"的教程说的都是 BMI270。
  - ⚠️ **不要碰 IF_CONF(0x6B)**：bit0 是「4 线(0)/3 线(1) SPI」选择，不是 SPI 使能位，
    写 1 会直接让 4 线 SPI 失效。（设计阶段资料曾把它当成"spi3_en 必须置 1"，是错的。）
  - 关键寄存器（已对照官方 `bmi160_defs.h`）：**ACC 数据 `0x12~0x17`、GYR 数据 `0x0C~0x11`
    （与 BMI270 恰好对调，陀螺在前）**、温度 `0x20/0x21`（T = raw/512 + 23）、
    ACC_CONF `0x40`、ACC_RANGE `0x41`（编码 ±2g=0x03 / ±4g=0x05 / ±8g=0x08 / ±16g=0x0C，
    与 BMI270 的 0x00~0x03 完全不同）、GYR_CONF `0x42`、GYR_RANGE `0x43`
    （0x00=±2000 … 0x04=±125dps，与 BMI270 相同）、软复位 = 向 `0x7E` 写 `0xB6`。
    ODR 编码也与 BMI270 不同：BMI160 acc 100Hz=0x08、gyr 200Hz=0x09（BMI270 是 0x0C/0x0D），
    默认 ACC_CONF=0x28（100Hz + normal 滤波）、GYR_CONF=0x29（200Hz + normal 滤波）。
  - 上电后与软复位后各需一次**伪首读**（读 CHIP_ID 后丢弃）把接口从 I2C 侧拉回 SPI。
  - INT1/INT2 本底板**未接线** → 只能轮询 STATUS(0x03) 的 drdy 位（bit6=acc、bit7=gyr，
    与 BMI270 的位定义对调）。
  - ERR_REG(0x02) 只用于判断"链路还读不读得到"，**不拿"非零"当初始化失败条件**：各错误位的bit在不同
    资料里口径不一致，且非致命位上电时就可能是 1，判非零会让好板子误报失败。
- **HC-15（`Lib/radio/`）**：433MHz LoRa 无线串口**透传**模块（广州汇承，手册 V1.0 2024-09-30），
  接 H3 6P 排针（原理图框名"无线HC12/15"），走 USART3：PC10=TX→模块 RXD、PC11=RX←模块 TXD、
  H3.5=GND、H3.6=VCC3V3。
  - ⚠️ **模块的 KEY(5 脚) 和 STA(6 脚) 在本底板上完全没有引出**（网表里 H3.1/H3.2 不带任何网络）。
    后果：① 无法用 MCU 拉低 KEY 进 AT 指令模式，模块参数只能保持出厂默认
    （9600,N,8,1 / 信道 028=434.00MHz / 无线速率 S3 / 功率 22dBm），要改参数得另接 USB-TTL；
    ② 读不到 STA 忙指示，半双工的收发间隔只能由软件延时保证。
  - 半双工、不能同时收发；一次连续写入 ≤1000 字节；空中按速率分包（S3 每包 80 字节）。
    默认速率 S3 下发 1 字节约 0.75 秒才到对端 —— **适合遥测/遥控，不适合闭环控制链路**。
  - 发射 22dBm 时电流约 125mA，手册要求电源 ≥300mA 且模块电源脚并 ≥47uF。
- 这两个驱动**只做了编译与链接验证，尚未上板**。验收点：BMI160 水平静止时 Z 轴约 1000 mg；
  HC-15 需要两台模块同信道同速率对发。

## 摄像头（OV7670）事实

- 方案：**DCMI 硬件同步 + DMA2_Stream1/Channel1**，默认 QQVGA(160×120) 全幅缩小、YUV422 提取 Gray8，XCLK 由 **MCO1(PA8)** 输出。
- **OV7670 模块的 XCLK 是输入**，模块无晶振时必须由 MCU 提供时钟（本工程默认HSI16MHz；OV7670 v1.4规定XCLK10–48MHz，需符合占空比规格）。
  上电顺序：通电 → 给时钟 → RESET 拉高 → PWDN 拉低。
- **PC6 占用（硬约束）**：`DCMI_D0 = PC6`，该脚不可再配成其它复用功能
  （早期占用此脚的呼吸灯 PWM.c 已于 2026-09-16 代码整理移除）。
- **完整视野默认模式**：OV7670 将 VGA(640×480) 整幅硬件下采样到 QQVGA(160×120)，
  DCMI 默认窗口为 **(0,0,160,120)**，覆盖全部输出。Gray8 输出19200字节、两块内部YUV422 DMA工作区各38400字节，另有19200字节灰度暂存区；每帧DMA计数9600个word。
  `CAM_SetImageSize()` 或调小 `CAM_WIDTH/HEIGHT` 仍代表显式中心裁剪，会减小视野；传感器输出尺寸必须与寄存器表一致，不能只改宏扩大。
  已验收30FPS基线固件 `Project/Objects/STM32F407_gray8_30fps.hex`，RAM(RW+ZI)=118480字节，屏幕标题 `GRAY8 LIVE`。用户实板反馈S30/C30/D30、skip0/err0（2026-09-15），本轮30FPS目标已通过当前观察验收。
  改 `Lib/cam/Include/ov7670.h` 的 `CAM_WIDTH` / `CAM_HEIGHT`。
- **可调参数集中在 `Lib/cam/Include/ov7670.h`**：头部常用入口为 `OV7670_FPS_DEF`（15/30/50）、`OV7670_EXP_LINES_DEF`（曝光行数，默认153）、`OV7670_AUTO_EXP_DEF` 和 `OV7670_FORMAT_DEF`（YUV取Gray8/RGB565彩色）。
  `ov7670_init()`自动应用宏；`ov7670_set_exposure_lines()`按行调曝光，切FPS保持请求行数并重新限幅；保留的`ov7670_set_exposure_time()`仍按us设置并在切FPS后保持请求时间。进阶参数及硬件内部区已标新手不建议修改。
  旧`CAM_*`函数继续兼容；用法见`Lib/cam/OV7670参数与接口说明.md`。
- **时钟**：PA8/AF0 的 MCO1 持续输出 HSI 16MHz。F407 没有 MCO1EN；CFGR[9:8] 为保留位。不能切输入检测自身输出，不能用 GPIO 突发时钟代替连续 XCLK。
- **30FPS基线传感器时钟**：HSI16、DBLV8A（PLL×6）、CLKRC01，按原厂公式内部24MHz，对应标称30FPS；初始化表和最终HIGH档一致。QQVGA降低PCLK，不自动提升帧率。COM7 bit2仅为RGB格式选择。
- **连续采集与统计**：默认Gray8用DCMI连续模式和DMA硬件双缓冲，帧间不停止。私有灰度暂存区经过sequence/generation/CT/TC验证才提交；寄存器写入及重初始化先停流。LCD_DisplayGray8单窗口流送；S/C/D分别是VSYNC/DMA/实际显示FPS，不用PCLK EXTI计数。RGB565和显式关闭CAM_ENABLE_STREAM保留单帧对照路径。
- SCCB（PD3/PD6）需**外部 4.7k 上拉**；驱动配开漏 + 内部上拉。
- **底板 H1（2x9P 排母）接线（2026-09-19 核对，原理图/PCB/网表三处一致）**：2x9P 灰排线有方向性，
  模块与 H1 之间**两排整体对调**（模块 1 脚→H1.2、2 脚→H1.1、3 脚→H1.4、4 脚→H1.3……）：
  `H1.1=GND`、`H1.2=3V3`、`H1.3=SIO_D/PD6`、`H1.4=SIO_C/PD3`、`H1.5=HREF/PA4`、`H1.6=VSYNC/PB7`、
  `H1.7=XCLK/PA8`、`H1.8=PCLK/PA6`、`H1.9=D6/PE5`、`H1.10=D7/PE6`、`H1.11=D4/PE4`、`H1.12=D5/PB6`、
  `H1.13=D2/PC8`、`H1.14=D3/PC9`、`H1.15=D0/PC6`、`H1.16=D1/PC7`、`H1.17=PWDN/PE0`、`H1.18=RST/PD2`。
  按模块手册脚号"1 对 1"直排会**反接电源**（2026-09-05 版已烧过一只模块）；H1.5/H1.6 的网络名 2026-09-19
  前也是反的（VSYNC 挂在 PA4 上），现已更正。完整表见 `E:\22th\考核\文档\引脚分配方案.md` §2 与
  `E:\22th\考核\文档\摄像头H1引脚核对_epro20260919.md`。
- **例程与显示（2026-09-15）**：\MY/main.c\ 是逐飞风格精简例程（128 行、1 个全局缓冲），
  只做「初始化 LCD/摄像头（失败上屏错误码并自动重试）+ 初始化成功后**清屏** + while(1) 取帧显示」，
  屏上不再有任何字符、没有每秒刷新。
  **当前例程走 RAW 路径**：主循环调用 \LCD_DisplayGray8(0, 0, w, h, camera_frame_buffer)\，
  把 160x120 原始灰度帧画在左上角（\LCD_IMAGE_X/Y\ 都是 0）。这条路已实板验证画面干净。
  重试间隔与等帧超时在 \ov7670.h\ 的 \CAM_INIT_RETRY_MS\ / \CAM_FRAME_TIMEOUT_MS\。
  统计 HUD 已移除（带统计的版本见 git 提交 5a2968b；
  帧率测量走主机侧 \scripts/test_camera_fps50.py\）。例程固件见
  \Project/Objects/STM32F407_gray8_cleanmain.hex\（RAW 版，61452 字节）。
- **旋转显示：实板未通过，暂未启用**。\LCD_DisplayGray8Rotated()\ / \LCD_ShowGray8()\ 与方向宏
  \LCD_IMAGE_ROTATION\（默认 \LCD_ROT_90\）都在驱动里，映射经
  \agent/camera_rotate_20260915/verify_mapping.py\ 穷举验证（源下标 = 源行*160 + 源列；
  90° 源行 = 159 - 目标列、源列 = 目标行），主机回归 \agent/camera_fps_20260915/test_lcd_rotate.py  13 组也通过。**但实板仍出现细横纹**，且已排除以下猜测：
  窄窗口（120 宽）单窗口连续写、整宽窗口（240 宽）一次开窗并每行写满 240 像素、每行开窗 +
  每行切回 8 位发坐标命令、源下标越界——四种组合都试过仍有条纹。
  结论：**主机回归通过不等于实板正确**；下一步应先做屏上自检（用同一套窗口机制画纯色横条与
  1 像素网格），先分清是窗口机制还是图像搬运的问题，再改代码。
  恢复旋转只需把主循环那一行换回 \LCD_ShowGray8(...)\ 并改回居中宏。
- 30FPS基线相关文件见 `docs/archive/tasks/OV7670摄像头驱动.md`。当前50FPS实验状态与默认档位见 `tasks/OV7670-50FPS实验.md`，尚未实板验收；原30FPS固件和标签保持。

## 摄像头（OV5640）与双驱动二选一机制（2026-09-28）

- **编译期二选一**：`Lib/cam/Include/cam_select.h` 的 `CAM_SENSOR` 选当前装配的摄像头
  （`CAM_SENSOR_OV7670=0` / `CAM_SENSOR_OV5640=1`，默认 OV5640）。两个器件层的 .h/.c 都用
  `#if (CAM_SENSOR == ...)` 包裹，未选中的编译为空文件。**两个驱动的 `CAM_*` 门面接口同名，
  不能同时参与编译**；`main.c` 经 `SENSOR_*` 别名调用 init/set_fps/set_exposure_time，
  测试例程对两只传感器完全相同。
- **OV5640 与 OV7670 的硬差异**（全部经 OV5640 数据手册核实）：SCCB 写地址 **0x78**（非 0x42）；
  **寄存器地址 16 位**（走 `SCCB_WriteReg16/SCCB_ReadReg16`）；产品 ID 0x300A/0x300B=**0x5640**；
  曝光寄存器 0x3500~0x3502 单位是"行 x 16"（手动曝光置 0x3503 bit0，上限 VTS-2 行）；
  增益 0x350A/0x350B 为 10 位、**1/16 倍单位**（0x0010=1x，手动置 0x3503 bit1）。
- **XCLK 复用现有配置**：微雪官方 F407 例程同样用 MCO1=HSI 16MHz，`clock.c` 不需要改。
  输出 160x120 YUV422→Gray8 由 ISP 缩放器全视野缩放（窗口寄存器 0x3808~0x3813，
  等价微雪 `OV5640_OutSize_Set`）。
- **帧率档位为标称值**：fps = PCLK/(HTS×VTS)，但 DVP 的 PCLK 分频在 0x460C bit1=0 时是自动模式，
  PCLK 无法精确反算（`CAM_SENSOR_PCLK_NOM_KHZ=28000` 为推算值）——15/20/30/50 档需板测校准。
- 寄存器表来源微雪 OV5640 Camera Board (B) 官方 F407 例程（程序化抽取，零转录误差）；
  移植过程与核对记录见 `docs/records/OV5640驱动移植_20260928.md`，微雪例程与数据手册文本
  留档在 `agent/ov5640_port_20260928/`。

## 调试与烧写（SWD）

- 调试口固定为 **SWD**（`Project/STM32F407.uvoptx` 里记录为 `ARM CoreSight SW-DP`），
  Flash 算法 `STM32F4xx_512.FLM`（512KB，与 VET6 匹配）。
- **PA15 与 PB3 被 LCD 占用**（CS / SCK），而它们是 JTAG 的 JTDI/JTDO，
  因此 **JTAG 在运行态必然不可用，Keil 的 Debug 端口必须是 SW**。
- 全工程不使用 PA13/PA14，也没有 SWJ 关断、STOP/STANDBY、IWDG；
  连 HardFault 的 `while(1)` 也不影响 SWD 连接与 halt。
- 2026-09-15 实板出现 Keil `No target connected`。芯片与供电正常（BOOT0+串口下载可连、
  读回 `Device ID 0x413`、全片擦除成功），判定**与固件无关**，指向 SWD 链路、接触或供电。
  **分层判定顺序与三种恢复手段见 `docs/knowledge/domain/stm32f407-swd-recovery.md`。**
- **MCO1 历史错误已核实**：F407 CFGR[9:8] 为保留位，[31:30] 是 MCO2 时钟源；不要写入虚构 MCO1EN。MCO2 位变更本身不代表 PC9 已输出时钟，是否驱动仍取决于 PC9 的 GPIO 复用选择。停止 XCLK 只将 PA8 改成模拟模式。

## 编辑 GBK 源码的方法

`Lib/`、`MY/` 源码是 GBK，普通读写工具会破坏编码。用现成脚本：

```
python scripts\gbk.py read  Lib/cam/Include/ov7670.h -o out.txt   # 取出为 UTF-8
python scripts\gbk.py write out.txt Lib/cam/Include/ov7670.h      # 写回 GBK+CRLF
python scripts\gbk.py sub   Lib/cam/Include/ov7670.h "旧" "新"     # 原地精确替换
```

## 版本控制（Gitee）

- 2026-09-15 初始化 git（分支 `main`），远端为**私有**仓库
  `git@gitee.com:zhang-jinge11/stm32f407-camera-driver.git`（SSH，remote 名 `origin`）。
- 首个版本提交 `e0a06e7` 标题 **"摄像头驱动30帧成功"**，附注标签 `camera-30fps-ok`，
  并在 Gitee 建了同名 Release：`https://gitee.com/zhang-jinge11/stm32f407-camera-driver/releases/tag/camera-30fps-ok`。
- `.gitignore` 排除 Keil 编译中间产物（`*.o/*.crf/*.axf/*.map/*.htm/Listings/*.uvoptx/*.uvguix.*`）
  与过程目录里的大体积产物（`*.exe`）；**白名单保留**两份交付固件
  `Project/Objects/STM32F407_gray8_30fps.hex`（已验收）与 `STM32F407_fullview_gray8.hex`（回退用）。
- 推送方式：`git push origin main`、`git push origin camera-30fps-ok`。仓库是私有的，
  未授权匿名访问；SSH key 为 `~/.ssh/id_ed25519`（账号 `zhang-jinge11`）。
- 发版脚本：`python scripts/gitee_release_upload.py <release_id> <token> <hex...>`
  把固件作为附件挂到指定 Release（本轮已挂 `STM32F407_gray8_30fps.hex`，
  下载地址 `.../releases/download/camera-30fps-ok/STM32F407_gray8_30fps.hex`）。
- 仓库建仓用的私人令牌属敏感凭据，**不写入任何项目文件**；泄露或过期后到
  `https://gitee.com/profile/personal_access_tokens` 撤销重发。
- 30FPS基线相关文件见 `docs/archive/tasks/OV7670摄像头驱动.md`。当前50FPS实验状态与默认档位见 `tasks/OV7670-50FPS实验.md`，尚未实板验收；原30FPS固件和标签保持。


## 摄像头真正稳定版（2026-09-24）

- 用户确认当前 30 FPS 启动恢复版可用并指定为真正稳定版；Gitee main 提交 `cac7107`，替代 `464f28f`。
- 默认 30 FPS、COM2 1×、DCMI 下降沿；启动 10 帧稳定期后检查 4 帧，异常最多重新初始化 3 次。
- 已记录实板：3 次重试后检查通过，1490 帧 / 49.653861 秒 ≈30.01 FPS，8 张图像无旧周期花纹，采集与串口校验错误为 0。具体重复上电次数未记录。
- 已板测 HEX：`Project/Objects/STM32F407_camera_30fps_boot_recovery.hex`；SHA-256 `79714c6deadaab7a4b452cb96e61b9f53b82062baffdaac7f0b6e5317627e2b3`。
- 本地使用 Lib/ 布局，Gitee 摄像头专用发布沿用 Drive/ 布局。发布说明见 `docs/records/摄像头真正稳定版_20260924.md`。


## 灰度赛道边线应用接口（2026-10-04）

- `Code/track_app.c`覆盖`Camera_ProcessFrame`和`Camera_DisplayProcessedFrame`两个弱回调；只在有效实时帧同步处理，LCD刷新使用同一帧边线结果。
- `Code/track_edges.c/.h`独立整数差分/逐行跟踪，参数在`Code/track_params.h`。白色路面、蓝色背景假设；坐标按应用Gray8。2026-10-06当前正常梯度48、内部差10，丢线侧输出图像最外端0/width-1；逐行left_found/right_found区分实测与兜底，兜底不参与预测/有效计数；-1表示无效或未处理行。27项边线/LCD回归、Keil全量构建通过，真实效果未板测，见`docs/records/边线连续性与弱边界恢复_20261006.md`。
- 同日连续性修复更新当前参数为梯度48（保留用户修改）/内部差10；已知边线附近允许24/6低阈值续接，短丢线最多4行保留真实搜索参考。失效预测可释放距离/宽度约束并经相邻行确认重搜，兜底坐标不参与参考。27项边线/LCD回归和Keil构建通过，固件`STM32F407_track_recovery.hex`，实际效果未板测，见`docs/records/边线连续性与弱边界恢复_20261006.md`；72/20已被替代。
- 随后针对主要单侧消失反馈，局部校验改用边界两侧3点中值，左右独立保留有效边线；单侧可在画面中心为白路面且相邻行确认时独立起搜。最近真实双边宽度可辅助丢失侧搜索16行，找到实际灰度边缘才标记有效。32项回归及Keil构建通过，当前固件`STM32F407_track_independent.hex`，无实拍/板测证据，见`docs/records/单边独立恢复与局部亮度校验_20261006.md`。
- 用户反馈独立单边版改善并提供横线异常照片，要求解决真实边界检测；LCD断线尝试已撤回，连线驱动恢复原样。当前`TRACK_VERTICAL_MEDIAN_ROWS=5`在检测中使用上下5行灰度中值，增加320字节行缓冲，不改显示/原图、不插值坐标。35项回归、C中值及Keil构建通过，当前固件`STM32F407_track_multiline.hex`，本版未板测；原始照片不等同于原Gray8帧，原因未最终确定。见`docs/records/短横带灰度证据修复_20261006.md`。
- `LCD_DisplayGray8Edges`在SPI发送时叠加左红右绿，不改原数组，诊断灰度抓图仍保持原图。软件回归及Keil重建通过，实际赛道和帧率未板测。详见`docs/records/灰度边线叠加_20261004.md`。


## 整图校正存储与坐标接口（2026-10-06）

- 用户报告上电巡线转一下就停，要求取消保护：当前LINE_FOLLOW_FRAME_STOP_ENABLE=0、LINE_FOLLOW_TIMING_STOP_ENABLE=0，关闭巡线图像无效/超时和控制调度超时停车。无效/缺失图像保持最后双轮目标，有效图像恢复后继续PD；首帧启动条件、轮速/PWM限幅及数值故障停止保留，原速度/电压实验时序检查不变。实际停止原因尚无停止码证据；软件双配置回归和Keil构建通过，本版未烧录。当前固件STM32F407_line_follow_no_stop.hex，见docs/records/巡线取消图像与调度停车_20261006.md。

- 巡线启动策略随后按用户要求改为自动：line_follow_params.h默认LINE_FOLLOW_AUTO_START=1，摄像头就绪及首张有效帧后直接启动，无需串口；巡线跳过遥测队列与UART接收错误停车条件，屏幕仍显示。首次启动只执行一次，stop或控制故障结束后不自行重新启动。当前固件STM32F407_line_follow_autostart.hex，软件/Keil验证通过，未板测；此前串口启动和巡线三列遥测描述已被本变更替代。见docs/records/巡线上电自动启动_20261006.md。

- 用户新增巡线PD外环：Code/line_follow.c/.h以完整累加ERR（含兜底）和实际帧间隔产生左减右差速rpm，左右目标为基础速度±差速/2；参数集中在line_follow_params.h。follow选择、run启动、stop制动，巡线时摄像头继续采集/显示，250ms失帧或无效中点结束运行；原同速/电压测试模式保留。已接入原5ms轮速控制任务，软件回归与Keil构建通过，参数未实车整定、本轮未烧录。见tasks/巡线PD差速控制.md及docs/records/巡线PD差速控制_20261006.md。

- 用户要求新增黄色中线与屏幕MID/ERR，丢线边缘兜底也参与中点计算，计算区域含兜底时标记EST；期望中线不绘制。默认误差为y=88～92中点平均减x=80，右正左负，半像素单位。`Code/track_center.c/.h`负责计算，`track_center_display.c/.h`使用既有LCD API显示；原Gray8与边线检测不改。软件回归及Keil构建通过，本轮未烧录。活动任务`tasks/赛道中线与屏幕误差.md`，详见`docs/records/赛道中线与屏幕误差_20261006.md`。
- 同日用户改为全行累加：上述88～92行平均误差已被替代，当前ERR为所有行`(left+right)/2-width/2-offset`的有符号和，不除行数；MID为全行平均位置，任意参与行含兜底时标记EST。旧TRACK_ERROR_ROW/RADIUS已移除，当前固件STM32F407_track_center_sum.hex。实际C计算/LCD及校正应用回归、Keil全量构建通过，未烧录；见`docs/records/中线误差全行累加_20261006.md`。

- `Code/track_app.c`支持Flash映射表->CCM校正Gray8->同图边线提取和LCD叠加；`camera_frame_buffer`及串口原图仍为采集灰度，不被重映射覆盖。
- 校正图19200字节由ARMCC固定在CCM 0x10000000，CPU访问，DMA双缓冲保留在普通SRAM。CCM区不依赖初值，重映射每帧完整覆盖。实际MAP布局已核对。
- 标定输入为应用Gray8（当前OV5640、160×120、已旋转180度）；表含尺寸及旋转元信息，未标定或不匹配时回退原图。`Camera_IsUndistorted()`可读当前帧状态。
- 用户改为手动调参：`Code/undistort_params.h`默认模式1，K1=-0.15、K2=0、ZOOM=1，均为试调值；模式0原图、模式2真实标定表。真实标定表仍为空，镜头效果未板测，不能宣称已消除真实畸变。活动任务`tasks/摄像头整图去畸变.md`。
- 手动表38400字节固定在CCM `0x10004B00`，与校正图共57600字节；启用CCM后初始化完整生成，同尺寸每帧整数查表。实际Keil全量构建和MAP边界验证通过，DMA仍在普通SRAM。详见`docs/records/摄像头手动畸变矫正_20261006.md`。


## 大津法二值巡线与图像DMA优化（2026-10-07）

- 用户要求用大津法并显示二值图，随后明确取消图像滤波、优化3～10FPS。当前`TRACK_BINARY_FILTER_PIXELS=1`，原5行中值及弱梯度续接已被替代。大津法使用全校正Gray8的256级直方图、跳过空直方图区间、单精度方差比较；Keil反汇编确认VMUL.F32/VDIV.F32。全高119～0找白色连通段首/末白像素，缺侧兜底0/159；全行ERR、EST、黄色中线及现有自动PD启动保持。
- 生产采集源码实际为`CAM_ENABLE_STREAM=0`，Ahead双原始DMA缓冲交替，DMA2 Stream1；前台改为零等待轮询，整帧超时及帧长/FIFO等完整性检查保留。连续模式为已有对照选项，并非当前生产默认。
- 二值图及红/绿/黄三条线合并为一次LCD窗口流；SPI3 TX用DMA1 Stream5 Channel0，普通SRAM的960字节双行缓冲，CPU准备下一行和DMA发送上一行重叠。中线不再逐点设置LCD窗口，CCM校正图由CPU读出构建行后再发DMA。原始数据与串口抓图不变。
- 图像预览上限30FPS、文字5Hz；屏幕CAP/D是成功交付/实际显示速率，P/L是完整处理/刷屏耗时。处理每张成功帧，保留现有自动启动和用户关闭的巡线图像/调度停车条件。当前用户参数base300、Kp0.05、Kd0.001、最大差速400、单轮上限500，未替用户改动。
- Keil全量构建0错误0警告，Code37716/RO13468/RW1500/ZI172540；普通SRAM116440/131072、CCM57600/65536。新固件STM32F407_track_otsu_dma.hex，主机DMA像素/异常恢复、采集所有权/轮询与PD回归通过；尚未烧录，不能据此声称实际帧率已达目标。详见docs/records/大津法与图像DMA优化_20261007.md。


## LCD DMA图像缺行修复（2026-10-07）

- 用户反馈上述DMA优化版图像只显示顶部几条横线。源码确认旧LCD_BinaryDmaWait把FEIF一律判错、错误后直接结束整帧，并忽略最后一行等待结果；缺少完整图重画。实际板端DMA标志未读取，不把FEIF当作已证实现场原因。
- 当前请求先关闭、清标志并设置行地址/长度，再使能DMA后开启SPI请求；采用FIFO半满。仅在活跃流发生FEIF时清除记录后继续等待；TE/DME、停止且未完成的FIFO事件、不完整TC超时走失败处理。传输结束先TXE再BSY，恢复8位SPI。
- 失败后重新设置完整窗口，用CPU重画同一二值帧和全部三线，本次上电后续保持CPU流送；不重复故障重试，不保留半张图。性能行末D/C标识路径，诊断API可读取硬错误数、最后状态和回退状态。无滤波、全行误差与PD参数未动。
- 修复版STM32F407_track_otsu_dma_fix.hex，实际C故障/瞬态FEIF/不完整TC/裁剪/三线同帧回归通过；Keil全量0错误0警告，Code38076/RO13468/RW1512/ZI172536，普通SRAM116448/131072，CCM57600。尚未烧录修复版，见docs/records/LCD_DMA缺行修复_20261007.md。


## PB10按键启停与运行停刷（2026-10-07）

- 用户确认PB10按下为0；当前MY/main.c配置GPIOB10输入上拉，SysTick以1ms采样，Code/motor_test.c对按下/释放均做20ms消抖，稳定按下仅生成一次前台事件。
- 用户最新要求替代上电自动启动：LINE_FOLLOW_AUTO_START默认0，上电停车；PB10按一下请求巡线启动，再按一下停车。尚未就绪/没有新鲜有效帧时启动请求等待，下一次按下可取消。物理启停不等待UART或遥测排队。
- MotorTest_IsRunning提供实际运行状态；主循环仅暂停LCD刷新，保留最后画面，采集、校正、大津法、全行中线误差与PD/轮速闭环继续；停车恢复二值图及状态文字。Camera_ReportPerformance仍只更新统计，不直接刷屏。
- 本轮只修改AUTO_START默认值，用户现有base400rpm、Kp0.06、Kd0.001等控制参数保持，图像/调度停车开关仍0。Keil全量0错误0警告，Code38328/RO13468/RW1520/ZI172536；固件STM32F407_pb10_toggle.hex，未烧录。见docs/records/PB10按键启停与运行停刷_20261007.md。


## OV7670 灰度循迹显示（2026-10-27）

> **2026-10-29 当前源码更新**：默认摄像头为 OV5640。`MY/main.c` 只做延时、LCD、按键初始化，然后调用 `CameraApp_Init()` 和循环调用 `CameraApp_Poll()`。`Code/camera_app.c` 管理摄像头初始化/启动自检、非阻塞采集、完成标志消费、图像处理/显示与曝光按键；只有完整校验并完成灰度转换的帧才发布，DMA 不直接写应用灰度数组。采集完成标志在前台置位，算法和显示也只在前台运行。DCMI/DMA、USART1、USART3 的外设中断由所属驱动持有；`MY/stm32f4xx_it.c` 的 SysTick 只递减延时。`Delay_us_Init()` 是 DWT 计数器的唯一初始化入口，重复调用不清零正在运行的计数器。电机控制代码保留但不调度，PB10 当前作为曝光减小键。中心 3/4 软件裁剪与去畸变状态见 `Code/image.c`；去畸变参数 K1=-0.30 等是旧 OV5640 试调值，不是标定结果。流程与调用约定见 `Code/README.md` 和 `docs/records/旧工程调用流程与当前工程整理_20261029.md`。以下为10月27日历史基线。

- 用户改用 **OV7670** 摄像头（原 OV5640），要求利用该摄像头循迹，屏幕只显示**实拍灰度图 + 中线 + 左右边线**，
  并关闭控制中断（控制代码保留）。
- `Lib/cam/Include/cam_select.h` 的 `CAM_SENSOR` 改为 `CAM_SENSOR_OV7670`：30FPS、固定曝光（行数在
  `ov7670.h` 的 `OV7670_EXP_LINES_DEF`，30FPS 档驱动限幅 508 行）、YUV422→Gray8、连续双缓冲。
- 倒装方向：`ov7670.h` 新增 `OV7670_GRAY_ROTATE_180`（默认 1），在 `ov7670.c` 两条 Gray8 转换路径里做
  整帧 180° 旋转（`dest[i]=src[pixels-1-i]`）；屏幕若上下颠倒改成 0 重编译即可。
- 取图改阻塞 `CAM_CaptureFrame()`（OV7670 无 ahead 接口），主循环 = 取帧 → 识别 → 刷屏；
  `main.c` 不再用 33ms 诊断曝光覆盖 OV7670 的固定曝光。
- 显示：新增 `LCD_DisplayGray8Lines()`（灰度 LUT + 三线，LCD 行 DMA 双缓冲，失败整帧 CPU 回退）；
  `Code/image.c` 显示由「二值图+三线」改为「灰度图+三线」，二值化只在识别内部用；屏幕不再有文字。
- 去畸变默认改 `CAMERA_UNDISTORT_OFF`：原 K1=-0.30 是按 OV5640 镜头试调，OV7670 不适用。
- 控制中断仍为关闭状态：SysTick 只有 `TimingDelay_Decrement()`，不调用 `MotorCtrl_*`、不初始化电机/PWM；
  `motor_ctrl.*` 仍在工程里编译但不调度，`image.c` 仍发布 `MotorCtrl_UpdateVision`。
- Keil 全量构建 0 错 0 警：`Code=18358 RO-data=7346 RW-data=324 ZI-data=126996`；
  链接区域 `RW_IRAM1` 127320/131072（余 3752 字节；栈 4KB、堆 512B 已含在 ZI 内），去畸变关闭后 CCM 未使用，ROM 约 25.7KB。
  固件 `Project/Objects/STM32F407_ov7670_gray_track.hex`，**未上板**。
  详见 `docs/records/OV7670灰度循迹显示_20261027.md`。
## 直角特征点连线与三色标注（2026-10-30）

- 当前 `Code/image.c` 的直角中线改为参考旧工程 `project/iar/project_config/ostu.c` 的 `connect_line()` DDA：从有效图像底部中心 `(80,119)` 连到 `(0,left_y)` / `(159,right_y)`；替代固定 x=32/128。普通扫线、引导线确认、直角触发条件及加权误差保持当前版本，并非整套 IAR 算法重移植。
- 图像显示使用 `LCD_DisplayGray8Lines()` 在处理后灰度图上叠加左黄（RGB565 0xFFE0）、右绿（0x07E0）、中红（0xF800）。边线丢失行不画，普通中线显示5..100行，直角修正连线显示到119行；中线绘制优先级最高。电机仍不调度。
- 旧工程目录有两份不同的 `ostu.c`：现有基础循迹源于 `project/code/ostu.c` 的188x120版本；IAR `.ewp` 实际引用 `project/iar/project_config/ostu.c` 的160x100版本。此次仅借用后者的直角中线连接方式。
- 实际 C 主机验证及 Keil 全量构建通过（0错误0警告）。固件 `Project/Objects/STM32F407_corner_lines.hex`，未烧录；记录见 `docs/records/直角连线与三色标注_20261030.md`。
