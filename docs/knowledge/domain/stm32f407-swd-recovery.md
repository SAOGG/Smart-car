---
id: domain.stm32f407-swd-recovery
kind: domain
description: ST-Link 报 No target connected 时的分层判定顺序、三种恢复手段（BOOT0+串口下载等）与防锁死清单
read_when:
  - Keil 下载或调试报 No target connected、No Cortex-M device found
  - ST-Link 连不上 STM32F407，怀疑芯片被锁死
  - 需要恢复本板的烧写通道，或要给串口下载做准备
status: active
last_verified: 2026-09-15
sources:
  - Project/STM32F407.uvoptx
  - Project/STM32F407.uvprojx
  - MY/stm32f4xx_it.c
  - Lib/system/Source/clock.c
  - Lib/system/Include/clock.h
  - Lib/cam/Include/dcmi.h
  - Lib/lcd/Include/lcd_spi_154.h
  - Lib/cam/Source/dcmi.c
  - https://www.alldatasheet.com/html-pdf/698371/STMICROELECTRONICS/AN2606/105240/54/AN2606.html
---

# STM32F407 的 SWD 连不上（No target connected）判定与恢复

## 这条报错的确切含义

Keil 弹 `Debugger - Cortex-M Error: No target connected` 表示：
**ST-Link 已被电脑识别，但 SWD 读不到芯片的 Debug Port（DP）**。

对比记忆：报 `No ST-LINK detected` 才是电脑/驱动/线缆侧的问题。

所以 `No target connected` 一定是「ST-Link ↔ PA13/PA14 这条链路」或「芯片当前状态」的问题，
**不是应用代码的逻辑问题**——判据见下一节。

## 先排除这些「看起来像但不是」的原因

| 情况 | 是否会导致 No target connected |
|---|---|
| 程序跑飞进 HardFault/MemManage/BusFault 的 `while(1)` 死循环 | **不会**。SWD 仍能连接并 halt 内核 |
| 程序开了 IWDG 且反复复位 | 会显著增加连接难度，但不是首因 |
| 程序把 PA13/PA14 复用成别的功能 | **会**，这是真正的"软锁死" |
| 程序进 STOP/STANDBY 且未开 DBGMCU 冻结 | **会** |
| 设了 RDP Level 2 | **会，且不可逆**（调试口永久失效） |
| STM32F407 存在"关掉 SWD"的选项字节 | **不存在**。F407 没有这类选项字节 |

2026-09-15 已逐个核对本工程 `MY/` 与 `Lib/` 下全部源码：**没有任何一处操作 PA13/PA14**，
也没有 `SWJ_Disable`、`GPIO_Remap`、`PWR_EnterSTOPMode`、`PWR_EnterSTANDBYMode`、`IWDG`。
因此本板出现该报错时，**优先怀疑硬件链路与供电，不要先去改代码**。

## 本工程引脚占用（冲突排查用）

- LCD：PB3(SCK)、PB5(SDA)、PA15(CS)、PD12(背光)、PD13(DC)
- OV7670/DCMI：PA4(HREF)、PA6(PCLK)、PA8(XCLK/MCO1)、PC6~PC9(D0~D3)、PB6(D5)、
  PB7(VSYNC)、PD2(RST)、PD3(SIO_C)、PD6(SIO_D)、PE0(PWDN)、PE4(D4)、PE5(D6)、PE6(D7)
- LED：PC0

**关键推论**：**PA15 与 PB3 是 JTAG 的 JTDI/JTDO**，被 LCD 当普通 IO 占用后，
**JTAG 链在运行态必然是断的**。所以 Keil 的 Debug 端口**必须**是 `SW`，绝不能是 `JTAG`
——否则会正好报 `No target connected`。

## 分层判定顺序

1. 看错误类型：`No ST-LINK detected` → 电脑侧；`No target connected` → 目标板侧。
2. **彻底断电重来**：拔 ST-Link USB、板子断电 10 秒，换一个 USB 口重插。
   克隆版 ST-Link 固件卡死、上次下载把 NRST 留在拉低状态，都会正好报这个错。
3. **只留 SWD 四根线**：拔掉摄像头与屏的全部杜邦线，只留 SWDIO/SWCLK/GND(+3.3V)。
   能连上 → 负载或接线问题。
4. **绕过用户程序**：按住 NRST 点下载；或 BOOT0=1 后上电再连。
   能连上 → 芯片与接线都好，问题只出在"程序运行中"这个窗口。
