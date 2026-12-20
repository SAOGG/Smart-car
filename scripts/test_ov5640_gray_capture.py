"""Exercise the real OV5640 Gray8 conversion and capture functions on a host.

GCC builds RGB565/YUYV x stream/snapshot variants with mocked DCMI calls.
This checks software pixel handling and frame ownership, not electrical timing.
Generated artifacts stay under agent/ov5640_waveshare_20260928/gray_tests.
"""
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "agent/ov5640_waveshare_20260928/gray_tests"


def function(source, name):
    match = re.search(r"^(?:static )?\w+\s+" + name + r"\s*\([^;]*?\)\s*\{", source, re.M)
    if not match:
        raise AssertionError(f"Missing actual driver function: {name}")
    pos = source.index("{", match.start()) + 1
    depth = 1
    while depth:
        depth += (source[pos] == "{") - (source[pos] == "}")
        pos += 1
    return source[match.start():pos] + "\n"


def lookup_table(source, name):
    """Compile the real lookup data, rather than rebuilding it in the test."""
    match = re.search(r"^static (?:const )?uint16\s+" + re.escape(name)
                      + r"\s*\[256\]\s*=\s*\{[^}]*\};", source, re.M)
    if not match:
        raise AssertionError(f"Missing actual 256-entry driver table: {name}")
    return match.group(0) + "\n"


PREAMBLE = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef int status_enum;
enum { STATUS_OK, STATUS_ERROR, STATUS_PARAM, STATUS_TIMEOUT };
#define CAM_FORMAT_GRAY8 0
#define CAM_OUTPUT_FORMAT CAM_FORMAT_GRAY8
#define CAM_BPP 1U
#define CAM_CAPTURE_BPP 2U
#define CAM_Y_BYTE_OFFSET 0U
#define CAM_SENSOR_WIDTH 160U
#define CAM_SENSOR_HEIGHT 120U
#define CAM_STREAM_TIMEOUT_MAX_MS 1000U
#define PIXELS (CAM_SENSOR_WIDTH * CAM_SENSOR_HEIGHT)
static uint16 cam_width = CAM_SENSOR_WIDTH, cam_height = CAM_SENSOR_HEIGHT;
static uint16 cam_offset_x, cam_offset_y;
static uint8 cam_init_flag = 1;
static uint8 cam_capture_buffer[PIXELS * 2U];
static uint8 input[PIXELS * 2U], expected[PIXELS];
static uint8 output[PIXELS + 2U], saved[PIXELS + 2U];
static unsigned full_starts, roi_starts;
static status_enum start_result = STATUS_OK;

#if CAM_ENABLE_STREAM
static uint8 cam_capture_buffer_next[PIXELS * 2U], cam_gray_staging[PIXELS];
static uint8 cam_stream_started;
static uint32 cam_stream_sequence, cam_dropped_frames;
typedef struct { uint32 CYCCNT; } fake_dwt;
static fake_dwt dwt;
#define DWT (&dwt)
static uint32 SystemCoreClock = 168000000U;
typedef struct { const uint8 *data; uint32 sequence; uint8 index; uint32 generation; } dcmi_frame_view;
static unsigned barrier_calls, acquire_calls, validate_calls, stop_calls;
static unsigned script_count, script_index;
static uint32 after_seen[8];
static uint8 accept[8];
static status_enum acquire_result = STATUS_OK, stop_result = STATUS_OK;
static void barrier(void) { ++barrier_calls; }
#define __DMB() barrier()
static status_enum Camera_DcmiStop(void) { ++stop_calls; return stop_result; }
static status_enum Camera_DcmiStreamStartFullFrame(void *a, void *b, uint32 n, uint16 w, uint16 h) {
    assert(a == cam_capture_buffer && b == cam_capture_buffer_next);
    assert(n == (uint32)w * h * 2U && w == CAM_SENSOR_WIDTH && h == CAM_SENSOR_HEIGHT);
    ++full_starts; return start_result;
}
static status_enum Camera_DcmiStreamStart(void *a, void *b, uint32 n, uint16 x, uint16 y, uint16 w, uint16 h) {
    assert(a == cam_capture_buffer && b == cam_capture_buffer_next);
    assert(n == (uint32)w * h * 2U && x == cam_offset_x && y == cam_offset_y);
    ++roi_starts; return start_result;
}
static status_enum Camera_DcmiStreamAcquire(uint32 after, dcmi_frame_view *view, uint32 timeout) {
    (void)timeout;
    assert(acquire_calls < 8U);
    after_seen[acquire_calls++] = after;
    dwt.CYCCNT += SystemCoreClock / 1000U;
    if (acquire_result != STATUS_OK) return acquire_result;
    if (script_index == script_count) return STATUS_TIMEOUT;
    view->data = input;
    view->sequence = script_index + 1U;
    view->index = 0;
    view->generation = 1;
    ++script_index;
    return STATUS_OK;
}
static uint8 Camera_DcmiStreamValidate(const dcmi_frame_view *view) {
    /* No caller bytes may change before ownership has been checked. */
    assert(memcmp(output, saved, sizeof output) == 0);
    assert(barrier_calls == validate_calls + 1U);
    assert(memcmp(cam_gray_staging, expected, (uint32)cam_width * cam_height) == 0);
    ++validate_calls;
    return accept[view->sequence - 1U];
}
#else
static uint8 cam_dcmi_flag;
static uint8 *cam_dcmi_buffer;
static uint32 cam_dcmi_bytes;
static uint8 dcmi_busy;
static uint8 Camera_DcmiGetBusy(void) { return dcmi_busy; }
static status_enum capture_result = STATUS_OK, crop_result = STATUS_OK;
static unsigned capture_calls, init_calls;
static unsigned rebind_calls;
static status_enum Camera_DcmiSnapshotSetBuffer(void *buffer, uint32 bytes) {
    assert(!dcmi_busy && buffer == cam_capture_buffer && bytes == cam_dcmi_bytes);
    ++rebind_calls; return start_result;
}

