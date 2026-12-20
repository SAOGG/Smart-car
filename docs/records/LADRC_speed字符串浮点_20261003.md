# speed字符串解析浮点数（2026-10-03）

用户要求用字符串读取浮点速度。UART原来就按字节拼接整行命令；本次将speed=<rpm>后的整段数字字符串使用strtof解析，结束指针确认没有尾部垃圾，并拒绝NaN/Inf。支持带符号小数及标准浮点指数写法，例如speed=500.25、speed=-200.125、speed=1.25e2；不再受原ParseFixed最多两位小数的限制。

Code/motor_test.c中的左右目标从int32的rpm100改为volatile float，启动和运行中直接将float传给SpeedCtrl_SetTarget，不经过乘100/整数截断/再除100。每个采样记录也保存当时float目标。

空闲ACK/status以及三列数据的目标字段采用%.9g浮点格式，支持float的有效精度而不回转成int32。测得速度仍使用原编码器rpm100数据，三列逗号+LF结构和20ms发送频率保持。voltage、bus与time沿用原单位定点解析。

默认两轮速度0，可直接run；二阶LADRC、wc=40/wo=100、5ms控制、20ms滑动测速、满幅PWM及持续运行保持。

实际Keil完整重建0错误0警告，Code=31964、RO=9556、RW=1420、ZI=111468；链接映射确认Command调用ARM strtof，且浮点输出_fp_digits已链接。源码/链接检查不等于串口实板测试，未烧写或板测，也未生成主机EXE。

备份与日志agent/speed_float_20261003。交付Project/Objects/STM32F407_speed_float.hex，并更新ladrc通用别名。命令仍需回车/换行终止；run后speed=500.25实时改目标，stop停止。