5. **换线 + 量引脚**：万用表量 PA13/PA14 对 GND 的电阻，正常几十 kΩ 以上；
   几欧姆说明被短路或器件拉死。

## 恢复手段 A：BOOT0 + 串口下载（绕开 SWD，最可靠）

STM32F407 片内 ROM Bootloader 支持 USART1(PA9/PA10)、USART3(PB10/PB11)、CAN2、USB DFU。

前提与参数：

- **BOOT0 拉高**（BOOT1/PB2 = 0），**然后复位或重新上电**——顺序不能反，
  先上电再拨 BOOT0 无效
- 串口格式 **8 数据位 + 偶校验(Even) + 1 停止位**；115200 起步，连不上降 9600
- 本工程 **PA9/PA10 空闲**（未被任何驱动占用），UART1 可用
- Bootloader 只认 **USART1/USART3**；若板上串口排针引到 USART2 则永远连不上
- 串口模块必须是 **3.3V 电平**；板子已由 ST-Link 供电时，模块的 VCC 不要接

步骤：

1. BOOT0 = 1，断电重上电（或按复位）
2. STM32CubeProgrammer → 连接方式选 **UART**（不是 ST-LINK）→ Port 选 COMx
   → Baudrate 115200 → Parity **Even** → Connect
3. 连上后 `Target information` 显示 `Device ID: 0x413`
4. **Full chip erase**（⚠️ 会清掉板内现有程序）→ 烧 `Project/Objects/STM32F407.hex`
5. BOOT0 拨回 0，复位

2026-09-15 实测：连接成功、读回 Device ID `0x413`、全片擦除执行成功。
同一次 Log 里反复出现 `GETID command not acknowledged` /
`Timeout occurred while waiting for acknowledgement`——这是**链路不稳**的信号
（与 SWD 连不上同源），排查时不要忽略它。

## 恢复手段 B：Keil Connect under Reset

Options for Target (Alt+F7) → Debug → ST-Link Debugger → Settings：

- **Port = `SW`**
- **Reset = `Connect under Reset`**（硬件上 NRST 必须接到 ST-Link，否则此选项无效）
- **Max Clock ≤ 1 MHz**（长杜邦线 + 摄像头高速信号下，4 MHz 容易握手失败）

等效土办法：按住板上 NRST，点下载，看到开始擦除再松手。

## 恢复手段 C：STM32CubeProgrammer + ST-LINK

连接方式选 ST-LINK → Mode = **Under reset** → Reset mode = Hardware reset → 频率降到 1 MHz。

## 防锁死清单

代码层面：

- PA13/PA14 永远不要复用成别的功能
- 以后若用 STOP/STANDBY，进入前必须 `DBGMCU_Config(DBGMCU_STOP | DBGMCU_STANDBY, ENABLE)`
- 不要开 IWDG 却不喂狗
- **绝对不要设 RDP Level 2**（不可逆，永久废掉调试口）；CubeProgrammer 里的
  `Read Unprotect (MCU)` 也不要随手勾
- 在 `main()` 开头留一个上电调试安全窗口（先 `Delay_ms(1000)` 再初始化外设），
  万一某个外设初始化把总线或供电搞崩，还留有连接与擦除的机会

硬件与操作层面：

- **不要长期用 ST-Link 的 3.3V 带屏 + 摄像头**：ST-Link 只能给约 100mA，
  板子+背光+OV7670 容易超，压降是微秒级的、万用表看不出来。
  板子用自己的 USB/5V 供电，ST-Link 只接 GND + SWDIO + SWCLK
- 杜邦线插拔前先断电，避免带电插拔打到 SWD 排针或引入静电
- SWD 线用短的；改完接线先断电再连
- 备第二块 ST-Link，用于区分"板子坏"还是"仿真器坏"

Keil 与工程配置（本工程目标值）：

| 位置 | 设置 |
|---|---|
| Debug → Port | `SW` |
| Debug → Reset | `Connect under Reset` |
| Debug → Max Clock | ≤ 1 MHz |
| Flash Download → 算法 | `STM32F4xx_512.FLM`（VET6 是 512KB，不要用 1024 那个） |
| Flash Download → 日常 | 用 Erase Sectors，不勾 Erase Full Chip |

## 两个容易误判的读数

- 本板芯片是 **STM32F407VET6（512KB）**。CubeProgrammer 在 UART 模式下可能显示
  `Flash size: 1 MB - Default`，那是读不到容量寄存器时的兜底值，**不是实测值**。
- `Device ID 0x413` 覆盖 **F405/407/415/417 全系**，**不能**用它区分容量。