static status_enum Camera_DcmiInit(uint8 *buffer, uint32 bytes) {
    assert(buffer == cam_capture_buffer && bytes == (uint32)cam_width * cam_height * 2U);
    ++init_calls;
    return start_result;
}
static status_enum Camera_DcmiCropDisable(void) { ++full_starts; return crop_result; }
static status_enum Camera_DcmiSetCrop(uint16 x, uint16 y, uint16 w, uint16 h) {
    assert(x == cam_offset_x && y == cam_offset_y && w == cam_width && h == cam_height);
    ++roi_starts; return crop_result;
}
static status_enum Camera_DcmiCaptureFrame(uint32 timeout) {
    (void)timeout;
    ++capture_calls;
    /* A failed hardware capture can leave a partially overwritten DMA buffer. */
    memcpy(cam_capture_buffer, input, (uint32)cam_width * cam_height * 2U);
    return capture_result;
}
#endif
'''


CHECKS = r'''
#if CAM_SENSOR_RGB565
static void check_all_rgb565_codes(void) {
    /* Exhaust the input domain against the original RGB channel formula.
     * The expected result does not use lookup tables or high/low decomposition. */
    static uint8 bus[65536U * 2U], gray[65536U + 2U];
    for (uint32 p = 0; p < 65536U; ++p) {
        bus[p * 2U] = (uint8)p;
        bus[p * 2U + 1U] = (uint8)(p >> 8);
    }
    memset(gray, 0xA5, sizeof gray);
    ov5640_convert_gray(gray + 1, bus, 65536U);
    assert(gray[0] == 0xA5 && gray[65537U] == 0xA5);
    for (uint32 p = 0; p < 65536U; ++p) {
        uint32 r5 = (p >> 11) & 31U;
        uint32 g6 = (p >> 5) & 63U;
        uint32 b5 = p & 31U;
        uint32 r = (r5 << 3) | (r5 >> 2);
        uint32 g = (g6 << 2) | (g6 >> 4);
        uint32 b = (b5 << 3) | (b5 >> 2);
        uint8 wanted = (uint8)((77U * r + 150U * g + 29U * b + 128U) >> 8);
        if (gray[p + 1U] != wanted) {
            fprintf(stderr, "RGB565 %04X: actual=%u expected=%u\n",
                    (unsigned)p, gray[p + 1U], wanted);
            assert(gray[p + 1U] == wanted);
        }
        assert(bus[p * 2U] == (uint8)p && bus[p * 2U + 1U] == (uint8)(p >> 8));
    }
}
#endif

