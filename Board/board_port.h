#ifndef BOARD_PORT_H
#define BOARD_PORT_H
#include "car.h"
void Board_Init(void);
uint32_t Board_Millis(void);
void Board_SubmitVision(const VisionResult *result);
void Board_SubmitGyro(float rate_rad_s, uint32_t sample_ms);
int Board_Start(void);
void Board_Stop(void);
/* 架空电机自检：忽略视觉/状态机，两轮按给定占空比（限幅 ±0.30）同向转 duration_ms 毫秒后自动停。
   duty>0 为逻辑前进（内部已乘 BOARD_MOTOR1_SIGN / BOARD_MOTOR2_SIGN），用于验证电机接线与转向。 */
void Board_BenchSpin(float duty, uint32_t duration_ms);
/* 前台读取中断状态的快照，包含模式、故障、左右轮速和占空比。 */
typedef struct {
    CarMode mode;
    CarFault fault;
    float speed_l, speed_r, duty_l, duty_r;
} BoardStatus;
void Board_GetStatus(BoardStatus *status);
#endif
