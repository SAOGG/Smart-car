# speed等号命令（2026-10-03）

按用户要求将串口目标速度命令从speed 500改为speed=500，空闲设置及运行中改目标使用相同格式。支持合法带符号小数，例如speed=-200、speed=500.25。每条命令仍需回车或换行；run与stop不变。旧空格格式不再识别。

修改Code/motor_test.c中的命令识别，复用原ParseFixed定点数字校验、双轮共同目标更新及IRQ保护；help与错误提示同步为speed=<rpm>。控制参数、二阶LADRC、满幅PWM、连续运行及三列LF波形不变。

实际Keil完整重建0错误0警告，已核对新识别条件、定点数字解析和HEX时间。未烧写/板测，未生成主机EXE。交付Project/Objects/STM32F407_speed_equals.hex，同时更新通用ladrc别名。

修改前源码与固件备份agent/speed_equals_20261003；构建日志在同目录。操作：speed=500、run；运行中speed=300更改目标，stop停止。