static void prepare(void) {
    memset(output, 0xA5, sizeof output);
    memcpy(saved, output, sizeof output);
#if CAM_ENABLE_STREAM
    cam_stream_started = 0;
    cam_stream_sequence = cam_dropped_frames = 0;
    dwt.CYCCNT = 0;
    acquire_calls = validate_calls = barrier_calls = script_index = 0;
    script_count = 1;
    memset(accept, 1, sizeof accept);
    acquire_result = stop_result = STATUS_OK;
#else
    cam_dcmi_flag = 0;
    dcmi_busy = 0;
    capture_result = crop_result = STATUS_OK;
    capture_calls = init_calls = 0;
#endif
    start_result = STATUS_OK;
    full_starts = roi_starts = 0;
    cam_init_flag = 1;
    cam_width = CAM_SENSOR_WIDTH;
    cam_height = CAM_SENSOR_HEIGHT;
    cam_offset_x = cam_offset_y = 0;
}

static void check_conversion(void) {
#if CAM_SENSOR_RGB565
    /* Literal low-byte-first bus values and independently known luma values. */
    const uint8 sample[] = { 0,0, 255,255, 0,248, 224,7, 31,0, 255,7, 31,248, 224,255 };
    const uint8 gray[] = { 0,255,77,149,29,178,106,226 };
    uint8 ramp[512], result[256];
    for (unsigned n = 0; n < 256; ++n) {
        uint16 p = (uint16)(((n >> 3) << 11) | ((n >> 2) << 5) | (n >> 3));
        ramp[n * 2U] = (uint8)p; ramp[n * 2U + 1U] = (uint8)(p >> 8);
    }
    ov5640_convert_gray(result, ramp, 256);
    assert(result[0] == 0 && result[255] == 255);
    for (unsigned n = 1; n < 256; ++n) {
        assert(result[n] >= result[n - 1U]);
        /* RGB565 channel quantization can shift neutral 8-bit gray by five. */
        assert(result[n] <= n + 5U && result[n] + 5U >= n);
    }
#else
    /* Chroma deliberately differs from Y, including full-range sentinel bytes. */
    const uint8 sample[] = { 0,255, 255,0, 77,17, 149,199, 29,128, 178,34, 106,222, 226,56 };
    const uint8 gray[] = { 0,255,77,149,29,178,106,226 };
#endif
    uint8 guarded[10], source_copy[sizeof sample];
    memcpy(source_copy, sample, sizeof sample);
    /* Exercise every tail length of the four-pixel RGB loop, including zero.
     * Byte-offset input also ensures the implementation needs no alignment. */
    uint8 unaligned[sizeof sample + 1U];
    memcpy(unaligned + 1, sample, sizeof sample);
    for (unsigned count = 0; count <= 8; ++count) {
        memset(guarded, 0xA5, sizeof guarded);
        ov5640_convert_gray(guarded + 1, unaligned + 1, count);
        assert(guarded[0] == 0xA5);
        assert(memcmp(guarded + 1, gray, count) == 0);
        for (unsigned n = count + 1U; n < sizeof guarded; ++n)
            assert(guarded[n] == 0xA5);
        assert(memcmp(unaligned + 1, source_copy, sizeof sample) == 0);
    }
    assert(memcmp(sample, source_copy, sizeof sample) == 0);
    for (unsigned n = 0; n < PIXELS; ++n) {
        input[n * 2U] = sample[(n % 8U) * 2U];
        input[n * 2U + 1U] = sample[(n % 8U) * 2U + 1U];
        expected[n] = gray[n % 8U];
    }
}

static void check_output(unsigned pixels) {
    assert(output[0] == 0xA5);
    assert(memcmp(output + 1, expected, pixels) == 0);
    for (unsigned n = pixels + 1U; n < sizeof output; ++n) assert(output[n] == 0xA5);
}

