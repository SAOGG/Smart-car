#ifndef CAR_CONFIG_H
#define CAR_CONFIG_H

/* 低速联调初值。轮径、轮距和每圈计数由实车标定。 */
#define CAR_DT                 0.005f /* s，固定与 TIM7 的 5 ms 同步；单改会造成测速和积分比例错误。 */
#define CAR_WHEEL_DIAMETER_M    0.040f /* m，填实测正值；越大，按同样脉冲估算的速度和里程越大。 */
#define CAR_WHEEL_BASE_M        0.100f /* m，填两轮接地中心的实测间距；越大，相同转向指令的差速越大。 */
#define CAR_COUNTS_PER_REV      280.0f /* 计数/轮圈，填实测正值；越大，同样脉冲算出的速度和里程越小。 */
/* 速度用米每秒，加减速用米每二次方秒，占空比用 0～1 的比例。 */
/* 以下建议值仅用于低速试调，须按实车结果调整。 */
/* ===== 激进试跑参数（先确认能跑起来；稳了再往回收） ===== */
#define CAR_SPEED_STRAIGHT      0.18f /* m/s，原 0.12；试跑加速。 */
#define CAR_SPEED_CORNER        0.12f /* m/s，原 0.08。 */
#define CAR_SPEED_CROSS         0.12f /* m/s，原 0.08。 */
#define CAR_SPEED_MAX           0.32f /* m/s，原 0.25。 */
#define CAR_ACCEL_MPS2          0.60f /* m/s²，原 0.30，起步更快。 */
#define CAR_DECEL_MPS2          1.00f /* m/s²，原 0.80。 */
#define CAR_DUTY_MAX            0.55f /* 0～1，原 0.35；驱动更有力。 */
#define CAR_PI_KP               1.3f /* 原 1.0。 */
#define CAR_PI_KI               2.5f /* 原 2.0。 */
#define CAR_STEER_KP            3.8f /* 原 3.0，纠偏更猛。 */
#define CAR_STEER_KD            0.10f /* 原 0.08。 */
#define CAR_HEADING_KP          1.8f /* 原 1.5。 */
#define CAR_OMEGA_MAX           3.0f /* rad/s，原 2.0。 */
/* 帧龄从取图时戳算起；丢线时限从上一帧有效识别的时戳算起。 */
#define CAR_FRAME_WARN_MS       100U  /* ms，原 70；容忍帧略旧，不停降速。 */
#define CAR_FRAME_STOP_MS       180U  /* ms，原 120；掉帧不易误停。 */
#define CAR_LOST_STOP_MS        250U  /* ms，原 100；丢线给更久恢复时间。 */
#define CAR_CROSS_MAX_MS        1800U /* ms，先保留 1800；越大允许通过更久，和里程限值任一超限即停车。 */
#define CAR_CROSS_MAX_M         0.25f /* m，先保留 0.25；越大允许在十字模式下走更远，按实际路口标定。 */
#define CAR_CROSS_COOLDOWN_M    0.08f /* m，先保留 0.08；越大越能防同一路口重复触发，也可能漏掉紧邻的路口。 */
#define CAR_MIN_CONFIDENCE      0.20f /* 0～1，原 0.35；激进放宽，便于起步。 */
#define CAR_CROSS_EXIT_ERROR    0.20f /* 归一化横偏，建议 0.15～0.25（约 12～20 px）；越大越容易接受偏离的出口。 */
#define CAR_CROSS_ENTRY_FWD_M   0.015f /* m，先保留 0.015；越大越晚开始确认出口。 */
#define CAR_CROSS_LOST_MS       250U  /* ms，先保留 250；越大越能容忍十字遮挡，但无有效线时走得更久。 */
#define CAR_STALL_MIN_DUTY      0.12f /* 0～1，先保留 0.12，须低于有效驱动限幅；越大越不容易开始累计无反馈时间。 */
#define CAR_STALL_MIN_SPEED     0.04f /* m/s，原 0.06；更容易进入无反馈检测，但有 1.5s 宽限。 */
#define CAR_STALL_TIMEOUT_MS    1500U /* ms，原 500；先让车动起来，别被编码器无反馈立刻停掉。 */
#define CAR_GYRO_MAX_AGE_MS     80U   /* ms，先保留 80；越大越晚回退到视觉，但可能使用偏旧的陀螺读数。 */
#define CAR_GYRO_CROSS_KP       3.0f  /* s⁻¹，启用后初试 1.0～3.0；越大航向纠正越强，过高易摆动。 */
#define CAR_CORNER_OMEGA        3.0f  /* rad/s，原 2.0。 */
#endif
