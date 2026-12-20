/* 主循环收串口命令、取图和找线；TIM7 中断独立更新两轮 PWM。 */
#include "delay.h"
#include "debug_uart.h"
#include "cam_select.h"
#include "ov5640.h"
#if CAM_SENSOR != CAM_SENSOR_OV5640
#error Select OV5640 for this target.
#endif
#include "board_port.h"
#include "board_config.h"
#include "bmi160.h"
#include "vision.h"
#include <stdio.h>
#if CAM_ENABLE_STREAM
#error This example uses snapshot capture; set CAM_ENABLE_STREAM to 0.
#endif

static uint8_t gray[VISION_W * VISION_H];
static VisionContext vision;
/* 依次与 VisionConfig 的字段对应：
   white_line：0 黑线，1 白线，蓝底白胶带用 1。
   threshold：灰度级 0～255，取实拍胶带与底面灰度的中间值；白线模式下越大筛得越严。
   min_width、max_width：px，满足 1 ≤ 最小宽度 ≤ 最大宽度 ≤ 159；最小值增大会漏细线，最大值增大会接纳宽线。
   max_step：px，初试 20～36，每次约 4；越大越容易跟上偏移，也越容易跳到旁边的线。
   reference_x：px，0～159，车辆摆正后标定；值增大时，同一条线的计算横偏减小。 */
static const VisionConfig config = {1, 100, 2, 22, 32, 79.5f};

/* 读数为毫度每秒。建议保留 32 个静止样本和 ±3000 mdps 门槛。
   样本数变大会延长校准；静止门槛变宽会把较大幅度晃动也当作零偏样本。 */
static uint8_t imu_ok, imu_samples;
static int32 imu_sum, imu_bias, imu_rate_mdps;

static void poll_imu(uint32_t now, CarMode mode)
{
    int32 acceleration[3], gyro[3], raw;
    if (!imu_ok || !BMI160_IsDataReady() || BMI160_ReadAll(acceleration, gyro) != STATUS_OK) return;
    raw = gyro[BOARD_GYRO_AXIS];
    if (imu_samples < 32U) {
        if (mode == CAR_RUNNING || raw < -3000 || raw > 3000) {
            imu_samples = 0;
            imu_sum = 0;
            return;
        }
        imu_sum += raw;
        if (++imu_samples == 32U) imu_bias = imu_sum / 32;
    }
    imu_rate_mdps = (raw - imu_bias) * BOARD_GYRO_SIGN;
    if (BOARD_GYRO_HOLD && imu_samples == 32U)
        Board_SubmitGyro(imu_rate_mdps * 0.000017453293f, now);
}

static const char *fault_name(CarFault fault)
{
    switch (fault) {
    case FAULT_FRAME_TIMEOUT: return "FRAME_TIMEOUT";
    case FAULT_LINE_LOST: return "LINE_LOST";
    case FAULT_CROSS_TIMEOUT: return "CROSS_TIMEOUT";
    case FAULT_ENCODER_LEFT: return "ENCODER_LEFT";
    case FAULT_ENCODER_RIGHT: return "ENCODER_RIGHT";
    default: return "NONE";
    }
}

int main(void)
{
    uint8_t ch;
    uint32_t seq = 0, capture_start, now, last_log = 0, capture_failures = 0;
    uint16_t width, height;
    VisionResult result;
    BoardStatus status;
    CarFault reported_fault = FAULT_NONE;
    status_enum capture_status;
    char log_line[140];
    int log_len;
    Delay_Init(); Delay_us_Init();
    Board_Init(); DebugUart_Init(); Vision_Init(&vision);
    imu_ok = (uint8_t)(BMI160_Init() == STATUS_OK);
    DebugUart_WriteStartup(imu_ok ? "BMI160 OK; keep car still for gyro zero\r\n" : "BMI160 INIT FAILED; visual control only\r\n");
    if (CAM_Init() != STATUS_OK) {
        DebugUart_WriteStartup("CAM INIT FAILED\r\n");
        Board_Stop();
        for (;;) { }
    }
    CAM_GetImageSize(&width, &height);
    if (width != VISION_W || height != VISION_H ||
        CAM_GetBufferSize() != sizeof(gray)) {
        DebugUart_WriteStartup("SELECT 160x120 GRAY8\r\n");
        Board_Stop();
        for (;;) { }
    }
    DebugUart_WriteStartup("CAM INIT OK; waiting for first frame\r\n");
    result.valid_rows = 0;
    for (;;) {
        while (DebugUart_Read(&ch)) {
            if (ch == 's') {
                if (Board_Start()) DebugUart_Write("RUN\r\n", 5);
                else DebugUart_Write("WAIT LINE\r\n", 11);
            }
            if (ch == 'x') Board_Stop();
        }
        /* 等待快照时 TIM7 继续控制。以取图开始时间估算帧龄，成功后才发布结果。 */
        capture_start = Board_Millis();
        capture_status = CAM_CaptureFrame(gray, sizeof(gray), 50U); /* 单次取帧上限 ms，先用 50；增大减轻等待不足，但会推迟前台处理串口。 */
        if (capture_status == STATUS_OK) {
            Vision_Process(&vision, &config, gray, ++seq, capture_start, &result);
            Board_SubmitVision(&result);
            if (seq == 1U) {
                static const char ready[] = "FIRST FRAME OK; s=start, x=stop\r\n";
                DebugUart_Write(ready, sizeof(ready) - 1U);
            }
        } else ++capture_failures;
        now = Board_Millis();
        Board_GetStatus(&status);
        poll_imu(now, status.mode);
        if (now - last_log >= 500U || status.fault != reported_fault) { /* 日志周期 ms，建议 500 起步；减小会增加串口负担。 */
            log_len = snprintf(log_line, sizeof(log_line),
                "frames=%lu fail=%lu rows=%u mode=%u fault=%s gyro=%ld cal=%u hold=%u\r\n",
                (unsigned long)seq, (unsigned long)capture_failures, (unsigned)result.valid_rows,
                (unsigned)status.mode, fault_name(status.fault), (long)imu_rate_mdps,
                (unsigned)(imu_samples == 32U), (unsigned)BOARD_GYRO_HOLD);
            if (log_len > 0 && (unsigned)log_len < sizeof(log_line) &&
                DebugUart_Write(log_line, (uint32_t)log_len)) {
                last_log = now;
                reported_fault = status.fault;
            }
        }
    }
}