#if !CAM_ENABLE_STREAM
static void check_raw_pair(void) {
    const uint8 *raw;
    uint32 raw_bytes;

    /* Both views must describe exactly one capture, including a smaller ROI. */
    for (unsigned roi = 0; roi < 2; ++roi) {
        prepare();
        if (roi) {
            cam_width = 80; cam_height = 60; cam_offset_x = 40; cam_offset_y = 30;
        }
        unsigned pixels = (unsigned)cam_width * cam_height;
        raw = NULL; raw_bytes = 0;
        assert(CAM_CaptureFrameWithRaw(output + 1, pixels, &raw, &raw_bytes, 10) == STATUS_OK);
        assert(capture_calls == 1 && init_calls == 1);
        assert(raw == cam_capture_buffer && raw_bytes == pixels * 2U);
        assert(memcmp(raw, input, raw_bytes) == 0);
        check_output(pixels);

        /* A second frame must update raw and gray together, not return a stale view. */
        memset(input, 0, sizeof input);
        memset(expected, 0, sizeof expected);
        assert(CAM_CaptureFrameWithRaw(output + 1, pixels, &raw, &raw_bytes, 10) == STATUS_OK);
        assert(capture_calls == 2 && init_calls == 1);
        assert(raw == cam_capture_buffer && raw_bytes == pixels * 2U);
        assert(memcmp(raw, input, raw_bytes) == 0);
        check_output(pixels);
        check_conversion();
    }

    /* Failed captures may overwrite DMA memory but cannot publish it or touch gray. */
    for (unsigned failure = 0; failure < 7; ++failure) {
        prepare();
        raw = input; raw_bytes = sizeof input;
        status_enum wanted = STATUS_ERROR;
        uint8 *gray = output + 1;
        uint32 gray_size = PIXELS;
        switch (failure) {
        case 0: capture_result = STATUS_TIMEOUT; wanted = STATUS_TIMEOUT; break;
        case 1: capture_result = STATUS_ERROR; break;
        case 2: start_result = STATUS_ERROR; break;
        case 3: crop_result = STATUS_ERROR; break;
        case 4: cam_init_flag = 0; break;
        case 5: gray = NULL; wanted = STATUS_PARAM; break;
        case 6: gray_size = PIXELS - 1U; wanted = STATUS_PARAM; break;
        }
        assert(CAM_CaptureFrameWithRaw(gray, gray_size, &raw, &raw_bytes, 10) == wanted);
        assert(raw == NULL && raw_bytes == 0);
        assert(memcmp(output, saved, sizeof output) == 0);
        assert(capture_calls == (failure < 2 ? 1U : 0U));
        if (failure >= 4) assert(init_calls == 0);
    }

    /* Missing output arguments must be rejected before any DCMI work starts. */
    for (unsigned missing = 0; missing < 3; ++missing) {
        prepare();
        raw = input; raw_bytes = sizeof input;
        const uint8 **raw_arg = missing == 1 ? &raw : NULL;
        uint32 *size_arg = missing == 0 ? &raw_bytes : NULL;
        assert(CAM_CaptureFrameWithRaw(output + 1, PIXELS, raw_arg, size_arg, 10) == STATUS_PARAM);
        if (raw_arg) assert(raw == NULL);
        if (size_arg) assert(raw_bytes == 0);
        assert(capture_calls == 0 && init_calls == 0);
        assert(memcmp(output, saved, sizeof output) == 0);
    }

    /* A rejected frame remains diagnostic-only, and the DMA must be stopped. */
    prepare();
    capture_result = STATUS_ERROR;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_ERROR);
    raw = NULL; raw_bytes = 0;
    assert(CAM_GetStoppedRawForDiagnostics(&raw, &raw_bytes) == STATUS_OK);
    assert(raw == cam_capture_buffer && raw_bytes == PIXELS * 2U);
    assert(memcmp(output, saved, sizeof output) == 0);
    dcmi_busy = 1;
    assert(CAM_GetStoppedRawForDiagnostics(&raw, &raw_bytes) == STATUS_ERROR);
    assert(raw == NULL && raw_bytes == 0);
    dcmi_busy = 0;
    cam_dcmi_flag = 0;
    assert(CAM_GetStoppedRawForDiagnostics(&raw, &raw_bytes) == STATUS_ERROR);
    assert(raw == NULL && raw_bytes == 0);
}
#endif

int main(void) {
#if CAM_SENSOR_RGB565
    check_all_rgb565_codes();
#endif
    check_conversion();
    prepare();
    assert(CAM_GetBufferSize() == PIXELS);
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_OK);
    assert(full_starts == 1 && roi_starts == 0);
    check_output(PIXELS);

    prepare();
    cam_width = 80; cam_height = 60; cam_offset_x = 40; cam_offset_y = 30;
    assert(CAM_GetBufferSize() == 4800U);
    assert(CAM_CaptureFrame(output + 1, 4800, 10) == STATUS_OK);
    assert(full_starts == 0 && roi_starts == 1);
    check_output(4800);

    prepare();
    assert(CAM_CaptureFrame(NULL, PIXELS, 10) == STATUS_PARAM);
    assert(CAM_CaptureFrame(output + 1, PIXELS - 1U, 10) == STATUS_PARAM);
    cam_init_flag = 0;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_ERROR);
    assert(memcmp(output, saved, sizeof output) == 0);

    prepare();
    start_result = STATUS_ERROR;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_ERROR);
    assert(memcmp(output, saved, sizeof output) == 0);

