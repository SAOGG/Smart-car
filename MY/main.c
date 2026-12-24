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
#include "lcd_camera_page.h"
#include "run_log.h"
#include "stm32f4xx.h"
#include <stdio.h>
#if CAM_ENABLE_STREAM
#error This example uses snapshot capture; set CAM_ENABLE_STREAM to 0.
#endif

/* ===== 运行日志实现（直接放 main.c，避免 Keil 工程未加入 run_log.c 时链接失败）=====
   Sector 4 = 0x08010000，64 KB。当前固件约 37 KB，不会重叠。
   每条 36 字节：magic WLG1、time_ms、seq、rows、conf、err、head、
   speed_l/r、duty_l/r、gyro、mode、fault、flags、checksum16（小端）。 */
#define RUN_LOG_MAGIC 0x31474C57UL

static uint16_t s_log_count;
static uint8_t  s_log_full;

static void log_put_u16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFFU);
    p[1] = (uint8_t)((v >> 8) & 0xFFU);
}

static void log_put_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFU);
    p[1] = (uint8_t)((v >> 8) & 0xFFU);
    p[2] = (uint8_t)((v >> 16) & 0xFFU);
    p[3] = (uint8_t)((v >> 24) & 0xFFU);
}

static uint32_t log_get_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static uint16_t log_record_checksum(const uint8_t *p)
{
    uint16_t sum = 0;
    uint16_t i;
    for (i = 0; i < RUN_LOG_RECORD_SIZE - 2U; ++i) sum = (uint16_t)(sum + p[i]);
    return sum;
}

static int log_record_valid(const uint8_t *p)
{
    uint16_t stored;
    if (log_get_u32(p) != RUN_LOG_MAGIC) return 0;
    stored = (uint16_t)p[34] | (uint16_t)((uint16_t)p[35] << 8);
    return (uint16_t)(stored == log_record_checksum(p));
}

static void log_flash_clear_status(void)
{
    FLASH->SR = FLASH_SR_EOP | FLASH_SR_WRPERR | FLASH_SR_PGAERR |
                FLASH_SR_PGPERR | FLASH_SR_PGSERR;
}

static void log_flash_wait(void)
{
    while (FLASH->SR & FLASH_SR_BSY) { }
}

static void log_flash_unlock(void)
{
    if (FLASH->CR & FLASH_CR_LOCK) {
        FLASH->KEYR = 0x45670123UL;
        FLASH->KEYR = 0xCDEF89ABUL;
    }
}

static void log_flash_lock(void)
{
    FLASH->CR |= FLASH_CR_LOCK;
}

static void log_flash_erase_sector4(void)
{
    log_flash_unlock();
    log_flash_wait();
    log_flash_clear_status();
    FLASH->CR &= ~FLASH_CR_PSIZE;
    FLASH->CR = (FLASH->CR & ~FLASH_CR_SNB) | (4UL << 3);
    FLASH->CR |= FLASH_CR_SER;
    FLASH->CR |= FLASH_CR_STRT;
    log_flash_wait();
    FLASH->CR &= ~FLASH_CR_SER;
    FLASH->CR &= ~FLASH_CR_SNB;
    log_flash_clear_status();
    log_flash_lock();
}

static int log_flash_program_words(uint32_t addr, const uint32_t *words, uint16_t count)
{
    uint16_t i;
    int ok = 0;
    log_flash_unlock();
    log_flash_wait();
    log_flash_clear_status();
    FLASH->CR &= ~FLASH_CR_PSIZE;
    FLASH->CR |= FLASH_CR_PSIZE_1;
    FLASH->CR |= FLASH_CR_PG;
    for (i = 0; i < count; ++i) {
        *(volatile uint32_t *)(uintptr_t)(addr + (uint32_t)i * 4UL) = words[i];
        log_flash_wait();
        FLASH->SR = FLASH_SR_EOP;
    }
    FLASH->CR &= ~FLASH_CR_PG;
    if ((FLASH->SR & (FLASH_SR_WRPERR | FLASH_SR_PGAERR |
                      FLASH_SR_PGPERR | FLASH_SR_PGSERR)) == 0U) ok = 1;
    log_flash_clear_status();
    log_flash_lock();
    return ok;
}

