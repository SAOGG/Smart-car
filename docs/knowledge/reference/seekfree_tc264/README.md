# 逐飞科技 TC264 开源库 — 编码规范参考（UTF-8 转码副本）

## 来源

- 仓库：**逐飞科技TC264开源库**（fork of `SeekFree/逐飞科技TC264开源库`）
- 克隆地址：https://gitee.com/northseawind/TC264_Library
- 版本：`doc/version.txt` = **V3.4.4**；分支 `master`；HEAD = `0b8a0f194f9c8741248119285ffe5025a5e8a5e8dc4a`
- 库路径：`Seekfree_TC264_Opensource_Library/Seekfree_TC264_Opensource_Library/libraries/`
- 官方上游：https://gitee.com/seekfree/TC264_Library

## 重要说明

1. 原始文件编码为 **GBK(936) + CRLF**（实测 114/114 文件）。本目录内文件已**转码为 UTF-8**，仅为便于阅读，
   **并非原始字节**。如需写出与逐飞一致的源文件，必须写回 **GBK(936) + CRLF**。
2. 本目录只是**参考副本**，不作为本项目编译输入；权威来源是上面的公开仓库。
3. 逐飞**官方文档**（非本目录）：
   - 开源库使用说明：https://gitee.com/seekfree/TC264_Library
   - 逐飞科技官方 Wiki / 公众号教程

## 文件清单与用途

| 文件 | 用途 |
|---|---|
| `zf_common/zf_common_typedef.h` | 类型别名、`ZF_*` 宏 |
| `zf_common/zf_common_headfile.h` | 总包含头，体现 `zf_common`/`zf_driver`/`zf_device` 分层 |
| `zf_common/zf_common_debug.h` | `zf_assert` / `zf_log` 与注释横幅范例 |
| `zf_driver/zf_driver_gpio.h` | 枚举命名（`gpio_pin_enum`）、宏函数注释范例 |
| `zf_driver/zf_driver_dma.h` | 精简 .h 范例 |
| `zf_driver/zf_driver_soft_iic.h/.c` | **SCCB 实现**（OV 摄像头寄存器读写）+ 结构体传参范例 |
| `zf_device/zf_device_ov7725.h/.c` | **摄像头器件层范例**（与 OV7670 最接近） |
| `zf_device/zf_device_mt9v03x.h` | 命令枚举 + 参数宏 + 全局变量声明范例 |
| `zf_device/zf_device_camera.h/.c` | 摄像头公共层；`.c` 中 `@return` 用法 |
| `zf_device/zf_device_type.h` | 设备类型枚举、回调函数指针 |
| `zf_device/zf_device_config.h` | 静态库（`.a`）对外接口声明的写法 |
| `zf_device/zf_device_icm20602.c` | 传感器 init 完整结构（返回值 + 超时 + 自检） |
| `doc/version.txt` | 版本号 |
