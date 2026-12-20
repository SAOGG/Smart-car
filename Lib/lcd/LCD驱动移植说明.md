# 1.54 寸 240×240 ST7789 SPI 液晶屏驱动移植说明

参考例程：`F407VET6\【1】参考例程\标准库\彩色液晶屏驱动-基于1.54寸240x240分辨率`
移植目标：本工程 `Drive` 文件夹（StdPeriph 标准库 / Keil MDK / microlib）

## 一、新增的文件

| 位置 | 文件 | 说明 |
|------|------|------|
| `Drive\Include` | `lcd_spi_154.h` `lcd_fonts.h` `lcd_image.h` | 驱动头文件 |
| `Drive\Source`  | `lcd_spi_154.c` `lcd_fonts.c` `lcd_image.c` | 驱动源文件（字模、图片数据） |
| `MY`            | `LCD_Test.c` `LCD_Test.h` | 测试程序，验证通过后可删除 |

Keil 工程（`Project\STM32F407.uvprojx`）已做两处改动：
1. `Drive` 组加入上面 6 个文件；
2. `STM32` 组加入 `stm32f4xx_spi.c`（SPI 库，必须加，否则链接报错）。

## 二、接线（与核心板网络名一致，未改动任何引脚）

| 屏幕 | STM32 | 备注 |
|------|-------|------|
| SCK  | PB3   | SPI3_SCK，复用功能 AF6 |
| SDA  | PB5   | SPI3_MOSI，复用功能 AF6 |
| CS   | PA15  | 普通 GPIO 输出 |
| DC   | PD13  | 普通 GPIO 输出 |
| BLK  | PD12  | 高电平点亮 |
| RES  | —     | 模块自带复位电路，驱动不控制（板上 LCD_RST_PC2 网络未使用） |

- SPI3 挂在 APB1（42MHz），2 分频 → **21MHz**，与原例程一致。
- PB3/PA15 复位后是 JTAG 引脚，被本驱动占用后只能用 **SWD** 调试（本工程本来就用 SWD，无影响）。
- 与 LED（PC0）、PWM（PC6）无引脚冲突。

## 三、调用顺序（重要）

```c
Delay_Init();        // 必须先初始化 SysTick 毫秒延时
Delay_us_Init();
LED_Init();
SPI_LCD_Init();      // 屏幕初始化，内部用 Delay_ms() 做 5ms / 120ms 复位延时
LCD_xxx(...);        // 之后才能显示
```

驱动把原例程里"空循环凑时间"的 `LCD_Delay()` 换成了工程统一的 `Delay_ms()`：
原例程的 `LCD_Delay(120)` 实际只有约 18ms，达不到 ST7789 要求的 120ms 复位时间；
**如果没先执行 `Delay_Init()` 就调用 `SPI_LCD_Init()`，程序会卡死在 `Delay_ms()` 的 while 循环里（无任何输出）。**

## 四、显示中文的注意事项（重要）

`LCD_DisplayChinese()` 是把字符串的 GBK 双字节编码和字模表里的索引**逐字节比较**，所以：

1. **含中文的 .c/.h 文件必须保存成 GBK / ANSI(936) 编码**，用 UTF-8 保存会导致中文完全不显示；
2. 只能显示字模表里已有的汉字（见 `lcd_fonts.c`）：
   - `CH_Font12/16/20/24/32` 目前都只有 5 个预置汉字（鹿、小、班、科、技，实际字模数组为 `Chinese_1212/1616/2020/2424/3232`，第一维大小 5）；
   要显示别的汉字，需要自己往 `lcd_fonts.c` 的字模表里加。
3. **显示中文前必须先 `LCD_SetTextFont(&CH_Font24)`**：`SPI_LCD_Init()` 只默认设置了 ASCII 字体，
   没设置中文字体就调用 `LCD_DisplayText()` 显示中文，`LCD_CHFonts` 是空指针，会直接硬件异常。

## 五、移植时修正的两处原例程缺陷

代码里都用中文注释 `移植修正：...` 标注了，原例程的其它逻辑未改动。

1. **`LCD_DrawImage()` 缓冲区溢出**（`lcd_spi_154.c`）
   原来按 `height` 计算缓冲区行数：`Buff_Height = 1024 / height`，一次写入 `width*Buff_Height` 个元素。
   只要图片**宽大于高**就会写穿 `LCD_Buff[1024]`（例：100×50 → 20×100 = 2000 个元素）。
   现改为按 `width` 计算，并增加 `width/height == 0` 的保护。

2. **`LCD_DisplayChinese()` 未找到汉字时的越界访问**（`lcd_spi_154.c`）
   原来字模表里没有该汉字时，`addr` 未赋值就用来取字模（地址随机，可能硬件异常），且比较循环会多读一行字模表。
   现改为：找不到直接返回（该字位置留空），并修正越界判断。

这两处测试程序都用不到，但显示任意中文/任意尺寸图片时会踩到。

## 六、验证情况

Keil 全编译（Rebuild）：**0 Error(s), 0 Warning(s)**
`Code=11298  RO-data=30738  RW-data=156  ZI-data=3092`
≈ Flash 42KB / 512KB，RAM 3.2KB / 128KB，余量充足。

`main()` 目前只做最小验证：黑底白字，在屏幕中央显示 **hello**（32×16 ASCII 字体，坐标 80,104）。
想跑完整测试：把 `main.c` 第 47 行的 `//	LCD_Test_Run();` 取消注释即可，它会循环播放 7 组测试：
刷屏（8 种背景色）→ 字符（ASCII 5 种字号 + 中文 5 种字号）→ 整数/小数/补空格/补 0 →
颜色（RGB 渐变条 + 深浅色块）→ 图形（直线/矩形/圆/椭圆）→ 图片（4 张 83×83）→ 四个显示方向。

> 说明：不调用 `LCD_Test_Run()` 时，链接器会自动删掉没用到的字模表和图片（Flash 只占约 13.6KB）；
> 取消注释后会回到约 42KB，这是链接器的正常行为，不是报错。

## 七、验证完想删掉测试程序

删除 `MY\LCD_Test.c`、`MY\LCD_Test.h`，再去掉 `main.c` 里的
`#include "LCD_Test.h"` 和 `LCD_Test_Run();` 两行即可，驱动本身不受影响。
原来的 LED 呼吸灯三种模式（`Breath_LED_GPIOmode/PWMmode/TimerMode`）都还在，取消注释即可恢复。

## 八、顺带发现（与本次移植无关的工程遗留问题）

- **下载算法不对**：`Project\STM32F407.uvoptx` 里 ST-Link 的 Flash 算法是 `STM32F4xx_1024.FLM`（1MB 版），
  而芯片是 512KB 的 STM32F407VET6。如果下载报错，去
  `Options for Target → Debug → Settings → Flash Download` 换成 `STM32F4xx_512.FLM`。
- **输出文件名**是 `STM32F429.axf`（工程从 F429 例程复制而来），不影响运行，可在 Target → Output 里改名。
- **`Drive\Include\GPIO.h`** 里 `LED_ON/LED_OFF/LED_Toggle` 用了未定义的 `LED1_PORT/LED1_PIN`，
  目前没人用所以能编译，一旦使用就会报错。