void RunLog_Init(void)
{
    const uint8_t *base = (const uint8_t *)RUN_LOG_SECTOR_ADDR;
    uint16_t i;
    s_log_count = 0U;
    s_log_full = 0U;
    for (i = 0; i < RUN_LOG_CAPACITY; ++i) {
        if (!log_record_valid(base + (uint32_t)i * RUN_LOG_RECORD_SIZE)) break;
        s_log_count = (uint16_t)(i + 1U);
    }
    if (s_log_count >= RUN_LOG_CAPACITY) {
        log_flash_erase_sector4();
        s_log_count = 0U;
    }
}

void RunLog_Write(const RunLogSample *s)
{
    uint8_t rec[RUN_LOG_RECORD_SIZE];
    uint32_t words[RUN_LOG_RECORD_SIZE / 4U];
    uint32_t addr;
    uint16_t i;

    if (s == 0 || s_log_full) return;
    if (s_log_count >= RUN_LOG_CAPACITY) { s_log_full = 1U; return; }

    for (i = 0; i < RUN_LOG_RECORD_SIZE; ++i) rec[i] = 0U;
    log_put_u32(&rec[0], RUN_LOG_MAGIC);
    log_put_u32(&rec[4], s->time_ms);
    log_put_u32(&rec[8], s->sequence);
    log_put_u16(&rec[12], s->valid_rows);
    log_put_u16(&rec[14], s->confidence_x1000);
    log_put_u16(&rec[16], (uint16_t)s->error_x1000);
    log_put_u16(&rec[18], (uint16_t)s->heading_mrad);
    log_put_u16(&rec[20], (uint16_t)s->speed_l_mms);
    log_put_u16(&rec[22], (uint16_t)s->speed_r_mms);
    log_put_u16(&rec[24], (uint16_t)s->duty_l_x1000);
    log_put_u16(&rec[26], (uint16_t)s->duty_r_x1000);
    log_put_u16(&rec[28], (uint16_t)s->gyro_mdps);
    rec[30] = s->mode;
    rec[31] = s->fault;
    rec[32] = s->flags;
    rec[33] = 0U;
    log_put_u16(&rec[34], log_record_checksum(rec));

    for (i = 0; i < RUN_LOG_RECORD_SIZE / 4U; ++i) {
        words[i] = log_get_u32(&rec[i * 4U]);
    }
    addr = RUN_LOG_SECTOR_ADDR + (uint32_t)s_log_count * RUN_LOG_RECORD_SIZE;
    if (log_flash_program_words(addr, words, (uint16_t)(RUN_LOG_RECORD_SIZE / 4U)))
        s_log_count++;
    else
        s_log_full = 1U;
}

static uint8_t gray[VISION_W * VISION_H];
static VisionContext vision;
/* 依次与 VisionConfig 的字段对应：
   white_line：0 黑线，1 白线，蓝底白胶带用 1。
   threshold：灰度级 0～255，取实拍胶带与底面灰度的中间值；白线模式下越大筛得越严。
   min_width、max_width：px，满足 1 ≤ 最小宽度 ≤ 最大宽度 ≤ 159；最小值增大会漏细线，最大值增大会接纳宽线。
   max_step：px，初试 20～36，每次约 4；越大越容易跟上偏移，也越容易跳到旁边的线。
   reference_x：px，0～159，车辆摆正后标定；值增大时，同一条线的计算横偏减小。 */
/* 激进试跑参数（白底黑线）：实拍模拟赛道 MEAN 29 / MAX 116，阈值 135 已大于全画面最亮值，
   整行 160px 都会被算成黑线并因超过 max_width=45 被丢弃（ROWS 0/21）。
   黑线模式像素 <= threshold 才算线，阈值必须落在黑线（约 15~20）和底面（约 30~40）之间，先设 25。
   线宽 1~45px、相邻行允许跳 48px。十字识别在 vision.h 里暂关闭（VISION_CROSS_ENABLE 0）。
   若赛道其实是蓝底白胶带，把第一个数改回 1、阈值改 70 左右。 */
