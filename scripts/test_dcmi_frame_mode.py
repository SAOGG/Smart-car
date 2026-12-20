"""Exercise actual DCMI full-frame/ROI startup code with host peripheral mocks.

Usage: python -X utf8 scripts/test_dcmi_frame_mode.py
Checks mode selection, buffer validation and failure propagation. It does not
model electrical timing, DMA transfer timing or camera image quality.
Generated C and executable stay under agent/ov5640_waveshare_20260928/.
"""
from pathlib import Path
import re
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "agent/ov5640_waveshare_20260928/dcmi_frame_mode"


def function(source, name):
    match = re.search(r"^(?:static )?status_enum\s+" + name + r"\s*\([^;]*?\)\s*\{",
                      source, re.M)
    if match is None:
        raise AssertionError(f"Missing actual function: {name}")
    end = source.index("{", match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[match.start():end]


PREFIX = r'''
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef enum { STATUS_OK, STATUS_ERROR, STATUS_PARAM, STATUS_TIMEOUT, STATUS_BUSY } status_enum;
enum { DISABLE, ENABLE };
#define DCMI_CR_CAPTURE 1U
#define DCMI_CR_CM 2U
#define DCMI_CR_CROP 4U
#define DCMI_CR_ENABLE 0x4000U
#define DMA_SxCR_CIRC 0x100U
#define DMA_Memory_0 0U
#define DCMI_DMA_ALL_FLAGS 31U
#define DCMI_FLAG_OVFRI 1U
#define DCMI_FLAG_ERRRI 2U
#define DCMI_FLAG_FRAMERI 4U
#define DCMI_FLAG_VSYNCRI 8U
#define DCMI_FLAG_LINERI 16U
#define CoreDebug_DEMCR_TRCENA_Msk 1U
#define DWT_CTRL_CYCCNTENA_Msk 1U
#define DMA2_Stream1_IRQn 1U
#define DCMI_IRQn 2U
#define DCMI_STREAM_DMA_IRQS 15U
#define DCMI_STREAM_DCMI_IRQS 11U
typedef struct { uint32 CR, CWSTRTR, CWSIZER; } dcmi_registers;
typedef struct { uint32 CR, NDTR, M0AR, M1AR; } dma_registers;
typedef struct { uint32 DEMCR; } debug_registers;
typedef struct { uint32 CTRL; } dwt_registers;
static dcmi_registers mock_dcmi;
static dma_registers mock_dma;
static debug_registers mock_debug;
static dwt_registers mock_dwt;
#define DCMI (&mock_dcmi)
#define DCMI_DMA (&mock_dma)
#define CoreDebug (&mock_debug)
#define DWT (&mock_dwt)
typedef struct {
    uint32 DCMI_VerticalStartLine, DCMI_HorizontalOffsetCount;
    uint32 DCMI_VerticalLineCount, DCMI_CaptureCount;
} DCMI_CROPInitTypeDef;
typedef struct {
    uint32 NVIC_IRQChannel, NVIC_IRQChannelPreemptionPriority;
    uint32 NVIC_IRQChannelSubPriority, NVIC_IRQChannelCmd;
} NVIC_InitTypeDef;
static uint32 SystemCoreClock = 168000000U;
static uint8 *dcmi_buffer_ptr, *dcmi_stream_buffers[2];
static uint32 dcmi_buffer_size;
static uint8 dcmi_stream_owned, dcmi_busy_flag, dcmi_stream_ready;
static uint8 dcmi_stream_index, dcmi_stream_fault, dcmi_stream_running;
static uint32 dcmi_stream_sequence, dcmi_stream_generation, dcmi_stream_last_cycle;
static struct { uint32 frames, vsyncs, errors, frame_cycles; } dcmi_stream_counters;
static unsigned checks, io_calls, init_calls, stop_calls, crop_writes;
static unsigned dma_starts, dcmi_starts, capture_starts;
static status_enum init_result, stop_result;
static unsigned invalid_init_state;
#define CHECK(x) do { ++checks; if (!(x)) { \
    fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #x); exit(1); } } while (0)
static status_enum Camera_DcmiInit(void *buffer, uint32 bytes) {
    ++io_calls; ++init_calls;
    if (init_result != STATUS_OK) return init_result;
    dcmi_buffer_ptr = invalid_init_state == 1 ? NULL : buffer;
    dcmi_buffer_size = bytes + (invalid_init_state == 2 ? 4U : 0U);
    mock_dma.NDTR = bytes / 4U;
    mock_dma.M0AR = (uint32)(uintptr_t)buffer;
    /* Deliberately leave CROP set: full-frame startup must actively clear it. */
    mock_dcmi.CR = DCMI_CR_CM | DCMI_CR_CROP;
    return STATUS_OK;
}
static status_enum Camera_DcmiStop(void) {
    ++io_calls; ++stop_calls;
    if (stop_result != STATUS_OK) return stop_result;
    dcmi_stream_owned = dcmi_busy_flag = dcmi_stream_running = 0;
    mock_dcmi.CR &= ~(DCMI_CR_ENABLE | DCMI_CR_CAPTURE);
    return STATUS_OK;
}
static void DCMI_CROPConfig(DCMI_CROPInitTypeDef *crop) {
    ++io_calls;
    mock_dcmi.CWSTRTR = crop->DCMI_HorizontalOffsetCount | (crop->DCMI_VerticalStartLine << 16);
    mock_dcmi.CWSIZER = crop->DCMI_CaptureCount | (crop->DCMI_VerticalLineCount << 16);
}
static void DCMI_CROPCmd(int enabled) {
    ++io_calls; ++crop_writes;
    if (enabled) mock_dcmi.CR |= DCMI_CR_CROP; else mock_dcmi.CR &= ~DCMI_CR_CROP;
}
static void DMA_DoubleBufferModeConfig(dma_registers *dma, uint32 address, uint32 target) {
    ++io_calls; CHECK(target == DMA_Memory_0); dma->M1AR = address;
}
static void DMA_DoubleBufferModeCmd(dma_registers *dma, int enabled) {
    ++io_calls; (void)dma; CHECK(enabled == ENABLE);
}
static void DMA_ClearFlag(dma_registers *dma, uint32 flags) { ++io_calls; (void)dma; (void)flags; }
static void DCMI_ClearFlag(uint32 flags) { ++io_calls; (void)flags; }
static void NVIC_ClearPendingIRQ(uint32 irq) { ++io_calls; (void)irq; }
static void NVIC_Init(NVIC_InitTypeDef *irq) { ++io_calls; (void)irq; }
static void DMA_ITConfig(dma_registers *dma, uint32 flags, int enabled) {
    ++io_calls; (void)dma; (void)flags; (void)enabled;
}
static void DCMI_ITConfig(uint32 flags, int enabled) { ++io_calls; (void)flags; (void)enabled; }
static void DMA_Cmd(dma_registers *dma, int enabled) {
    ++io_calls; (void)dma;
    if (enabled) { CHECK(crop_writes == 1); ++dma_starts; }
}
static void DCMI_Cmd(int enabled) {
    ++io_calls; if (enabled) { CHECK(dma_starts == 1); ++dcmi_starts; }
}
static void DCMI_CaptureCmd(int enabled) {
    ++io_calls; if (enabled) { CHECK(dcmi_starts == 1); ++capture_starts; }
}
static void __DMB(void) { }
'''


TESTS = r'''
static void *const b0 = (void *)(uintptr_t)0x20000000U;
static void *const b1 = (void *)(uintptr_t)0x20010000U;
static void reset(void) {
    memset(&mock_dcmi, 0, sizeof(mock_dcmi));
    memset(&mock_dma, 0, sizeof(mock_dma));
    dcmi_buffer_ptr = NULL; dcmi_buffer_size = 0;
    dcmi_stream_owned = dcmi_busy_flag = dcmi_stream_running = 0;
    io_calls = init_calls = stop_calls = crop_writes = 0;
    dma_starts = dcmi_starts = capture_starts = 0;
    init_result = stop_result = STATUS_OK; invalid_init_state = 0;
    SystemCoreClock = 168000000U;
}
static status_enum start(unsigned full) {
    return full ? Camera_DcmiStreamStartFullFrame(b0, b1, 38400, 160, 120)
                : Camera_DcmiStreamStart(b0, b1, 9600, 40, 30, 80, 60);
}
static void no_start(void) {
    CHECK(!dma_starts && !dcmi_starts && !capture_starts);
    CHECK(!dcmi_stream_owned && !dcmi_busy_flag && !dcmi_stream_running);
}
static void test_modes(void) {
    for (unsigned full = 0; full < 2; ++full) {
        reset(); CHECK(start(full) == STATUS_OK);
        CHECK(init_calls == 1 && stop_calls == 1 && crop_writes == 1);
        CHECK(!!(mock_dcmi.CR & DCMI_CR_CROP) == !full);
        CHECK(!(mock_dcmi.CR & DCMI_CR_CM));
        CHECK(mock_dma.NDTR == (full ? 9600U : 2400U));
        CHECK(mock_dma.M0AR == 0x20000000U && mock_dma.M1AR == 0x20010000U);
        CHECK(dcmi_stream_buffers[0] == b0 && dcmi_stream_buffers[1] == b1);
        CHECK(dcmi_stream_owned && dcmi_busy_flag && dcmi_stream_running);
        CHECK(dma_starts == 1 && dcmi_starts == 1 && capture_starts == 1);
        if (!full) {
            CHECK(mock_dcmi.CWSTRTR == ((30U << 16) | 80U));
            CHECK(mock_dcmi.CWSIZER == ((59U << 16) | 159U));
        }
    }
}
static void test_failures(void) {
    for (unsigned full = 0; full < 2; ++full) {
        reset(); init_result = STATUS_ERROR;
        CHECK(start(full) == STATUS_ERROR);
        CHECK(init_calls == 1 && !stop_calls && !crop_writes); no_start();
        reset(); init_result = STATUS_TIMEOUT;
        CHECK(start(full) == STATUS_TIMEOUT);
        CHECK(init_calls == 1 && !stop_calls && !crop_writes); no_start();
        reset(); stop_result = STATUS_TIMEOUT;
        CHECK(start(full) == STATUS_TIMEOUT);
        CHECK(init_calls == 1 && stop_calls == 1 && !crop_writes); no_start();
        /* Inject inconsistent Init output to exercise actual crop error returns. */
        reset(); invalid_init_state = 1;
        CHECK(start(full) == STATUS_ERROR);
        CHECK(!stop_calls && !crop_writes); no_start();
    }
    reset(); invalid_init_state = 2;
    CHECK(start(0) == STATUS_PARAM);
    CHECK(!stop_calls && !crop_writes); no_start();
}
static void test_rejected_before_io(void) {
    reset();
    CHECK(Camera_DcmiStreamStartFullFrame(b0, b1, 19200, 160, 120) == STATUS_PARAM);
    CHECK(Camera_DcmiStreamStart(b0, b1, 19200, 0, 0, 160, 120) == STATUS_PARAM);
    CHECK(Camera_DcmiStreamStartFullFrame(b0, b0, 38400, 160, 120) == STATUS_PARAM);
    CHECK(Camera_DcmiStreamStart(b0, (void *)(uintptr_t)0x20000004U,
                                9600, 40, 30, 80, 60) == STATUS_PARAM);
    CHECK(Camera_DcmiStreamStartFullFrame(NULL, b1, 38400, 160, 120) == STATUS_PARAM);
    CHECK(Camera_DcmiStreamStartFullFrame(b0, (void *)(uintptr_t)0x20010001U,
                                         38400, 160, 120) == STATUS_PARAM);
    CHECK(Camera_DcmiStreamStartFullFrame((void *)(uintptr_t)0xfffffff0U,
                                         b1, 38400, 160, 120) == STATUS_PARAM);
    CHECK(Camera_DcmiStreamStartFullFrame(b0, b1, 0, 0, 0) == STATUS_PARAM);
    CHECK(Camera_DcmiStreamStartFullFrame(b0, b1, 159U * 120U * 2U,
                                         159, 120) == STATUS_PARAM);
    SystemCoreClock = 0; CHECK(start(1) == STATUS_PARAM);
    SystemCoreClock = 168000000U;
    dcmi_stream_owned = 1;
    CHECK(start(0) == STATUS_BUSY && start(1) == STATUS_BUSY);
    dcmi_stream_owned = 0; dcmi_busy_flag = 1;
    CHECK(start(0) == STATUS_BUSY && start(1) == STATUS_BUSY);
    CHECK(io_calls == 0);
}
int main(void) {
    test_modes(); test_failures(); test_rejected_before_io();
    printf("PASS: %u actual-source DCMI full-frame/ROI startup checks\n", checks);
    return 0;
}
'''


def main():
    source = (ROOT / "Lib/cam/Source/dcmi.c").read_text(encoding="gbk")
    source = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
    header = (ROOT / "Lib/cam/Include/dcmi.h").read_text(encoding="gbk")
    bpp = re.search(r"^#define\s+DCMI_BYTES_PER_PIXEL\s+[^\r\n/]+", header, re.M)
    if bpp is None:
        raise AssertionError("Missing DCMI_BYTES_PER_PIXEL")
    names = ("Camera_DcmiSetCrop", "Camera_DcmiCropDisable", "dcmi_stream_start",
             "Camera_DcmiStreamStart", "Camera_DcmiStreamStartFullFrame")
    code = PREFIX + "\n" + bpp.group() + "\n"
    code += "\n".join(function(source, name) for name in names) + TESTS
    compiler = shutil.which("gcc")
    if compiler is None:
        raise SystemExit("GCC is required for this host regression")
    OUT.mkdir(parents=True, exist_ok=True)
    generated = OUT / "dcmi_frame_mode_host.c"
    executable = OUT / "dcmi_frame_mode_host.exe"
    generated.write_text(code, encoding="utf-8")
    subprocess.run([compiler, "-std=c99", "-Wall", "-Wextra", "-Werror",
                    "-Wno-pointer-to-int-cast", "-O2", str(generated),
                    "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True, timeout=10)


if __name__ == "__main__":
    main()
