#ifndef RUN_LOG_H_INCLUDED
#define RUN_LOG_H_INCLUDED

#include <stdint.h>

/* 运行日志：占用 STM32F407VET6 的 Sector 4（0x08010000，64 KB）。
   当前固件约 37 KB，不会与日志区重叠。每帧 36 字节，最多 1820 条。
   日志掉电不丢失；上电只扫描已有记录并继续追加，不主动擦除。
   读日志不需要串口：用 scripts/read_run_log.py 通过 ST-Link 读出并解析。 */

#define RUN_LOG_SECTOR_ADDR   0x08010000UL
#define RUN_LOG_SECTOR_SIZE   0x00010000UL
#define RUN_LOG_RECORD_SIZE   36U
#define RUN_LOG_CAPACITY      (RUN_LOG_SECTOR_SIZE / RUN_LOG_RECORD_SIZE)

/* 记录周期：运行时 50 ms（20 Hz）抓动态；待机/故障锁存后 500 ms 省空间。 */
#define RUN_LOG_RUN_PERIOD_MS   50U
#define RUN_LOG_IDLE_PERIOD_MS  500U

#define RUN_LOG_FLAG_VALID     0x01U
#define RUN_LOG_FLAG_CROSS     0x02U
#define RUN_LOG_FLAG_CORNER    0x04U
#define RUN_LOG_FLAG_SHARP_R   0x08U
#define RUN_LOG_FLAG_SHARP_L   0x10U
#define RUN_LOG_FLAG_GYRO_CAL  0x20U

typedef struct {
    uint32_t time_ms;
    uint32_t sequence;
    uint16_t valid_rows;
    uint16_t confidence_x1000;
    int16_t error_x1000;
    int16_t heading_mrad;
    int16_t speed_l_mms;
    int16_t speed_r_mms;
    int16_t duty_l_x1000;
    int16_t duty_r_x1000;
    int16_t gyro_mdps;
    uint8_t mode;
    uint8_t fault;
    uint8_t flags;
} RunLogSample;

void RunLog_Init(void);
void RunLog_Write(const RunLogSample *sample);

#endif