static const VisionConfig config = {0, 25, 1, 45, 48, 79.5f};

/* 自动启动：连续 AUTO_START_FRAMES 帧有效且置信度达标的识别结果后发车一次。
   设为 0 则只认串口 's' 启动；无论哪种方式，'x' 停车或发生故障后不会自动重启。 */
#define AUTO_START_ON_LINE      1
#define AUTO_START_FRAMES       8U
#define AUTO_START_CONFIDENCE   0.20f

/* 架空电机自检：1=摄像头初始化成功后（LCD 显示 CAMERA INIT OK），两轮以 0.18 占空比同向慢转 1.5 秒后停止，
   用来在没有赛道/视觉丢线时单独验证电机接线和转向。必须先架空车轮；验证完改回 0 再上赛道。 */
#define BENCH_MOTOR_SELF_TEST   0

/* LCD 摄像头参数页：1=启用（Lib/lcd 的 CameraPage），0=不初始化屏幕、不占用前台时间。 */
#define CAM_PAGE_ENABLE         1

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
    uint32_t last_page = 0, last_frame_ms = 0, last_runlog_ms = 0;
    uint8_t logged_mode = 0xFFU;
    uint16_t width, height;
    uint8_t autostart_done = 0U, start_hits = 0U, have_frame = 0U;
    VisionResult result = {0};
    BoardStatus status;
#if CAM_PAGE_ENABLE
    CameraPageStatus page;
    char lcd_line1[32], lcd_line2[32];
#endif
    CarFault reported_fault = FAULT_NONE;
    status_enum capture_status;
    cam_error_enum cam_err;
    const char *cam_err_str;
    char log_line[220];
    int log_len;
    Delay_Init(); Delay_us_Init();
    DebugUart_Init();
#if CAM_PAGE_ENABLE
    /* LCD 放在摄像头初始化之前：即使 CAM_Init 失败或分辨率不对，也能把原因显示在 1.54 寸屏上。
       10 针 FPC 排线直插核心板 SPI-LCD 座（4 线屏）：SCL=PB3, SDA=PB5, CS=PA15, DC=PD13, BLK=PD12（原厂驱动引脚）。 */
    CameraPage_Init();
    CameraPage_BootScreen("CAMERA MONITOR", "LCD: SPI3 4WIRE 240x240", "CAM: INITIALIZING...", 0, 0,
                          LCD_CYAN, LCD_YELLOW);
#endif
    Board_Init(); Vision_Init(&vision); RunLog_Init();
    imu_ok = (uint8_t)(BMI160_Init() == STATUS_OK);
    DebugUart_WriteStartup(imu_ok ? "BMI160 OK; keep car still for gyro zero\r\n" : "BMI160 INIT FAILED; visual control only\r\n");
    if (CAM_Init() != STATUS_OK) {
        cam_err = CAM_GetErrorCode();
        cam_err_str = CAM_GetErrorString(cam_err);
        log_len = snprintf(log_line, sizeof(log_line), "CAM INIT FAILED err=%d %s\r\n",
                           (int)cam_err, cam_err_str);
        if (log_len > 0 && (unsigned)log_len < sizeof(log_line))
            DebugUart_Write(log_line, (uint32_t)log_len);
        else
            DebugUart_WriteStartup("CAM INIT FAILED\r\n");
#if CAM_PAGE_ENABLE
        snprintf(lcd_line1, sizeof(lcd_line1), "ERR CODE %d", (int)cam_err);
        snprintf(lcd_line2, sizeof(lcd_line2), "%s", (cam_err_str != 0) ? cam_err_str : "UNKNOWN ERROR");
        CameraPage_BootScreen("CAMERA INIT FAILED", lcd_line1, lcd_line2,
                              "CHECK CAMERA / WIRES", "SYSTEM HALTED", LCD_RED, LCD_RED);
#endif
        Board_Stop();
        for (;;) { }
    }
    CAM_GetImageSize(&width, &height);
    if (width != VISION_W || height != VISION_H ||
        CAM_GetBufferSize() != sizeof(gray)) {
        DebugUart_WriteStartup("SELECT 160x120 GRAY8\r\n");
#if CAM_PAGE_ENABLE
        snprintf(lcd_line1, sizeof(lcd_line1), "GOT %ux%u GRAY8", (unsigned)width, (unsigned)height);
        snprintf(lcd_line2, sizeof(lcd_line2), "BUF %lu NEED %u",
                 (unsigned long)CAM_GetBufferSize(), (unsigned)sizeof(gray));
        CameraPage_BootScreen("CAMERA SIZE FAILED", lcd_line1, lcd_line2,
                              "SELECT 160x120 GRAY8", "SYSTEM HALTED", LCD_RED, LCD_YELLOW);
#endif
        Board_Stop();
        for (;;) { }
    }
    DebugUart_WriteStartup("CAM INIT OK; waiting for first frame\r\n");