#if CAM_ENABLE_STREAM
    prepare();
    accept[0] = 0;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 0) == STATUS_TIMEOUT);
    assert(validate_calls == 1 && cam_stream_sequence == 0);
    assert(memcmp(output, saved, sizeof output) == 0);
    /* A later completed frame is converted and published without restarting DMA. */
    script_count = 2;
    accept[1] = 1;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_OK);
    assert(cam_stream_sequence == 2 && cam_dropped_frames == 1);
    assert(full_starts == 1);
    check_output(PIXELS);

    prepare();
    accept[0] = 0; script_count = 2;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_OK);
    assert(acquire_calls == 2 && after_seen[0] == 0 && after_seen[1] == 1);
    assert(cam_stream_sequence == 2 && cam_dropped_frames == 1);
    check_output(PIXELS);

    prepare();
    accept[0] = 0;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_TIMEOUT);
    assert(memcmp(output, saved, sizeof output) == 0);

    prepare();
    acquire_result = STATUS_ERROR;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_ERROR);
    assert(!cam_stream_started && stop_calls == 1);
    assert(memcmp(output, saved, sizeof output) == 0);
#else
    prepare();
    capture_result = STATUS_TIMEOUT;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_TIMEOUT);
    assert(memcmp(output, saved, sizeof output) == 0);
    capture_result = STATUS_OK;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_OK);
    check_output(PIXELS);
    prepare();
    crop_result = STATUS_ERROR;
    unsigned before = capture_calls;
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_ERROR);
    assert(capture_calls == before && memcmp(output, saved, sizeof output) == 0);
    check_raw_pair();
    prepare();
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_OK);
    unsigned previous_inits = init_calls, previous_rebinds = rebind_calls;
    cam_dcmi_buffer = input; /* another valid same-sized raw buffer, idle */
    assert(CAM_CaptureFrame(output + 1, PIXELS, 10) == STATUS_OK);
    assert(init_calls == previous_inits && rebind_calls == previous_rebinds + 1);
    assert(cam_dcmi_buffer == cam_capture_buffer);
#endif
    printf("PASS: %s -> Gray8, %s, byte order/luma/guards/crop/failure ownership%s\n",
           CAM_SENSOR_RGB565 ? "RGB565" : "YUYV", CAM_ENABLE_STREAM ? "stream" : "snapshot",
           CAM_ENABLE_STREAM ? "" : "/same-frame raw views");
#if CAM_SENSOR_RGB565
    puts("PASS: actual driver tables and conversion match all 65536 RGB565 values");
#endif
    return 0;
}
'''


def main():
    compiler = shutil.which("gcc")
    if not compiler:
        raise SystemExit("GCC is required to run the OV5640 host regression.")
    source = (ROOT / "Lib/cam/Source/ov5640.c").read_text(encoding="gbk")
    tables = (lookup_table(source, "ov5640_gray_high")
              + lookup_table(source, "ov5640_gray_low"))
    common = function(source, "ov5640_convert_gray") + function(source, "CAM_GetBufferSize")
    stream = function(source, "ov5640_stop_stream") + function(source, "ov5640_capture_stream")
    capture = function(source, "CAM_CaptureFrame")
    capture_raw = function(source, "CAM_CaptureFrameWithRaw")
    capture_stopped_raw = function(source, "CAM_GetStoppedRawForDiagnostics")
    OUT.mkdir(parents=True, exist_ok=True)
    for rgb in (1, 0):
        for enabled in (1, 0):
            profile = f"{'rgb565' if rgb else 'yuyv'}_{'stream' if enabled else 'snapshot'}"
            generated = OUT / f"{profile}.c"
            executable = OUT / f"{profile}.exe"
            generated.write_text(PREAMBLE + (tables if rgb else "") + common
                                 + (stream if enabled else "") + capture
                                 + (capture_raw + capture_stopped_raw if not enabled else "") + CHECKS,
                                 encoding="utf-8")
            subprocess.run([compiler, "-std=c99", "-Wall", "-Wextra", "-Werror",
                            f"-DCAM_SENSOR_RGB565={rgb}", f"-DCAM_ENABLE_STREAM={enabled}",
                            str(generated), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    main()