#if CAM_PAGE_ENABLE
    snprintf(lcd_line1, sizeof(lcd_line1), "SIZE %ux%u GRAY8", (unsigned)width, (unsigned)height);
    snprintf(lcd_line2, sizeof(lcd_line2), "BUF %lu BYTES", (unsigned long)CAM_GetBufferSize());
    CameraPage_BootScreen("CAMERA INIT OK", lcd_line1, lcd_line2,
                          "WAIT FIRST FRAME...", 0, LCD_GREEN, LCD_GREEN);
    DebugUart_WriteStartup("LCD CAMERA MONITOR READY\r\n");
#endif
#if BENCH_MOTOR_SELF_TEST
    Board_BenchSpin(0.18f, 1500U);   /* 架空后 1.5s 低速同向转，验证电机与方向 */
#endif
    for (;;) {
        while (DebugUart_Read(&ch)) {
            if (ch == 's') {
                if (Board_Start()) { autostart_done = 1U; DebugUart_Write("RUN\r\n", 5); }
                else DebugUart_Write("WAIT LINE\r\n", 11);
            }
            if (ch == 'x') { autostart_done = 1U; Board_Stop(); }
        }
        /* 等待快照时 TIM7 继续控制。以取图开始时间估算帧龄，成功后才发布结果。 */
        capture_start = Board_Millis();
        capture_status = CAM_CaptureFrame(gray, sizeof(gray), 50U); /* 单次取帧上限 ms，先用 50；增大减轻等待不足，但会推迟前台处理串口。 */
        if (capture_status == STATUS_OK) {
            last_frame_ms = capture_start;
            have_frame = 1U;
            Vision_Process(&vision, &config, gray, ++seq, capture_start, &result);
            Board_SubmitVision(&result);
            if (seq == 1U) {
                static const char ready[] = "FIRST FRAME OK; s=start, x=stop\r\n";
                DebugUart_Write(ready, sizeof(ready) - 1U);
            }
            if (AUTO_START_ON_LINE && !autostart_done) {
                if (result.valid && result.confidence >= AUTO_START_CONFIDENCE) {
                    if (++start_hits >= AUTO_START_FRAMES) {
                        if (Board_Start()) { autostart_done = 1U; DebugUart_Write("AUTO RUN\r\n", 10); }
                    }
                } else start_hits = 0U;
            }
        } else ++capture_failures;
        now = Board_Millis();
        Board_GetStatus(&status);
        poll_imu(now, status.mode);
        /* 运行日志写入片内 Flash（Sector 4）：运行中 20 Hz，待机/故障 2 Hz，模式切换立即补一条。
           上电不擦除，跨多次上电累计；写满后内存满标志，下次上电整区擦除重记。 */
        {
            uint32_t log_period = (status.mode == CAR_RUNNING) ? RUN_LOG_RUN_PERIOD_MS : RUN_LOG_IDLE_PERIOD_MS;
            if ((uint32_t)(now - last_runlog_ms) >= log_period || status.mode != logged_mode) {
                RunLogSample rec;
                int32_t gyro = imu_rate_mdps;
                if (gyro > 32767) gyro = 32767;
                else if (gyro < -32768) gyro = -32768;
                rec.time_ms = now;
                rec.sequence = seq;
                rec.valid_rows = result.valid_rows;
                rec.confidence_x1000 = (uint16_t)(result.confidence * 1000.0f + 0.5f);
                rec.error_x1000 = (int16_t)(result.error_x * 1000.0f);
                rec.heading_mrad = (int16_t)(result.heading * 1000.0f);
                rec.speed_l_mms = (int16_t)(status.speed_l * 1000.0f);
                rec.speed_r_mms = (int16_t)(status.speed_r * 1000.0f);
                rec.duty_l_x1000 = (int16_t)(status.duty_l * 1000.0f);
                rec.duty_r_x1000 = (int16_t)(status.duty_r * 1000.0f);
                rec.gyro_mdps = (int16_t)gyro;
                rec.mode = (uint8_t)status.mode;
                rec.fault = (uint8_t)status.fault;
                rec.flags = 0U;
                if (result.valid) rec.flags |= RUN_LOG_FLAG_VALID;
                if (result.cross_candidate) rec.flags |= RUN_LOG_FLAG_CROSS;
                if (result.corner_candidate) rec.flags |= RUN_LOG_FLAG_CORNER;
                if (result.sharp_turn > 0) rec.flags |= RUN_LOG_FLAG_SHARP_R;
                else if (result.sharp_turn < 0) rec.flags |= RUN_LOG_FLAG_SHARP_L;
                if (imu_samples == 32U) rec.flags |= RUN_LOG_FLAG_GYRO_CAL;
                RunLog_Write(&rec);
                last_runlog_ms = now;
                logged_mode = (uint8_t)status.mode;
            }
        }
        if (now - last_log >= 500U || status.fault != reported_fault) { /* 日志周期 ms，建议 500 起步；减小会增加串口负担。 */
            log_len = snprintf(log_line, sizeof(log_line),
                "f=%lu fail=%lu rows=%u err=%d head=%d conf=%u mode=%u fault=%s "
                "sl=%d sr=%d dl=%d dr=%d gyro=%ld cal=%u hold=%u cr=%u%u%d\r\n",
                (unsigned long)seq, (unsigned long)capture_failures, (unsigned)result.valid_rows,
                (int)(result.error_x * 100.0f), (int)(result.heading * 100.0f),
                (unsigned)(result.confidence * 100.0f),
                (unsigned)status.mode, fault_name(status.fault),
                (int)(status.speed_l * 1000.0f), (int)(status.speed_r * 1000.0f),
                (int)(status.duty_l * 1000.0f), (int)(status.duty_r * 1000.0f),
                (long)imu_rate_mdps, (unsigned)(imu_samples == 32U), (unsigned)BOARD_GYRO_HOLD,
                (unsigned)result.corner_candidate, (unsigned)result.cross_candidate,
                (int)result.sharp_turn);
            if (log_len > 0 && (unsigned)log_len < sizeof(log_line) &&
                DebugUart_Write(log_line, (uint32_t)log_len)) {
                last_log = now;
                reported_fault = status.fault;
            }
        }
#if CAM_PAGE_ENABLE
        /* 屏幕刷新：默认 200ms 一次（CAM_PAGE_PERIOD_MS 在 lcd_camera_page.h）。
           第一帧到来之前保留 “CAMERA INIT OK / WAIT FIRST FRAME...” 启动页，避免参数页把结果一闪带过。 */
        if (have_frame && now - last_page >= CAM_PAGE_PERIOD_MS) {
            page.sequence = seq;
            page.capture_failures = capture_failures;
            page.frame_age_ms = have_frame ? (now - last_frame_ms) : 0U;
            page.mode = (uint8_t)status.mode;
            page.fault = fault_name(status.fault);
            page.gyro_cal = (uint8_t)(imu_samples == 32U);
            page.speed_l = status.speed_l;
            page.speed_r = status.speed_r;
            page.duty_l = status.duty_l;
            page.duty_r = status.duty_r;
            CameraPage_Update(now, gray, &vision, &config, &result, &page);
            last_page = now;
        }
#endif
    }
}
